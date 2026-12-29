import hmac
import json
import os
import re
import threading
import time
from datetime import datetime

from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import classes
import game
import advice
import metaplan as metaplan_mod
import planner
import solver
from solver import (MIN_LEN, QUESTS, Filters, Lexicon, letters_only, read_tsv, restriction_key_ok,
                    restrictions_ok)

HERE = os.path.dirname(os.path.abspath(__file__))
LISTS_DIR = os.environ.get("LISTS_DIR", os.path.join(HERE, "lists"))
STATE_DIR = os.environ.get("STATE_DIR", "/data")
GAME_DIR = os.environ.get("GAME_DIR", "/game")
BLOCK_FILE = os.path.join(STATE_DIR, "blocked.txt")
BOARD_FILE = os.path.join(STATE_DIR, "board.json")         # the last board Magic Wand sent
TOKEN_FILE = os.path.join(STATE_DIR, "board_token.txt")    # its upload token; no file = uploads off
PREFS_FILE = os.path.join(STATE_DIR, "prefs.json")         # the page's choices, for the advice sent to Magic Wand
# Board uploads from Magic Wand (the owner's own companion tool): off unless MAGIC_WAND=1
MAGIC_WAND = os.environ.get("MAGIC_WAND", "").strip().lower() in ("1", "true", "yes", "on")
MAX_RACK = 80
POS_TAGS = "nvarx" + "".join(game.KINDS.values())

with open(os.path.join(LISTS_DIR, "dicts.json")) as f:
    DICTS = json.load(f)
# the game's own word list, if the player supplied units.json
GAME_FILE = game.find(GAME_DIR)
if GAME_FILE:
    DICTS.insert(0, {"id": "game", "label": "Towers of Babble (game data)", "count": None, "game": True})
solver.CURSED.update(game.load_cursed(GAME_DIR))   # enables the "cursed word" quest
GAME_BLACKLIST = game.load_blacklist(GAME_DIR)     # words the game refuses: always hidden
HARV_TAGS = {"wood", "ore", "crystal", "multi", "multi_harvest", "harvest_aura"}
DICT_IDS = [d["id"] for d in DICTS]
DEFAULT_DICT = os.environ.get("DEFAULT_DICT") or ("game" if GAME_FILE else "nwl2023")
if DEFAULT_DICT not in DICT_IDS:
    DEFAULT_DICT = DICT_IDS[0]

_lex: dict[str, Lexicon] = {}
_sets: dict[str, frozenset] = {}
_lock = threading.Lock()


def load_game() -> Lexicon:
    defs: dict[str, str] = {}
    for d in ("csw21", "nwl2023"):   # borrow definitions; NWL's win where both have one
        path = os.path.join(LISTS_DIR, f"words-{d}.tsv")
        if os.path.exists(path):
            defs.update((w, df) for w, _, df in read_tsv(path) if df)
    rows, stats, effects, harv = game.load(GAME_FILE, defs)
    solver.HARVESTERS.update(harv)
    DICTS[0]["count"] = sum(1 for r in rows if len(r[0]) >= MIN_LEN)
    return Lexicon(rows=rows, units=stats, effects=effects)


def get_lex(dict_id: str) -> Lexicon:
    if dict_id not in DICT_IDS:
        raise HTTPException(400, f"unknown dictionary {dict_id}")
    with _lock:
        if dict_id not in _lex:
            _lex[dict_id] = load_game() if dict_id == "game" else \
                Lexicon(os.path.join(LISTS_DIR, f"words-{dict_id}.tsv"))
        return _lex[dict_id]


def word_set(dict_id: str) -> frozenset:
    """Just the words of a list, for membership checks without building a full Lexicon."""
    if dict_id not in _sets:
        if dict_id == "game":
            _sets[dict_id] = frozenset(get_lex("game").words)
        else:
            with open(os.path.join(LISTS_DIR, f"words-{dict_id}.tsv"), encoding="utf-8") as f:
                _sets[dict_id] = frozenset(line.split("\t", 1)[0] for line in f)
    return _sets[dict_id]


# ---------- blocklist (shared across workers via a file) ----------
_block_cache = (None, frozenset())


