# The game's word list (optional, recommended)

Towers of Babble ships its whole dictionary in a file called `units.json`. It lists every word the game accepts and what each word does: tower, harvester, action modifier or quality modifier, with its stats. Copy yours into this folder, and the helper:

- adds a **Towers of Babble (game data)** dictionary and uses it by default, so it only suggests words the game accepts
- filters by the game's real unit types instead of guessing from grammar
- shows each word's type and stats when you click it

The file belongs to the game's developers, so it isn't included here. Copy it from your own install:

```
C:\Program Files (x86)\Steam\steamapps\common\Towers of Babble\TowersOfBabble_Data\StreamingAssets\units.json
```

If Steam is installed somewhere else, right-click the game in Steam and choose **Manage → Browse local files**, then open `TowersOfBabble_Data\StreamingAssets`.

Also copy `blacklist.txt` from the same folder (recommended). It lists words the game refuses even though `units.json` has some of them (slurs and the like), and the helper never suggests them.

Optionally, copy `cursed_words.txt` too. It adds a **Cursed word** quest, for bonuses that involve the game's cursed words.

Then restart the helper: `docker compose restart`. No rebuild is needed. After a game update, copy the file again and restart.
