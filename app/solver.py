"""Word finding and multi-word rack solving over a POS-tagged word list."""
from __future__ import annotations

import random
import re
import time
from dataclasses import dataclass, field

import numpy as np

A = ord("A")
SCORES = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ",
                  [1, 3, 3, 2, 1, 4, 2, 4, 1, 8, 5, 1, 3, 1, 1, 3, 10, 1, 1, 1, 1, 4, 4, 8, 4, 10]))
POS_ORDER = "nvarx"
VOWELS = "AEIOU"


def letters_only(s: str) -> str:
    return "".join(c for c in (s or "").upper() if "A" <= c <= "Z")


def counts_of(s: str) -> np.ndarray:
    v = np.zeros(26, dtype=np.int16)
    for c in s:
        v[ord(c) - A] += 1
    return v


def counts_to_str(v) -> str:
    return "".join(chr(A + i) * int(n) for i, n in enumerate(v) if n > 0)


QUESTS = {"pal": "Palindrome", "rep3": "3+ of one letter", "rep4": "4+ of one letter",
          "yonly": "Y is the only vowel", "pair2": "Double pair", "bookend": "Book end",
          "vheavy": "Vowel heavy", "cursed": "Cursed word", "kind3": "3 of a kind"}
# the game's cursed words (game/cursed_words.txt), filled in by main.py when present
CURSED: set[str] = set()
# the game's harvesters: word -> what it gathers and its specials (see game.harvester_tags)
HARVESTERS: dict[str, frozenset] = {}
MIN_LEN = 3   # the game rejects words shorter than this


def quest_ok(word: str, quest: str) -> bool:
    if quest.startswith("word:"):   # a mystery-word quest: that exact word
        return word == quest[5:]
    if quest.startswith("len"):     # "words of exactly N letters"
        return quest[3:].isdigit() and len(word) == int(quest[3:])
    if quest.startswith("min"):     # "words of N or more letters"
        return quest[3:].isdigit() and len(word) >= int(quest[3:])
    if quest.startswith("pts"):     # "a word worth N or more points across all its tiles"
        return quest[3:].isdigit() and sum(SCORES.get(c, 0) for c in word) >= int(quest[3:])
    if quest.startswith("tile"):    # "use N 'X' tiles in completed words"
        return quest[4:5] in word
    if quest == "pal":
        return word == word[::-1]
    if quest == "cursed":
        return word in CURSED
    if quest == "yonly":
        return "Y" in word and not any(v in word for v in "AEIOU")
    if quest == "pair2":   # two different letters each appearing at least twice, anywhere
        return sum(1 for c in set(word) if word.count(c) >= 2) >= 2
    if quest == "bookend":  # starts and ends with the same letter
        return word[0] == word[-1]
    if quest == "vheavy":   # 6+ letters, at most 2 consonants (the game counts Y as a vowel here)
        return len(word) >= 6 and sum(c not in "AEIOUY" for c in word) <= 2
    if quest.startswith("rep"):
        n = int(quest[3:])
        return max(word.count(c) for c in set(word)) >= n
    return False


# Level restrictions: unlike quests, every word must satisfy all the active ones.
RESTRICTIONS = {
    "twice": lambda w: len(set(w)) < len(w),             # some letter appears at least twice, anywhere
    "over1": lambda w: any(SCORES[c] > 1 for c in w),    # some letter is worth more than 1 point
    "endcons": lambda w: w[-1] not in VOWELS,            # last letter is a consonant (Y counts as one)
    "endvowel": lambda w: w[-1] in VOWELS,               # last letter is A, E, I, O or U
    "startvowel": lambda w: w[0] in VOWELS,
    "startcons": lambda w: w[0] not in VOWELS,
    "norepeat": lambda w: len(set(w)) == len(w),         # no letter used twice
    "pts2x2": lambda w: sum(SCORES[c] >= 2 for c in w) >= 2,   # two letters worth 2+ points
}
# "pts3" etc.: some letter is worth at least that many points ("over1" is the old name of pts2)
for _p in (2, 3, 4, 5, 8, 10):
    RESTRICTIONS[f"pts{_p}"] = lambda w, p=_p: any(SCORES[c] >= p for c in w)
SUM_RE = re.compile(r"sum(\d{1,3})")   # "sum12": the word's letters total 12+ points


def restriction_key_ok(key: str) -> bool:
    return key in RESTRICTIONS or bool(SUM_RE.fullmatch(key))