def blocked() -> frozenset:
    global _block_cache
    try:
        mtime = os.path.getmtime(BLOCK_FILE)
    except OSError:
        return frozenset()
    if _block_cache[0] != mtime:
        with open(BLOCK_FILE, encoding="utf-8") as f:
            _block_cache = (mtime, frozenset(w for w in (letters_only(x) for x in f) if w))
    return _block_cache[1]


def write_blocked(words: set[str]) -> None:
    os.makedirs(STATE_DIR, exist_ok=True)
    tmp = BLOCK_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("".join(w + "\n" for w in sorted(words)))
    os.replace(tmp, BLOCK_FILE)


app = FastAPI(title="Babble Helper")


@app.middleware("http")
async def revalidate(request, call_next):
    """The page and its scripts: browsers ask for a newer copy on every load (no stale app.js
    after an update)."""
    resp = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        resp.headers["Cache-Control"] = "no-cache"
    return resp


app.mount("/static", StaticFiles(directory=os.path.join(HERE, "static")), name="static")


def make_filters(min_len: int, max_len: int, pos: str, exclude_nouns: bool, quest: str = "",
                 restrict: str = "", prefer: str = "", effects: str = "", need: str = "",
                 harv: str = "", tinit: str = "", tlen: str = "", mlen: str = "") -> Filters:
    def lens(s: str) -> frozenset:
        return frozenset(int(x) for x in re.findall(r"\d{1,2}", s))
    return Filters(min_len=max(MIN_LEN, min_len), max_len=min(15, max_len),
                   t_noinit="".join(sorted(set(letters_only(tinit)))), t_nolen=lens(tlen), m_nolen=lens(mlen),
                   include_pos="".join(c for c in pos if c in POS_TAGS),
                   exclude_nouns=exclude_nouns, blocked=blocked() | GAME_BLACKLIST,
                   quest=quest if quest in QUESTS or re.fullmatch(r"word:[A-Z]{3,15}", quest) else "",
                   prefer="".join(c for c in prefer if c in POS_TAGS),
                   effects=frozenset(e for e in effects.split(",")[:40] if re.fullmatch(r"[a-z_]{1,30}", e)),
                   restrict=tuple(dict.fromkeys(r for r in restrict.split(",")[:20] if restriction_key_ok(r))),
                   need="".join(sorted(set(letters_only(need))))[:5],
                   harv=frozenset(t for t in harv.split(",") if t in HARV_TAGS))


@app.get("/")
def index():
    return FileResponse(os.path.join(HERE, "static", "index.html"))


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return FileResponse(os.path.join(HERE, "static", "favicon-32.png"), media_type="image/png")


@app.get("/api/dicts")
def dicts():
    if GAME_FILE:
        get_lex("game")   # fills in its word count
    return {"dicts": DICTS, "default": DEFAULT_DICT, "cursed": len(solver.CURSED),
            "blacklist": len(GAME_BLACKLIST), "magic_wand": MAGIC_WAND}


@app.get("/api/words")
def words(letters: str, dict: str = DEFAULT_DICT, min_len: int = MIN_LEN, max_len: int = 15, pos: str = "",
          exclude_nouns: bool = False, contains: str = "", starts: str = "", ends: str = "",
          must: str = "", quest: str = "", restrict: str = "", prefer: str = "", effects: str = "",
          need: str = "", harv: str = "", tinit: str = "", tlen: str = "", mlen: str = "",
          start: str = "", limit: int = Query(3000, le=10000)):
    lex = get_lex(dict)
    letters = letters_only(letters)[:MAX_RACK]
    flt = make_filters(min_len, max_len, pos, exclude_nouns, quest, restrict, prefer, effects, need, harv,
                       tinit, tlen, mlen)
    return lex.find_words(letters, flt, letters_only(contains), letters_only(starts),
                          letters_only(ends), letters_only(must), limit, letters_only(start)[:26])


class SolveReq(BaseModel):
    letters: str
    dict: str = DEFAULT_DICT
    must_words: list[str] = []
    must_letters: str = ""
    min_len: int = MIN_LEN
    max_len: int = 15
    pos: str = ""
    exclude_nouns: bool = False
    quest: str = ""
    prefer: str = ""         # unit types whose combos are listed first
    effects: str = ""        # comma-separated modifier effects whose combos are listed first
    restrict: str = ""       # comma-separated level restrictions
    need: str = ""           # level restriction: letters every word must contain
    harv: str = ""           # comma-separated harvester tags every harvester must have
    tinit: str = ""          # level rules about what's built: tower initials used,
    tlen: str = ""           # tower word lengths used,
    mlen: str = ""           # modifier word lengths used
    start: str = ""        # sort letter: rank combos by their best word starting with it
    sort: str = ""           # "best" or "vowels" (any sort if loose): search specially for it
    loose: bool = False      # rank by the sort first, leftovers second
    slack: int = Field(0, ge=0, le=3)
    time_limit: float = Field(3.0, ge=0.5, le=15.0)


