"""Meta word plans: lines of buildings on the map whose initials could spell a word, with the
cell for each letter still missing.

Game rules (from the game's code, via the Magic Wand session; not play-tested):
- Rows read left to right, columns top to bottom (relic "mirrored": also backwards).
- Every building covers 2x2 cells and is placed by its bottom-left cell (its anchor). Neighbours
  in a line are exactly 2 cells apart in the same row or column: no gaps, no half offsets.
- The letter is the first letter of the base word. Towers and harvesters count, starting ones too.
- 3+ letters, and the whole unbroken line must be the word: a building touching either end
  breaks it. The word must be in units.json (not blacklisted) or a cursed word.
- Each building in the line gets 50% of the word's bonus over its kind's plain default, so the
  gain is roughly half the word's stat budget for every building in the line.
- A building can be in one row word and one column word.
- Buildings lock when a wave starts, so a plan has to fix every cell when its building is placed.

Coordinates: x to the right, y up, (0,0) at the bottom left. The upload's grid lists rows top
to bottom: "." open ground, anything else can't be built on.
"""
from __future__ import annotations

import json
import re
import time

import numpy as np

from planner import WEIGHTS

SCORES = {**dict.fromkeys("AEIOULNSTR", 1), **dict.fromkeys("DG", 2), **dict.fromkeys("BCMP", 3),
          **dict.fromkeys("FHVWY", 4), "K": 5, **dict.fromkeys("JX", 8), **dict.fromkeys("QZ", 10)}
MAX_LINE = 15
# effort to get a new building with a given first letter: common letters are easy to start a
# word with, rare ones can take waves
LETTER_COST = {c: (1.0 if w >= 4 else 2.0 if w >= 2 else 4.0) for c, w in WEIGHTS.items()}
HELD_COST = 0.0    # a building in inventory: place it
RACK_COST = 0.3    # one building the rack can spell now (the rack makes one at a time)


def budget(lex, w: str) -> float:
    try:
        return float(json.loads(lex.units[w]).get("budget") or 0)
    except (KeyError, ValueError, TypeError):
        return float(sum(SCORES.get(c, 0) for c in w) * len(w) * 2.1)


class Map:
    """The board's buildable cells and the buildings on them, by anchor."""

    def __init__(self, grid: dict, buildings: list[dict]):
        self.w = int(grid.get("w") or 0)
        rows = [str(r) for r in grid.get("cells") or []]
        self.h = int(grid.get("h") or len(rows))
        self.open = np.zeros((self.w, self.h), dtype=bool)
        for i, row in enumerate(rows[: self.h]):
            y = self.h - 1 - i                       # first string = top row
            for x, ch in enumerate(row[: self.w]):
                self.open[x, y] = ch == "."
        self.taken = np.zeros((self.w, self.h), dtype=bool)
        self.at: dict[tuple[int, int], dict] = {}   # anchor -> building
        for b in buildings:
            x, y = b.get("x"), b.get("y")
            if x is None or y is None or not b.get("word"):
                continue
            self.at[(x, y)] = b
            self.taken[max(0, x):max(0, x + 2), max(0, y):max(0, y + 2)] = True

    def with_extra(self, extra: list[dict]) -> "Map":
        """This map with more buildings on it (a plan, as if built)."""
        m = Map.__new__(Map)
        m.w, m.h, m.open = self.w, self.h, self.open
        m.taken, m.at = self.taken.copy(), dict(self.at)
        for b in extra:
            x, y = b["x"], b["y"]
            m.at[(x, y)] = b
            m.taken[max(0, x):max(0, x + 2), max(0, y):max(0, y + 2)] = True
        return m

    def free(self, x: int, y: int) -> bool:
        if x < 0 or y < 0 or x + 2 > self.w or y + 2 > self.h:
            return False
        return bool(self.open[x:x + 2, y:y + 2].all() and not self.taken[x:x + 2, y:y + 2].any())

    def letter(self, x: int, y: int) -> str:
        b = self.at.get((x, y))
        return b["word"][0].upper() if b else ""

    def lines(self):
        """Every run of usable spots in a row (left to right) or column (top to bottom):
        lists of anchors, each a building or a free spot."""
        for horiz in (True, False):
            outer = range(self.h - 1) if horiz else range(self.w - 1)
            for o in outer:
                for parity in (0, 1):
                    if horiz:
                        spots = [(x, o) for x in range(parity, self.w - 1, 2)]
                    else:
                        top = self.h - 2 - parity
                        spots = [(o, y) for y in range(top, -1, -2)]
                    run = []
                    for s in spots + [None]:
                        if s is not None and (s in self.at or self.free(*s)):
                            run.append(s)
                            continue
                        if len(run) >= 3:
                            yield horiz, run
                        run = []


