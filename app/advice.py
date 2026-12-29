"""Advice sent back to Magic Wand with each board upload: the top "Best use" plan as a few short
lines. The page's own choices (dictionary, word types, quest, mystery guess...) come from the
prefs the page last saved; the level's rules come from the upload itself, read the same way the
page reads them (app.js applyLevelRules)."""
import re

import planner
import solver
from solver import SCORES, letters_only

MAX_LINES, MAX_CHARS = 8, 80


def level_rules(restrictions: list[str], board: dict) -> dict:
    """The upload's level rules as filter settings. Mirrors applyLevelRules in app.js."""
    out = {"min_len": None, "restrict": [], "need": "", "tinit": "", "tlen": "", "mlen": "",
           "forced": False, "banned": "", "no_dupes": False}
    towers = [letters_only(b.get("word", "")) for b in board.get("towers", [])]
    towers = [w for w in towers if w]
    mods = [letters_only(m) for b in board.get("towers", []) + board.get("harvesters", [])
            for m in b.get("modifiers", [])]
    mods = [m for m in mods if m]
    lens = lambda ws: ",".join(str(n) for n in sorted({len(w) for w in ws}))
    for raw in restrictions:
        r = str(raw).strip()
        if m := re.search(r"only words (\d+)\+ letters", r, re.I):
            out["min_len"] = max(3, int(m[1]))
        elif m := re.search(r"total (\d+)\+ letter points", r, re.I):
            out["restrict"].append(f"sum{int(m[1])}")
        elif m := re.search(r"need a letter worth (\d+)\+ points", r, re.I):
            p = next((v for v in (2, 3, 4, 5, 8, 10) if v >= int(m[1])), 10)
            out["restrict"].append(f"pts{p}")
        elif re.search(r"two letters worth 2\+", r, re.I):
            out["restrict"].append("pts2x2")
        elif re.search(r"same letter twice", r, re.I):
            out["restrict"].append("twice")
        elif re.search(r"cannot repeat a letter", r, re.I):
            out["restrict"].append("norepeat")
        elif re.search(r"start with a vowel", r, re.I):
            out["restrict"].append("startvowel")
        elif re.search(r"start with a consonant", r, re.I):
            out["restrict"].append("startcons")
        elif re.search(r"end with a vowel", r, re.I):
            out["restrict"].append("endvowel")
        elif re.search(r"end with a consonant", r, re.I):
            out["restrict"].append("endcons")
        elif m := re.search(r"include the letter '?([a-z])'?", r, re.I):
            out["need"] = m[1].upper()
        elif re.search(r"start with different letters", r, re.I):
            out["tinit"] = "".join(sorted({w[0] for w in towers}))
        elif re.search(r"new tower needs a unique word length", r, re.I):
            out["tlen"] = lens(towers)
        elif re.search(r"new modifier needs a unique word length", r, re.I):
            out["mlen"] = lens(mods)
        elif re.search(r"every word you make rerolls the rest", r, re.I):
            out["forced"] = True
        elif re.search(r"never holds two", r, re.I):
            out["no_dupes"] = True
        elif re.search(r"never (receive|draw|get|offer)", r, re.I) and not re.search(r"used \d+ times", r, re.I):
            out["banned"] += "".join(re.findall(r"\b[A-Z]\b", r))
    return out


def quest_for(prefs: dict, board: dict) -> tuple[str, bool]:
    """The quest to aim for, and whether it is a mystery answer the user hasn't chosen to see."""
    mysteries = board.get("mystery") or []
    myst = next((m for m in mysteries if m.get("major")), mysteries[0] if mysteries else None)
    if myst:
        if prefs.get("mystery_auto") and letters_only(myst.get("answer", "")):
            return "word:" + letters_only(myst["answer"]), False
        guess = letters_only(prefs.get("mystery_guess", ""))
        if len(guess) >= 3 and prefs.get("mystery_def", "") == myst.get("definition", ""):
            return "word:" + guess, False
    return prefs.get("quest", ""), False