@app.post("/api/solve")
def solve(req: SolveReq):
    lex = get_lex(req.dict)
    letters = letters_only(req.letters)[:MAX_RACK]
    flt = make_filters(req.min_len, req.max_len, req.pos, req.exclude_nouns, req.quest, req.restrict,
                       req.prefer, req.effects, req.need, req.harv, req.tinit, req.tlen, req.mlen)
    must_words = [w for w in (letters_only(x) for x in req.must_words) if w]
    res = lex.solve(letters, flt, must_words, letters_only(req.must_letters),
                    slack=req.slack, time_limit=req.time_limit, start=letters_only(req.start)[:6],
                    sort=req.sort, loose=req.loose)
    # pinned words are always kept, so flag any that break a level restriction
    res["pinned_restricted"] = [w for w in must_words if not restrictions_ok(w, flt.restrict, flt.need)]
    return res


class PlanReq(SolveReq):
    staged: str = ""         # tiles already in the active word (a reroll keeps them)
    round_vowel: str = ""    # level rule: one vowel per wave
    banned: str = ""         # level rule: letters never drawn
    no_dupes: bool = False   # level rule: the rack never holds two of a letter
    minted: bool = False     # relic: tiles worth 2+ points survive a reroll
    forced: bool = False     # level rule: every word rerolls the rest of the rack
    can_reroll: bool = True  # False when the player can't afford a reroll
    rank: str = Field("quest", pattern="^(quest|points|meta)$")   # quest words first, most points, or the meta plan
    meta_need: str = Field("", max_length=15)   # first letters the chosen meta word plan still needs
    board_quests: bool = False   # also aim at the quests of the last board Magic Wand sent
    mystery_guess: str = Field("", max_length=15)
    mystery_def: str = Field("", max_length=600)
    mystery_auto: bool = False
    build_bonus: int = Field(0, ge=0, le=99)   # talent bonuses to the building limit (EXPANSIVE...)
    clever: bool = False     # relic: the first 2 rack clears each wave refill the rack
    clever_left: int = Field(2, ge=0, le=2)   # of those refills, how many are left this wave
    rack_size: int = Field(0, ge=0, le=40)    # rack capacity (tiles a refill brings)


