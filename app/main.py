import json
import os
import re
import threading

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import game
import solver
from solver import MIN_LEN, QUESTS, RESTRICTIONS, Filters, Lexicon, letters_only, read_tsv, restrictions_ok

HERE = os.path.dirname(os.path.abspath(__file__))
LISTS_DIR = os.environ.get("LISTS_DIR", os.path.join(HERE, "lists"))
STATE_DIR = os.environ.get("STATE_DIR", "/data")
GAME_DIR = os.environ.get("GAME_DIR", "/game")
BLOCK_FILE = os.path.join(STATE_DIR, "blocked.txt")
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
app.mount("/static", StaticFiles(directory=os.path.join(HERE, "static")), name="static")


def make_filters(min_len: int, max_len: int, pos: str, exclude_nouns: bool, quest: str = "",
                 restrict: str = "", prefer: str = "", effects: str = "", need: str = "",
                 harv: str = "") -> Filters:
    return Filters(min_len=max(MIN_LEN, min_len), max_len=min(15, max_len),
                   include_pos="".join(c for c in pos if c in POS_TAGS),
                   exclude_nouns=exclude_nouns, blocked=blocked() | GAME_BLACKLIST,
                   quest=quest if quest in QUESTS else "",
                   prefer="".join(c for c in prefer if c in POS_TAGS),
                   effects=frozenset(e for e in effects.split(",")[:40] if re.fullmatch(r"[a-z_]{1,30}", e)),
                   restrict=tuple(r for r in RESTRICTIONS if r in restrict.split(",")),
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
            "blacklist": len(GAME_BLACKLIST)}


@app.get("/api/words")
def words(letters: str, dict: str = DEFAULT_DICT, min_len: int = MIN_LEN, max_len: int = 15, pos: str = "",
          exclude_nouns: bool = False, contains: str = "", starts: str = "", ends: str = "",
          must: str = "", quest: str = "", restrict: str = "", prefer: str = "", effects: str = "",
          need: str = "", harv: str = "", start: str = "", limit: int = Query(3000, le=10000)):
    lex = get_lex(dict)
    letters = letters_only(letters)[:MAX_RACK]
    flt = make_filters(min_len, max_len, pos, exclude_nouns, quest, restrict, prefer, effects, need, harv)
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
                       req.prefer, req.effects, req.need, req.harv)
    must_words = [w for w in (letters_only(x) for x in req.must_words) if w]
    res = lex.solve(letters, flt, must_words, letters_only(req.must_letters),
                    slack=req.slack, time_limit=req.time_limit, start=letters_only(req.start)[:6],
                    sort=req.sort, loose=req.loose)
    # pinned words are always kept, so flag any that break a level restriction
    res["pinned_restricted"] = [w for w in must_words if not restrictions_ok(w, flt.restrict, flt.need)]
    return res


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