# the game's word quest texts -> quest keys (exact wording from the game's code, via Magic Wand)
QUEST_TEXTS = [
    (r"words? of exactly (\d+) letters", lambda m: f"len{m[1]}"),
    (r"words? (?:of|with) (\d+) or more letters", lambda m: f"min{m[1]}"),
    (r"use \d+ '([A-Z])' tiles", lambda m: f"tile{m[1].upper()}"),
    (r"cursed words?", lambda m: "cursed"),
    (r"same letter 4 or more times", lambda m: "rep4"),
    (r"same letter 3 or more times", lambda m: "rep3"),
    (r"two different letters twice", lambda m: "pair2"),
    (r"worth (\d+) or more points", lambda m: f"pts{m[1]}"),
    (r"no A/E/I/O/U that uses a Y", lambda m: "yonly"),
    (r"6\+ letters with at most two consonants", lambda m: "vheavy"),
    (r"begin and end with the same letter", lambda m: "bookend"),
    (r"palindromes?", lambda m: "pal"),
    (r"make the word '([A-Z]+)'", lambda m: "word:" + m[1].upper()),
    (r"use every letter on your rack", lambda m: "clear"),
]
# quests about buildings, resources or the map: not something a set of words can do
BOARD_QUEST = re.compile(r"^(control|spell a meta word|have \d+|mine \d+)", re.I)


def _spell(word: str, rack: str, times: int = 1) -> str:
    """Letters the rack lacks to spell `word` `times` times ("" = it can)."""
    miss = ""
    for c in sorted(set(word)):
        short = word.count(c) * times - rack.count(c)
        miss += c * max(0, short)
    return miss


def _names(ws: list[str], n: int = 4) -> str:
    return ", ".join(ws[:n]) + (f" (+{len(ws) - n} more)" if len(ws) > n else "")


def copies_tip(own: dict[str, int], target: int, rack: str) -> str:
    """How to get N copies of one building, from what's owned and the rack."""
    if not own:
        return "Spell the same tower or harvester word several times; short ones are easiest."
    best = max(own.values())
    # any building the rack can spell enough more times to reach the target, fewest spellings first
    finish = sorted((target - c, len(w), w) for w, c in own.items() if c < target and not _spell(w, rack, target - c))
    tips = []
    if finish:
        tips.append("Finish it this turn: spell " + ", or ".join(
            f"{w} {'once more' if k == 1 else f'{k} more times'} (you have {target - k})" for k, _, w in finish[:3]) + ".")
        return " ".join(tips)
    lead = sorted(w for w, c in own.items() if c == best)
    for w in lead[:3]:
        k = target - best
        miss = _spell(w, rack, k)
        if not miss:
            tips.append(f"Spell {w} {'once more' if k == 1 else f'{k} more times'} to finish (you have {best}).")
        else:
            pool, keep = list(rack), []
            for c in w:   # the word's letters the rack has (each tile once)
                if c in pool:
                    pool.remove(c)
                    keep.append(c)
            tips.append(f"You have {best} {w}; {'another' if k == 1 else f'{k} more'} needs {', '.join(miss)} "
                        f"(not on your rack), so no play this turn finishes it."
                        + (f" To chase it, stage {', '.join(keep)} so the reroll keeps them, and hope for "
                           f"{'an ' if miss[0] in 'AEFHILMNORSX' else 'a '}{miss[0]}" + (" and more" if len(miss) > 1 else "")
                           + ", if no other quest needs those letters more." if keep and k == 1 else ""))
    if best >= 2:
        return " ".join(tips)
    twice = [w for w, c in own.items() if not _spell(w, rack, 2)]
    once = [w for w, c in own.items() if not _spell(w, rack) and w not in twice]
    if twice:
        tips.append(f"Spelling one you have twice more finishes it: {_names(sorted(twice, key=len))}.")
    elif once:
        tips.append(f"A second copy now gets you closer: {_names(sorted(once, key=len))}.")
    return " ".join(tips)


def quest_label(key: str) -> str:
    """A short name for a quest key, for marking which quest a word is for."""
    for pre, f in (("len", lambda v: f"exactly {v} letters"), ("min", lambda v: f"{v}+ letters"),
                   ("pts", lambda v: f"{v}+ points"), ("tile", lambda v: f"'{v}' tiles"),
                   ("word:", lambda v: "the word"), ("init:", lambda v: "meta plan"),
                   ("same:", lambda v: "3 of a kind")):
        if key.startswith(pre):
            return f(key[len(pre):])
    return {"mod": "modifier", "clear": "rack clear", "pair2": "two pairs"}.get(key, solver.QUESTS.get(key, key))