@app.post("/api/plan")
def plan(req: PlanReq):
    """Best use of letters: words to play now, tiles to keep, then one free reroll."""
    lex = get_lex(req.dict)
    rack = letters_only(req.letters)[:MAX_RACK]
    if not rack:
        return {"plans": []}
    flt = make_filters(req.min_len, req.max_len, req.pos, req.exclude_nouns, req.quest, req.restrict,
                       req.prefer, req.effects, req.need, req.harv, req.tinit, req.tlen, req.mlen)
    quest = flt.quest if flt.quest != "kind3" else ""
    quests, used, unknown, tips = None, [], [], []
    room = None
    if req.board_quests and MAGIC_WAND:
        board = read_json(BOARD_FILE) or {}
        if board.get("towers") or board.get("harvesters"):
            room = advice.build_room(board, req.build_bonus)
        quests, used, unknown = advice.board_quests(
            board, {"mystery_guess": req.mystery_guess, "mystery_def": req.mystery_def,
                    "mystery_auto": req.mystery_auto}, quest, rack=rack + letters_only(req.staged), tips=tips)
    rank = req.rank
    if rank == "meta":
        quests = advice.with_meta(quests if quests is not None else [(quest, 1.0, True)] if quest else [],
                                  letters_only(req.meta_need))
        rank = "quest"
    clever_n = req.clever_left
    if req.board_quests and MAGIC_WAND:   # Magic Wand's count wins if it sends one
        clever_n = advice.clever_left(board, {"clever_left": req.clever_left})
    rv = letters_only(req.round_vowel)[:1]
    pl = planner.Planner(lex, flt, quest, rv if rv in solver.VOWELS else "", letters_only(req.banned),
                         req.no_dupes, req.minted, quests=quests, builds_left=room["left"] if room else None,
                         clever=clever_n if req.clever else 0, rack_size=req.rack_size)
    res = pl.plan(rack, letters_only(req.staged)[:15], req.forced, min(req.time_limit * 2, 12.0),
                  can_reroll=req.can_reroll, rank=rank)
    for p in res.get("plans", []):   # which quests each word counts for (no more than each still needs)
        hits: dict[str, list[str]] = {}
        for k, _, left in pl.quests:
            if k == "clear":
                continue
            cap = (99 if left else 1) if isinstance(left, bool) else int(left)
            ws = sorted(set(p.get("words", [])), key=lambda w: sum(pl.meets(w, q) for q, _, _ in pl.quests))
            if k.startswith("same:"):   # the copies quest: the building with the most copies after this plan
                own = planner.same_owned(k)
                ws.sort(key=lambda w: -(own.get(w, 0) + p["words"].count(w)))
                lead = max(own.values(), default=0)   # labelled only if it passes the copies you lead with
                ws = [w for w in ws if own.get(w, 0) + p["words"].count(w) > lead][:1]
            for w in ws:
                if cap and pl.meets(w, k):   # words that meet fewer quests take it first
                    hits.setdefault(w, []).append(advice.quest_label(k))
                    cap -= 1
        p["quest_hits"] = hits
    return {**res, "quests": [{"key": k, "weight": w, "left": r} for k, w, r in pl.quests],
            "quests_used": used, "quests_unknown": unknown, "quest_tips": tips, "build_room": room}


@app.get("/api/meta")
def meta(line: str, dict: str = DEFAULT_DICT, min_len: int = Query(8, ge=3, le=15), limit: int = Query(300, le=2000)):
    """Meta word helper: words of min_len+ letters that contain the initials already in a line
    of buildings ("?" = an empty spot). Each result says which initials are still needed."""
    pat = re.sub(r"[^A-Z?]", "", line.upper())[:15]
    if not pat.strip("?"):
        return {"line": pat, "total": 0, "words": []}
    lex = get_lex(dict)
    rx = re.compile("(?=(" + pat.replace("?", "[A-Z]") + "))")
    skip = blocked() | GAME_BLACKLIST
    fixed = sum(c != "?" for c in pat)
    out = []
    for w in lex.words:
        if len(w) < min_len or len(w) < len(pat) or w in skip:
            continue
        m = rx.search(w)
        if not m:
            continue
        at = m.start()
        # the word's letters outside the line's filled spots, in order
        needed = w[:at] + "".join(c for c, p in zip(w[at:at + len(pat)], pat) if p == "?") + w[at + len(pat):]
        out.append({"w": w, "at": at, "need": needed, "n": len(w) - fixed, "p": lex.pos_of.get(w, ""),
                    "s": lex.score(w)})
    out.sort(key=lambda r: (r["n"], -r["s"], r["w"]))
    return {"line": pat, "total": len(out), "words": out[:limit]}


@app.get("/api/check")
def check(word: str, dict: str = DEFAULT_DICT):
    """Definition (from the current list) plus which lists contain the word."""
    w = letters_only(word)
    lex = get_lex(dict)
    info = lex.word_info(w) if w in lex.pos_of else {"w": w, "s": lex.score(w), "p": "", "d": ""}
    if not info["d"]:
        for d in DICT_IDS:   # borrow a definition from another list if this one has none
            other = _lex.get(d)
            if other and other.defs.get(w):
                info = {**info, "d": other.defs[w], "p": info["p"] or other.pos_of[w]}
                break
    unit = get_lex("game").units.get(w) if GAME_FILE else None
    if unit:   # the game's type and stats, whichever list is selected
        info = {**info, "unit": json.loads(unit), "kind": get_lex("game").pos_of[w]}
    return {**info, "in": [d for d in DICT_IDS if w in word_set(d)], "blocked": w in blocked(),
            "blacklisted": w in GAME_BLACKLIST}