class MetaPlanner:
    def __init__(self, lex, skip: set[str], cursed: set[str], min_len: int = 3):
        self.lex = lex
        words = [w for w in lex.words if 3 <= len(w) <= MAX_LINE and w not in skip]
        words += [w for w in cursed if 3 <= len(w) <= MAX_LINE and w not in skip and w not in lex.pos_of]
        self.by_len: dict[int, tuple[list[str], np.ndarray, np.ndarray]] = {}
        for n in range(3, MAX_LINE + 1):
            ws = sorted({w for w in words if len(w) == n})
            if not ws:
                continue
            arr = np.array([[ord(c) - 65 for c in w] for w in ws], dtype=np.int8)
            gain = np.array([budget(lex, w) * n * 0.5 for w in ws], dtype=np.float32)
            self.by_len[n] = (ws, arr, gain)
        # buildings (towers, harvesters) the rack might spell, for "build now"
        self.build_words = [w for w, p in zip(lex.words, lex.pos) if p in ("T", "H")
                            and len(w) >= min_len and w not in skip]
        self.build_counts = np.array([[w.count(chr(65 + i)) for i in range(26)] for w in self.build_words],
                                     dtype=np.int16) if self.build_words else np.zeros((0, 26), np.int16)
        self.build_budget = np.array([budget(lex, w) for w in self.build_words], dtype=np.float32)
        self.build_init = np.array([ord(w[0]) - 65 for w in self.build_words], dtype=np.int8)

    def rack_builds(self, rack: str, tinit: str = "") -> dict[str, str]:
        """For each first letter: the best building word the rack can spell now."""
        if not rack or not len(self.build_words):
            return {}
        have = np.zeros(26, dtype=np.int16)
        for c in rack:
            have[ord(c) - 65] += 1
        ok = (self.build_counts <= have).all(axis=1)
        out: dict[str, str] = {}
        for i in np.flatnonzero(ok)[np.argsort(-self.build_budget[ok], kind="stable")]:
            w = self.build_words[i]
            if w[0] not in out and not (w[0] in tinit and self.lex.pos_of.get(w) == "T"):
                out[w[0]] = w
        return out

    def plan(self, m: Map, held: list[str], rack: str = "", tinit: str = "", mirrored: bool = False,
             limit: int = 10, max_new: int = 6, one_vowel: bool = False, quest_len: int = 0,
             time_limit: float = 3.0, through: set | None = None, only_horiz: bool | None = None,
             cross: bool = True, held_first: bool = False) -> dict:
        """`quest_len`: the level's quest "spell a meta word of N or more letters" (0 = none):
        plans that meet it rank first. `through`/`only_horiz`: only lines through these spots, in
        that direction (for crossings). `cross`: also find, for the top plans, a word that
        crosses each one later. `held_first`: plans that place inventory buildings come first, a
        few for each held letter, even short low-value words (a held building does nothing unplaced)."""
        t0 = time.monotonic()
        args = (rack, tinit, mirrored, 2, max_new, one_vowel, quest_len)
        active = self.active(m, mirrored)
        in_active = {}   # anchor -> (direction, word) of each building already in a meta word
        for a in active:
            for c in a["cells"]:
                in_active[(c["x"], c["y"], a["dir"])] = a
        builds = self.rack_builds(rack, tinit)
        held_letters = [w[0].upper() for w in held if w]
        # inventory letters: the easiest lines for each are always listed (not for crossings)
        held_set = sorted(set(held_letters)) if cross else []
        # tower initials already used, on "start with different letters" levels: harvesters only
        self.cost = cost = np.array([LETTER_COST.get(chr(65 + i), 1.0) * (2.0 if chr(65 + i) in tinit else 1.0)
                                     for i in range(26)], dtype=np.float32)
        if one_vowel:   # "each wave only one vowel is offered": a vowel building waits for its wave
            for c in "AEIOU":
                cost[ord(c) - 65] = max(cost[ord(c) - 65], 2.5)
        quick = cost.copy()   # a first pass, before counting how many of each letter are in hand
        for c in set(held_letters):
            quick[ord(c) - 65] = HELD_COST
        cands = []
        seen_pat: dict[tuple, list] = {}
        for horiz, run in m.lines():
            if time.monotonic() - t0 > time_limit:
                break
            if only_horiz is not None and horiz != only_horiz:
                continue
            if through and not any(s in through for s in run):
                continue
            n_run = len(run)
            for i in range(n_run):
                if i > 0 and run[i - 1] in m.at:      # a building before it would join the line
                    continue
                for j in range(i + 3, min(n_run, i + MAX_LINE) + 1):
                    if j < n_run and run[j] in m.at:   # nor one after it
                        continue
                    spots = run[i:j]
                    pat = tuple(m.letter(*s) for s in spots)
                    if sum(not c for c in pat) > max_new:
                        break    # longer ones need even more new buildings
                    if through and not any(s in through for s in spots):
                        continue
                    best = seen_pat.get(pat)
                    if best is None:
                        best = self.match(pat, quick, mirrored)
                        for c in held_set:   # and the best words that use this held letter
                            if "" in pat:
                                best = best + self.match(pat, quick, mirrored, must=c)
                        seen_pat[pat] = best
                    for w, gain, effort, rev in best:
                        cands.append((horiz, spots, w, gain, effort, rev))
        # score: what the line gains (less any meta word it replaces), per unit of effort
        out = []
        dirs = {True: "row", False: "col"}
        for horiz, spots, w, gain, effort, rev in cands:
            d = dirs[horiz]
            letters = w[::-1] if rev else w
            replaced = {id(in_active[(x, y, d)]): in_active[(x, y, d)] for x, y in spots if (x, y, d) in in_active}
            if any(a["word"] == w and len(a["cells"]) == len(spots) for a in replaced.values()):
                continue   # already built
            gain_net = gain - sum(a["gain"] for a in replaced.values())
            if gain_net <= 0:
                continue
            effort, src = self.effort([c for c, s in zip(letters, spots) if s not in m.at], held_letters, builds)
            held_used = [c for c, s in zip([c for c, s in zip(letters, spots) if s not in m.at], src) if s == "held"]
            breaks = [a["word"] for a in self.broken(m, spots, horiz, active)]
            out.append({"word": w, "dir": d, "rev": rev, "spots": spots, "letters": letters,
                        "gain": round(gain_net), "effort": round(effort, 1), "breaks": breaks,
                        "replaces": [a["word"] for a in replaced.values()],
                        "quest": bool(quest_len and len(w) >= quest_len), "held_used": held_used,
                        "score": gain_net / (1 + effort) * (0.5 if breaks else 1.0)})
        # a line on open ground could go anywhere: put it near the buildings (or the middle of
        # the buildable ground) rather than in a corner
        if m.at:
            cx = sum(x for x, _ in m.at) / len(m.at); cy = sum(y for _, y in m.at) / len(m.at)
        else:
            xs, ys = np.nonzero(m.open)
            cx, cy = (float(xs.mean()), float(ys.mean())) if len(xs) else (m.w / 2, m.h / 2)

        def dist(p):
            sx = sum(x for x, _ in p["spots"]) / len(p["spots"]); sy = sum(y for _, y in p["spots"]) / len(p["spots"])
            return (sx - cx) ** 2 + (sy - cy) ** 2

        out.sort(key=lambda p: (not p["quest"], -round(p["score"], 3), dist(p)))
        if held_set:
            # a few plans for each held letter first (easiest to finish), then the rest by held used
            first, picked = [], set()
            easy = sorted(range(len(out)), key=lambda k: (out[k]["effort"], -out[k]["score"], dist(out[k])))
            for c in held_set:   # the easiest lines to finish that place it
                n = 0
                for k in easy:
                    p = out[k]
                    if c in p["held_used"] and k not in picked and p["word"] not in {q["word"] for q in first}:
                        first.append(p); picked.add(k); n += 1
                        if n == 3:
                            break
            for p in first:
                p["for_held"] = True
            if held_first:
                rest = [p for k, p in enumerate(out) if k not in picked]
                rest.sort(key=lambda p: (-len(p["held_used"]), not p["quest"], -round(p["score"], 3), dist(p)))
                out = first + rest
            else:   # best plans first; the inventory lines still come after them
                out = out + first
        plans, seen, per_line = [], set(), {}
        for p in out:
            if len(plans) >= limit and not p.get("for_held"):
                continue
            fresh = not any(s in m.at for s in p["spots"])
            # the same word on open ground is one plan wherever it goes: list it once (the nearest)
            key = (p["word"],) if fresh else (p["word"], p["dir"], p["spots"][0])
            line = None if fresh else (p["dir"], p["spots"][0], len(p["spots"]))
            if key in seen or (line and per_line.get(line, 0) >= 2):   # at most 2 words for the same spots
                continue
            seen.add(key)
            if line:
                per_line[line] = per_line.get(line, 0) + 1
            plans.append(self.detail(m, p, held_letters, builds))
        if cross:   # and later, a second meta word crossing each of the top plans
            for p in plans[:6]:
                if time.monotonic() - t0 > time_limit * 2:
                    break
                p["cross"] = self.crossings(m, p, held_letters, args)
        return {"active": active, "plans": plans, "elapsed": round(time.monotonic() - t0, 2)}

    def crossings(self, m: Map, p: dict, held_letters: list[str], args: tuple) -> list[dict]:
        """The best words for a line across this plan, once it's built: they share one building
        (a building can be in one row word and one column word)."""
        new = [c for c in p["cells"] if c["have"] != "placed"]
        m2 = m.with_extra([{"word": c["c"], "x": c["x"], "y": c["y"]} for c in new])
        left = list(held_letters)
        for c in new:
            if c["have"] == "held" and c["c"] in left:
                left.remove(c["c"])
        rack, tinit, mirrored, limit, max_new, one_vowel, quest_len = args
        sub = self.plan(m2, left, "", tinit, mirrored, limit, max_new, one_vowel, quest_len,
                        time_limit=0.5, through={(c["x"], c["y"]) for c in p["cells"]},
                        only_horiz=p["dir"] != "row", cross=False)
        return [{"word": q["word"], "dir": q["dir"], "gain": q["gain"], "new": q["new"],
                 "cells": q["cells"]} for q in sub["plans"]]

    def match(self, pat: tuple, cost: np.ndarray, mirrored: bool, k: int = 8, must: str = "") -> list:
        """The best few words for a line pattern ("" = empty spot): (word, gain, effort, reversed).
        `must`: only words with this letter on an empty spot."""
        n = len(pat)
        if n not in self.by_len:
            return []
        ws, arr, gain = self.by_len[n]
        res = []
        for rev in ((False, True) if mirrored else (False,)):
            p = pat[::-1] if rev else pat
            ok = np.ones(len(ws), dtype=bool)
            empty = []
            for i, c in enumerate(p):
                if c:
                    ok &= arr[:, i] == ord(c) - 65
                else:
                    empty.append(i)
            if must:
                ok &= (arr[:, empty] == ord(must) - 65).any(axis=1) if empty else False
            idx = np.flatnonzero(ok)
            if not len(idx):
                continue
            effort = cost[arr[idx][:, empty]].sum(axis=1) if empty else np.zeros(len(idx), np.float32)
            score = gain[idx] / (1 + effort)
            for t in idx[np.argsort(-score)[:k]] if len(idx) > k else idx:
                e = float(cost[arr[t, empty]].sum()) if empty else 0.0
                res.append((ws[t], float(gain[t]), e, rev))
        return res

    def effort(self, new: list[str], held_letters: list[str], builds: dict[str, str]):
        """Effort to fill the new spots, and where each letter comes from: inventory first
        (each held building once), then the rack for the hardest letter it can start, then later."""
        pool = list(held_letters)
        src = []
        for c in new:
            if c in pool:
                pool.remove(c)
                src.append("held")
            else:
                src.append("later")
        later = [k for k, s in enumerate(src) if s == "later" and new[k] in builds]
        if later:
            k = max(later, key=lambda k: self.cost[ord(new[k]) - 65])
            src[k] = "rack"
        total = sum(HELD_COST if s == "held" else RACK_COST if s == "rack" else float(self.cost[ord(c) - 65])
                    for c, s in zip(new, src))
        return total, src

    def detail(self, m: Map, p: dict, held_letters: list[str], builds: dict[str, str]) -> dict:
        """Each spot of a plan: placed already, from inventory, buildable from the rack now, or later."""
        new = [c for c, s in zip(p["letters"], p["spots"]) if s not in m.at]
        src = iter(self.effort(new, held_letters, builds)[1])
        cells = []
        for (x, y), c in zip(p["spots"], p["letters"]):
            b = m.at.get((x, y))
            if b:
                cells.append({"x": x, "y": y, "c": c, "have": "placed", "word": b["word"].upper(),
                              "locked": bool(b.get("locked"))})
                continue
            s = next(src)
            cells.append({"x": x, "y": y, "c": c, "have": s, **({"word": builds[c]} if s == "rack" else {})})
        need = [c for c in cells if c["have"] != "placed"]
        return {"word": p["word"], "dir": p["dir"], "rev": p["rev"], "gain": p["gain"], "effort": p["effort"],
                "breaks": p["breaks"], "replaces": p["replaces"], "cells": cells,
                "new": len(need), "later": sum(c["have"] == "later" for c in need),
                "fresh": len(need) == len(cells), "quest": p["quest"], "held_used": p.get("held_used", []),
                "for_held": bool(p.get("for_held"))}

    def active(self, m: Map, mirrored: bool) -> list[dict]:
        """Meta words the board spells now."""
        out = []
        for horiz in (True, False):
            step = (2, 0) if horiz else (0, -2)
            for (x, y), b in m.at.items():
                px, py = x - step[0], y - step[1]
                if (px, py) in m.at:
                    continue    # not the start of a line
                spots = [(x, y)]
                while (spots[-1][0] + step[0], spots[-1][1] + step[1]) in m.at:
                    spots.append((spots[-1][0] + step[0], spots[-1][1] + step[1]))
                if len(spots) < 3:
                    continue
                s = "".join(m.letter(*q) for q in spots)
                for w in ((s, s[::-1]) if mirrored else (s,)):
                    n = len(w)
                    if n in self.by_len:
                        ws, _, gain = self.by_len[n]
                        i = np.searchsorted(ws, w)
                        if i < len(ws) and ws[i] == w:
                            out.append({"word": w, "dir": "row" if horiz else "col", "gain": round(float(gain[i])),
                                        "cells": [{"x": a, "y": c, "c": m.letter(a, c)} for a, c in spots]})
                            break
        return out

    def broken(self, m: Map, spots: list, horiz: bool, active: list[dict]) -> list[dict]:
        """Meta words in the other direction that a new building on these spots would extend
        (and so break)."""
        out = []
        for a in active:
            if (a["dir"] == "row") == horiz:
                continue
            first, last = a["cells"][0], a["cells"][-1]
            if a["dir"] == "row":
                ends = {(first["x"] - 2, first["y"]), (last["x"] + 2, last["y"])}
            else:
                ends = {(first["x"], first["y"] + 2), (last["x"], last["y"] - 2)}
            if any(s in ends and s not in m.at for s in spots):
                out.append(a)
        return out