def clever_left(board: dict, prefs: dict) -> int:
    """Free refills left this wave from the "clever" relic: Magic Wand's count if it sends one,
    else what the page says (default 2)."""
    for k in ("clever_left", "clever_refills_left"):
        if board.get(k) is not None:
            return max(0, min(2, int(board[k])))
    return max(0, min(2, int(prefs.get("clever_left", 2))))


def build_room(board: dict, bonus: int = 0) -> dict:
    """The building limit (the game's rule, via Magic Wand): the level's limit (30 if it sets
    none) plus talent bonuses (EXPANSIVE etc., not in the rule text: `bonus`, set on the page),
    against placed towers and harvesters (starting ones included, inventory not). Held buildings
    need a slot too, so `left` = slots after placing them. Numbers sent by Magic Wand win."""
    m = next((re.search(r"building limit is (\d+)", str(r), re.I) for r in board.get("restrictions") or []
              if re.search(r"building limit is \d+", str(r), re.I)), None)
    limit = int(board["build_limit"]) if board.get("build_limit") else (int(m[1]) if m else 30) + max(0, int(bonus or 0))
    placed = int(board["build_count"]) if board.get("build_count") is not None else \
        len(board.get("towers") or []) + len(board.get("harvesters") or [])
    held = sum(1 for h in board.get("inventory") or [] if h.get("kind") in ("TOWER", "HARVESTER"))
    return {"limit": limit, "placed": placed, "held": held, "left": max(0, limit - placed - held),
            "sent": bool(board.get("build_limit"))}


