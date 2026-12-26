"""Secret classes: a building qualifies for a class when its current totals (base word plus
its modifiers) reach every one of the class's thresholds.

Formulas and thresholds come from the game's code. Not modelled, all of which only raise
values: mastery, talents, relics other than "classist", meta-word bonuses and letter buffs. So
"qualifies" is reliable, and "does not qualify" may be pessimistic.
"""
from __future__ import annotations

# id -> (label, building kinds allowed, {stat: threshold}); harvest_interval is a ceiling
CLASSES = {
    "shady_doctor": ("Shady doctor", "T", {"poison": 30, "heal_aura": 3}),
    "purgatory": ("Purgatory", "TH", {"burn_aura": 3, "heal_aura": 3}),
    "thorns": ("Thorns", "TH", {"armor": 10, "max_hp": 500}),
    "artillery": ("Artillery", "T", {"range": 14, "splash": 5}),
    "chain_lightning": ("Chain lightning", "T", {"crit": 175, "chain": 3}),
    "shatter": ("Shatter", "T", {"stun": 25, "knockback": 5}),
    "dizzy": ("Dizzy", "T", {"multishot": 4, "slow": 125}),
    "aurabot": ("Aurabot", "TH", {"dmg_buff_aura": 4, "firerate_buff_aura": 4}),
    "sniper": ("Sniper", "T", {"armor_shred": 10, "pierce": 4}),
    "specialist": ("Specialist", "T", {"chain": 2, "multishot": 2, "splash": 2}),
    "immortal": ("Immortal", "TH", {"heal_aura": 3, "armor": 8, "max_hp": 300}),
    "clapback": ("Clapback", "T", {"knockback": 5, "max_hp": 400}),
    "ramping_toxicity": ("Ramping toxicity", "T", {"attack_speed": 4, "poison": 30}),
    "freezerburn": ("Freezerburn", "T", {"burn_aura": 3, "slow_aura": 3}),
    "main_tank": ("Main tank", "TH", {"burn_aura": 3, "max_hp": 450}),
    "shredder": ("Shredder", "T", {"armor_shred": 25}),
    "support": ("Support", "TH", {"heal_aura": 5, "armor_buff_aura": 5}),
    "heavy_armor": ("Heavy armor", "TH", {"armor": 10, "armor_buff_aura": 5}),
    "speculator": ("Speculator", "H", {"crit": 135, "harvest_amount": 7}),
    "weightlifter": ("Weightlifter", "H", {"armor": 10, "harvest_interval": 1.0}),
}
CEILINGS = {"harvest_interval"}
CLASSIST = 2 / 3   # the "classist" relic scales every threshold by this
STATS = ("max_hp", "armor", "damage", "range", "attack_speed", "harvest_amount", "harvest_interval")


def totals(unit: dict, kind: str, mods: list[dict], base1: frozenset = frozenset(),
           default: dict | None = None) -> dict[str, float]:
    """Effective stats and specials of a building: its base unit plus its modifiers' deltas.
    `base1` holds "damage", "range" and/or "hp" for level rules like "Your towers have 1 base
    damage": that base becomes 1 + max(0, word value - the kind's default value)."""
    add: dict[str, float] = {}
    mult: dict[str, float] = {}
    grant: dict[str, float] = {}
    for m in mods:
        for d in m.get("deltas") or []:
            stat, op, v = d.get("stat"), d.get("op"), float(d.get("value") or 0)
            if op == "add":
                add[stat] = add.get(stat, 0.0) + v
            elif op == "mult":
                mult[stat] = mult.get(stat, 1.0) * v
            elif op == "grant":
                grant[stat] = grant.get(stat, 0.0) + v
    a = lambda s: add.get(s, 0.0)
    m = lambda s: mult.get(s, 1.0)
    t: dict[str, float] = {}
    for sp in unit.get("specials") or []:
        t[sp["name"]] = t.get(sp["name"], 0.0) + float(sp.get("value") or 0)
    for k, v in grant.items():
        t[k] = t.get(k, 0.0) + v
    default = default or {}

    def rebased(field: str) -> float:   # a "1 base ..." level rule
        return 1 + max(0.0, float(unit.get(field) or 0) - float(default.get(field) or 0))

    damage = float(unit.get("damage") or 0) + (10 if kind == "T" else 0)    # added when the game loads
    rng = float(unit.get("range") or 0) + (1.32 if kind == "T" else 0)
    health = float(unit.get("health") or 0)
    if kind == "T" and "damage" in base1:
        damage = rebased("damage")
    if kind == "T" and "range" in base1:
        rng = rebased("range")
    if "hp" in base1:
        health = rebased("health")
    interval = float(unit.get("attackInterval") or 0)
    t["max_hp"] = max(1.0, (health + a("toughness")) * m("toughness"))
    t["armor"] = (float(unit.get("armor") or 0) + a("armor")) * m("armor")
    t["damage"] = (damage + a("damage")) * m("damage")
    t["range"] = (rng + a("range")) * m("range")
    t["attack_speed"] = ((1 + 1 / interval if interval > 0 else 1) + a("attack_speed")) * m("attack_speed")
    t["harvest_amount"] = (float(unit.get("harvestAmount") or 0) + a("harvest_amount")) * m("harvest_amount")
    hi = float(unit.get("harvestInterval") or 0)
    t["harvest_interval"] = (max(0.3, hi) / (1 + 1.8 * a("harvest_speed")) / (1 + (m("harvest_speed") - 1) * 1.5)
                             if kind == "H" and hi > 0 else 0.0)
    return t


def _check(cid: str, t: dict, kind: str, scale: float) -> dict:
    label, kinds, reqs = CLASSES[cid]
    rows, prog = [], 1.0
    for stat, need in reqs.items():
        have = t.get(stat, 0.0)
        if stat in CEILINGS:
            need = need / scale
            ok = 0 < have <= need
            frac = min(1.0, need / have) if have > 0 else 0.0
        else:
            need = need * scale
            ok = have >= need
            frac = min(1.0, have / need) if need > 0 else 1.0
        prog *= frac
        rows.append({"stat": stat, "need": round(need, 2), "have": round(have, 2), "ok": ok})
    return {"id": cid, "label": label, "allowed": kind in kinds, "met": kind in kinds and all(r["ok"] for r in rows),
            "progress": round(prog, 3) if kind in kinds else 0.0, "reqs": rows}


def evaluate(unit: dict, kind: str, mods: list[dict], classist: bool = False,
             base1: frozenset = frozenset(), default: dict | None = None) -> dict:
    """Totals plus every class's status, met classes first, then the closest."""
    t = totals(unit, kind, mods, base1, default)
    scale = CLASSIST if classist else 1.0
    res = {cid: _check(cid, t, kind, scale) for cid in CLASSES}
    if res["heavy_armor"]["met"]:   # heavy armor adds HP, which counts for other classes' max_hp
        t["max_hp"] += t["max_hp"] * 1.5 * min(1.0, t["armor"] / 50)
        res = {cid: _check(cid, t, kind, scale) for cid in CLASSES}
    order = sorted(res.values(), key=lambda c: (not c["met"], not c["allowed"], -c["progress"], c["label"]))
    return {"totals": {k: round(v, 2) for k, v in t.items()}, "classes": order,
            "met": [c["id"] for c in order if c["met"]]}
