"""The game's own dictionary: StreamingAssets/units.json from a Towers of Babble install.

Every word the game accepts is in it, with its unit type and stats. The file belongs to the
game's developers, so it is never shipped: each player copies theirs into the game/ folder.
"""
from __future__ import annotations

import json
import os

# unit type -> the one-letter tag used in a word's "pos" field (uppercase, unlike the
# lowercase part-of-speech tags of the Scrabble lists)
KINDS = {"TOWER": "T", "HARVESTER": "H", "MODIFIER_ACTION": "A", "MODIFIER_QUALITY": "Q"}
MAX_LEN = 15


def load(path: str, defs: dict[str, str]):
    """(word, kind tag, definition) rows, each word's stats as compact JSON, and each
    modifier's effects (the stats it changes or grants, e.g. "multi_harvest", "heal_aura").
    Definitions are borrowed from `defs`, since the game file has none."""
    with open(path, encoding="utf-8") as f:
        units = json.load(f)["units"]
    rows, stats, effects, harv = [], {}, {}, {}
    for u in units:
        w = str(u.get("word", "")).upper()
        tag = KINDS.get(u.get("kind"))
        if not tag or not (w.isascii() and w.isalpha()) or len(w) > MAX_LEN:
            continue
        rows.append((w, tag, defs.get(w, "")))
        fx = sorted({d["stat"] for d in u.get("deltas") or [] if isinstance(d, dict) and d.get("stat")})
        if fx and tag in "AQ":
            effects[w] = tuple(fx)
        if tag == "H":
            harv[w] = harvester_tags(u)
        u = {k: v for k, v in u.items() if k not in ("word", "scrabble")}
        stats[w] = json.dumps(u, separators=(",", ":"))
    rows.sort()
    return rows, stats, effects, harv


def load_defaults(path: str) -> dict[str, dict]:
    """Each unit kind's plain default stats (units.json "defaults"), by kind tag."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return {KINDS[d["kind"]]: d for d in data.get("defaults") or [] if d.get("kind") in KINDS}


def harvester_tags(u: dict) -> frozenset[str]:
    """What a harvester gathers and its specials: "wood", "ore", "crystal", "multi" (two or
    more resources), "multi_harvest" and "harvest_aura"."""
    res = {str(r) for r in u.get("harvestResources") or []}
    tags = set(res)
    if len(res) >= 2:
        tags.add("multi")
    tags.update(s["name"] for s in u.get("specials") or [] if isinstance(s, dict) and s.get("name"))
    return frozenset(tags)


def load_cursed(game_dir: str) -> set[str]:
    """The game's cursed words (StreamingAssets/cursed_words.txt), one per line."""
    return _word_file(game_dir, "cursed_words.txt")


def load_blacklist(game_dir: str) -> frozenset[str]:
    """Words the game refuses even though units.json lists some of them (slurs and the
    like): StreamingAssets/blacklist.txt, one per line."""
    return frozenset(_word_file(game_dir, "blacklist.txt"))


def _word_file(game_dir: str, name: str) -> set[str]:
    path = os.path.join(game_dir, name)
    if not os.path.isfile(path):
        return set()
    with open(path, encoding="utf-8-sig") as f:
        return {w for w in (line.strip().upper() for line in f) if w.isascii() and w.isalpha()}


def find(game_dir: str) -> str | None:
    path = os.path.join(game_dir, "units.json")
    return path if os.path.isfile(path) else None