def board_quests(board: dict, prefs: dict, extra: str = "", rack: str = "",
                 tips: list | None = None) -> tuple[list[tuple[str, float, bool]], list[str], list[str]]:
    """The upload's quests as (key, weight, how many still count): the major quest counts double,
    a quest asking for several words counts each one it still needs (from quest_progress if sent). Also the texts aimed at, and those not understood.
    `extra`: a quest chosen on the page, added if not already there. `tips`: if given, gets a
    hint for each text aimed at ("" if it needs none), for quests whose best play isn't obvious."""
    rack = letters_only(rack or board.get("rack", ""))
    if tips is None:
        tips = []
    major = str(board.get("quest") or "")
    texts = list(dict.fromkeys([t for t in [major, *(board.get("quests") or [])] if t]))
    progress = {str(p.get("text")): p for p in board.get("quest_progress") or [] if isinstance(p, dict)}
    out, used, unknown = [], [], []
    for t in texts:
        pr = progress.get(t)
        if pr and pr.get("complete"):
            continue
        # major: quest_progress says so. "quest" is only the first unfinished quest (a minor one
        # once the major is done), so it's used only when no progress was sent
        weight = 2.0 if (pr.get("major") if pr else t == major) else 1.0
        n = re.search(r"\b(?:make|use) (\d+)\b|\b(\d+) times\b", t, re.I)
        target = int(n[1] or n[2]) if n else 1
        if pr and pr.get("target"):   # how many are still needed
            rep = max(1, int(pr["target"]) - int(pr.get("done") or 0))
            note = f" ({pr.get('done', 0)}/{pr['target']})"
        else:
            rep = target
            note = ""
        key = ""
        if m := re.search(r"control (\d+) copies of the exact same", t, re.I):
            # "3 of a kind": copies of one building, placed or held (held ones get placed)
            own: dict[str, int] = {}
            for b in [*(board.get("towers") or []), *(board.get("harvesters") or []),
                      *(h for h in board.get("inventory") or [] if h.get("kind") in ("TOWER", "HARVESTER"))]:
                w = letters_only(str(b.get("word", "")))
                if w:
                    own[w] = own.get(w, 0) + 1
            best = max(own.values(), default=0)
            rep = max(1, int(m[1]) - best)
            key = "same:" + ",".join(f"{w}={c}" for w, c in sorted(own.items()))
            out.append((key, weight, rep))
            used.append(("major: " if weight == 2.0 else "") + t + note)
            tips.append(copies_tip(own, int(m[1]), rack))
            continue
        if m := re.search(r"control (\d+) buildings that each hold (\d+) modifiers?", t, re.I):
            # modifier words: as many as the closest buildings still need to reach N modifiers each
            k = int(m[2])
            one_mod = any(re.search(r"starting towers can only hold one mod", str(r), re.I)
                          for r in board.get("restrictions") or [])
            needs, have = [], 0   # (modifiers still needed, building)
            for kind, bs in (("T", board.get("towers") or []), ("H", board.get("harvesters") or [])):
                for b in bs:
                    if one_mod and kind == "T" and b.get("starting"):
                        continue   # can never hold 2
                    n = len(b.get("modifiers") or [])
                    name = letters_only(str(b.get("word", "")))
                    if n >= k:
                        have += 1
                    else:
                        mods = ", ".join(letters_only(x) for x in b.get("modifiers") or [])
                        needs.append((k - n, name + (f" (has {mods})" if mods else "")))
            needs += [(k, letters_only(str(h.get("word", ""))) + " (in inventory)")
                      for h in board.get("inventory") or [] if h.get("kind") in ("TOWER", "HARVESTER")]
            needs.sort(key=lambda x: x[0])
            short = max(1, int(m[1]) - (int(pr.get("done") or 0) if pr else have))
            pick = needs[:short]
            rep = max(1, sum(n for n, _ in pick))
            out.append(("mod", weight, rep))
            used.append(("major: " if weight == 2.0 else "") + t + note)
            if pick:
                parts = []
                for n in sorted({n for n, _ in pick}):
                    cnt = sum(1 for x, _ in pick if x == n)
                    pool = [b for x, b in needs if x == n]
                    if cnt == len(pool) or len(pool) == 1:
                        parts.append(" and ".join(f"{n} on {b}" for b in pool[:cnt]))
                    else:
                        parts.append(f"{n} each on {cnt} of {_names(pool)}" if cnt > 1 else f"{n} on one of {_names(pool)}")
                tip = (f"{rep} modifier word{'s' if rep > 1 else ''} finish it: " + "; then ".join(parts) + ". "
                       "Put a building's modifiers on the same building, not spread across several. "
                       "More modifier words than that add nothing to this quest.")
                if one_mod:
                    tip += " Starting towers are left out: on this level they hold only one."
            else:
                tip = "No building can reach that many modifiers: place a new tower or harvester first."
            tips.append(tip)
            continue
        if BOARD_QUEST.search(t.strip()):
            continue   # board/resource quest (the meta word one is used by the meta word plan)
        if re.search(r"whose definition is", t, re.I):
            myst = next((m for m in board.get("mystery") or [] if m.get("definition") and m["definition"] in t), None)
            if myst:
                if prefs.get("mystery_auto") and letters_only(myst.get("answer", "")):
                    key = "word:" + letters_only(myst["answer"])
                elif (len(letters_only(prefs.get("mystery_guess", ""))) >= 3
                      and prefs.get("mystery_def", "") == myst.get("definition", "")):
                    key = "word:" + letters_only(prefs["mystery_guess"])
            if not key:
                unknown.append("mystery word (type a guess, or tick auto-solve)")
                continue
        else:
            for rx, f in QUEST_TEXTS:
                if m := re.search(rx, t, re.I):
                    key = f(m)
                    break
        if not key:
            unknown.append(t)
            continue
        out.append((key, weight, rep))
        used.append(("major: " if weight == 2.0 else "") + t + note)
        need = "Y" if key == "yonly" else key[4] if key.startswith("tile") else ""
        if key.startswith("word:") and rack and _spell(key[5:], rack):
            tips.append(f"{key[5:]} needs {', '.join(_spell(key[5:], rack))}, not on your rack: keep its letters staged through the reroll.")
        elif need and rack and need not in rack:
            tips.append(f"Needs {'an' if need in 'AEFHILMNORSX' else 'a'} {need}; none on your rack, so no play this turn helps it.")
        else:
            tips.append("")
    if extra and extra != "kind3" and extra not in {k for k, _, _ in out}:
        out.append((extra, 1.0, 99))
    return out, used, unknown


META_WEIGHT = 3.0   # "complete meta plan": a needed building outranks a major quest word


def with_meta(quests: list, need: str) -> list:
    """Quests plus the meta word plan: buildings starting with the letters it still needs."""
    return list(quests) + ([("init:" + need, META_WEIGHT, len(need))] if need else [])


def fit(s: str) -> str:
    return s if len(s) <= MAX_CHARS else s[:MAX_CHARS - 1] + "…"