# ---------- buildings worth deleting (the game's rules, via the Magic Wand session) ----------
# Deleting: prep phase only, no cost and no refund, the word is gone, its modifiers go back to
# inventory, a building-limit slot frees up. Starting and locked buildings can be deleted.
# A harvester uses a resource node (2x2) when the node has some left, its type is one the word
# harvests, no other harvester mines it, and centre-to-centre distance <= max(1, R) world units
# (1 grid cell = 1/3 unit), R = stat if stat <= 5.32 else 5.32 * (stat / 5.32) ** 0.49.
CELL = 1 / 3


def harvest_reach(stat: float) -> float:
    r = stat if stat <= 5.32 else 5.32 * (stat / 5.32) ** 0.49
    return max(1.0, r)


def _unit(lex, w: str) -> dict:
    try:
        return json.loads(lex.units[w.upper()])
    except (KeyError, ValueError, TypeError):
        return {}


def deletions(lex, board: dict, active: list[dict], limit: int = 6, held: list[str] | None = None,
              protect_meta: bool = True) -> list[dict]:
    """Buildings to delete, best first: harvesters with nothing to harvest in reach, then the
    weakest buildings (damage dealt this level if Magic Wand sends it, else stat budget with
    modifiers). Each says what comes back (modifiers; letters with the "frugal" relic) and which
    meta word it would break. A building in a meta word is never suggested, unless a held tower
    or harvester has the same first letter and at least its stat budget: then it's a swap (delete,
    place the held one on the same cell, the meta word stays; the modifiers come back to reuse)."""
    held_b = sorted(((float(_unit(lex, h).get("budget") or 0), h.upper()) for h in held or []), reverse=True)
    relics = [str(r).lower() for r in board.get("relics") or []]
    frugal = "frugal" in relics
    nodes = board.get("nodes")
    in_meta: dict[tuple, list[str]] = {}
    for a in active:
        for c in a["cells"]:
            in_meta.setdefault((c["x"], c["y"]), []).append(a["word"])
    rows = []
    for kind, bs in (("T", board.get("towers") or []), ("H", board.get("harvesters") or [])):
        for b in bs:
            w = str(b.get("word", "")).upper()
            if not w or b.get("x") is None:
                continue
            u = _unit(lex, w)
            mods = [str(m).upper() for m in b.get("modifiers") or []]
            mu = [_unit(lex, m) for m in mods]
            power = float(u.get("budget") or 0) + sum(float(m.get("budget") or 0) for m in mu)
            row = {"word": w, "kind": kind, "x": b["x"], "y": b["y"], "starting": bool(b.get("starting")),
                   "mods": mods, "power": round(power, 1), "dmg": b.get("dmg_dealt"),
                   "breaks": in_meta.get((b["x"], b["y"]), []), "reach": None}
            if frugal:
                n = len(w)
                row["letters_back"] = max(0, min(-(-n // 2) + 1, n - 1))
            if kind == "H" and isinstance(nodes, list):
                add = sum(float(d.get("value") or 0) for m in mu for d in m.get("deltas") or []
                          if d.get("stat") in ("range", "harvest_range") and d.get("op") == "add")
                mult = 1.0
                for m in mu:
                    for d in m.get("deltas") or []:
                        if d.get("stat") in ("range", "harvest_range") and d.get("op") == "mult":
                            mult *= float(d.get("value") or 1)
                reach = harvest_reach((float(u.get("harvestRange") or 0) + add) * mult)
                kinds = {str(k).lower() for k in u.get("harvestResources") or []}
                cx, cy = b["x"] + 1, b["y"] + 1
                usable = [n for n in nodes if float(n.get("amount") or 0) > 0 and str(n.get("type", "")).lower() in kinds
                          and ((n["x"] + 1 - cx) ** 2 + (n["y"] + 1 - cy) ** 2) ** 0.5 * CELL <= reach]
                row["reach"] = len(usable)
                row["kinds"] = sorted(kinds)
            rows.append(row)
    if not rows:
        return []
    # weakness: damage dealt (towers, when sent) or power, against the median of the same kind
    for kind in ("T", "H"):
        same = [r for r in rows if r["kind"] == kind]
        key = "dmg" if kind == "T" and all(isinstance(r["dmg"], (int, float)) for r in same) else "power"
        base = [r for r in same if not r["starting"]] or same   # starting ones are long words: leave them out
        vals = sorted(float(r[key] or 0) for r in base)
        med = vals[len(vals) // 2] if vals else 0
        for r in same:
            r["ratio"] = round(float(r[key] or 0) / med, 2) if med else 1.0
            r["by"] = "damage dealt" if key == "dmg" else "stat budget"
    # quests a deletion would set back: copies of one building, buildings holding N modifiers
    texts = [str(p.get("text", "")) for p in board.get("quest_progress") or [] if not p.get("complete")] \
        or [str(t) for t in board.get("quests") or []]
    copies = any(re.search(r"copies of the exact same", t, re.I) for t in texts)
    held_n = next((int(m[1]) for t in texts if (m := re.search(r"each hold (\d+) modifiers", t, re.I))), 0)
    count = {}
    for r in rows:
        count[r["word"]] = count.get(r["word"], 0) + 1
    for r in rows:
        r["quest"] = []
        if copies and count[r["word"]] >= 2:
            r["quest"].append(f"one of your {count[r['word']]} {r['word']} (3 of a kind)")
        if held_n and len(r["mods"]) >= held_n:
            r["quest"].append(f"holds {held_n} modifiers (fully modified)")
    out = []
    for r in rows:
        if r["kind"] == "H" and r["reach"] == 0:
            r["why"] = f"nothing to harvest in reach (no {'/'.join(r['kinds']) or 'resource'} node with any left)"
            r["rank"] = 0
        elif r["ratio"] < 0.6:
            r["why"] = f"weak: {r['by']} {round(r['ratio'] * 100)}% of your typical {'tower' if r['kind'] == 'T' else 'harvester'}"
            r["rank"] = 1
        else:
            continue
        if r["breaks"]:   # in a meta word: only as a swap for a held building with its letter (or unprotected)
            base = float(_unit(lex, r["word"]).get("budget") or 0)
            swap = next((h for b, h in held_b if h[0] == r["word"][0] and b >= base), None)
            if not swap:
                if protect_meta:
                    continue
                out.append(r)   # listed with its "breaks" warning
                continue
            r["swap"] = swap
            r["why"] += f"; swap in your held {swap} on the same cell (same letter, keeps {', '.join(r['breaks'])})"
            r["breaks"] = []
        out.append(r)
    out.sort(key=lambda r: (r["rank"], bool(r["breaks"]) or bool(r["quest"]), r["ratio"]))
    return out[:limit]
