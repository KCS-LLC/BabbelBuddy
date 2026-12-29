"use strict";
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const SCORES = {A:1,B:3,C:3,D:2,E:1,F:4,G:2,H:4,I:1,J:8,K:5,L:1,M:3,N:1,O:1,P:3,Q:10,R:1,S:1,T:1,U:1,V:4,W:4,X:8,Y:4,Z:10};
const POS_NAMES = {n: "noun", v: "verb", a: "adj", r: "adv", x: "other",
                   T: "tower", H: "harvester", A: "action modifier", Q: "quality modifier"};
const KIND_BADGE = {T: "tower", H: "harv", A: "act", Q: "qual"};
const PAGE = 50;
const VOWELS = "AEIOU";

let tab = "solve", solveData = null, solveSort = "fewest", shown = PAGE;
let findData = null, findSort = "len";
let startLetter = "";   // "Starts with" sort letter, shared by both tabs

const clean = s => (s || "").toUpperCase().replace(/[^A-Z]/g, "");
function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}

// ---------- persisted settings ----------
const FIELDS = ["dict", "quest", "letters", "min_len", "max_len", "must_letters", "must_words", "slack", "time_limit", "starts", "contains", "ends", "need", "board-in", "board-held", "board-slots", "tinit", "tlen", "mlen", "mystery-guess", "plan-staged", "plan-rank", "mp-max", "mp-prio", "plan-bonus", "mp-del", "plan-clever-left"];
function save() {
  const s = {tab, solveSort, findSort, startLetter, kinds, effects: [...effects],
             harv: $$("[data-harv]:checked").map(c => c.dataset.harv),
             pos: $$(".pos-chips input[value]:checked").map(c => c.value).join(""), restrict: restrictions(), loose: $("#loose").checked,
             sawGame: DICTS.some(d => d.game), mystery, mysteryAuto: $("#mystery-auto").checked,
             exclude_nouns: $("#exclude_nouns").checked};
  FIELDS.forEach(f => { if ($("#" + f)) s[f] = $("#" + f).value; });   // (game-only fields may be absent)
  localStorage.setItem("babble", JSON.stringify(s));
  renderSummary();
  sendPrefs();
}
// with Magic Wand on, the server gets the page's choices so the advice it sends back matches
let prefsTimer = null;
function sendPrefs() {
  if ($("#wand")?.classList.contains("hidden")) return;
  clearTimeout(prefsTimer);
  prefsTimer = setTimeout(() => {
    const f = filterParams();
    const body = {dict: f.dict, quest: $("#quest").value, pos: f.pos, prefer: f.prefer, effects: f.effects,
                  harv: f.harv, exclude_nouns: f.exclude_nouns, min_len: f.min_len, max_len: f.max_len,
                  restrict: f.restrict, need: f.need, tinit: f.tinit || "", tlen: f.tlen || "", mlen: f.mlen || "",
                  minted: $("#plan-minted").checked, mystery_def: mystery?.definition || "",
                  mystery_guess: clean($("#mystery-guess").value), mystery_auto: $("#mystery-auto").checked,
                  plan_rank: $("#plan-rank").value, meta_need: mpNeed(), build_bonus: +$("#plan-bonus").value || 0,
                  clever_left: +$("#plan-clever-left").value};
    fetch("/api/prefs", {method: "POST", headers: {"content-type": "application/json"}, body: JSON.stringify(body)}).catch(() => {});
  }, 800);
}
// the filters in force, as a line of pills at the top of the sidebar
function renderSummary() {
  const box = $("#active-summary");
  if (!box) return;
  const items = [];
  const q = activeQuest();
  if (q) items.push(["q", "★ " + questLabel()]);
  $$("[data-restrict]:checked").forEach(c => items.push(["", c.closest("label").textContent.trim()]));
  if ($("#minpt").value) items.push(["", `letter worth ${$("#minpt").value}+`]);
  if (+$("#sumpts").value > 0) items.push(["", `${$("#sumpts").value}+ points`]);
  if (clean($("#need").value)) items.push(["", `has ${clean($("#need").value)}`]);
  const lo = +$("#min_len").value || 3, hi = +$("#max_len").value || 15;
  if (lo !== 3 || hi !== 15) items.push(["", hi === 15 ? `${lo}+ letters` : `${lo}–${hi} letters`]);
  if (isGame()) {
    for (const [k, v] of Object.entries(kinds))
      if (v !== "allow") items.push(["", (v === "prefer" ? "★ " : "✕ ") + ($(`.kind[data-kind="${k}"]`)?.textContent.replace(/^[✓★✕]\s*/, "") || k)]);
    $$("[data-harv]:checked").forEach(c => items.push(["", "harvester: " + c.closest("label").textContent.trim()]));
    if (effects.size) items.push(["", `${effects.size} modifier effect${effects.size > 1 ? "s" : ""}`]);
    if (clean($("#tinit").value)) items.push(["", `towers not ${clean($("#tinit").value)}…`]);
    if ($("#tlen").value.trim()) items.push(["", `tower lengths used ${$("#tlen").value}`]);
    if ($("#mlen").value.trim()) items.push(["", `modifier lengths used ${$("#mlen").value}`]);
  }
  box.replaceChildren(...(items.length ? [el("b", null, "Active:")] : []),
                      ...items.map(([c, t]) => el("span", c || null, t)));
}
function load() {
  let s; try { s = JSON.parse(localStorage.getItem("babble") || "{}"); } catch { s = {}; }
  FIELDS.forEach(f => { if (s[f] != null && $("#" + f)) $("#" + f).value = s[f]; });
  if (+$("#min_len").value < 3) $("#min_len").value = 3;   // older saved settings allowed 2
  if ($("#quest").selectedIndex < 0) $("#quest").value = "";   // saved quest no longer offered
  $$(".pos-chips input[value]").forEach(c => c.checked = (s.pos || "").includes(c.value));
  for (const k in kinds) if (KIND_STATES.includes(s.kinds?.[k])) kinds[k] = s.kinds[k];
  if (Object.values(kinds).every(v => v === "exclude")) for (const k in kinds) kinds[k] = "allow";
  effects = new Set((Array.isArray(s.effects) ? s.effects : []).filter(e => e in EFFECT_NAMES));
  $$("[data-harv]").forEach(c => c.checked = Array.isArray(s.harv) && s.harv.includes(c.dataset.harv));
  renderKinds();
  renderEffects();
  // switch to the game's own list the first time it's available
  if (!s.sawGame && DICTS.some(d => d.game)) $("#dict").value = "game";
  syncDictMode();
  $("#exclude_nouns").checked = !!s.exclude_nouns;
  $$("[data-restrict]").forEach(c => c.checked = (s.restrict || "").split(",").includes(c.dataset.restrict));
  // minimum letter points; "over1" is the old 2+ checkbox
  const saved = (s.restrict || "").split(",");
  const pts = saved.map(r => r === "over1" ? "pts2" : r).find(r => /^pts\d+$/.test(r));
  $("#minpt").value = pts ? pts.slice(3) : "";
  const sum = saved.find(r => /^sum\d+$/.test(r));
  $("#sumpts").value = sum ? sum.slice(3) : "";
  if ($("#minpt").selectedIndex < 0) $("#minpt").value = "";
  if (s.solveSort) solveSort = s.solveSort === "score" ? "best" : s.solveSort;   // "Top score" became "Best word"
  $("#loose").checked = !!s.loose;
  if (s.findSort) findSort = s.findSort;
  startLetter = startLetters(s.startLetter);
  $$(".start-letter").forEach(i => i.value = startLetter);
  setTab(s.tab || "solve");
  markSorts();
  mystery = s.mystery && typeof s.mystery === "object" ? s.mystery : null;
  $("#mystery-auto").checked = !!s.mysteryAuto;
  renderMystery();
  syncQuestSort();
  renderRack();
}