def build(lex, make_filters, board: dict, prefs: dict, time_limit: float = 5.0) -> dict | None:
    rack = letters_only(board.get("rack", ""))
    if not rack:
        return None
    restrictions = board.get("restrictions") or []
    lv = level_rules(restrictions, board)
    if restrictions:   # a level's rules replace the old level's, as on the page
        min_len, restrict, need = lv["min_len"] or 3, lv["restrict"], lv["need"]
        tinit, tlen, mlen = lv["tinit"], lv["tlen"], lv["mlen"]
    else:
        min_len, restrict, need = prefs.get("min_len", 3), str(prefs.get("restrict", "")).split(","), prefs.get("need", "")
        tinit, tlen, mlen = prefs.get("tinit", ""), prefs.get("tlen", ""), prefs.get("mlen", "")
    quest, _ = quest_for(prefs, board)
    flt = make_filters(int(min_len or 3), int(prefs.get("max_len", 15) or 15), prefs.get("pos", ""),
                       bool(prefs.get("exclude_nouns")), quest, ",".join(r for r in restrict if r),
                       prefs.get("prefer", ""), prefs.get("effects", ""), need, prefs.get("harv", ""),
                       tinit, tlen, mlen)
    relics = [str(r).lower() for r in board.get("relics") or []]
    minted = "minted" in relics or bool(prefs.get("minted"))
    clever = clever_left(board, prefs) if "clever" in relics else 0
    rv = letters_only(board.get("round_vowel", ""))[:1]
    cost = int(board.get("reroll_cost") or 0)
    ore = (board.get("resources") or {}).get("ore")
    can_reroll = ore is None or cost <= int(ore)
    quests, _, _ = board_quests(board, prefs, prefs.get("quest", ""))
    rank = prefs.get("plan_rank") or "quest"
    if rank == "meta":
        quests = with_meta(quests, letters_only(prefs.get("meta_need", "")))
        rank = "quest"
    room = build_room(board, prefs.get("build_bonus", 0))
    pl = planner.Planner(lex, flt, "", rv if rv in solver.VOWELS else "", lv["banned"], lv["no_dupes"], minted,
                         quests=quests, builds_left=room["left"],
                         clever=clever, rack_size=int(board.get("rack_capacity") or 0))
    res = pl.plan(rack, letters_only(board.get("staged", ""))[:15], lv["forced"], time_limit,
                  can_reroll=can_reroll, rank=rank)
    if not res["plans"]:
        return None
    top = res["plans"][0]
    star = lambda w: w + "★" if quests and pl.qword(w) > 0 else w
    quest = bool(quests)
    wave = f"Wave {board['wave']}/{board.get('wave_total') or '?'} · " if board.get("wave") else ""
    title = fit(f"{wave}Best use: ~{top['total']:g} value")
    lines = []
    lines.append(fit("Play: " + ", ".join(star(w) for w in top["words"]) + f"  ({top['now']})")
                 if top["words"] else "Play nothing yet")
    if top["keep"]:
        lines.append(fit(f"Keep typed: {top['keep']}  (stage it before rerolling)"))
    if top["reroll"] and top["after"] < 1:   # too few tiles for a reroll to help
        lines.append(fit(f"Keep the rest: {top['left']}"))
    elif top["reroll"]:
        price = "free" if cost == 0 else f"{cost} ore"
        lines.append(fit(f"Then reroll {top['reroll']} tiles ({price}) → ~{top['after']:g} more"))
    elif not top["left"]:
        lines.append("Rack clear! +10 wood, +10 ore, +5 crystal")
    elif top["left"]:
        lines.append(fit(f"Keep the rest: {top['left']}"))
    if not can_reroll:
        lines.append(fit(f"No reroll: it costs {cost} ore, you have {ore}"))
    if quest and not top.get("q"):
        lines.append("No quest word fits this rack")
    for alt in res["plans"][1:3]:
        if len(lines) >= MAX_LINES:
            break
        how = f", keep {alt['keep']}" if alt["keep"] else ""
        how += f", reroll {alt['reroll']}" if alt["reroll"] and alt["after"] >= 1 else ""
        lines.append(fit("Or: " + (", ".join(star(w) for w in alt["words"]) or "nothing") + how + f"  (~{alt['total']:g})"))
    return {"title": title, "lines": lines[:MAX_LINES]}
