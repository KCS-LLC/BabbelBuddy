# Babble Helper

A self-hosted word finder and multi-word solver for **Towers of Babble**. Enter all your letter tiles and it finds the set of words that leaves the fewest letters unused. It can also aim for quest words, units (towers and harvesters) or modifiers, or words that start with a given letter.

**Best with the game's own word list:** copy `units.json` from your game install into the `game/` folder ([how](game/README.md)). Then the helper only suggests words the game accepts, and knows exactly which words are towers, harvesters or modifiers.

<img src="app/static/apple-touch-icon.png" width="64" alt="icon">

> Fan-made tool. Not affiliated with or endorsed by the developers of Towers of Babble.

## Features

- **Solver.** Finds combinations of words that use up your whole rack, or leave as few letters as possible. It handles long racks (tested up to 60+ letters), and the search is time-boxed (1.5 to 12 s).
  - Sort by fewest words, most words, best word (highest-scoring single word), longest word, starting vowels (most words that start with A, E, I, O or U), or **starts with** up to 6 letters (combos with a different word starting with each letter come first: all letters, then fewer, then by those words' points). Handy for finishing a word on the board: type the letters you still need. With a type set to ★ (e.g. towers), only those words count.
  - **Allow leftovers** ranks combos by the chosen sort first, even if that leaves letters unused. When it's off, fewest leftovers always comes first (except for "starts with").
  - **Pinned words** go into every combo. **Must-use letters** can't be left over.
  - **Near-misses** shows combos with 1 to 3 more letters left over than the best.
- **Word finder.** Lists every single word your letters can make, with starts/contains/ends filters.
- **Word types.** With the game's list, each type (tower, harvester, action modifier, quality modifier) can be **allowed**, **preferred** (combos with the most of it come first, and other types still fill in) or **excluded**. Presets: only towers, only harvesters, only modifiers, no harvesters. For example, prefer harvesters early in a run, then exclude them later. Modifiers buff your units without adding one that may reroute enemies. Without it, the Scrabble lists fall back to grammar tags (Scrabble lists plus WordNet), which only roughly match the game.
- **Harvester kind.** With the game's list, limit harvesters to those that gather wood, ore or crystal, gather 2+ resources, or have the multi-harvest or harvest aura special. Every ticked item must hold; towers and modifiers are unaffected.
- **Modifier effects.** With the game's list, tick the effects you want a modifier to add to a tower (multi-harvest, healing aura, damage, slow, crit and so on, read from `units.json`). Modifiers with a ticked effect get ★ and combos with the most of them come first.
- **Quests.** Palindrome, 3+ or 4+ of one letter, Y is the only vowel, double pair, book end, vowel heavy, cursed word (needs the game's `cursed_words.txt` in `game/`), and 3 of a kind (the same tower or harvester three times). Quest words (★) and combos containing them sort to the top.
- **Board panel** (game's list). List your buildings and their modifiers to see each one's **secret classes**, the closest ones and what they're missing, progress on **fully modded** (4 buildings with 2 modifiers) and **triple-class**, and modifiers your rack can spell that would complete a class. Totals use the game's formulas but leave out talents, mastery, relics (except classist) and meta-word bonuses, so the game may show a class the panel calls close.
- **Best use of letters.** Suggests which words to play now, which high-point tiles to keep (stage) and how many to reroll, assuming one free reroll of what's left. Words are valued by letter points × length (the unit's stat budget), and the reroll by simulating the game's tile draws (vowel balancing, letter weights). Quest words rank first, or switch to most points, or to **complete meta plan** (towers and harvesters starting with the letters the chosen meta word plan still needs come first); with Magic Wand it aims at the level's own quests (the major quest counts double, a "make 10 words" quest counts every word, and "control 3 copies of the exact same tower or harvester" aims at more copies of a building you already have, and "control N buildings that each hold 2 modifiers" aims at as many modifier words as the closest buildings still need). Under "Aiming at", quests whose best play isn't obvious get a tip: which buildings take the modifiers, which copy to spell (or which letters to stage when the rack is missing one), or that the rack lacks a needed letter. With Magic Wand it follows the building limit (the level's limit, or 30, plus a talent bonus such as EXPANSIVE that you enter as "limit bonus", against placed towers and harvesters): with no room left it suggests no tower or harvester words (except ones a quest counts just for spelling, such as "make the word KEYBOARD", which can wait in inventory), and plans with more of them than there is room for come last. Staged tiles (the active word) count as letters to play, so a staged quest word shows up; staged tiles no word uses stay kept through the reroll. With the **clever relic** (the first 2 rack clears each wave refill the rack for free), plans that use every tile come first while refills are left, found with the multi-word solver so big racks get full clears too, and valued with what the free new rack is worth; set "refills left" by hand (Magic Wand's count is used if it sends one). Options: minted relic, clever relic, "every word rerolls the rest", staged tiles; with Magic Wand, the wave's vowel and banned letters too.
- **Meta word helper.** Type the initials of the buildings already in a line (`?` for a gap) to list 8+ letter words that fit, and jump to combos starting with the letters still needed.
- **Meta word plan** (with Magic Wand, which sends the map and building positions). Lists the meta words on the board now and the best lines to build: a word, the cell for each missing letter, and where each letter can come from (inventory, a building your rack can spell now, or later). It favours common first letters, puts a cap on new buildings (default 6, a few waves' worth), and warns when a plan would break another meta word. **Suggest building deletion** lists buildings worth deleting in prep (red on the map): harvesters with no resource node in reach first (once Magic Wand sends nodes), then the weakest buildings (damage dealt if sent, else stat budget with modifiers, against your non-starting buildings), with what comes back (modifiers; letters with the frugal relic) and any open quest it would set back. Buildings in a meta word are left out, unless you hold a tower or harvester with the same letter and at least its stat budget to swap in on the same cell; "meta words too" lists them anyway, with a warning. The list also shows on its own when a held building has no free slot. A **Place from inventory** line always shows, for each tower or harvester you hold, the easiest lines that place it (even a short word next to your buildings), so none sits unused; **use inventory first** also lists those plans first. Buildings lock when a wave starts, so place each one on its planned cell. It doesn't weigh how well a cell defends.
- **Level restrictions.** For levels that limit which words you can play: every word must use the same letter twice, must contain a letter worth at least X points (2, 3, 4, 5, 8 or 10), must end with a consonant (Y counts as a consonant), must end with a vowel (A, E, I, O, U), must start with a vowel or consonant, can't repeat a letter, need two letters worth 2+, must total N+ letter points, or must contain a given letter (type it in "every word has"). With the game's list there are also rules about what's already built: tower initials used, tower lengths used, modifier lengths used. Words that break a ticked rule are hidden.
- **Dictionaries.** The game's own list (default when `game/units.json` is present), NWL2023 (default otherwise), TWL2016, Collins CSW21, OSPD5, ENABLE, Words With Friends. A **word check** shows which lists contain a word.
- **Blocklist.** "Game rejects this" hides a word from all results, and the list persists across restarts. With the game's `blacklist.txt` in `game/`, words the game refuses are hidden automatically.
- Clicking any word shows its definition, score and anagrams, plus its game type and stats (damage, range, buffs, cost) with the game's list. Words are 3 to 15 letters, as in the game.

## Run it

You need Docker with the Compose plugin.

```sh
git clone https://github.com/KCS-LLC/BabbelBuddy.git
cd BabbelBuddy
docker compose up -d --build
```

Then open <http://localhost:8090>. The first build takes a minute or two: it downloads the word lists and tags them.

Then copy the game's `units.json` into `game/` and run `docker compose restart` ([details](game/README.md)).

To change the port, edit `ports` in `compose.yaml`. To change the default dictionary, set `DEFAULT_DICT` there (`game`, `nwl2023`, `twl2016`, `csw21`, `ospd5`, `enable`, `wwf`).

Blocked words are stored in `state/blocked.txt`.

### Windows

1. Install [Docker Desktop](https://www.docker.com/products/docker-desktop/) and start it. Wait until it says the engine is running.
2. Get the code. Either:
   - **With git:** run the three commands above in PowerShell, or
   - **Without git:** on this page click **Code → Download ZIP**, extract it, then in PowerShell:
     ```powershell
     cd $HOME\Downloads\BabbelBuddy-main
     docker compose up -d --build
     ```
3. Copy `units.json` from `C:\Program Files (x86)\Steam\steamapps\common\Towers of Babble\TowersOfBabble_Data\StreamingAssets` into the `game` folder, then run `docker compose restart`.
4. Open <http://localhost:8090>.

Docker Desktop restarts the app automatically whenever Docker is running.

### Stop or update

```sh
docker compose down                  # stop
git pull                             # update (or download a fresh ZIP)
docker compose up -d --build         # rebuild and start
```

Your blocked words in `state/` and the game file in `game/` are kept across `git pull` updates. If you update with a fresh ZIP, copy the old `state` and `game` folders into the new one.

## Word lists

The Scrabble tournament lists are copyrighted, so they are **not included in this repo**. `tools/fetch_lists.py` downloads them during the Docker build from a pinned commit of [scrabblewords/scrabblewords](https://github.com/scrabblewords/scrabblewords) and checks each file's SHA-256 hash. Only ENABLE, which is public domain, ships in `data/`.

The game uses its own list, close to NWL2023 but not the same: about 3,300 of its words aren't in NWL2023, and about 4,400 NWL2023 words aren't in the game. With `game/units.json` you get the exact list. It is the game developers' data, so it's never committed here, and `.gitignore` keeps it out. With a Scrabble list instead, block any word the game rejects.

## Optional: board uploads from Magic Wand

Off by default; only useful with the author's separate Magic Wand tool. To turn it on, create `compose.override.yaml` (it's gitignored) with:

```yaml
services:
  babble:
    environment:
      MAGIC_WAND: "1"
```

Then put a long random token in `state/board_token.txt` and give the same token to Magic Wand, and run `docker compose up -d`. Magic Wand sends `POST /api/board` with `Authorization: Bearer <token>`, and the top bar gets a **Live from Magic Wand** switch (the page fills in each new board and searches again) and a **Load now** button. The reply to each upload includes `advice` (a title and up to 8 short lines with the top "Best use" plan), worked out with the level's rules from the upload and the page's other choices (saved to `state/prefs.json`). It never shows a mystery answer unless auto-solve is on.

## How the solver works

`app/solver.py` treats the rack as an exact-cover problem over anagram groups. At each step it branches on the rarest remaining letter: it either uses a word containing that letter or leaves the letter over. Branches are partitioned so that no multiset of words is explored twice, and any branch that can't beat the best leftover found so far is pruned. Several passes with different candidate orders (long-first, short-first, score-first) give the different sorts good options. Quest, best-word, starting-vowel and start-letter searches get their own passes.

API: `GET /api/words`, `POST /api/solve`, `GET /api/check`, `GET/POST/DELETE /api/blocked`, `GET /api/dicts`.

## License

The code is released under [GPL-3.0](LICENSE). The word lists belong to their respective owners. WordNet is used under the Princeton WordNet license.