// ---------- filters ----------
// The game's list has exact unit types; the Scrabble lists only have grammar tags.
const isGame = () => !!DICTS.find(d => d.id === $("#dict").value)?.game;
// Game unit types: each is allowed, preferred (its combos listed first) or excluded.
const KIND_STATES = ["allow", "prefer", "exclude"];
const KIND_MARK = {allow: "✓", prefer: "★", exclude: "✕"};
let kinds = {T: "allow", H: "allow", A: "allow", Q: "allow"};
function chipsPos() {
  if (!isGame()) return $$(".pos-chips input[value]:checked").map(c => c.value).join("");
  const ok = Object.keys(kinds).filter(k => kinds[k] !== "exclude");
  return ok.length === 4 ? "" : ok.join("");
}
const preferParam = () => isGame() ? Object.keys(kinds).filter(k => kinds[k] === "prefer").join("") : "";
function renderKinds() {
  $$(".kind").forEach(b => {
    const st = kinds[b.dataset.kind];
    b.dataset.state = st;
    b.textContent = `${KIND_MARK[st]} ${b.dataset.label}`;
    b.title = st === "allow" ? "Allowed. Click to prefer" : st === "prefer"
      ? "Preferred: combos with it come first. Click to exclude" : "Excluded: never suggested. Click to allow";
  });
  $("#harv-chips").classList.toggle("off", kinds.H === "exclude");   // no harvesters at all
  const allowed = chipsPos() || "TAQH";
  $$(".kpreset").forEach(b => b.classList.toggle("active",
    [...b.dataset.kinds].sort().join("") === [...allowed].sort().join("") && !preferParam()));
}
function kindsChanged() { renderKinds(); renderEffects(); save(); if (clean($("#letters").value)) go(); }
$$(".kind").forEach(b => {
  b.dataset.label = b.textContent;
  b.onclick = () => {
    const k = b.dataset.kind;
    let next = KIND_STATES[(KIND_STATES.indexOf(kinds[k]) + 1) % 3];
    // never exclude the last allowed type
    if (next === "exclude" && Object.keys(kinds).every(o => o === k || kinds[o] === "exclude")) next = "allow";
    kinds[k] = next;
    kindsChanged();
  };
});
$$(".kpreset").forEach(b => b.onclick = () => {
  for (const k in kinds) kinds[k] = b.dataset.kinds.includes(k) ? "allow" : "exclude";
  kindsChanged();
});
// Modifier effects (the stats a modifier changes or grants, from units.json): ticked ones
// make their modifiers preferred, the same way a ★ type does.
const EFFECT_GROUPS = [
  ["Harvest", {multi_harvest: "Multi-harvest", harvest_amount: "Harvest amount", harvest_speed: "Harvest speed",
               harvest_aura: "Harvest aura"}],
  ["Attack", {damage: "Damage", attack_speed: "Attack speed", crit: "Crit", range: "Range",
              multishot: "Multishot", pierce: "Pierce", chain: "Chain", splash: "Splash"}],
  ["On enemies", {slow: "Slow", stun: "Stun", knockback: "Knockback", poison: "Poison",
                  burn_aura: "Burn aura", armor_shred: "Armor shred"}],
  ["Defense", {heal_aura: "Healing aura", armor: "Armor", toughness: "Toughness"}],
  ["Buff nearby towers", {dmg_buff_aura: "Damage aura", firerate_buff_aura: "Fire-rate aura",
                          armor_buff_aura: "Armor aura", slow_aura: "Slow aura"}],
];
const EFFECT_NAMES = Object.assign({}, ...EFFECT_GROUPS.map(g => g[1]));
let effects = new Set();
const effectsParam = () => isGame() ? [...effects].join(",") : "";
// is this word preferred: a ★ type, or a modifier with a ticked effect
const isPref = w => preferParam().includes(w.p) || (!!effectsParam() && !!w.fx?.some(e => effects.has(e)));
const prefActive = () => !!(preferParam() || effectsParam());
function prefLabel() {
  const parts = [...preferParam()].map(k => POS_NAMES[k] + "s");
  if (effectsParam()) parts.push("modifiers with " + [...effects].map(e => EFFECT_NAMES[e]).join(" or "));
  return parts.join(" or ");
}
function renderEffects() {
  const box = $("#effects");
  if (!box.childElementCount) {
    for (const [name, list] of EFFECT_GROUPS) {
      const row = el("div", "fx-group");
      row.append(el("span", "fx-name", name));
      for (const [k, label] of Object.entries(list)) {
        const c = el("label", "chip");
        const inp = el("input");
        inp.type = "checkbox";
        inp.dataset.effect = k;
        inp.onchange = () => { inp.checked ? effects.add(k) : effects.delete(k); kindsChanged(); };
        c.append(inp, " " + label);
        row.append(c);
      }
      box.append(row);
    }
  }
  $$("[data-effect]").forEach(i => i.checked = effects.has(i.dataset.effect));
  $("#effects-count").textContent = effects.size ? `(★ ${effects.size})` : "";
}
$("#effects-clear").onclick = e => { e.preventDefault(); effects.clear(); kindsChanged(); };
function syncDictMode() {
  const g = isGame();
  $$(".kinds").forEach(e => e.classList.toggle("hidden", !g));
  $$(".pos-chips").forEach(e => e.classList.toggle("hidden", g));
}
const harvParam = () => isGame() && kinds.H !== "exclude" ? $$("[data-harv]:checked").map(c => c.dataset.harv).join(",") : "";
$$("[data-harv]").forEach(c => c.addEventListener("change", kindsChanged));
function restrictions() {
  const r = $$("[data-restrict]:checked").map(c => c.dataset.restrict);
  if ($("#minpt").value) r.push("pts" + $("#minpt").value);
  if (+$("#sumpts").value > 0) r.push("sum" + Math.round(+$("#sumpts").value));
  return r.join(",");
}
const rerun = () => { save(); if (clean($("#letters").value)) go(); };
$("#minpt").addEventListener("change", rerun);
$("#sumpts").addEventListener("input", rerun);
// "already built" level rules: tower initials, tower lengths, modifier lengths
$("#tinit").addEventListener("input", e => { e.target.value = clean(e.target.value); rerun(); });
$$("#tlen, #mlen").forEach(i => i.addEventListener("input", rerun));
const builtParams = () => isGame() ? {tinit: clean($("#tinit").value), tlen: $("#tlen").value, mlen: $("#mlen").value} : {};
function filterParams() {
  return {
    min_len: Math.max(3, +$("#min_len").value || 3), max_len: +$("#max_len").value || 15,
    pos: chipsPos(), exclude_nouns: !isGame() && $("#exclude_nouns").checked, dict: $("#dict").value,
    quest: activeQuest(), restrict: restrictions(), need: clean($("#need").value), harv: harvParam(), prefer: preferParam(), effects: effectsParam(), ...builtParams(),
  };
}
// ---------- mystery-word quests ----------
// {definition, length, answer} from Magic Wand; the answer stays hidden unless auto-solve is on
let mystery = null;
// rack rules from the last Magic Wand upload (for "Best use")
let rackRules = {round_vowel: "", banned: "", no_dupes: false, reroll_cost: 0};
let rackOre = null;   // ore on hand, if Magic Wand sent it
function mysteryWord() {
  if (!isGame()) return "";
  if ($("#mystery-auto").checked && mystery?.answer) return clean(mystery.answer);
  const g = clean($("#mystery-guess").value);
  return g.length >= 3 ? g : "";
}
// the quest sent to the server: a mystery word overrides the dropdown
const activeQuest = () => mysteryWord() ? "word:" + mysteryWord() : $("#quest").value;
const questLabel = () => mysteryWord() ? `Mystery word ${mysteryWord()}`
  : $("#quest").selectedOptions[0]?.textContent.replace(/\s*\(.*\)$/, "") || "quest";
function renderMystery() {
  const def = $("#mystery-def");
  def.replaceChildren();
  if (mystery?.definition) def.append(el("b", null, "Mystery: "), `"${mystery.definition}"`, mystery.length ? ` (${mystery.length} letters)` : "");
  $("#mystery-auto-chip").classList.toggle("hidden", !mystery?.answer);
  if (!mystery?.answer) $("#mystery-auto").checked = false;
  const auto = $("#mystery-auto").checked;
  $("#mystery-guess").disabled = auto;
  if (auto) def.append(el("span", "ok", `  Auto-solved: ${clean(mystery.answer)}`));
}
function mysteryChanged() { renderMystery(); syncQuestSort(); save(); if (clean($("#letters").value)) go(); }
$("#mystery-guess").addEventListener("input", e => { e.target.value = clean(e.target.value); mysteryChanged(); });
$("#mystery-auto").addEventListener("change", mysteryChanged);
$("#mystery-cands").onclick = async e => {
  e.preventDefault();
  const letters = clean($("#letters").value), n = mystery?.length || clean($("#mystery-guess").value).length;
  const list = $("#mystery-list");
  if (!letters || !n) { list.replaceChildren(el("span", "hint", "Needs your letters and a mystery length.")); return; }
  const q = new URLSearchParams({letters, dict: $("#dict").value, min_len: n, max_len: n, limit: 300});
  const d = await (await fetch("/api/words?" + q)).json();
  list.replaceChildren();
  if (!d.words?.length) { list.append(el("span", "hint", `No ${n}-letter word from your letters.`)); return; }
  d.words.forEach(w => {
    const b = el("button", "word", w.w);
    b.title = w.d || "";
    b.onclick = () => { $("#mystery-auto").checked = false; $("#mystery-guess").value = w.w; mysteryChanged(); };
    list.append(b);
  });
};
function syncQuestSort() {
  const on = !!activeQuest();
  $("#sort-quest").classList.toggle("hidden", !on);
  if (!on && solveSort === "quest") { solveSort = "fewest"; markSorts(); }
}
$("#quest").addEventListener("change", () => { syncQuestSort(); save(); if (clean($("#letters").value)) go(); });
$$("[data-restrict]").forEach(c => c.addEventListener("change", () => { save(); if (clean($("#letters").value)) go(); }));
$("#need").addEventListener("input", () => {
  const inp = $("#need");
  inp.value = clean(inp.value).slice(0, 3);
  save();
  if (clean($("#letters").value)) go();
});
$$(".preset").forEach(b => b.onclick = () => {   // grammar-tag presets (Scrabble lists)
  const p = b.dataset.preset;
  const want = p === "nouns" ? "n" : p === "mods" ? "ar" : "";
  $$(".pos-chips input[value]").forEach(c => c.checked = want.includes(c.value));
  $("#exclude_nouns").checked = p === "mods";
  save();
});

// ---------- tabs ----------
function setTab(t) {
  tab = t;
  $$(".tab").forEach(b => b.classList.toggle("active", b.dataset.tab === t));
  $$(".solve-only").forEach(e => e.classList.toggle("hidden", t !== "solve"));
  $$(".find-only").forEach(e => e.classList.toggle("hidden", t !== "find"));
  $("#solve-out").classList.toggle("hidden", t !== "solve");
  $("#find-out").classList.toggle("hidden", t !== "find");
  $("#go").textContent = t === "solve" ? "Solve" : "Find";
}
$$(".tab").forEach(b => b.onclick = () => { setTab(b.dataset.tab); save(); });

// ---------- tiles ----------
function tiles(str, cls = "") {
  const box = el("span", "tiles " + cls);
  for (const c of str) {
    const t = el("span", "tile" + (cls.includes("left") ? " left" : ""), c);
    if (!cls.includes("small")) t.append(el("sub", null, SCORES[c]));
    box.append(t);
  }
  return box;
}
function renderRack() {
  const s = clean($("#letters").value);
  const box = $("#rack-tiles");
  box.replaceChildren(...(s ? [...tiles(s, "small").children] : []));
  if (s) box.append(el("span", "hint", ` ${s.length} letters`));
}
$("#letters").addEventListener("input", renderRack);

// ---------- go ----------
function go() { save(); tab === "solve" ? solve() : find(); }
$("#go").onclick = go;
$$("input").forEach(i => {
  if (!i.closest(".tools")) i.addEventListener("keydown", e => { if (e.key === "Enter") go(); });
});