def _restriction(word: str, key: str) -> bool:
    m = SUM_RE.fullmatch(key)
    if m:
        return sum(SCORES[c] for c in word) >= int(m.group(1))
    return RESTRICTIONS[key](word)


def restrictions_ok(word: str, restrict: tuple[str, ...], need: str = "") -> bool:
    """All ticked level restrictions hold, and the word contains every `need` letter."""
    return all(c in word for c in need) and all(_restriction(word, r) for r in restrict)


@dataclass
class Filters:
    min_len: int = MIN_LEN
    max_len: int = 15
    include_pos: str = ""        # subset of "nvarx"; empty = any
    exclude_nouns: bool = False
    blocked: frozenset = frozenset()   # words the game rejects
    quest: str = ""              # key of QUESTS, or "" for none
    prefer: str = ""             # pos/kind tags to rank first (combos containing one come first)
    restrict: tuple[str, ...] = ()     # keys of RESTRICTIONS; all must hold
    need: str = ""               # level restriction: every word contains each of these letters
    harv: frozenset = frozenset()      # harvesters must have all these tags; other kinds unaffected
    # level rules about what's already built: towers can't start with these letters or have
    # these lengths, modifiers can't have these lengths
    t_noinit: str = ""
    t_nolen: frozenset = frozenset()
    m_nolen: frozenset = frozenset()
    effects: frozenset = frozenset()   # modifier effects to rank first, like preferred types

    def word_ok(self, word: str, pos: str) -> bool:
        if word in self.blocked:
            return False
        if not (self.min_len <= len(word) <= self.max_len):
            return False
        if self.exclude_nouns and "n" in pos:
            return False
        if self.include_pos == "n":
            # The game treats any word that can be another part of speech as a
            # modifier, so "nouns only" means words tagged ONLY as nouns.
            if pos != "n":
                return False
        elif self.include_pos and not any(p in pos for p in self.include_pos):
            return False
        if self.harv and pos == "H" and not self.harv <= HARVESTERS.get(word, frozenset()):
            return False
        if pos == "T" and (word[0] in self.t_noinit or len(word) in self.t_nolen):
            return False
        if pos in ("A", "Q") and len(word) in self.m_nolen:
            return False
        return restrictions_ok(word, self.restrict, self.need)


def read_tsv(path: str):
    """(word, pos, definition) rows of a built word list."""
    with open(path, encoding="utf-8") as f:
        for line in f:
            yield line.rstrip("\n").split("\t", 2)


