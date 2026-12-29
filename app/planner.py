"""'Best use of letters': which words to play now, which tiles to keep, then one free reroll.

Game rules (from the game's code, via the Magic Wand session; not all verified in play):
- Playing a word does not refill the rack. A reroll replaces every rack tile except the ones staged
  in the active word, so staging is the only way to keep tiles through a reroll.
- A word's worth is the unit it makes: stat budget ~ letter points x length.
- New tiles: weighted random with replacement. Vowel or consonant first, with
  P(vowel) = clamp(0.4 + 0.35 * (0.4 - vowel share of the rack), 0.3, 0.7), 0.4 if empty;
  then a letter by weight within the group.
"""
import functools
import random
import time

import numpy as np

import solver
from solver import SCORES, VOWELS, Filters, Lexicon

WEIGHTS = dict(A=9, B=2, C=2, D=4, E=12, F=2, G=3, H=2, I=9, J=1, K=1, L=4, M=2, N=6, O=8, P=2, Q=1,
               R=6, S=4, T=6, U=4, V=2, W=2, X=1, Y=2, Z=1)
SAMPLES = 100
BEAM = 30
_quest_sig_cache: dict = {}


def value(w: str) -> int:
    return sum(SCORES[c] for c in w) * len(w)


@functools.lru_cache(maxsize=64)
def same_owned(q: str) -> dict[str, int]:
    """The "same:" quest key: buildings owned and how many copies of each."""
    out = {}
    for part in q[5:].split(","):
        w, _, c = part.partition("=")
        if w:
            out[w] = int(c or 0)
    return out