// The parts of a solve request that depend on the sort. Plain sorts share one search;
// best/vowels/start, and every sort when leftovers are allowed, get their own.
function sortReq() {
  const loose = $("#loose").checked;
  return {
    start: solveSort === "start" ? startLetter : "",
    sort: solveSort !== "start" && (loose || ["best", "vowels"].includes(solveSort)) ? solveSort : "",
    loose,
  };
}
let solveSeq = 0, lastReq = null;   // newest search sent; older replies are ignored
async function solve() {
  const letters = clean($("#letters").value);
  if (!letters) return;
  const body = {
    letters, ...filterParams(),
    must_letters: clean($("#must_letters").value),
    must_words: $("#must_words").value.split(/[\s,;]+/).map(clean).filter(Boolean),
    slack: +$("#slack").value, time_limit: +$("#time_limit").value,
    ...sortReq(),
  };
  const st = $("#solve-status");
  st.textContent = `Searching (up to ${body.time_limit}s)…`;
  $("#go").disabled = true;
  const seq = ++solveSeq;
  lastReq = {start: body.start, sort: body.sort, loose: body.loose};
  let data;
  try {
    const r = await fetch("/api/solve", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
    data = await r.json();
    data.loose = body.loose;
  } catch (e) { data = {error: String(e)}; }
  if (seq !== solveSeq) return;
  solveData = data;
  $("#go").disabled = false;
  shown = PAGE;
  renderSolutions();
}

// Leftovers rank first, or, with "allow leftovers", only break ties in the chosen sort.
const ranked = (metric, ties) => (a, b) =>
  ($("#loose").checked ? metric(a, b) || a.left_n - b.left_n : a.left_n - b.left_n || metric(a, b)) || ties(a, b);
const byN = (a, b) => a.n - b.n, byScore = (a, b) => b.score - a.score;
const SORTERS = {
  fewest: ranked(byN, byScore),
  most: ranked((a, b) => b.n - a.n, byScore),
  best: ranked((a, b) => b.best - a.best, (a, b) => byScore(a, b) || byN(a, b)),
  vowels: ranked((a, b) => b.nv - a.nv, (a, b) => byScore(a, b) || byN(a, b)),
  longest: ranked((a, b) => b.longest - a.longest, byN),
  quest: ranked((a, b) => (b.nq || 0) - (a.nq || 0), byN),
  // start letters always outrank leftovers: most letters with their own word (sc, from the
  // server), then the points of those words (sp)
  start: (a, b) => {
    if (!startLetter) return SORTERS.fewest(a, b);
    return (b.sc || 0) - (a.sc || 0) || (b.sp || 0) - (a.sp || 0) || a.left_n - b.left_n || a.n - b.n;
  },
};
// start letters typed in a "Starts with" box: distinct, at most 6
const startLetters = v => [...new Set(clean(v))].slice(0, 6).join("");
const startList = () => [...startLetter].join(", ");

function renderSolutions() {
  const st = $("#solve-status"), list = $("#solutions");
  list.replaceChildren();
  $("#more").classList.add("hidden");
  const d = solveData;
  if (!d) return;
  if (d.error || d.detail) { st.textContent = d.error || JSON.stringify(d.detail); return; }
  if (!d.solutions.length) { st.textContent = "No solutions found with these filters."; return; }
  st.replaceChildren();
  const best = d.best_left;
  const optimal = d.proven || best === 0;
  if (d.loose) st.append(el("b", null, "Leftovers allowed "), `(fewest possible here: ${best}) `);
  else st.append(el("b", null, best === 0 ? "All letters used! " : `Best: ${best} letter${best === 1 ? "" : "s"} left over `),
                 el("span", optimal ? "ok" : null, optimal ? "(optimal) " : "(best found, search not exhaustive) "));
  st.append(`· ${d.found.toLocaleString()} combos found in ${d.elapsed}s` + (d.truncated && !optimal ? " · try a longer search time" : ""));
  if (d.quest) {
    const q = questLabel();
    const line = el("div");
    if (!d.quest_possible) line.append(el("span", null, `★ No "${q}" word can be made from these letters.`));
    else if (d.quest_best_left == null) line.append(el("span", null, `★ No "${q}" combo found in time. Try a longer search time.`));
    else line.append(el("b", "ok", `★ ${q}: `), d.quest_best_left === 0 ? "can use all letters" : `best ${d.quest_best_left} left over`);
    st.append(line);
  }

  if (d.pinned_restricted?.length)
    st.append(el("div", null, `Pinned, but breaks a level restriction: ${d.pinned_restricted.join(", ")}`));
  if (d.prefer && !d.pref_possible)
    st.append(el("div", null, `No preferred ${prefLabel()} can be made from these letters.`));
  if (solveSort === "start" && startLetter && !d.solutions.some(s => s.sc > 0))
    st.append(el("div", null, `No combo has a word starting with ${startLetter.length > 1 ? "any of " : ""}${startList()}.`));
  if (solveSort === "vowels" && !d.solutions.some(s => s.nv > 0))
    st.append(el("div", null, "No combo has a word starting with a vowel."));

  const sols = [...d.solutions];
  // sort words within each solution longest first
  sols.forEach(s => s.groups.sort((a, b) => b[0].w.length - a[0].w.length));
  const base = SORTERS[solveSort];
  // quest combos first; with preferred unit types, the most preferred words next (after
  // fewest leftovers, unless leftovers are allowed), then the chosen sort
  const noQ = s => d.quest && !s.nq ? 1 : 0;
  // (the start sort already counts only preferred words, and must outrank everything else)
  const byPref = (a, b) => !d.prefer || solveSort === "start" ? 0 : (d.loose ? 0 : a.left_n - b.left_n) || b.np - a.np;
  sols.sort((a, b) => noQ(a) - noQ(b) || byPref(a, b) || base(a, b));
  sols.slice(0, shown).forEach((s, i, arr) => {
    if (noQ(s) && (i === 0 || !noQ(arr[i - 1])))
      list.append(el("div", "divider", "Without a ★ quest word"));
    list.append(solutionRow(s, i, d.pinned, d.prefer));
  });
  if (sols.length > shown) {
    const m = $("#more");
    m.classList.remove("hidden");
    m.textContent = `Show more (${sols.length - shown} more)`;
  }
}

function solutionRow(s, i, pinned, prefer = false) {
  const row = el("div", "sol");
  row.append(el("span", "rank", "#" + (i + 1)));
  for (const p of pinned) row.append(wordChip(p, [p], true));
  const L = solveSort === "start" ? startLetter : solveSort === "vowels" ? VOWELS : "";
  for (const g of s.groups) {
    const shownWord = (L && !g[0].q && g.find(x => L.includes(x.w[0]))) || g[0];
    const chip = wordChip(shownWord, g);
    if (L ? L.includes(shownWord.w[0]) : solveSort === "best" && shownWord.s === s.best) chip.classList.add("startw");
    if (prefer && isPref(shownWord)) chip.classList.add("prefw");
    row.append(chip);
  }
  if (s.left_n) {
    const lo = el("span", "leftover", "left:");
    lo.append(tiles(s.left, "small left"));
    row.append(lo);
  }
  row.append(el("span", "meta", `${s.n + pinned.length} words · ${s.score} pts · longest ${s.longest}` +
                                (solveSort === "best" ? ` · best word ${s.best} pts` : "") +
                                (solveSort === "vowels" ? ` · ${s.nv} start with a vowel` : "") +
                                (solveSort === "start" && startLetter.length > 1
                                  ? ` · ${s.sc || 0}/${startLetter.length} start letters, ${s.sp || 0} pts` : "") +
                                (solveData.quest ? ` · ${s.nq} ★` : "") +
                                (prefer ? ` · ${s.np} preferred` : "")));
  return row;
}

function posBadge(p) {
  const b = el("span", "pos");
  if (KIND_BADGE[p]) {   // the game's unit type
    b.append(el("span", "k" + p, KIND_BADGE[p]));
    return b;
  }
  [...p].forEach((c, i) => {
    const t = el("span", c === "n" ? "n" : null, (i ? "/" : "") + (c === "n" ? "N" : c));
    b.append(t);
  });
  return b;
}

function wordChip(info, alts, pinned = false) {
  const c = el("span", "word" + (pinned ? " pinned" : "") + (info.q ? " quest" : ""), info.w);
  if (info.q) c.prepend(el("span", "star", "★"));
  c.append(posBadge(info.p));
  if (alts.length > 1) c.append(el("span", "alt", `+${alts.length - 1}`));
  c.onclick = e => { e.stopPropagation(); showPop(c, info, alts); };
  return c;
}

$("#more").onclick = () => { shown += PAGE; renderSolutions(); };
$$(".sort").forEach(b => b.onclick = () => { solveSort = b.dataset.sort; afterSortChange(b); });
$("#loose").addEventListener("change", e => afterSortChange(e.target));
$$(".fsort").forEach(b => b.onclick = () => { findSort = b.dataset.sort; afterSortChange(b); });

// Re-render, or re-run the search when the server must search for this sort or rank by a new
// start letter (it only sends the top combos/words per sort).
function afterSortChange(src) {
  markSorts(); save();
  const inSolve = !!src.closest("#solve-out");
  if (inSolve) {
    if (solveSort === "start" && !startLetter) src.closest(".sorts").querySelector(".start-letter").focus();
    const want = sortReq(), had = lastReq;
    const stale = had && (want.loose !== had.loose || (want.start && want.start !== had.start) ||
                          (want.sort && want.sort !== had.sort));
    if (solveData && !solveData.error && stale) solve();
    else renderSolutions();
  } else {
    if (findSort === "start" && !startLetter) src.closest(".sorts").querySelector(".start-letter").focus();
    if (findData && !findData.error && findStart() && findData.startReq !== findStart()) find();
    else renderWords();
  }
}
$$(".start-letter").forEach(inp => inp.addEventListener("input", () => {
  startLetter = startLetters(inp.value);
  $$(".start-letter").forEach(i => i.value = startLetter);
  const inSolve = !!inp.closest("#solve-out");
  if (inSolve) solveSort = startLetter ? "start" : (solveSort === "start" ? "fewest" : solveSort);
  else findSort = startLetter ? "start" : (findSort === "start" ? "len" : findSort);
  afterSortChange(inp);
}));
function markSorts() {
  $$(".sort").forEach(b => b.classList.toggle("active", b.dataset.sort === solveSort));
  $$(".fsort").forEach(b => b.classList.toggle("active", b.dataset.sort === findSort));
}

// ---------- word finder ----------
// first letters the current finder sort puts on top ("" = none)
function findStart() { return findSort === "start" ? startLetter : findSort === "vowels" ? VOWELS : ""; }
async function find() {
  const letters = clean($("#letters").value);
  if (!letters) return;
  const f = filterParams();
  const q = new URLSearchParams({letters, ...f, must: clean($("#must_letters").value),
    starts: clean($("#starts").value), contains: clean($("#contains").value), ends: clean($("#ends").value),
    start: findStart()});
  $("#find-status").textContent = "Searching…";
  try {
    findData = await (await fetch("/api/words?" + q)).json();
    findData.startReq = q.get("start");
  } catch (e) { findData = {error: String(e)}; }
  renderWords();
}

function renderWords() {
  const st = $("#find-status"), out = $("#words");
  out.replaceChildren();
  const d = findData;
  if (!d) return;
  if (d.error || d.detail) { st.textContent = d.error || JSON.stringify(d.detail); return; }
  st.textContent = `${d.total.toLocaleString()} words` + (d.total > d.words.length ? ` (showing ${d.words.length})` : "") +
    (activeQuest() ? ` · ${d.quest_total} ★ quest` : "");
  let words = [...d.words];
  const questWords = words.filter(w => w.q);
  if (questWords.length) {
    const g = el("div", "len-group quest-group");
    g.append(el("h3", null, `★ Quest words (${questWords.length})`));
    const l = el("div", "list");
    questWords.forEach(w => l.append(finderChip(w)));
    g.append(l);
    out.append(g);
    words = words.filter(w => !w.q);
  }
  const prefer = prefActive();
  const prefWords = prefer ? words.filter(isPref) : [];
  if (prefer) {
    const g = el("div", "len-group pref-group");
    g.append(el("h3", null, `★ Preferred: ${prefLabel()} (${prefWords.length})`));
    const l = el("div", "list");
    if (prefWords.length) prefWords.forEach(w => l.append(finderChip(w)));
    else l.append(el("span", "hint", "None from these letters."));
    g.append(l);
    out.append(g);
    words = words.filter(w => !isPref(w));
  }
  const first = findStart();
  if (first) {
    const what = findSort === "vowels" ? "a vowel" : startList();
    const sw = words.filter(w => first.includes(w.w[0]))
      .sort((a, b) => b.w.length - a.w.length || b.s - a.s);
    const g = el("div", "len-group start-group");
    g.append(el("h3", null, `Starts with ${what} (${sw.length})`));
    const l = el("div", "list");
    if (sw.length) sw.forEach(w => l.append(finderChip(w)));
    else l.append(el("span", "hint", `No words starting with ${what} from these letters.`));
    g.append(l);
    out.append(g);
    words = words.filter(w => !first.includes(w.w[0]));
  }
  if (findSort === "alpha") words.sort((a, b) => a.w.localeCompare(b.w));
  else if (findSort === "score") words.sort((a, b) => b.s - a.s || b.w.length - a.w.length);
  if (["len", "start", "vowels"].includes(findSort)) {
    const groups = new Map();
    words.forEach(w => { if (!groups.has(w.w.length)) groups.set(w.w.length, []); groups.get(w.w.length).push(w); });
    for (const [len, ws] of groups) {
      const g = el("div", "len-group");
      g.append(el("h3", null, `${len} letters (${ws.length})`));
      const l = el("div", "list");
      ws.forEach(w => l.append(finderChip(w)));
      g.append(l);
      out.append(g);
    }
  } else {
    const l = el("div", "list");
    l.style.cssText = "display:flex;flex-wrap:wrap;gap:.35rem";
    words.forEach(w => l.append(finderChip(w)));
    out.append(l);
  }
}
function finderChip(w) {
  const c = el("span", "word" + (w.q ? " quest" : ""), w.w);
  if (w.q) c.prepend(el("span", "star", "★"));
  c.append(el("sup", null, w.s), posBadge(w.p));
  c.onclick = e => { e.stopPropagation(); showPop(c, w, [w]); };
  return c;
}

// ---------- popover ----------
const pop = $("#pop");
function showPop(anchor, info, alts) {
  pop.replaceChildren();
  pop.append(el("h4", null, `${info.w}  ·  ${info.s} pts`));
  pop.append(el("div", "hint", [...info.p].map(c => POS_NAMES[c]).join(", ")));
  pop.append(el("div", "def", info.d || "(no definition)"));
  if (alts.length > 1) {
    pop.append(el("div", "lbl", "Anagrams (same letters)"));
    const a = el("div", "alts");
    alts.forEach(x => {
      const c = el("span", "word", x.w);
      c.append(posBadge(x.p));
      c.title = x.d;
      c.onclick = e => { e.stopPropagation(); showPop(anchor, x, alts); };
      a.append(c);
    });
    pop.append(a);
  }
  const stats = el("div", "unit");
  const lists = el("div", "lists hint", "checking lists…");
  pop.append(stats, lists);
  checkWord(info.w).then(r => {
    if (!r) return;
    lists.replaceChildren(listMembership(r));
    if (r.unit) stats.replaceChildren(...unitStats(r.unit, r.kind));
    else if (DICTS.some(d => d.game)) stats.replaceChildren(el("b", "bad", "Not in the game's word list"));
  });
  const act = el("div", "actions");
  const pin = el("button", null, "Pin & re-solve");
  pin.onclick = () => {
    const cur = $("#must_words").value.split(/[\s,;]+/).map(clean).filter(Boolean);
    cur.push(info.w);
    $("#must_words").value = cur.join(", ");
    hidePop(); setTab("solve"); go();
  };
  const copy = el("button", null, "Copy");
  copy.onclick = () => { navigator.clipboard?.writeText(info.w); copy.textContent = "Copied"; };
  const rej = el("button", "danger", "Game rejects this");
  rej.title = "Block this word: it will never be suggested again (undo under Dictionary tools)";
  rej.onclick = async () => { await blockWord(info.w); hidePop(); go(); };
  act.append(pin, rej, copy);
  pop.append(act);
  pop.classList.remove("hidden");
  const r = anchor.getBoundingClientRect();
  const pw = pop.offsetWidth, ph = pop.offsetHeight;
  let x = Math.min(r.left, window.innerWidth - pw - 8);
  let y = r.bottom + 6;
  if (y + ph > window.innerHeight - 8) y = Math.max(8, r.top - ph - 6);
  pop.style.left = Math.max(8, x) + "px";
  pop.style.top = y + "px";
}
// The game's stats for a word, as lines for the popover
const num = v => +(+v).toFixed(2);
function unitStats(u, kind) {
  const lines = [];
  const head = el("div");
  head.append(el("b", "k" + kind, POS_NAMES[kind] || kind), ` · cost ${num(u.budget)}`);
  lines.push(head);
  if (kind === "T")
    lines.push(el("div", null, `${num(u.damage)} damage every ${num(u.attackInterval)}s ` +
      `(${num(u.damage / u.attackInterval)}/s) · range ${num(u.range)} · health ${num(u.health)}` +
      (u.armor != null ? ` · armor ${num(u.armor)}` : "") + (u.targeting ? ` · targets ${u.targeting}` : "")));
  if (kind === "H")
    lines.push(el("div", null, `+${num(u.harvestAmount)} ${(u.harvestResources || []).join("/")} every ` +
      `${num(u.harvestInterval)}s · range ${num(u.harvestRange)} · health ${num(u.health)}`));
  if (u.specials?.length)
    lines.push(el("div", null, "Specials: " + u.specials.map(s => `${s.name.replace(/_/g, " ")} ${num(s.value)}`).join(", ")));
  if (u.deltas?.length)
    lines.push(el("div", null, "Buff: " + u.deltas.map(d => {
      const stat = d.stat.replace(/_/g, " ");
      return d.op === "add" ? `${stat} +${num(d.value)}` : d.op === "mult" ? `${stat} ×${num(d.value)}`
        : `grants ${stat} ${num(d.value)}`;
    }).join(", ")));
  return lines;
}
function hidePop() { pop.classList.add("hidden"); }
document.addEventListener("click", e => { if (!pop.contains(e.target)) hidePop(); });
document.addEventListener("keydown", e => { if (e.key === "Escape") hidePop(); });
window.addEventListener("scroll", hidePop, {passive: true});

// ---------- clear / reset ----------
function clearResults() {
  solveData = null; findData = null;
  $("#solutions").replaceChildren(); $("#words").replaceChildren();
  $("#more").classList.add("hidden");
  $("#solve-status").textContent = "Enter your letters and press Solve.";
  $("#find-status").textContent = "Enter your letters and press Find.";
}
$("#clear").onclick = () => {
  ["letters", "must_letters", "must_words", "starts", "contains", "ends"].forEach(f => $("#" + f).value = "");
  // drop the "Starts with" letter too, falling back to each tab's default sort
  startLetter = "";
  $$(".start-letter").forEach(i => i.value = "");
  if (solveSort === "start") solveSort = "fewest";
  if (findSort === "start") findSort = "len";
  markSorts();
  clearResults(); renderRack(); hidePop(); save();
  $("#letters").focus();
};
$("#reset-filters").onclick = () => {
  $$(".pos-chips input[value]").forEach(c => c.checked = false);
  $("#exclude_nouns").checked = false;
  $$("[data-restrict]").forEach(c => c.checked = false);
  $("#minpt").value = "";
  $("#sumpts").value = "";
  $$("#tinit, #tlen, #mlen").forEach(i => i.value = "");
  $("#need").value = "";
  $$("[data-harv]").forEach(c => c.checked = false);
  for (const k in kinds) kinds[k] = "allow";
  effects.clear();
  renderKinds();
  renderEffects();
  $("#min_len").value = 3; $("#max_len").value = 15;
  $("#slack").value = "0"; $("#time_limit").value = "3"; $("#quest").value = "";
  $("#mystery-guess").value = ""; $("#mystery-auto").checked = false; mystery = null;
  $("#mystery-list").replaceChildren(); renderMystery();
  syncQuestSort();
  ["must_letters", "must_words", "starts", "contains", "ends"].forEach(f => $("#" + f).value = "");
  save();
};

// ---------- dictionaries ----------
let DICTS = [];
async function loadDicts() {
  const r = await (await fetch("/api/dicts")).json();
  DICTS = r.dicts;
  const sel = $("#dict");
  sel.replaceChildren(...DICTS.map(d => {
    const o = el("option", null, `${d.label} · ${Math.round(d.count / 1000)}k`);
    o.value = d.id;
    return o;
  }));
  sel.value = r.default;
  // the cursed-word quest needs the game's cursed_words.txt
  if (r.cursed) $("#quest-cursed").hidden = false;
  else $("#quest-cursed").remove();
  // the Board panel needs the game's stats; loading from Magic Wand needs MAGIC_WAND=1
  if (!DICTS.some(d => d.game)) $("#board-tools").remove();
  else if (r.magic_wand) $("#wand").classList.remove("hidden");
  // "3 of a kind" needs unit types, so the game's list
  if (DICTS.some(d => d.game)) $("#quest-kind3").hidden = false;
  else $("#quest-kind3").remove();
}
$("#dict").addEventListener("change", () => { syncDictMode(); save(); if (clean($("#letters").value)) go(); });

async function checkWord(w) {
  try { return await (await fetch(`/api/check?word=${encodeURIComponent(w)}&dict=${$("#dict").value}`)).json(); }
  catch { return null; }
}
function listMembership(r) {
  const box = el("span");
  box.append("In: ");
  DICTS.forEach((d, i) => {
    box.append(el("span", r.in.includes(d.id) ? "inlist" : "notin", d.id.toUpperCase()));
    if (i < DICTS.length - 1) box.append(" ");
  });
  if (r.blacklisted) box.append(el("b", "bad", " · the game refuses this word (blacklist.txt)"));
  if (r.blocked) box.append(el("b", null, " · blocked"));
  return box;
}
async function runCheck() {
  const w = clean($("#check-word").value);
  if (!w) return;
  const r = await checkWord(w);
  const out = $("#check-out");
  out.replaceChildren();
  if (!r) return;
  out.append(el("b", null, w + " "), listMembership(r));
  if (r.d) out.append(el("div", null, r.d));
}
$("#check-go").onclick = runCheck;
$("#check-word").addEventListener("keydown", e => { if (e.key === "Enter") runCheck(); });

// ---------- blocklist ----------
function renderBlocked(words) {
  $("#blocked-count").textContent = words.length;
  $("#blocked-list").replaceChildren(...words.map(w => {
    const c = el("span", "chip blocked", w);
    const x = el("button", null, "✕");
    x.title = "Unblock";
    x.onclick = async () => {
      renderBlocked((await (await fetch("/api/blocked?word=" + w, {method: "DELETE"})).json()).words);
    };
    c.append(x);
    return c;
  }));
}
async function blockWord(w) {
  const r = await fetch("/api/blocked", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({word: w})});
  renderBlocked((await r.json()).words);
}
$("#block-go").onclick = async () => {
  const w = clean($("#block-word").value);
  if (w) { await blockWord(w); $("#block-word").value = ""; }
};
$("#block-word").addEventListener("keydown", e => { if (e.key === "Enter") $("#block-go").click(); });