class Lexicon:
    def __init__(self, path: str | None = None, rows=None, units: dict[str, str] | None = None,
                 effects: dict[str, tuple[str, ...]] | None = None):
        """From a built word-list file, or from (word, pos, definition) rows. `units` maps a
        word to its game stats (compact JSON) and `effects` a modifier to the stats it changes,
        when the list is the game's own data."""
        self.words: list[str] = []
        self.pos: list[str] = []
        self.defs: dict[str, str] = {}
        self.units = units or {}
        self.effects = effects or {}
        for w, p, d in (rows if rows is not None else read_tsv(path)):
            self.words.append(w)
            self.pos.append(p)
            self.defs[w] = d
        self.pos_of = dict(zip(self.words, self.pos))
        # group anagrams by signature
        groups: dict[str, list[int]] = {}
        for i, w in enumerate(self.words):
            groups.setdefault("".join(sorted(w)), []).append(i)
        self.sig_keys = list(groups)
        self.sig_words = [groups[k] for k in self.sig_keys]
        n = len(self.sig_keys)
        self.sig_counts = np.zeros((n, 26), dtype=np.int16)
        self.sig_mask = np.zeros(n, dtype=np.int64)
        self.sig_len = np.zeros(n, dtype=np.int16)
        self.sig_score = np.zeros(n, dtype=np.int32)
        for i, k in enumerate(self.sig_keys):
            m = 0
            for c in k:
                self.sig_counts[i, ord(c) - A] += 1
                m |= 1 << (ord(c) - A)
            self.sig_mask[i] = m
            self.sig_len[i] = len(k)
            self.sig_score[i] = sum(SCORES[c] for c in k)

    # ---------- helpers ----------
    def score(self, w: str) -> int:
        return sum(SCORES.get(c, 0) for c in w)

    def preferred(self, w: str, flt: Filters) -> bool:
        if flt.prefer and any(c in flt.prefer for c in self.pos_of.get(w, "")):
            return True
        return bool(flt.effects) and any(e in flt.effects for e in self.effects.get(w, ()))

    def word_info(self, w: str, quest: str = "") -> dict:
        info = {"w": w, "s": self.score(w), "p": self.pos_of.get(w, ""), "d": self.defs.get(w, "")}
        if w in self.effects:
            info["fx"] = self.effects[w]
        if quest:
            info["q"] = quest_ok(w, quest)
        return info

    def fitting_sigs(self, rack: np.ndarray) -> np.ndarray:
        """Indices of signatures whose letters fit within the rack."""
        rmask = 0
        for i in range(26):
            if rack[i] > 0:
                rmask |= 1 << i
        cand = np.nonzero((self.sig_mask & ~rmask) == 0)[0]
        ok = (self.sig_counts[cand] <= rack).all(axis=1)
        return cand[ok]

    def allowed_words(self, sig: int, flt: Filters) -> list[str]:
        out = []
        for wi in self.sig_words[sig]:
            if flt.word_ok(self.words[wi], self.pos[wi]):
                out.append(self.words[wi])
        return out

    # ---------- single-word finder ----------
    def find_words(self, letters: str, flt: Filters, contains: str = "", starts: str = "",
                   ends: str = "", must: str = "", limit: int = 5000, start: str = "") -> dict:
        rack = counts_of(letters)
        need = counts_of(must)
        res = []
        for sig in self.fitting_sigs(rack):
            if need.any() and not (self.sig_counts[sig] >= need).all():
                continue
            for w in self.allowed_words(sig, flt):
                if contains and contains not in w:
                    continue
                if starts and not w.startswith(starts):
                    continue
                if ends and not w.endswith(ends):
                    continue
                res.append(w)
        q = flt.quest
        if q == "kind3":   # a tower or harvester the rack can spell three times
            def qok(w: str) -> bool:
                return bool(set(self.pos_of.get(w, "")) & {"T", "H"}) and bool((counts_of(w) * 3 <= rack).all())
        else:
            def qok(w: str) -> bool:
                return quest_ok(w, q)
        # quest words, then words starting with one of the `start` letters, first so the limit
        # never cuts them off
        res.sort(key=lambda w: (not qok(w) if q else 0, not self.preferred(w, flt),
                                w[0] not in start if start else 0,
                                -len(w), -self.score(w), w))
        total = len(res)
        nq = sum(qok(w) for w in res) if q else 0
        words = []
        for w in res[:limit]:
            info = self.word_info(w)
            if q:
                info["q"] = qok(w)
            words.append(info)
        return {"total": total, "quest_total": nq, "pref_total": sum(self.preferred(w, flt) for w in res),
                "words": words}

    # ---------- multi-word solver ----------
    def solve(self, letters: str, flt: Filters, must_words: list[str], must_letters: str,
              slack: int = 0, time_limit: float = 3.0, per_sort: int = 250, start: str = "",
              sort: str = "", loose: bool = False) -> dict:
        """`start` (one or more letters) and `sort` ("best" or "vowels") add searches aimed at that
        sort. With several start letters, combos with a word for each letter (a different word
        per letter) rank first, then by those words' points.
        `loose` ranks by the sort first and leftovers second, and aims searches at any sort."""
        rack = counts_of(letters)
        pinned = counts_of("".join(must_words))
        if (pinned > rack).any():
            short = counts_to_str(np.maximum(pinned - rack, 0))
            return {"error": f"Pinned words need letters not in the rack: {short}"}
        rack = rack - pinned
        req = counts_of(must_letters)
        allowed_left = rack - req          # max copies of each letter that may be left over
        if (allowed_left < 0).any():
            short = counts_to_str(np.maximum(-allowed_left, 0))
            return {"error": f"Must-use letters not available after pinned words: {short}"}

        sigs = [s for s in self.fitting_sigs(rack) if self.allowed_words(s, flt)]
        quest = flt.quest
        quest_sigs = frozenset(s for s in sigs if any(quest_ok(w, quest) for w in self.allowed_words(s, flt))) \
            if quest else frozenset()
        pinned_q = sum(quest_ok(w, quest) for w in must_words) if quest else 0
        # "3 of a kind": the same tower/harvester word three times. A property of the combo, not
        # of one word, so it gets pinned triples instead of the quest-required searches.
        triple = quest == "kind3"
        if triple:
            quest_sigs = frozenset(s for s in sigs if (self.sig_counts[s] * 3 <= rack).all() and
                                   any(set(self.pos_of.get(w, "")) & {"T", "H"} for w in self.allowed_words(s, flt)))
        qreq = frozenset() if triple else quest_sigs   # combos must contain one of these
        prefer = bool(flt.prefer or flt.effects)
        pref_sigs = frozenset(s for s in sigs if any(self.preferred(w, flt) for w in self.allowed_words(s, flt))) \
            if prefer else frozenset()
        pinned_p = sum(self.preferred(w, flt) for w in must_words)
        vowel_sigs = frozenset(s for s in sigs if any(w[0] in VOWELS for w in self.allowed_words(s, flt)))
        sigs = np.array(sigs, dtype=np.int64)
        orders = [
            lambda s: (-self.sig_len[s], -self.sig_score[s]),    # long words first
            lambda s: (self.sig_len[s], -self.sig_score[s]),     # short words first
            lambda s: (-self.sig_score[s], -self.sig_len[s]),    # high score first
        ]

        # sorts that count words of some kind: which words count
        target = {"vowels": vowel_sigs, "quest": qreq if loose else frozenset(),
                  "most": frozenset(sigs.tolist()) if loose else frozenset()}.get(sort, frozenset())
        if prefer and not target:   # otherwise aim the extra searches at preferred-type words
            target = pref_sigs

        def target_order(seed: int):   # short target words first, shuffled
            rnd = random.Random(seed)
            return lambda s: (s not in target, max(int(self.sig_len[s]), 3 + seed % 3), rnd.random())

        def run_passes(search: _Search, budget_total: float, orders: list = orders) -> bool:
            t0 = time.monotonic()
            for i, key in enumerate(orders):
                budget = (budget_total - (time.monotonic() - t0)) / (len(orders) - i)
                order = np.array(sorted(search.sigs.tolist(), key=key), dtype=np.int64)
                if search.run(order, time.monotonic() + budget):
                    return True   # exhaustive pass already found everything within the bound
            return False

        t_start = time.monotonic()
        # Start-letter and best-word sorts: pin each of the top words for that sort and solve the
        # rest, so combos built around those words are always in the results.
        pin_searches = []
        cands = []
        start = "".join(dict.fromkeys(start))[:6]

        def starter(w: str) -> bool:   # counts toward the start letters: preferred words only, if any type is ★
            return w[0] in start and (not prefer or self.preferred(w, flt))

        starts_of: dict[int, frozenset] = {}   # sig -> start letters its counting anagrams begin with

        def sig_starts(sig: int) -> frozenset:
            if sig not in starts_of:
                starts_of[sig] = frozenset(w[0] for w in self.allowed_words(sig, flt) if starter(w))
            return starts_of[sig]

        prefixes = []
        if start:
            # pin the highest-scoring sets of one word per start letter (all letters first)
            k = 12 if len(start) == 1 else 8 if len(start) <= 3 else 4 if len(start) <= 5 else 3
            per = {c: sorted((s for s in sigs.tolist() if c in sig_starts(s)),
                             key=lambda s: -self.sig_score[s])[:k] for c in start}
            sets: dict[tuple, int] = {}

            def build(i: int, chosen: list[int], left: np.ndarray):
                if i == len(start):
                    if chosen:
                        key = tuple(sorted(chosen))
                        sets[key] = sum(int(self.sig_score[s]) for s in chosen)
                    return
                for s in per[start[i]]:
                    if s not in chosen and (self.sig_counts[s] <= left).all():
                        build(i + 1, chosen + [s], left - self.sig_counts[s])
                build(i + 1, chosen, left)

            build(0, [], rack)
            prefixes = sorted(sets, key=lambda p: (-len(p), -sets[p]))[:12]
        elif sort == "best":
            cands = sorted(sigs.tolist(), key=lambda s: (-self.sig_score[s], -self.sig_len[s]))
        elif sort == "longest" and loose:
            cands = sorted(sigs.tolist(), key=lambda s: (-self.sig_len[s], -self.sig_score[s]))
        if triple:   # pin each of the best triples and solve the rest
            for s in sorted(quest_sigs, key=lambda s: (-self.sig_len[s], -self.sig_score[s]))[:12]:
                prefixes.append((int(s),) * 3)
        for s in cands[:12]:
            rack2 = rack - self.sig_counts[s]
            fit = (self.sig_counts[sigs] <= rack2).all(axis=1)
            q = qreq if (quest and not pinned_q and qreq and s not in qreq) else None
            pin_searches.append(_Search(self, rack2, np.minimum(allowed_left, rack2), sigs[fit], slack,
                                        quest=q, prefix=(int(s),)))
        for p in prefixes:
            rack2 = rack - self.sig_counts[list(p)].sum(axis=0)
            fit = (self.sig_counts[sigs] <= rack2).all(axis=1)
            q = qreq if (quest and not pinned_q and qreq and not set(p) & qreq) else None
            pin_searches.append(_Search(self, rack2, np.minimum(allowed_left, rack2), sigs[fit], slack,
                                        quest=q, prefix=tuple(int(s) for s in p)))
        if target:
            # combos made only of target words (for "most", only of the shortest words), then
            # target-first in general. Shuffled restarts, since one long pass only varies the
            # last few words. With `loose`, leaving a few more letters can fit more target words.
            q = qreq if (quest and not pinned_q and qreq) else None
            shortest = min(int(self.sig_len[s]) for s in target)
            most = sort == "most" and loose and not prefer
            only = np.array([s for s in sigs.tolist()
                             if s in target and (not most or self.sig_len[s] == shortest)], dtype=np.int64)
            wide = max(slack, 4) if loose else slack
            pin_searches.append(_Search(self, rack, allowed_left, only, wide, cap=1500 if loose else 8000))
            pin_searches.append(_Search(self, rack, allowed_left, sigs, wide, quest=q, cap=1500))
        pin_budget = time_limit * (0.6 if target else 1 / 3) if pin_searches else 0.0
        for i, ps in enumerate(pin_searches):
            b = (pin_budget - (time.monotonic() - t_start)) / (len(pin_searches) - i)
            run_passes(ps, max(b, 0.02), [target_order(k) for k in range(8)] if target else orders)

        # With a quest, run a quest-required search too (each has its own best leftover), so
        # quest combos show up even when they leave more letters over than the overall best.
        free = _Search(self, rack, allowed_left, sigs, slack)
        searches = [free]
        if quest and not pinned_q and qreq:
            searches.insert(0, _Search(self, rack, allowed_left, sigs, slack, quest=qreq))
        # same for preferred types: combos that must contain at least one
        if prefer and not pinned_p and pref_sigs:
            searches.insert(0, _Search(self, rack, allowed_left, sigs, slack, quest=pref_sigs))
        proven = False
        for i, search in enumerate(searches):
            budget = (time_limit - (time.monotonic() - t_start)) / (len(searches) - i)
            done = run_passes(search, budget)
            if search is free:
                proven = done
        elapsed = time.monotonic() - t_start

        merged: dict[tuple, dict] = {}
        for search in pin_searches + searches:
            for r in search.results():
                merged.setdefault(r["key"], r)
        if loose and sort == "fewest":   # one word and leave the rest
            for s in sigs.tolist():
                left = rack - self.sig_counts[s]
                if (left <= allowed_left).all():
                    merged.setdefault((s,), {
                        "key": (s,), "left": counts_to_str(left), "left_n": int(left.sum()), "n": 1,
                        "score": int(self.sig_score[s]), "longest": int(self.sig_len[s])})
        sols = list(merged.values())
        if loose:
            sols = [s for s in sols if s["n"]] or sols   # "use nothing" is no suggestion
        for s in sols:
            if triple:   # how many words appear three times
                s["nq"] = sum(1 for sig in set(s["key"]) if sig in quest_sigs and s["key"].count(sig) >= 3)
            else:
                s["nq"] = pinned_q + sum(1 for sig in s["key"] if sig in quest_sigs)
            s["np"] = pinned_p + sum(1 for sig in s["key"] if sig in pref_sigs)
            s["nv"] = sum(1 for sig in s["key"] if sig in vowel_sigs)
            s["best"] = max((int(self.sig_score[sig]) for sig in s["key"]), default=0)
        quest_lefts = [s["left_n"] for s in sols if s["nq"] > 0]
        # keep the top N under each sort so the client can re-sort locally
        def ranked(metric, *ties):   # leftovers first, or (loose) only as the first tie-break
            if loose:
                return lambda s: (metric(s), s["left_n"], *(t(s) for t in ties))
            return lambda s: (s["left_n"], metric(s), *(t(s) for t in ties))

        def by_n(s): return s["n"]
        def by_score(s): return -s["score"]

        keyfns = {
            "fewest": ranked(by_n, by_score),
            "most": ranked(lambda s: -s["n"], by_score),
            "best": ranked(lambda s: -s["best"], by_score, by_n),
            "vowels": ranked(lambda s: -s["nv"], by_score, by_n),
            "longest": ranked(lambda s: -s["longest"], by_n),
        }
        if quest:
            by_quest = ranked(lambda s: -s["nq"], by_n)
            keyfns["quest"] = lambda s: (s["nq"] == 0, *by_quest(s))
            if sort in keyfns and sort != "quest":
                by_sort = keyfns[sort]
                keyfns["quest_" + sort] = lambda s: (s["nq"] == 0, *by_sort(s))
        if start:
            # how many start letters get their own word (any anagram counts), then those words' points
            pinned_words = [(frozenset(w[0]) if starter(w) else frozenset(), self.score(w)) for w in must_words]

            def coverage(words: list[tuple[frozenset, int]]) -> tuple[int, int]:
                best = (0, 0)

                def rec(i: int, used: int, n: int, pts: int):   # letter i gets an unused word, or none
                    nonlocal best
                    if i == len(start):
                        best = max(best, (n, pts))
                        return
                    for j, (ls, sc) in enumerate(words):
                        if not used >> j & 1 and start[i] in ls:
                            rec(i + 1, used | 1 << j, n + 1, pts + sc)
                    rec(i + 1, used, n, pts)

                rec(0, 0, 0, 0)
                return best

            for s in sols:
                words = pinned_words + [(sig_starts(g), int(self.sig_score[g])) for g in s["key"]]
                s["sc"], s["sp"] = coverage([w for w in words if w[0]])
            keyfns["start"] = lambda s: (-s["sc"], -s["sp"], s["left_n"], s["n"])
            if quest:
                keyfns["quest_start"] = lambda s: (s["nq"] == 0, -s["sc"], -s["sp"], s["left_n"], s["n"])
        if prefer:   # quest combos first, then (after leftovers, unless loose) most preferred-type words
            for name, fn in list(keyfns.items()):
                keyfns["pref_" + name] = lambda s, fn=fn: (bool(quest) and s["nq"] == 0,
                                                           0 if loose else s["left_n"], -s["np"], *fn(s))
        keep: dict[tuple, dict] = {}
        for fn in keyfns.values():
            for s in sorted(sols, key=fn)[:per_sort]:
                keep[s["key"]] = s
        pinned_info = [self.word_info(w, quest) for w in must_words]

        def word_order(w: str):   # quest, preferred-type, start-letter words, then nouns/units
            return (not quest_ok(w, quest) if quest else 0,
                    not self.preferred(w, flt),
                    not starter(w) if start else 0,
                    not any(c in "nTH" for c in self.pos_of.get(w, "")) if not flt.exclude_nouns else 0)

        out = []
        for s in keep.values():
            groups = []
            for sig in s["key"]:
                ws = sorted(self.allowed_words(sig, flt), key=word_order)
                infos = [self.word_info(w, quest) for w in ws]
                if triple and sig in quest_sigs and s["key"].count(sig) >= 3:
                    for i in infos:   # the tripled word (a tower or harvester) is the quest word
                        i["q"] = bool(set(i["p"]) & {"T", "H"})
                    infos.sort(key=lambda i: not i["q"])
                groups.append(infos)
            out.append({"groups": groups, "left": s["left"], "left_n": s["left_n"], "n": s["n"],
                        "score": s["score"], "longest": s["longest"], "nq": s["nq"],
                        "nv": s["nv"], "best": s["best"], "np": s["np"],
                        "sc": s.get("sc", 0), "sp": s.get("sp", 0)})
        return {
            "solutions": out,
            "pinned": pinned_info,
            "quest": quest,
            "prefer": prefer,
            "pref_possible": bool(pinned_p or pref_sigs),
            "quest_possible": bool(pinned_q or quest_sigs),
            "quest_best_left": min(quest_lefts, default=None),
            "best_left": min((s["left_n"] for s in out), default=None),
            "found": len(sols),
            "proven": proven,
            "truncated": free.truncated and not proven,
            "elapsed": round(elapsed, 2),
            "candidates": int(len(sigs)),
        }