class Planner:
    def __init__(self, lex: Lexicon, flt: Filters, quest: str = "", round_vowel: str = "",
                 banned: str = "", no_dupes: bool = False, minted: bool = False,
                 quests: list[tuple[str, float, bool]] | None = None, builds_left: int | None = None,
                 clever: int = 0, rack_size: int = 0):
        """`quests`: (quest key, weight, still needed) for every quest to aim at: how many words
        (tiles, for a tile quest) still count; True = no limit, False = 1. Default: just `quest`.
        `builds_left`: towers/harvesters that can still be placed (building limit); None = no limit.
        At 0, tower and harvester words are left out (they'd only sit in inventory); plans with
        more of them than that rank after the rest.
        `clever`: free refills left this wave from the "clever" relic (the first 2 rack clears each
        wave refill the rack); while any are left, plans that clear the rack rank first.
        `rack_size`: tiles a refill brings (the rack capacity)."""
        self.builds_left = builds_left
        self.clever, self.rack_size = clever, rack_size
        self.lex, self.flt, self.quest = lex, flt, quest
        self.quests = [q for q in (quests if quests is not None else [(quest, 1.0, True)] if quest else []) if q[0]]
        self._qsigs = None   # sigs with a word for some quest (found on first use)
        self.round_vowel, self.banned = round_vowel, set(banned)
        self.no_dupes, self.minted = no_dupes, minted
        self._allowed: dict[int, str] = {}    # sig -> a playable word (a quest word if any)
        self._future: dict[tuple, tuple[float, float]] = {}
        self.vals = lex.sig_score.astype(np.int64) * lex.sig_len
        ok_len = (lex.sig_len >= flt.min_len) & (lex.sig_len <= flt.max_len)
        self.vals[~ok_len] = -1
        self._dead = np.zeros(len(self.vals), dtype=bool)   # sigs with no playable word

    # ---------- words ----------
    def building(self, w: str) -> bool:
        return self.lex.pos_of.get(w, "") in ("T", "H")

    def made_quest(self, w: str) -> bool:
        """The word counts for a quest just by being spelled (into inventory at the building limit),
        unlike copies to control or meta word buildings, which need placing."""
        return any(not q.startswith(("same:", "init:")) and q != "mod" and self.meets(w, q)
                   for q, _, _ in self.quests)

    def over_limit_words(self, words) -> int:
        """Buildings in a plan that need a slot (a building made only for a quest can wait in inventory)."""
        return sum(self.building(w) and not self.made_quest(w) for w in words)

    def meets(self, w: str, q: str) -> bool:
        if q.startswith("init:"):   # a building whose first letter a meta word plan needs
            return w[0] in q[5:] and self.building(w)
        if q.startswith("same:"):   # another copy of a building already owned
            return w in same_owned(q)
        if q == "mod":   # a modifier word, to attach to a building
            return self.lex.pos_of.get(w, "") in ("A", "Q")
        return solver.quest_ok(w, q)

    def qword(self, w: str) -> float:
        """Quest weight of one word (each quest it meets)."""
        return sum(wt for q, wt, _ in self.quests if self.meets(w, q))

    def qplan(self, words, cleared: bool = False) -> float:
        """Quest weight of a set of words: repeatable quests count every word (a tile quest every
        tile), others once. `cleared`: the words use the whole rack (the Rack Clear quest)."""
        total = 0.0
        for q, wt, rep in self.quests:
            if q == "clear":
                n = int(cleared)
            elif q.startswith("init:"):   # each needed letter once (twice if the plan needs two)
                pool = list(q[5:])
                n = 0
                for w in words:
                    if w[0] in pool and self.building(w):
                        pool.remove(w[0])
                        n += 1
            elif q.startswith("tile"):
                n = sum(w.count(q[4:5]) for w in words)
            elif q == "mod":
                n = sum(self.meets(w, q) for w in words)
            elif q.startswith("same:"):   # copies of one building beyond the most owned now
                own = same_owned(q)
                done = max(own.values(), default=0)
                best = max([own.get(w, 0) + list(words).count(w) for w in words if self.building(w)], default=0)
                n = max(0, best - done)
                if not isinstance(rep, bool):   # any building can finish it, not just the lead one
                    target = done + int(rep)
                    for w in set(words):
                        if not self.building(w) or w not in own:
                            continue
                        have, add = own.get(w, 0), list(words).count(w)
                        # reaching the target is full credit; part of the way, a share of it (so a
                        # first copy of two needed still counts and the search keeps it)
                        # (only a tie-breaker while it doesn't pass the copies you already lead with)
                        share = 0.9 if have + add > done else 0.05
                        n = max(n, int(rep) if have + add >= target else share * int(rep) * add / (target - have))
            else:
                n = sum(solver.quest_ok(w, q) for w in words)
            cap = (99 if rep else 1) if isinstance(rep, bool) else int(rep)   # how many still count
            total += wt * min(n, cap)
        return total

    def word_for(self, sig: int) -> str:
        if sig not in self._allowed:
            ws = self.lex.allowed_words(sig, self.flt)
            if self.builds_left == 0:
                ws = [w for w in ws if not self.building(w) or self.made_quest(w)]
            if self.quests and ws:
                ws.sort(key=lambda w: -self.qword(w))
            self._allowed[sig] = ws[0] if ws else ""
        return self._allowed[sig]

    def covers(self, rack: str, time_limit: float, must: tuple[str, ...] = ()) -> list[tuple[str, ...]]:
        """Word sets that use every tile (from the multi-word solver), for the clever relic.
        `must`: words every set includes (quest words)."""
        if not hasattr(self.lex, "_sig_index"):
            self.lex._sig_index = {k: i for i, k in enumerate(self.lex.sig_keys)}
        res = self.lex.solve(rack, self.flt, list(must), "", slack=0, time_limit=time_limit, per_sort=40)
        if res.get("error"):
            return []
        out = []
        for sol in res.get("solutions", []):
            if sol["left_n"]:
                continue
            words = []
            for g in sol["groups"]:
                sig = self.lex._sig_index.get("".join(sorted(g[0]["w"]))) if g else None
                w = self.word_for(sig) if sig is not None else ""
                if not w:
                    break
                words.append(w)
            else:
                out.append(tuple(sorted(list(must) + words)))
        return out

    def quest_sigs(self) -> np.ndarray:
        """Bool per sig: some word in it meets a quest (before filters)."""
        if self._qsigs is None:
            lex = self.lex
            m = np.zeros(len(lex.sig_len), dtype=bool)
            for q, _, _ in self.quests:
                if q == "clear":
                    continue
                if q.startswith("init:"):
                    th = _quest_sig_cache.get((id(lex), "init"))
                    if th is None:   # per first letter: sigs with a tower or harvester starting with it
                        th = np.zeros((26, len(lex.sig_len)), dtype=bool)
                        for s, ws in enumerate(lex.sig_words):
                            for i in ws:
                                if lex.pos[i] in ("T", "H"):
                                    th[ord(lex.words[i][0]) - 65, s] = True
                        _quest_sig_cache[(id(lex), "init")] = th
                    for c in set(q[5:]):
                        m |= th[ord(c) - 65]
                    continue
                if q == "mod":
                    hit = _quest_sig_cache.get((id(lex), "mod"))
                    if hit is None:
                        hit = np.array([any(lex.pos[i] in ("A", "Q") for i in ws) for ws in lex.sig_words], dtype=bool)
                        _quest_sig_cache[(id(lex), "mod")] = hit
                    m |= hit
                    continue
                if q.startswith("same:"):
                    for w in same_owned(q):
                        key = "".join(sorted(w))
                        if key in lex.sig_keys:
                            m[lex.sig_keys.index(key)] = True
                    continue
                if q.startswith("len") and q[3:].isdigit():
                    m |= lex.sig_len == int(q[3:])
                elif q.startswith("min") and q[3:].isdigit():
                    m |= lex.sig_len >= int(q[3:])
                elif q.startswith("tile") and q[4:5].isalpha():
                    m |= lex.sig_counts[:, ord(q[4]) - 65] > 0
                elif q.startswith("word:"):
                    key = "".join(sorted(q[5:]))
                    if key in lex.sig_keys:
                        m[lex.sig_keys.index(key)] = True
                else:
                    hit = _quest_sig_cache.get((id(lex), q))
                    if hit is None:
                        hit = np.array([any(solver.quest_ok(lex.words[i], q) for i in ws) for ws in lex.sig_words],
                                       dtype=bool)
                        _quest_sig_cache[(id(lex), q)] = hit
                    m |= hit
            self._qsigs = m
        return self._qsigs

    def options(self, rack: np.ndarray, k: int) -> list[tuple[int, str]]:
        """The k most valuable playable words that fit, plus up to k quest words, as (value, word)."""
        sigs = self.lex.fitting_sigs(rack)
        if not len(sigs):
            return []
        vals = self.vals[sigs]
        out = []
        order = np.argsort(-vals, kind="stable")
        for i in order:
            if vals[i] < 0:
                break
            w = self.word_for(int(sigs[i]))
            if w:
                out.append((int(vals[i]), w))
                if len(out) == k:
                    break
        if self.quests:   # quest words are often short and cheap: keep them in the running
            qs = self.quest_sigs()[sigs]
            have = {w for _, w in out}
            n = 0
            for i in order:
                if n == k or vals[i] < 0:
                    break
                if not qs[i]:
                    continue
                w = self.word_for(int(sigs[i]))
                if w and w not in have and self.qword(w) > 0:
                    out.append((int(vals[i]), w))
                    n += 1
        return out

    def best(self, rack: np.ndarray) -> tuple[int, str]:
        sigs = self.lex.fitting_sigs(rack)
        vals = self.vals[sigs].copy()
        while len(vals):
            i = int(np.argmax(vals))
            if vals[i] < 0:
                break
            s = int(sigs[i])
            w = "" if self._dead[s] else self.word_for(s)
            if w:
                return int(vals[i]), w
            self._dead[s] = True
            vals[i] = -1
        return 0, ""

    def greedy(self, rack: np.ndarray) -> tuple[int, bool]:
        """Total value from playing the best word repeatedly; and whether that clears the rack."""
        total, rack = 0, rack.copy()
        while True:
            v, w = self.best(rack)
            if not w:
                return total, not rack.any()
            total += v
            rack -= solver.counts_of(w)

    # ---------- draws ----------
    def draw(self, kept: str, n: int, rng: random.Random) -> str:
        tiles = list(kept)
        for _ in range(n):
            for _try in range(50):
                vshare = sum(c in VOWELS for c in tiles) / len(tiles) if tiles else None
                pv = 0.4 if vshare is None else min(0.7, max(0.3, 0.4 + 0.35 * (0.4 - vshare)))
                group = VOWELS if rng.random() < pv else "BCDFGHJKLMNPQRSTVWXYZ"
                c = rng.choices(group, [WEIGHTS[x] for x in group])[0]
                if self.round_vowel and c in VOWELS and c != self.round_vowel:
                    if rng.random() < 0.7:
                        c = self.round_vowel
                    else:
                        cons = "BCDFGHJKLMNPQRSTVWXYZ"
                        c = rng.choices(cons, [WEIGHTS[x] for x in cons])[0]
                if c in self.banned or (self.no_dupes and c in tiles):
                    continue
                break
            tiles.append(c)
        return "".join(tiles)

    def future(self, kept: str, n: int) -> tuple[float, float]:
        """Expected value (and chance of clearing the rack) after rerolling n tiles, keeping `kept`."""
        key = ("".join(sorted(kept)), n)
        if key not in self._future:
            if n <= 0 and not kept:
                self._future[key] = (0.0, 1.0)
            else:
                rng = random.Random(hash(key) & 0xFFFF)
                vals, clears = [], 0
                for _ in range(SAMPLES):
                    v, c = self.greedy(solver.counts_of(self.draw(kept, n, rng)))
                    vals.append(v)
                    clears += c
                self._future[key] = (sum(vals) / len(vals), clears / SAMPLES)
        return self._future[key]

    def kept_by_relic(self, left: str) -> str:
        return "".join(c for c in left if SCORES[c] >= 2) if self.minted else ""

    # ---------- plans ----------
    def plan(self, rack: str, staged: str = "", forced: bool = False, time_limit: float = 6.0,
             can_reroll: bool = True, rank: str = "quest") -> dict:
        """Plans ranked by quest words now, then value now + expected value after one reroll
        (rank="points": by value alone).
        `forced`: the level rerolls the rest of the rack after every word (so one word, then reroll).
        `can_reroll`: False when the player can't afford a reroll.
        `staged`: tiles in the active word. They can be played like the rack's (the staged word
        itself, or untyped into other words); the ones no word uses are kept through the reroll."""
        t0 = time.monotonic()
        start = solver.counts_of(rack + staged)
        # beam over sets of words to play now
        states = {(): start}
        frontier = [()]
        depth = 1 if forced else 4
        for _ in range(depth):
            nxt = []
            for s in frontier:
                for v, w in self.options(states[s], BEAM):
                    key = tuple(sorted(s + (w,)))
                    if key not in states:
                        states[key] = states[s] - solver.counts_of(w)
                        nxt.append(key)
            nxt.sort(key=lambda k: -sum(value(w) for w in k))
            frontier = nxt[:BEAM]
            if self.quests:   # and the sets with the most quest progress
                keep = set(frontier)
                for k in sorted(nxt, key=lambda k: (-self.qplan(k), -sum(value(w) for w in k)))[:BEAM]:
                    if k not in keep:
                        frontier.append(k)
            if time.monotonic() - t0 > time_limit / 3:
                break
        clever = self.clever if not forced else 0
        if clever:   # full clears the beam can miss on a big rack
            for words in self.covers(rack + staged, time_limit / 3):
                states.setdefault(words, np.zeros_like(start))
            if self.quests:   # and full clears around the best quest words found
                qsets = []
                for k in sorted(states, key=lambda k: -self.qplan(k)):
                    qw = tuple(sorted(w for w in k if self.qword(w) > 0))
                    if not qw or self.qplan(k) <= 0 or qw in qsets:
                        continue
                    qsets.append(qw)
                    if len(qsets) == 3:
                        break
                for qw in qsets:
                    if time.monotonic() - t0 > time_limit * 0.7:
                        break
                    for words in self.covers(rack + staged, time_limit / 8, must=qw):
                        states.setdefault(words, np.zeros_like(start))
        plans = []
        for words, left_counts in states.items():
            left = "".join(chr(65 + i) * int(c) for i, c in enumerate(left_counts))
            now = sum(value(w) for w in words)
            q = round(self.qplan(words, cleared=not left), 1) if self.quests else 0   # (drops tie-breakers)
            builds = self.over_limit_words(words)
            over = max(0, builds - self.builds_left) if self.builds_left is not None else 0
            plans.append({"words": list(words), "now": now, "q": q, "left": left, "over_limit": over,
                          "quest_words": [w for w in words if self.quests and self.qword(w) > 0]})
        by_q = rank != "points"
        refill = 0.0
        if clever:   # what a free full rack is worth (and a second one if it clears too)
            r, c = self.future("", max(self.rack_size, len(rack)))
            refill = r * (1 + (c if clever >= 2 else 0))
        unclear = lambda p: bool(clever) and bool(p["left"])   # clever: clears first
        plans.sort(key=lambda p: (p["over_limit"] > 0, unclear(p), -p["q"] if by_q else 0, -p["now"]))
        plans = plans[:60]
        # what one free reroll is worth after each; and keeping (staging) high-point tiles
        out = []
        for p in plans:
            if time.monotonic() - t0 > time_limit:
                break
            left = p["left"]
            if not can_reroll and not forced:   # can't afford it: play now, keep the rest
                bonus = 0.0 if left else refill
                out.append({**p, "keep": "", "reroll": 0, "after": round(bonus, 1), "refill": bool(clever and not left),
                            "clear": 0.0 if left else 1.0, "total": round(p["now"] + bonus, 1)})
                continue
            st, loose = "", left   # staged tiles no word uses (still typed), and the rest
            for c in staged:
                if c in loose:
                    st += c
                    loose = loose.replace(c, "", 1)
            keeps = {st + self.kept_by_relic(loose)}
            hi = sorted((c for c in loose if SCORES[c] >= 4), key=lambda c: -SCORES[c])
            for k in range(1, min(3, len(hi)) + 1):
                keeps.add(st + self.kept_by_relic(loose) + "".join(hi[:k]))
            for kept in keeps:
                own = kept[len(st):]   # rack tiles to stage as well
                rest = loose
                for c in own:
                    rest = rest.replace(c, "", 1)
                exp, clear = self.future(kept, len(rest))
                exp += refill if not left else clear * refill   # clever: a clear brings a free rack
                out.append({**p, "keep": own, "reroll": len(rest), "after": round(exp, 1),
                            "refill": bool(clever and not left),
                            "clear": round(clear, 2), "total": round(p["now"] + exp, 1)})
        # also: no reroll at all (play the most now, keep the rest)
        out.sort(key=lambda p: (p["over_limit"] > 0, unclear(p), -p["q"] if by_q else 0, -p["total"]))
        res, seen = [], set()
        for p in out:
            key = (tuple(p["words"]), p["keep"])
            if key in seen:
                continue
            seen.add(key)
            res.append(p)
            if len(res) == 8:
                break
        return {"plans": res, "elapsed": round(time.monotonic() - t0, 2),
                "per_tile": {n: round(self.future(staged, n)[0] / max(1, n), 1) for n in (4, 8, 13)
                             if time.monotonic() - t0 < time_limit + 2}}