(async () => {
  await loadDicts();
  const defaultDict = $("#dict").value;
  load();
  if (!$("#dict").value) { $("#dict").value = defaultDict; syncDictMode(); }   // saved list no longer exists
  renderBlocked((await (await fetch("/api/blocked")).json()).words);
  renderSummary();
  if (!$("#wand").classList.contains("hidden")) {
    $("#wand-live").checked = localStorage.getItem("babble-live") === "1";
    wandPoll();
    sendPrefs();
    mpGo();
  }
})();

// ---------- meta word helper ----------
// A line of buildings spells a word with their initials. Given the initials so far ("?" for
// an empty spot), list words that fit and the initials still needed.
let metaTimer = null, metaSeq = 0;
async function metaSearch() {
  const line = $("#meta-line").value.toUpperCase().replace(/[^A-Z?]/g, "");
  const out = $("#meta-out");
  if (!line.replace(/\?/g, "")) { out.replaceChildren(); return; }
  const seq = ++metaSeq;
  const q = new URLSearchParams({line, dict: $("#dict").value, min_len: $("#meta-min").value});
  let d;
  try { d = await (await fetch("/api/meta?" + q)).json(); } catch { d = null; }
  if (seq !== metaSeq) return;   // a newer search is under way
  if (!d || !d.words) { out.replaceChildren(el("div", "hint", "Search failed.")); return; }
  out.replaceChildren(el("div", "hint", d.total
    ? `${d.total} words fit${d.total > d.words.length ? `, showing ${d.words.length}` : ""}. Grey letters are already in the line.`
    : "No word fits this line."));
  // letters a held building could supply (its initial), as a multiset
  const heldInit = parseHeld().map(h => h.word[0]);
  const cover = need => { const pool = [...heldInit]; let rest = "";
    for (const c of need) { const k = pool.indexOf(c); if (k >= 0) pool.splice(k, 1); else rest += c; }
    return rest; };
  const rows = d.words.map(r => ({...r, rest: cover(r.need)}));
  if (heldInit.length) rows.sort((a, b) => a.rest.length - b.rest.length);   // stable: keeps the server order
  const list = el("div", "meta-list");
  for (const r of rows) {
    const b = el("button", "meta-word");
    const inHand = r.need.length - r.rest.length;
    b.title = `Still needed: ${[...r.need].join(" ")}` + (inHand ? ` (${inHand} from buildings in hand)` : "") +
      ". Click to find words starting with the rest.";
    const word = el("span", "mw");
    [...r.w].forEach((c, i) => {
      const placed = i >= r.at && i < r.at + d.line.length && d.line[i - r.at] !== "?";
      word.append(el("span", placed ? "placed" : "needed", c));
    });
    b.append(word, el("small", null, ` +${r.n}` + (inHand ? ` (${inHand} in hand)` : "")));
    b.onclick = () => useMeta(r.rest || r.need);
    list.append(b);
  }
  out.append(list);
}
// look for words starting with the letters a meta word still needs
function useMeta(need) {
  startLetter = startLetters(need);
  $$(".start-letter").forEach(i => i.value = startLetter);
  solveSort = "start";
  markSorts();
  setTab("solve");
  save();
  if (clean($("#letters").value)) solve();
  $("#solve-out").scrollIntoView({behavior: "smooth", block: "start"});
}
$("#meta-line").addEventListener("input", () => { clearTimeout(metaTimer); metaTimer = setTimeout(metaSearch, 250); });