# ---------- board: buildings on the map, secret classes, uploads from Magic Wand ----------
class Building(BaseModel):
    word: str = Field("", max_length=40)
    modifiers: list[str] = Field([], max_length=6)
    starting: bool = False   # brought into the level (for "Starting towers can only hold one mod")
    x: int | None = Field(None, ge=-1, le=1000)   # map anchor (bottom-left cell, y up), for meta words
    y: int | None = Field(None, ge=-1, le=1000)
    locked: bool = False     # placed before a wave started: can't move any more


class Mystery(BaseModel):
    definition: str = Field("", max_length=600)
    answer: str = Field("", max_length=20)     # the puzzle's solution: the page hides it unless asked
    length: int = Field(0, ge=0, le=15)
    major: bool = False


class Held(BaseModel):
    """A word the player holds but hasn't placed (a building, or a modifier to attach)."""
    word: str = Field("", max_length=40)
    kind: str = Field("", max_length=30)   # TOWER, HARVESTER, MODIFIER_ACTION, MODIFIER_QUALITY
    starting: bool = False


class Grid(BaseModel):
    """The level's map: rows top to bottom, "." = open buildable ground."""
    w: int = Field(0, ge=0, le=200)
    h: int = Field(0, ge=0, le=200)
    cells: list[str] = Field([], max_length=200)


class QuestProgress(BaseModel):
    text: str = Field("", max_length=400)
    done: int = Field(0, ge=0, le=100000)
    target: int = Field(0, ge=0, le=100000)
    complete: bool = False
    major: bool = False


class BoardUpload(BaseModel):
    grid: Grid | None = None
    quest_progress: list[QuestProgress] = Field([], max_length=30)   # every quest, finished ones too
    mystery: list[Mystery] = Field([], max_length=10)   # open mystery-word quests
    inventory: list[Held] = Field([], max_length=200)   # held, not placed
    staged: str = Field("", max_length=20)        # tiles in the active word (kept by a reroll)
    rack_capacity: int = Field(0, ge=0, le=60)
    reroll_cost: int = Field(0, ge=0, le=100000)  # ore; 0 = free
    round_vowel: str = Field("", max_length=1)    # one-vowel rule: this wave's vowel
    relics: list[str] = Field([], max_length=50)  # relic ids, e.g. minted, clever, classist
    resources: dict[str, int] = Field({}, max_length=10)   # wood, ore, crystal on hand
    wave: int = Field(0, ge=0, le=1000)
    wave_total: int = Field(0, ge=0, le=1000)
    phase: str = Field("", max_length=20)          # prep or combat
    rack: str = Field("", max_length=200)
    level: str = Field("", max_length=100)
    quest: str = Field("", max_length=400)
    quests: list[str] = Field([], max_length=30)
    restrictions: list[str] = Field([], max_length=30)
    towers: list[Building] = Field([], max_length=200)
    harvesters: list[Building] = Field([], max_length=200)