@dataclass
class _Search:
    lex: Lexicon
    rack: np.ndarray
    allowed_left: np.ndarray
    sigs: np.ndarray
    slack: int
    quest: frozenset | None = None   # if set, every solution must contain one of these sigs
    prefix: tuple = ()               # sigs already placed (pinned by the caller), part of every key
    cap: int = 8000            # new solutions per pass
    best: int = 10 ** 9
    sols: dict = field(default_factory=dict)
    capped: bool = False
    truncated: bool = False

    def bound(self) -> int:
        return self.best + self.slack

    def run(self, order: np.ndarray, deadline: float) -> bool:
        """One DFS pass with candidates in the given order. Returns True if it completed."""
        self.deadline = deadline
        self.timed_out = False
        self.C = self.lex.sig_counts[order]
        self.P = self.C > 0
        self.order = order
        self.Q = np.array([int(s) in self.quest for s in order], dtype=bool) if self.quest is not None else None
        self.capped = False
        self.added = 0
        self._rec(self.rack.copy(), np.arange(len(order)), np.zeros(26, dtype=np.int16), [],
                  self.Q is None)
        complete = not self.timed_out and not self.capped
        self.truncated = self.truncated or not complete
        return complete

    def _record(self, chosen: list[int], left: np.ndarray):
        n_left = int(left.sum())
        if n_left > self.bound():
            return
        key = tuple(sorted([*self.prefix, *(int(self.order[r]) for r in chosen)]))
        if key in self.sols:
            return
        if n_left < self.best:
            self.best = n_left
            b = self.bound()
            self.sols = {k: v for k, v in self.sols.items() if v[1] <= b}
        self.sols[key] = (counts_to_str(left), n_left)
        self.added += 1
        if self.added >= self.cap:
            self.capped = True

    def _rec(self, R: np.ndarray, idx: np.ndarray, left: np.ndarray, chosen: list[int], has_q: bool):
        if self.timed_out or self.capped:
            return
        if time.monotonic() > self.deadline:
            self.timed_out = True
            return
        # quest still unmet and no quest word left to pick: dead end
        if not has_q and not self.Q[idx].any():
            return
        # letters no remaining candidate can cover are forced leftovers
        if len(idx):
            cover = self.P[idx].any(axis=0)
        else:
            cover = np.zeros(26, dtype=bool)
        forced = np.where(cover, 0, R).astype(np.int16)
        if forced.any():
            left = left + forced
            if (left > self.allowed_left).any():
                return
            R = R - forced
        if int(left.sum()) > self.bound():
            return
        if not R.any():
            if has_q:
                self._record(chosen, left)
            return
        # branch on the remaining letter with the fewest candidate words
        Pi = self.P[idx]
        counts = Pi.sum(axis=0)
        present = np.nonzero(R > 0)[0]
        L = int(present[np.argmin(counts[present])])
        has_L = Pi[:, L]
        Ci = self.C[idx]
        excluded = np.zeros(len(idx), dtype=bool)
        for pos in np.nonzero(has_L)[0]:
            row = int(idx[pos])
            R2 = R - self.C[row]
            keep = ~excluded & (Ci <= R2).all(axis=1)
            chosen.append(row)
            self._rec(R2, idx[keep], left, chosen, has_q or bool(self.Q[row]))
            chosen.pop()
            if self.timed_out or self.capped:
                return
            excluded[pos] = True   # later branches never use this word: no duplicate multisets
        # or: leave every remaining copy of L unused (and never use an L-word below here)
        nL = R[L]
        if left[L] + nL <= self.allowed_left[L] and int(left.sum()) + int(nL) <= self.bound():
            R2 = R.copy()
            R2[L] = 0
            left2 = left.copy()
            left2[L] += nL
            keep = ~has_L
            self._rec(R2, idx[keep], left2, chosen, has_q)

    def results(self) -> list[dict]:
        out = []
        b = self.bound()
        for key, (left, n_left) in self.sols.items():
            if n_left > b:
                continue
            out.append({
                "key": key, "left": left, "left_n": n_left, "n": len(key),
                "score": int(sum(int(self.lex.sig_score[s]) for s in key)),
                "longest": int(max((self.lex.sig_len[s] for s in key), default=0)),
            })
        return out