// ---------- board: secret classes ----------
// "WORD: MOD, MOD" per line -> [{word, modifiers, starting}]; a leading * marks a starting
// building (brought into the level)
function parseBoard() {
  return $("#board-in").value.split("\n").map(line => {
    const [w, rest = ""] = line.split(":");
    return {word: clean(w), modifiers: rest.split(/[,\s]+/).map(clean).filter(Boolean),
            starting: w.trim().startsWith("*")};
  }).filter(b => b.word);
}
// held, not placed: one word per line, * = starting
function parseHeld() {
  return $("#board-held").value.split(/[\n,]+/).map(t => ({word: clean(t), starting: t.trim().startsWith("*")}))
    .filter(h => h.word);
}
function writeBoard(list) {
  $("#board-in").value = list.map(b => (b.starting ? "*" : "") + b.word +
    (b.modifiers.length ? ": " + b.modifiers.join(", ") : "")).join("\n");
  save();
}
const STAT_NAMES = {max_hp: "max HP", attack_speed: "attack speed", harvest_amount: "harvest amount",
                    harvest_interval: "harvest interval", ...EFFECT_NAMES};
let boardSeq = 0;
async function boardCheck() {
  const out = $("#board-out");
  const buildings = parseBoard();
  if (!buildings.length && !$("#board-held").value.trim()) { out.replaceChildren(el("div", "hint", "Add some buildings first.")); return; }
  const seq = ++boardSeq;
  out.replaceChildren(el("div", "hint", "Checking…"));
  const held = parseHeld();
  const body = {buildings, held, rack: $("#board-suggest").checked ? clean($("#letters").value) : "",
                classist: $("#board-classist").checked, slots: +$("#board-slots").value,
                tower_slots: $("#rule-t1").checked ? 1 : 0, starting_one_mod: $("#rule-start1").checked,
                base1: $$("[data-base1]:checked").map(c => c.dataset.base1),
                unique_mod_len: $("#rule-mlen").checked, mlen: $("#mlen").value,
                restrict: restrictions(), need: clean($("#need").value)};
  let d;
  try {
    const r = await fetch("/api/board/eval", {method: "POST", headers: {"content-type": "application/json"}, body: JSON.stringify(body)});
    d = await r.json();
  } catch { d = null; }
  if (seq !== boardSeq) return;
  if (!d || !d.buildings) { out.replaceChildren(el("div", "hint", d?.detail || "Check failed.")); return; }
  out.replaceChildren();
  const sum = el("div", "board-sum");
  sum.append(el("span", d.fully_modded.have >= d.fully_modded.need ? "ok" : null,
                `Fully modded: ${d.fully_modded.have}/${d.fully_modded.need} buildings with 2 modifiers`),
             " · ",
             el("span", d.triple_class.length ? "ok" : null,
                `Triple-class: ${d.triple_class.length ? d.triple_class.join(", ") : "none yet"}`));
  if (d.triple_class_held?.length) sum.append(" ", el("span", "ok", `(in hand: ${d.triple_class_held.join(", ")} once placed)`));
  out.append(sum);
  const k3 = (d.kind3 || []).filter(k => k.placed + k.held >= 2 || (k.held && k.rack_ok));
  if (k3.length) {
    const kl = el("div", "board-sum");
    kl.append("3 of a kind (needs 3 placed): ");
    k3.slice(0, 5).forEach(k => kl.append(el("span", k.placed >= 3 ? "cls met" : k.rack_ok ? "cls gain" : "cls",
      `${k.word} ${k.placed} placed + ${k.held} in hand` + (k.spell ? ` + spell ${k.spell}${k.rack_ok ? " ✓" : " (rack can't)"}` : ""))));
    out.append(kl);
  }
  const tinit = clean($("#tinit").value), tlen = new Set(($("#tlen").value.match(/\d+/g) || []).map(Number));
  let pi = 0;
  d.buildings.forEach(b => {
    if (b.held && b.kind === "T") {   // the uniqueness rules apply when it gets built
      if (tinit.includes(b.word[0])) b.blocked = `can't place: a tower already starts with ${b.word[0]}`;
      else if (tlen.has(b.word.length)) b.blocked = `can't place: a tower already has ${b.word.length} letters`;
    }
    out.append(buildingCard(b, b.held ? -1 : pi++));
  });
}
function buildingCard(b, i) {
  const card = el("div", "bcard");
  const head = el("div", "bhead");
  head.append(el("b", null, b.word), el("span", "pos k" + (b.kind || "x"), KIND_BADGE[b.kind] || "?"));
  if (b.starting) head.append(el("small", "hint", "starting"));
  if (b.held) head.append(el("small", "hint ok", "in hand"));
  if (b.blocked) head.append(el("small", "hint warn", b.blocked));
  for (const m of b.modifiers || []) head.append(el("span", m.ok ? "bmod" : "bmod bad", m.word + (m.ok ? "" : " ✗")));
  if (b.free_slots != null) head.append(el("small", "hint", ` ${b.free_slots} free slot${b.free_slots === 1 ? "" : "s"}`));
  card.append(head);
  if (b.error) { card.append(el("div", "hint", b.error)); return card; }
  const met = b.classes.filter(c => c.met);
  const metLine = el("div", "bmet");
  metLine.append(met.length ? `Classes (${met.length}): ` : "No classes yet.");
  met.forEach(c => metLine.append(el("span", "cls met", c.label)));
  card.append(metLine);
  const near = b.classes.filter(c => !c.met && c.allowed && c.progress > 0).slice(0, 3);
  if (near.length) {
    const nl = el("div", "bnear");
    nl.append("Closest: ");
    near.forEach(c => {
      const s = el("span", "cls");
      s.append(c.label + " ");
      s.append(el("small", null, c.reqs.map(r => `${STAT_NAMES[r.stat] || r.stat} ${r.have}/${r.need}${r.ok ? "✓" : ""}`).join(", ")));
      nl.append(s);
    });
    card.append(nl);
  }
  if (b.suggestions?.length) {
    const sl = el("div", "bsug");
    sl.append(b.held ? "Once placed: " : "From your rack / hand: ");
    b.suggestions.forEach(s => {
      const btn = el("button", "sug" + (s.new.length ? " gain" : ""));
      const names = s.new.map(id => b.classes.find(c => c.id === id)?.label || id);
      btn.textContent = s.mods.map(m => s.held?.includes(m) ? m + " (held)" : m).join(" + ") + (names.length ? ` → ${names.join(", ")}` : "");
      btn.title = `Classes with this: ${s.met.length}. Click to add to ${b.word}.`;
      if (i < 0) btn.disabled = true;
      btn.onclick = () => {
        const list = parseBoard();
        if (list[i]) { list[i].modifiers.push(...s.mods); writeBoard(list); boardCheck(); }
      };
      sl.append(btn);
    });
    card.append(sl);
  }
  return card;
}
// Level rules as the game words them -> page settings. Returns what was applied, what was only
// noted (affects the letters dealt or the map, not which words to pick) and what wasn't recognised.
// Same level, newer board: only update the rules that depend on what's built
function refreshBuiltRules(rules, board) {
  const towers = (board.towers || []).map(b => clean(b.word)).filter(Boolean);
  const modWords = [...(board.towers || []), ...(board.harvesters || [])].flatMap(b => (b.modifiers || []).map(clean)).filter(Boolean);
  const lens = ws => [...new Set(ws.map(w => w.length))].sort((a, b) => a - b).join(",");
  for (const raw of rules) {
    const r = String(raw);
    if (/start with different letters/i.test(r)) $("#tinit").value = [...new Set(towers.map(w => w[0]))].join("");
    else if (/new tower needs a unique word length/i.test(r)) $("#tlen").value = lens(towers);
    else if (/new modifier needs a unique word length/i.test(r)) $("#mlen").value = lens(modWords);
  }
  save();
  return {applied: [], noted: [], unknown: [], same: true};
}
function applyLevelRules(rules, board) {
  const res = {applied: [], noted: [], unknown: []};
  if (!rules.length) return res;   // nothing read: leave the current settings alone
  // a new level: clear the old level's rules first
  $$("[data-restrict]").forEach(c => c.checked = false);
  $("#minpt").value = ""; $("#sumpts").value = ""; $("#need").value = "";
  $$("#tinit, #tlen, #mlen").forEach(i => i.value = "");
  $("#rule-t1").checked = false; $("#rule-start1").checked = false; $("#rule-mlen").checked = false;
  $$("[data-base1]").forEach(c => c.checked = false);
  $("#min_len").value = 3;
  const towers = (board.towers || []).map(b => clean(b.word)).filter(Boolean);
  const modWords = [...(board.towers || []), ...(board.harvesters || [])].flatMap(b => (b.modifiers || []).map(clean)).filter(Boolean);
  const lens = ws => [...new Set(ws.map(w => w.length))].sort((a, b) => a - b).join(",");
  const tick = k => { const c = $(`[data-restrict="${k}"]`); if (c) c.checked = true; };
  const NOTED = [/drawn tiles become/i, /never receive/i, /only one vowel is offered/i, /rack never holds/i,
                 /never drawn again/i, /building limit/i, /more towers than harvesters/i, /enem/i,
                 /of your towers can hold modifiers/i, /every word you make rerolls/i, /rack rerolls also reroll/i,
                 /reroll prices/i, /starting rack is \d+ slots smaller/i, /upgrades/i];
  for (const raw of rules) {
    const r = String(raw).trim();
    let m;
    if ((m = r.match(/only words (\d+)\+ letters/i))) $("#min_len").value = Math.max(3, +m[1]);
    else if ((m = r.match(/total (\d+)\+ letter points/i))) $("#sumpts").value = +m[1];
    else if ((m = r.match(/need a letter worth (\d+)\+ points/i))) {
      const opt = [...$("#minpt").options].map(o => +o.value).filter(v => v >= +m[1]).sort((a, b) => a - b)[0];
      $("#minpt").value = opt ? String(opt) : "10";
    }
    else if (/two letters worth 2\+/i.test(r)) tick("pts2x2");
    else if (/same letter twice/i.test(r)) tick("twice");
    else if (/cannot repeat a letter/i.test(r)) tick("norepeat");
    else if (/start with a vowel/i.test(r)) tick("startvowel");
    else if (/start with a consonant/i.test(r)) tick("startcons");
    else if (/end with a vowel/i.test(r)) tick("endvowel");
    else if (/end with a consonant/i.test(r)) tick("endcons");
    else if ((m = r.match(/include the letter '?([a-z])'?/i))) $("#need").value = m[1].toUpperCase();
    else if (/^towers can hold only 1 modifier/i.test(r)) $("#rule-t1").checked = true;
    else if (/^starting towers can only hold one mod/i.test(r)) $("#rule-start1").checked = true;
    else if ((m = r.match(/1 base (damage|range|hp)/i))) { const c = $(`[data-base1="${m[1].toLowerCase()}"]`); if (c) c.checked = true; }
    else if (/start with different letters/i.test(r)) $("#tinit").value = [...new Set(towers.map(w => w[0]))].join("");
    else if (/new tower needs a unique word length/i.test(r)) $("#tlen").value = lens(towers);
    else if (/new modifier needs a unique word length/i.test(r)) { $("#mlen").value = lens(modWords); $("#rule-mlen").checked = true; }
    else { (NOTED.some(x => x.test(r)) ? res.noted : res.unknown).push(r); continue; }
    res.applied.push(r);
  }
  save();
  return res;
}
// Live: check for a new board every few seconds and load it when it arrives
const WAND_EVERY = 3000;
let wandTimer = null, wandSeen = localStorage.getItem("babble-seen") || "";
function wandStatus(d, fresh) {
  const s = $("#wand-status");
  if (!d || !d.received_at) { s.textContent = "No board from Magic Wand yet."; return; }
  const t = new Date(d.received_at);
  const when = isNaN(t) ? d.received_at : t.toLocaleTimeString();
  const res = d.resources || {};
  const stock = ["wood", "ore", "crystal"].filter(k => res[k] != null).map(k => `${res[k]} ${k}`).join(", ");
  s.textContent = `${d.level ? `Level ${d.level} · ` : ""}` +
    (d.wave ? `wave ${d.wave}${d.wave_total ? "/" + d.wave_total : ""}${d.phase ? ` (${d.phase})` : ""} · ` : "") +
    (stock ? `${stock} · ` : "") + `board from ${when}` +
    (d.received_at !== wandSeen ? " · new, not loaded" : "");
  s.classList.toggle("fresh", !!fresh);
  if (fresh) setTimeout(() => s.classList.remove("fresh"), 4000);
}
async function wandPoll() {
  clearTimeout(wandTimer);
  let d = null;
  try { d = await (await fetch("/api/board", {cache: "no-store"})).json(); } catch { /* server busy or restarting */ }
  if (d && d.received_at && d.received_at !== wandSeen && $("#wand-live").checked) await boardLoad(d);
  else {
    wandStatus(d, false);
    if (d?.received_at && d.received_at !== mpSeen && syncMystery(d) && clean($("#letters").value)) go();
  }
  // the meta word plan only reads the server's board, so it follows every upload, Live or not
  if (d?.received_at && d.received_at !== mpSeen) { mpSeen = d.received_at; mpGo(); }
  wandTimer = setTimeout(wandPoll, WAND_EVERY);
}
$("#wand-live").addEventListener("change", e => {
  localStorage.setItem("babble-live", e.target.checked ? "1" : "0");
  wandPoll();
});
// an open mystery-word quest (the major one if several); a new definition clears the old guess.
// Follows every upload, Live or not (it only shows the definition and the auto-solve box)
function syncMystery(d) {
  const myst = (d.mystery || []).find(m => m.major) || (d.mystery || [])[0] || null;
  const was = JSON.stringify(mystery);
  if (myst?.definition !== mystery?.definition) { $("#mystery-guess").value = ""; $("#mystery-list").replaceChildren(); }
  if (!myst) $("#mystery-auto").checked = false;
  mystery = myst ? {definition: myst.definition || "", length: +myst.length || 0, answer: myst.answer || ""} : null;
  renderMystery(); syncQuestSort(); save();
  return JSON.stringify(mystery) !== was;
}
async function boardLoad(given) {
  let d = given instanceof Event ? null : given;
  if (!d) try { d = await (await fetch("/api/board", {cache: "no-store"})).json(); } catch { d = null; }
  if (d?.received_at) { wandSeen = d.received_at; localStorage.setItem("babble-seen", wandSeen); }
  wandStatus(d, true);
  if (!d || !(d.towers || d.harvesters)) { $("#board-out").replaceChildren(el("div", "hint", "Magic Wand hasn't sent a board yet.")); return; }
  writeBoard([...(d.towers || []), ...(d.harvesters || [])].map(b => ({word: clean(b.word), modifiers: (b.modifiers || []).map(clean).filter(Boolean), starting: !!b.starting})));
  $("#board-held").value = (d.inventory || []).map(h => (h.starting ? "*" : "") + clean(h.word)).filter(t => clean(t)).join("\n");
  if (d.rack) { $("#letters").value = clean(d.rack); renderRack(); save(); }
  // rack rules and relics for "Best use"
  $("#plan-staged").value = clean(d.staged || "");
  rackRules = {round_vowel: clean(d.round_vowel || "").slice(0, 1), banned: "", no_dupes: false,
               reroll_cost: +d.reroll_cost || 0, rack_size: +d.rack_capacity || 0};
  rackOre = d.resources && d.resources.ore != null ? +d.resources.ore : null;
  $("#plan-forced").checked = false;
  for (const raw of d.restrictions || []) {
    const r = String(raw);
    if (/every word you make rerolls the rest/i.test(r)) $("#plan-forced").checked = true;
    else if (/never holds two/i.test(r)) rackRules.no_dupes = true;
    else if (/never (receive|draw|get|offer)/i.test(r) && !/used \d+ times/i.test(r))
      rackRules.banned += (r.match(/\b[A-Z]\b/g) || []).join("");
  }
  if (Array.isArray(d.relics)) {
    const relics = d.relics.map(x => String(x).toLowerCase());
    $("#plan-minted").checked = relics.includes("minted");
    $("#plan-clever").checked = relics.includes("clever");
    if (d.clever_left != null) $("#plan-clever-left").value = String(Math.max(0, Math.min(2, +d.clever_left)));
    $("#board-classist").checked = relics.includes("classist");
  }
  // the level's rules: applied when they change (a new level), so later uploads in the same
  // level don't undo settings changed by hand; the "already built" lists follow the board
  const rulesKey = JSON.stringify([d.level || "", d.restrictions || []]);
  const sameLevel = rulesKey === localStorage.getItem("babble-rules");
  const rules = sameLevel ? refreshBuiltRules(d.restrictions || [], d) : applyLevelRules(d.restrictions || [], d);
  localStorage.setItem("babble-rules", rulesKey);
  syncMystery(d);
  await boardCheck();
  const out = $("#board-out");
  const notes = [];
  if (rules.unknown.length) notes.push(el("div", "hint warn", `Not recognised, set by hand if it matters: ${rules.unknown.join(" · ")}`));
  if (rules.noted.length) notes.push(el("div", "hint", `Noted (doesn't change which words to pick): ${rules.noted.join(" · ")}`));
  if (rules.applied.length) notes.push(el("div", "hint ok", `Level rules applied: ${rules.applied.join(" · ")}`));
  const qs = [d.quest, ...(d.quests || [])].filter(Boolean);
  notes.push(el("div", "hint", `From Magic Wand${d.level ? ` (level ${d.level})` : ""}, ${d.received_at || ""}${qs.length ? ` · quests: ${[...new Set(qs)].join(" · ")}` : ""}` +
    (d.rack ? "" : " · rack empty (mid-wave), so your letters were kept")));
  out.prepend(...notes.reverse());
  mpGo();
  if (clean($("#letters").value)) {   // re-run the searches with the level's rules
    go();
    if (!$("#plan-box").classList.contains("hidden")) planGo();
  }
}
// ---------- best use of letters ----------
let planSeq = 0;
async function planGo() {
  const letters = clean($("#letters").value);
  const box = $("#plan-box"), out = $("#plan-out");
  box.classList.remove("hidden");
  if (!letters) { out.replaceChildren(el("div", "hint", "Enter your letters first.")); return; }
  const seq = ++planSeq;
  out.replaceChildren(el("div", "hint", "Working it out…"));
  const body = {letters, ...filterParams(), time_limit: +$("#time_limit").value,
                staged: clean($("#plan-staged").value), minted: $("#plan-minted").checked,
                forced: $("#plan-forced").checked, ...rackRules,
                can_reroll: rackOre == null || rackRules.reroll_cost <= rackOre,
                rank: $("#plan-rank").value, meta_need: mpNeed(), board_quests: !$("#wand").classList.contains("hidden"),
                mystery_guess: clean($("#mystery-guess").value), mystery_def: mystery?.definition || "",
                mystery_auto: $("#mystery-auto").checked, build_bonus: +$("#plan-bonus").value || 0,
                clever: $("#plan-clever").checked, clever_left: +$("#plan-clever-left").value};
  let d;
  try {
    const r = await fetch("/api/plan", {method: "POST", headers: {"content-type": "application/json"}, body: JSON.stringify(body)});
    d = await r.json();
  } catch { d = null; }
  if (seq !== planSeq) return;
  if (!d || !d.plans) { out.replaceChildren(el("div", "hint", d?.detail || "Couldn't work it out.")); return; }
  out.replaceChildren();
  if (!d.plans.length) { out.append(el("div", "hint", "No playable words with these letters and filters.")); return; }
  const q = (d.quests || []).length > 0;
  const names = (d.quests_used || []).length ? d.quests_used : q ? [questLabel()] : [];
  if (body.rank === "meta") {
    const p = mpData?.plans?.[mpSel];
    out.append(el("div", body.meta_need ? "hint ok" : "hint warn", !p ? "No meta word plan yet (it needs Magic Wand's map), so this ranks by quests."
      : body.meta_need ? `Meta plan ${p.word}: buildings starting with ${[...body.meta_need].join(", ")} come first (★). Pick another plan in the Meta word panel to change it.`
      : `Meta plan ${p.word} needs nothing more from your rack: place it from inventory.`));
  }
  if (q) {   // each quest on its line, with a tip when the best play isn't obvious
    const tips = d.quest_tips || [];
    const box = el("div", "hint ok quest-aim", "★ Aiming at:");
    names.forEach((n, i) => {
      if (n.startsWith("init:")) return;
      const row = el("div", "quest-line", n);
      if (tips[i]) row.append(el("div", "quest-tip", tips[i]));
      box.append(row);
    });
    out.append(box);
  }
  const room = d.build_room;
  if (room) {   // the building limit: no room = no tower or harvester words
    const lim = room.sent ? `limit ${room.limit}` : `limit ${room.limit} incl. +${+$("#plan-bonus").value || 0} bonus`;
    const held = room.held ? ` + ${room.held} held to place` : "";
    out.append(el("div", room.left ? "hint" : "hint warn", room.left
      ? `Buildings: ${room.placed} placed${held} of ${lim}: room for ${room.left} more. Plans with more tower/harvester words than that come last.`
      : `Buildings: ${room.placed} placed${held} of ${lim}: no room, so tower and harvester words are left out (they'd only sit in inventory). Delete one in prep to free a slot.`));
  }
  if (body.clever && !body.forced) out.append(el("div", body.clever_left ? "hint ok" : "hint", body.clever_left
    ? `Clever relic: ${body.clever_left} free refill${body.clever_left > 1 ? "s" : ""} left this wave, so plans that clear the rack come first. Their "after" is what the new rack is worth.`
    : "Clever relic: no free refills left this wave (set it back to 2 at the next wave)."));
  if ((d.quests_unknown || []).length) out.append(el("div", "hint warn", "Not aimed at (not recognised): " + d.quests_unknown.join(" · ")));
  out.append(el("div", "hint", "Value = letter points × length (the unit's stat budget). " +
    "\"After\" is the average from one free reroll of the tiles left, played as well as a quick search can." +
    (q ? (body.rank === "points" ? " Ranked by points; ★ marks quest words."
                                 : " Plans with more quest progress come first (the major quest counts double).") : "") +
    (body.can_reroll ? (rackRules.reroll_cost ? ` Note: your next reroll costs ${rackRules.reroll_cost} ore.` : "")
      : ` You can't afford a reroll (${rackRules.reroll_cost} ore, you have ${rackOre}), so no plan rerolls.`)));
  d.plans.forEach((p, i) => {
    const row = el("div", "plan-row" + (i === 0 ? " top" : ""));
    const qw = new Set(p.quest_words || []);
    const hits = w => (p.quest_hits?.[w] || []).length ? ` (${p.quest_hits[w].join(", ")})` : "";
    row.append(el("span", "pw", p.words.length ? "Play " + p.words.map(w => qw.has(w) ? w + "★" + hits(w) : w).join(" + ") : "Play nothing"),
               el("small", null, p.words.length ? `(${p.now}${q && p.q ? `, quest ${p.q}` : ""})` : ""));
    if (p.over_limit) row.append(el("span", "warn", `· ${p.over_limit} building${p.over_limit > 1 ? "s" : ""} over the limit`));
    if (p.keep) row.append(el("span", null, `· keep ${p.keep} (stage it before rerolling)`));
    row.append(el("span", null, p.reroll ? `· reroll ${p.reroll} → ~${p.after}` : p.left ? "· keep the rest" : p.refill ? `· rack clear! free refill → ~${p.after}` : "· rack clear!"),
               el("b", null, `= ${p.total}`));
    if (p.reroll) row.append(el("small", "hint", `rack clear after: ${Math.round(p.clear * 100)}%`));
    if (p.words.length) {
      const b = el("button", "link", "pin these");
      b.title = "Pin these words in the Solve tab";
      b.onclick = () => { $("#must_words").value = p.words.join(" "); save(); setTab("solve"); solve(); };
      row.append(b);
    }
    out.append(row);
  });
}
// ---------- meta word plan from Magic Wand's map ----------
let mpData = null, mpSel = 0, mpSeq = 0, mpSeen = "", mpCross = 0;
const MP_COLORS = {placed: "#8b92a5", held: "#7ee787", rack: "#e3b341", later: "#6cb6ff"};
async function mpGo() {
  if ($("#wand").classList.contains("hidden")) return;
  const seq = ++mpSeq;
  let d;
  try { d = await (await fetch("/api/metaplan?max_new=" + $("#mp-max").value + ($("#mp-prio").value === "held" ? "&held_first=true" : "") + ($("#mp-del").value ? "&deletions=true" : "") + ($("#mp-del").value === "all" ? "&meta_too=true" : ""), {cache: "no-store"})).json(); } catch { d = null; }
  if (seq !== mpSeq) return;
  const box = $("#mp-box");
  box.classList.toggle("hidden", !d?.grid);
  if (!d?.grid) { mpData = null; return; }
  const same = mpData?.plans?.[mpSel] && d.plans[mpSel]?.word === mpData.plans[mpSel].word;
  mpData = d;
  if (!same) mpSel = 0;
  mpRender();
  sendPrefs();   // Magic Wand's advice follows the plan's letters
}
// first letters the chosen meta word plan still needs built (not placed, not in inventory)
function mpNeed() {
  const p = mpData?.plans?.[mpSel];
  return p ? p.cells.filter(c => c.have === "rack" || c.have === "later").map(c => c.c).join("") : "";
}
function mpChosen() {   // a different plan chosen: Best use (complete meta plan) and Magic Wand follow it
  sendPrefs();
  if ($("#plan-rank").value === "meta" && !$("#plan-box").classList.contains("hidden")) planGo();
}
function mpPlace(p) {   // where each letter comes from, in the order to place them
  const order = {held: 0, rack: 1, later: 2};
  return p.cells.filter(c => c.have !== "placed").sort((a, b) => order[a.have] - order[b.have]);
}
function mpRender() {
  const d = mpData, out = $("#mp-out");
  out.replaceChildren();
  if (d.active.length) out.append(el("div", "hint ok", "Meta words now: " +
    d.active.map(a => `${a.word} (${a.dir}, ~${a.gain})`).join(" · ")));
  if (!d.plans.length) out.append(el("div", "hint", "No line on the map can make a meta word with that many new buildings."));
  if (d.deletions) {   // buildings worth deleting (prep only; modifiers come back)
    const box = el("div", "mp-next mp-del", $("#mp-del").value ? "Delete (in prep): "
      : "Delete (in prep) to make room for what you hold: ");
    if (!d.deletions.length) box.append("nothing stands out as weak" + (d.nodes_sent ? "" : " (harvester reach not checked)") + ".");
    if ($("#mp-del").value !== "all") box.append(el("div", "hint", "Buildings in a meta word are left out unless you hold a tower or harvester with the same letter and at least its strength to swap in (choose \"meta words too\" to see them)."));
    d.deletions.forEach((r, k) => {
      const back = [r.mods.length ? `${r.mods.join(", ")} back to inventory` : "",
                    r.letters_back ? `${r.letters_back} random letters of ${r.word} (frugal)` : ""].filter(Boolean).join("; ");
      const line = el("div", "mp-del-row", `${r.word} at ${r.x},${r.y}${r.starting ? " (starting)" : ""}: ${r.why}` +
        (back ? ` · gives back ${back}` : "") + (r.breaks.length ? ` · breaks meta word ${r.breaks.join(", ")}` : "") +
        ((r.quest || []).length ? ` · sets back a quest: ${r.quest.join("; ")}` : ""));
      if (r.breaks.length || (r.quest || []).length) line.classList.add("warn");
      box.append(line);
    });
    const gaps = [d.nodes_sent ? "" : "harvesters' resource reach (Magic Wand doesn't send resource nodes yet)",
                  d.dmg_sent ? "" : "damage dealt (so weakness is judged by stat budget with modifiers)"].filter(Boolean);
    if (gaps.length) box.append(el("div", "hint", "Not checked: " + gaps.join("; ") + "."));
    out.append(box);
  }
  const room = d.build_room;
  if (room && room.placed >= room.limit)
    out.append(el("div", "hint warn", `At the building limit (${room.placed} of ${room.limit}): nothing new can be placed until you delete a building in prep (its modifiers come back).`));
  if (d.held.length) {   // where each held tower or harvester can go (always shown)
    const room = d.build_room, free = room ? room.limit - room.placed : Infinity;
    const box = el("div", "mp-next mp-inv", "Place from inventory: ");
    if (free < d.held.length) box.append(el("div", "warn", free <= 0
      ? `No free building slot (${room.placed} of ${room.limit}): delete a building in prep first (suggestions below), then place.`
      : `Only ${free} free building slot${free > 1 ? "s" : ""} for ${d.held.length} held: place the best, or delete a building first (suggestions below).`));
    const letters = [...new Set(d.held.map(h => h[0].toUpperCase()))];
    letters.forEach((c, n) => {
      if (n) box.append(" · ");
      const names = d.held.filter(h => h[0].toUpperCase() === c).map(h => h.toUpperCase()).join(", ");
      box.append(el("b", null, `${names}: `));
      const opts = d.plans.map((p, i) => [p, i]).filter(([p]) => p.for_held && (p.held_used || []).includes(c));
      if (!opts.length) { box.append(el("span", "warn", "no line found (try more new buildings)")); return; }
      opts.forEach(([p, i], k) => {
        const cell = p.cells.find(q => q.have === "held" && q.c === c);
        const s = el("span", "mp-cross" + (i === mpSel ? " sel" : ""),
          `${p.word} at ${cell.x},${cell.y} (${p.new - p.held_used.length ? p.new - p.held_used.length + " more to build" : "complete"})`);
        s.title = "Show this plan on the map";
        s.onclick = () => { const moved = mpSel !== i; mpCross = 0; mpSel = i; mpRender(); if (moved) mpChosen(); };
        if (k) box.append(", ");
        box.append(s);
      });
    });
    out.append(box);
  }
  const held = [...d.held];
  d.plans.forEach((p, i) => {
    const b = el("button", "mp-row" + (i === mpSel ? " sel" : ""));
    const w = el("span", "w");
    p.cells.forEach(c => w.append(el("span", c.have, c.c)));
    if (p.quest) w.append(el("span", "rack", "★"));
    const at = p.cells[0];
    b.append(w, el("small", null, ` ${p.dir === "row" ? "row" : "column"}${p.fresh ? " on open ground" : ` from ${at.x},${at.y}`}` +
      ` · gain ~${p.gain} · ${p.new} new` + ((p.held_used || []).length ? ` · places ${p.held_used.join("")} from inventory` : "") + (p.replaces.length ? ` · replaces ${p.replaces.join(", ")}` : "") +
      (p.breaks.length ? ` · breaks ${p.breaks.join(", ")}` : "")));
    if (i === mpSel) {
      const pool = [...held];
      const take = c => { const k = pool.findIndex(h => h[0].toUpperCase() === c); return k < 0 ? c : pool.splice(k, 1)[0].toUpperCase(); };
      const steps = mpPlace(p).map(c => {
        const from = c.have === "held" ? `${take(c.c)} from inventory`
          : c.have === "rack" ? `${c.word} (spell it now)` : `a building starting with ${c.c}, later`;
        return `${c.c} at ${c.x},${c.y}: ${from}`;
      });
      b.append(el("div", "mp-next", "Place: " + steps.join(" · ")));
      if ((p.cross || []).length) {
        const cr = el("div", "mp-next", "Later, a second meta word across it: ");
        p.cross.forEach((x, k) => {
          const shared = x.cells.find(c => p.cells.some(q => q.x === c.x && q.y === c.y));
          const s = el("span", "mp-cross" + (k === mpCross ? " sel" : ""),
            `${x.word} (${x.dir === "row" ? "row" : "column"} through ${shared ? shared.c : "?"}, ~${x.gain}, ${x.new} more)`);
          s.title = "Show it on the map";
          s.onclick = e => { e.stopPropagation(); mpCross = k; mpRender(); };
          if (k) cr.append(" · ");
          cr.append(s);
        });
        b.append(cr);
      }
    }
    b.onclick = () => { const moved = mpSel !== i; if (moved) mpCross = 0; mpSel = i; mpRender(); if (moved) mpChosen(); };
    out.append(b);
  });
  out.append(el("div", "hint", "Gray: placed · green: in inventory · gold: your rack can spell it now · blue: build later. " +
    "Buildings lock when a wave starts, so put each one on its planned cell. Gain ≈ half the word's stat budget for each building in the line. " +
    "Doesn't weigh how well a cell defends: check the spot is useful for that building."));
  mpDraw();
}
function mpDraw() {
  const d = mpData, cv = $("#mp-map"), g = d.grid;
  const p = d.plans[mpSel];
  // zoom to the buildings and the chosen plan, with a margin
  const x2 = p?.cross?.[mpCross];
  const pts = [...d.buildings, ...(p ? p.cells : []), ...(x2 ? x2.cells : [])];
  let x0 = 0, x1 = g.w, y0 = 0, y1 = g.h;   // y up
  if (pts.length) {
    x0 = Math.max(0, Math.min(...pts.map(q => q.x)) - 6); x1 = Math.min(g.w, Math.max(...pts.map(q => q.x)) + 8);
    y0 = Math.max(0, Math.min(...pts.map(q => q.y)) - 6); y1 = Math.min(g.h, Math.max(...pts.map(q => q.y)) + 8);
    const minW = 30;   // not too zoomed in
    if (x1 - x0 < minW) { const c = (x0 + x1) / 2; x0 = Math.max(0, Math.floor(c - minW / 2)); x1 = Math.min(g.w, x0 + minW); }
  }
  const px = Math.max(4, Math.min(20, Math.floor(440 / (x1 - x0))));
  cv.width = (x1 - x0) * px; cv.height = (y1 - y0) * px;
  const ctx = cv.getContext("2d");
  const fill = {".": "#2a2f3b", "~": "#1f3a5a", "#": "#0d0f13"};
  const cx = x => (x - x0) * px, cy = y => (y1 - 1 - y) * px;   // cell (x, y) -> canvas top-left
  for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) {
    ctx.fillStyle = fill[g.cells[g.h - 1 - y]?.[x]] || "#3a3030"; ctx.fillRect(cx(x), cy(y), px, px);
  }
  const box = (x, y) => [cx(x), cy(y + 1), 2 * px, 2 * px];   // anchor = bottom-left, y up
  const letter = (c, x, y, color) => {
    ctx.fillStyle = color; ctx.font = `bold ${Math.floor(px * 1.3)}px system-ui`; ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.fillText(c, cx(x) + px, cy(y + 1) + px);
  };
  d.buildings.forEach(b => {
    ctx.fillStyle = b.locked ? "#4a5068" : "#5d6684"; ctx.fillRect(...box(b.x, b.y));
    letter(b.c, b.x, b.y, "#e6e8ee");
  });
  (d.deletions || []).forEach(r => {   // suggested deletions: red outline
    const [bx, by, bw, bh] = box(r.x, r.y);
    ctx.lineWidth = Math.max(2, px / 4); ctx.strokeStyle = "#f85149"; ctx.strokeRect(bx + 1, by + 1, bw - 2, bh - 2);
  });
  if (!p) return;
  ctx.lineWidth = Math.max(1, px / 5);
  p.cells.forEach(c => {
    const [bx, by, bw, bh] = box(c.x, c.y);
    ctx.strokeStyle = MP_COLORS[c.have]; ctx.strokeRect(bx + 1, by + 1, bw - 2, bh - 2);
    if (c.have !== "placed") letter(c.c, c.x, c.y, MP_COLORS[c.have]);
  });
  if (!x2) return;   // the later crossing word, dashed
  ctx.setLineDash([px / 2, px / 3]);
  x2.cells.forEach(c => {
    if (p.cells.some(q => q.x === c.x && q.y === c.y)) return;   // the shared building
    const [bx, by, bw, bh] = box(c.x, c.y);
    ctx.strokeStyle = MP_COLORS[c.have] || "#8b92a5"; ctx.strokeRect(bx + 1, by + 1, bw - 2, bh - 2);
    if (c.have !== "placed") letter(c.c, c.x, c.y, MP_COLORS[c.have]);
  });
  ctx.setLineDash([]);
}
$("#mp-go").onclick = mpGo;
$("#mp-max").addEventListener("change", () => { save(); mpGo(); });
$("#mp-prio").addEventListener("change", () => { save(); mpGo(); });
$("#mp-del").addEventListener("change", () => { save(); mpGo(); });

$("#plan-go").onclick = planGo;
$("#plan-close").onclick = () => $("#plan-box").classList.add("hidden");
$$("#plan-minted, #plan-forced, #plan-clever").forEach(c => c.addEventListener("change", () => { sendPrefs(); planGo(); }));
$("#plan-clever-left").addEventListener("change", () => { save(); sendPrefs(); planGo(); });
$("#plan-rank").addEventListener("change", () => { save(); planGo(); });
$("#plan-bonus").addEventListener("change", () => { save(); sendPrefs(); planGo(); });
$("#board-go").onclick = boardCheck;
$("#board-load").onclick = boardLoad;
$("#board-in").addEventListener("input", save);
$("#board-held").addEventListener("input", save);
$("#board-slots").addEventListener("change", () => { save(); boardCheck(); });
$$("#board-classist, #rule-t1, #rule-start1, #rule-mlen, [data-base1]").forEach(c => c.addEventListener("change", boardCheck));
$("#meta-min").addEventListener("change", metaSearch);