def board_token() -> str:
    try:
        with open(TOKEN_FILE, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


@app.post("/api/board")
def put_board(board: BoardUpload, authorization: str = Header("")):
    """Magic Wand sends the current game state here. Needs "Authorization: Bearer <token>",
    the token being the contents of state/board_token.txt. Off unless MAGIC_WAND=1."""
    if not MAGIC_WAND:
        raise HTTPException(404, "Not Found")
    token = board_token()
    if not token:
        raise HTTPException(503, "board uploads are off: no state/board_token.txt")
    sent = authorization[7:].strip() if authorization[:7].lower() == "bearer " else ""
    if not hmac.compare_digest(sent.encode(), token.encode()):
        raise HTTPException(401, "missing or wrong token")
    if any(len(s) > 400 for s in board.quests + board.restrictions):
        raise HTTPException(422, "quest or restriction text too long")
    data = board.model_dump()
    # milliseconds, so two uploads in the same second still count as two for the page's Live mode
    data["received_at"] = datetime.now().astimezone().isoformat(timespec="milliseconds")
    write_json(BOARD_FILE, data)
    out = {"ok": True, "received_at": data["received_at"],
           "buildings": len(board.towers) + len(board.harvesters), "advice": None}
    try:   # the top "Best use" plan, for Magic Wand to show; never fails the upload
        prefs = read_json(PREFS_FILE)
        out["advice"] = advice.build(get_lex(prefs.get("dict") if prefs.get("dict") in DICT_IDS else
                                             ("game" if GAME_FILE else DEFAULT_DICT)),
                                     make_filters, data, prefs, time_limit=5.0)
    except Exception as e:   # noqa: BLE001
        print("advice failed:", repr(e), flush=True)
    return out


def write_json(path: str, data) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def read_json(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


class Prefs(BaseModel):
    """The page's own choices, used for the advice sent back to Magic Wand."""
    dict: str = Field("", max_length=20)
    quest: str = Field("", max_length=30)
    pos: str = Field("", max_length=10)
    prefer: str = Field("", max_length=10)
    effects: str = Field("", max_length=800)
    harv: str = Field("", max_length=100)
    exclude_nouns: bool = False
    min_len: int = Field(3, ge=3, le=15)
    max_len: int = Field(15, ge=3, le=15)
    restrict: str = Field("", max_length=300)
    need: str = Field("", max_length=5)
    tinit: str = Field("", max_length=26)
    tlen: str = Field("", max_length=40)
    mlen: str = Field("", max_length=40)
    minted: bool = False
    mystery_def: str = Field("", max_length=600)
    mystery_guess: str = Field("", max_length=15)
    mystery_auto: bool = False
    plan_rank: str = Field("quest", pattern="^(quest|points|meta)$")
    meta_need: str = Field("", max_length=15)
    build_bonus: int = Field(0, ge=0, le=99)
    clever_left: int = Field(2, ge=0, le=2)


@app.post("/api/prefs")
def put_prefs(prefs: Prefs):
    if not MAGIC_WAND:
        raise HTTPException(404, "Not Found")
    write_json(PREFS_FILE, prefs.model_dump())
    return {"ok": True}


@app.get("/api/board")
def get_board():
    """The last board Magic Wand sent, or {} if none."""
    if not MAGIC_WAND:
        raise HTTPException(404, "Not Found")
    try:
        with open(BOARD_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


_meta_planners: dict = {}


@app.get("/api/metaplan")
def metaplan(limit: int = Query(10, ge=1, le=30), max_new: int = Query(6, ge=1, le=15), held_first: bool = False,
             deletions: bool = False, meta_too: bool = False):
    """Meta word plans for the last board Magic Wand sent (needs its map and building positions)."""
    if not MAGIC_WAND:
        raise HTTPException(404, "Not Found")
    board = read_json(BOARD_FILE) or {}
    grid = board.get("grid") or {}
    if not grid.get("w") or not grid.get("cells"):
        return {"grid": None, "plans": [], "active": []}
    if "game" not in DICT_IDS:
        raise HTTPException(400, "Meta word plans need the game's units.json in game/")
    lex = get_lex("game")
    skip = blocked() | GAME_BLACKLIST
    key = (id(lex), skip)
    mp = _meta_planners.get(key)
    if mp is None:
        _meta_planners.clear()
        mp = _meta_planners[key] = metaplan_mod.MetaPlanner(lex, skip, solver.CURSED)
    buildings = [b for b in (board.get("towers") or []) + (board.get("harvesters") or [])]
    m = metaplan_mod.Map(grid, buildings)
    held = [h["word"] for h in board.get("inventory") or [] if h.get("kind") in ("TOWER", "HARVESTER")]
    lv = advice.level_rules(board.get("restrictions") or [], board)
    relics = [str(r).lower() for r in board.get("relics") or []]
    res = mp.plan(m, held, letters_only(board.get("rack", "")), lv["tinit"], "mirrored" in relics, limit, max_new,
                  any(re.search(r"only one vowel", r, re.I) for r in board.get("restrictions") or []),
                  next((int(hit[1]) for t in board.get("quests") or [board.get("quest") or ""]
                        if (hit := re.search(r"meta word of (\d+) or more letters", str(t), re.I))), 0),
                  held_first=held_first)
    room = advice.build_room(board, (read_json(PREFS_FILE) or {}).get("build_bonus", 0))
    return {"grid": {"w": m.w, "h": m.h, "cells": grid.get("cells")},
            "buildings": [{"x": b.get("x"), "y": b.get("y"), "c": b["word"][0].upper(), "word": b["word"].upper(),
                           "locked": bool(b.get("locked"))} for b in m.at.values()],
            "held": held, "build_room": room,
            # shown when asked, and always when held buildings can't be placed (no free slot)
            "deletions": metaplan_mod.deletions(lex, board, res["active"], held=held, protect_meta=not meta_too)
            if deletions or (held and room["placed"] + len(held) > room["limit"]) else None,
            "nodes_sent": isinstance(board.get("nodes"), list),
            "dmg_sent": any("dmg_dealt" in b for b in board.get("towers") or []),
            "frugal": "frugal" in [str(r).lower() for r in board.get("relics") or []], **res}


class EvalReq(BaseModel):
    buildings: list[Building] = Field([], max_length=200)
    held: list[Held] = Field([], max_length=200)   # inventory: buildings to place, modifiers to attach
    rack: str = ""                 # for modifier suggestions
    classist: bool = False         # the relic that lowers every threshold to 2/3
    slots: int = Field(2, ge=1, le=3)   # modifier slots per building
    tower_slots: int = Field(0, ge=0, le=3)   # level rule "Towers can hold only 1 modifier" (0 = slots)
    starting_one_mod: bool = False   # level rule "Starting towers can only hold one mod"
    base1: list[str] = Field([], max_length=3)   # level rules "1 base damage/range/HP"
    suggest: bool = True
    restrict: str = ""
    need: str = ""
    mlen: str = ""                 # level rule: modifier lengths already used
    unique_mod_len: bool = False   # level rule "Each new modifier needs a unique word length"


_defaults: dict = {}


def kind_defaults() -> dict:
    if not _defaults and GAME_FILE:
        _defaults.update(game.load_defaults(GAME_FILE))
    return _defaults


@app.post("/api/board/eval")
def eval_board(req: EvalReq):
    """Each building's secret classes (met, then closest) and, from the rack, the modifiers
    that would complete the most classes. Plus progress on the "fully modded" quest."""
    if not GAME_FILE:
        raise HTTPException(400, "needs the game's units.json")
    lex = get_lex("game")
    stats = lambda w: json.loads(lex.units[w]) if w in lex.units else None
    rack = letters_only(req.rack)[:MAX_RACK]
    mods_avail: list[tuple[str, dict, bool]] = []   # (word, stats, held)
    held_mods: dict[str, int] = {}   # held modifier -> copies (attached without spelling it)
    held_builds: list[Building] = []
    for h in req.held:
        hw = letters_only(h.word)
        hk = lex.pos_of.get(hw, "")
        if hw not in lex.units:
            continue
        if hk in ("A", "Q"):
            held_mods[hw] = held_mods.get(hw, 0) + 1
        elif hk in ("T", "H"):
            held_builds.append(Building(word=hw, starting=h.starting))
    if req.suggest:
        used_lens = {int(x) for x in re.findall(r"\d+", req.mlen)}
        mods_avail = [(w, stats(w), True) for w in held_mods if len(w) not in used_lens]
        if rack:
            flt = make_filters(MIN_LEN, 15, "AQ", False, restrict=req.restrict, need=req.need, mlen=req.mlen)
            found = lex.find_words(rack, flt, limit=4000)["words"]
            mods_avail += [(r["w"], stats(r["w"]), False) for r in found
                           if r["w"] in lex.units and r["w"] not in held_mods]
    out = []
    for b, is_held in [(b, False) for b in req.buildings] + [(b, True) for b in held_builds]:
        w = letters_only(b.word)
        if not w:
            continue
        unit, kind = stats(w), lex.pos_of.get(w, "")
        row = {"word": w, "kind": kind, "modifiers": [], "error": "", "held": is_held}
        if not unit:
            row["error"] = "not in the game's word list"
            out.append(row)
            continue
        mods = []
        for m in b.modifiers:
            mw = letters_only(m)
            if not mw:
                continue
            mu, mk = stats(mw), lex.pos_of.get(mw, "")
            ok = bool(mu) and mk in ("A", "Q")
            row["modifiers"].append({"word": mw, "kind": mk, "ok": ok})
            if ok:
                mods.append(mu)
        if kind not in ("T", "H"):
            row["error"] = "only towers and harvesters have classes"
            out.append(row)
            continue
        base1 = frozenset(x for x in req.base1 if x in ("damage", "range", "hp"))

        def evf(ms: list[dict], unit=unit, kind=kind, base1=base1) -> dict:
            return classes.evaluate(unit, kind, ms, req.classist, base1, kind_defaults().get(kind))

        ev = evf(mods)
        row.update(ev)
        slots = req.tower_slots if kind == "T" and req.tower_slots else req.slots
        if kind == "T" and b.starting and req.starting_one_mod:
            slots = 1
        row["starting"] = b.starting
        free = slots - len(mods)
        row["free_slots"] = max(0, free)
        if free > 0 and mods_avail:
            row["suggestions"] = suggest(evf, mods, mods_avail, rack, set(ev["met"]), free,
                                         req.unique_mod_len, held_mods)
        out.append(row)
    placed = [r for r in out if not r["held"]]
    modded = sum(1 for r in placed if sum(m["ok"] for m in r.get("modifiers", [])) >= 2)
    # "3 of a kind" needs three placed copies: copies on the board + in hand, and whether the
    # rack can spell the rest
    copies: dict[str, list[int]] = {}
    for r in out:
        if r["kind"] in ("T", "H") and not r["error"]:
            copies.setdefault(r["word"], [0, 0])[1 if r["held"] else 0] += 1
    rc = solver.counts_of(rack)
    kind3 = []
    for w, (on, inh) in copies.items():
        need = max(0, 3 - on - inh)
        kind3.append({"word": w, "placed": on, "held": inh, "spell": need,
                      "rack_ok": bool((solver.counts_of(w) * need <= rc).all())})
    kind3.sort(key=lambda k: (not k["rack_ok"], k["spell"], -k["placed"], k["word"]))
    return {"buildings": out, "fully_modded": {"have": modded, "need": 4},
            "triple_class": [r["word"] for r in placed if len(r.get("met", [])) >= 3],
            "triple_class_held": [r["word"] for r in out if r["held"] and len(r.get("met", [])) >= 3],
            "kind3": kind3[:10]}


def suggest(evf, mods: list[dict], avail: list[tuple[str, dict, bool]], rack: str,
            met: set, free: int, unique_len: bool, held: dict | None = None) -> list[dict]:
    """Modifiers from the rack (one, or two that fit together) ranked by classes met.
    `evf` evaluates the building with a list of modifiers; `unique_len` (a level rule) means two
    new modifiers can't share a word length."""
    def score(ev):   # classes met, then how close the three nearest unmet ones are
        near = sorted((c["progress"] for c in ev["classes"] if c["allowed"] and not c["met"]), reverse=True)[:3]
        return (len(ev["met"]), round(sum(near), 3))

    singles = []
    held = held or {}
    for w, mu, _ in avail:
        ev = evf(mods + [mu])
        singles.append((score(ev), w, mu, ev))
    singles.sort(key=lambda x: (x[0], x[1]), reverse=True)
    picks = [(s, [w], ev) for s, w, _, ev in singles[:60]]
    if free >= 2:   # pairs among the most promising singles that fit the rack together
        top = singles[:40]
        rc = solver.counts_of(rack)
        for i in range(len(top)):
            for j in range(i, len(top)):
                (_, w1, m1, _), (_, w2, m2, _) = top[i], top[j]
                if unique_len and len(w1) == len(w2):
                    continue
                if w1 == w2 and w1 in held:
                    if held[w1] < 2:
                        continue
                elif (solver.counts_of("".join(x for x in (w1, w2) if x not in held)) > rc).any():
                    continue
                ev = evf(mods + [m1, m2])
                picks.append((score(ev), [w1, w2], ev))
    picks.sort(key=lambda x: (x[0], -len(x[1])), reverse=True)
    res, seen = [], set()
    for s, ws, ev in picks:
        key = tuple(sorted(ws))
        if key in seen:
            continue
        seen.add(key)
        res.append({"mods": ws, "met": ev["met"], "new": [c for c in ev["met"] if c not in met],
                    "held": [x for x in ws if x in held]})
        if len(res) == 8:
            break
    return res


class BlockReq(BaseModel):
    word: str


@app.get("/api/blocked")
def get_blocked():
    return {"words": sorted(blocked())}


@app.post("/api/blocked")
def add_blocked(req: BlockReq):
    w = letters_only(req.word)
    if w:
        write_blocked(set(blocked()) | {w})
    return {"words": sorted(blocked())}


@app.delete("/api/blocked")
def remove_blocked(word: str):
    write_blocked(set(blocked()) - {letters_only(word)})
    return {"words": sorted(blocked())}


get_lex(DEFAULT_DICT)   # warm the default list at startup
