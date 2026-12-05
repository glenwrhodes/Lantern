# Lantern

[![CI](https://github.com/glenwrhodes/Lantern/actions/workflows/ci.yml/badge.svg)](https://github.com/glenwrhodes/Lantern/actions/workflows/ci.yml)

A small text adventure engine for the terminal, with an amber-on-black
interface built on [Textual](https://textual.textualize.io/). It comes with one
short adventure, **The Keeper's Light**.

Copyright (c) 2026 Tiny Moosh Games Inc.

## Play

Needs Python 3.11 or newer.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\lantern
```

Options:

| Option | What it does |
| --- | --- |
| `lantern path\to\story.toml` | Play another adventure file |
| `--plain` | Plain text in and out, no full-screen UI (works in pipes and basic terminals) |
| `--save-dir DIR` | Put save files in `DIR` |
| `--no-title` | Skip the title screen |

In the game: type commands at the `>` prompt. **Up/Down** recall earlier
commands, **PgUp/PgDn** scroll the transcript, **Ctrl+Q** quits.

### Commands

| Command | Also |
| --- | --- |
| `look` | `l` |
| `examine lantern` | `x`, `inspect`, `look at`, `look in`, `search` |
| `take key` | `get`, `grab`, `pick up`, `pick the key up`, `take all` |
| `drop key` | `put down`, `drop all` |
| `inventory` | `i`, `inv` |
| `north` ... `down`, `in`, `out` | `n s e w ne nw se sw u d`, `go north`, `climb up` |
| `open door` / `close door` | `shut` |
| `unlock door with key` | `unlock door` uses the right key if you carry it |
| `lock door with key` | |
| `read logbook` | |
| `light lantern` | `turn on`, `ignite` |
| `extinguish lantern` | `put out`, `blow out`, `turn off` |
| `wait` | `z` |
| `again` | `g` repeats the last command |
| `save [name]`, `restore [name]` | `load`; the name is the rest of the line; with no name, the slot `save` |
| `restart`, `quit`, `help` | `q`, `?` |

`it` means the last thing you named (`examine key`, `take it`). Chain commands
with `.` or `then` (`take lantern. north`). If a name is ambiguous the game
asks which one you mean, and you can just answer `brass`.

### Saves

Saves are small JSON files, one per name, stored in:

1. the `--save-dir` folder if given, else
2. the folder in the `LANTERN_SAVE_DIR` environment variable, else
3. `%APPDATA%\Lantern\saves` on Windows (`~/.local/share/lantern/saves` elsewhere).

A save records only the game state (where you are, where each item is, door
states, flags, turns), never adventure text. Each one is tagged with the
adventure's `id` and `version`. A save from another adventure, or another
version of the same one, is refused with a message rather than loaded wrong.
Saves are written to a temp file and then swapped in, so a crash can't leave
a half-written save.

Names are turned into safe file names: `save My.Game` saves as `my-game`, and
`restore my.game` finds it again. Folder parts like `../` are dropped, so a
name can't point outside the save folder. After saving, the game shows the
folder with `~` in place of your home folder, so your account name doesn't
appear on screen when you record or stream.

## Writing an adventure

An adventure is one TOML file. The engine has no story knowledge at all; see
[`adventures/keepers_light.toml`](adventures/keepers_light.toml) for a full
example. When a file has mistakes, the loader lists all of them at once, with
where each one is and a "did you mean" hint for typos:

```
story.toml has 2 problem(s):
  - rooms.hall.exits.down refers to unknown room "celar" (did you mean "cellar"?)
  - items.lamp: unknown key "descripton" (did you mean "description"?)
```

Long text can be written across several lines; single line breaks are
joined into spaces and blank lines start a new paragraph.

### `[adventure]`

| Key | Required | Meaning |
| --- | --- | --- |
| `id` | yes | Short unique id; save files are tagged with it |
| `title` | yes | Shown on the title screen and status bar |
| `version` | yes | Whole number. Bump it when a change would break old saves |
| `start` | yes | Room id the player starts in |
| `intro` | | Text shown before the first room |
| `author` | | |
| `win_banner`, `lose_banner` | | Banner text when the story ends |

### `[rooms.<id>]`

| Key | Meaning |
| --- | --- |
| `name`, `description` | Required |
| `dark` | `true` if the room is pitch black without a lit light source |
| `exits` | Table of direction to destination (see below) |

Exits use `north south east west northeast northwest southeast southwest up down in out`:

```toml
[rooms.hall.exits]
north = "yard"                                   # plain exit
east  = { to = "tower", door = "iron_door" }     # through a door
west  = { blocked = "The sea is that way." }     # can't go, with a message
```

### `[doors.<id>]`

| Key | Meaning |
| --- | --- |
| `name`, `description` | Required |
| `aliases`, `adjectives` | Extra words players can use |
| `locked`, `open` | Starting state (default closed and unlocked) |
| `key` | Item id that locks and unlocks it |

A door is shared by the exits on both sides that name it.

### `[items.<id>]`

| Key | Meaning |
| --- | --- |
| `name`, `description` | Required. The last word of the name is its noun |
| `aliases`, `adjectives` | Extra words: `aliases = ["lantern"]`, `adjectives = ["storm"]` |
| `location` | Room id, `"player"` (carried) or `"nowhere"` (default). Scenery can list several rooms |
| `here` | Text shown in the room until the player first picks the item up |
| `scenery` | Fixed in place and not listed (it's in the room description) |
| `portable` | `false` for things that are listed but can't be taken |
| `take_message` | What to say when someone tries to take a fixed item |
| `text` | What `read` shows |
| `light_source`, `lit`, `lit_with`, `light_message` | Things that can be lit and light up dark rooms; `lit_with` is the item needed to light it |
| `article` | `a`/`an` is automatic; set `"some"` or `""` to override |

Players refer to things by any noun, optionally with adjectives: the brass
key answers to `key` and `brass key`, but not to `brass` alone.

### `[verbs]`

Adds verbs beyond the built-in ones, with synonyms. They only do something
through triggers.

```toml
[verbs]
fill = ["refill", "pour", "top up"]
```

### `[[triggers]]`

Triggers are the puzzles. When the player uses `verb` on `item` (optionally
`with` a second item) and every condition holds, the effects run instead of
the normal response. Triggers are checked in file order and the first match
wins, so put specific cases before general ones.

| Key | Meaning |
| --- | --- |
| `verb` | Required. An adventure verb, or one of `examine take drop open close unlock lock read light extinguish wait` |
| `item` | Item or door the verb is used on (leave out for verbs like `wait`) |
| `with` | Second item, which must be carried. `fill lamp` uses it automatically if carried |
| `in_room`, `has`, `flag`, `not_flag` | Conditions |
| `say` | Text to show |
| `set_flag`, `clear_flag` | Flags to change |
| `move` | `[{ item = "matches", to = "here" }]`: `to` is a room id, `here`, `player` or `nowhere` |
| `unlock`, `open` | Door ids |
| `end` | `"win"` or `"lose"` |

For adventure verbs the two objects can come in either order, so one trigger
covers both `fill lamp with oil` and `pour oil into lamp`.

## Development

```powershell
.\.venv\Scripts\python -m pytest
```

The tests cover the parser, the loader and its error messages, the engine,
saving and loading, a complete playthrough of The Keeper's Light, and the
Textual UI driven headlessly, including resizing the window. Tests always
save into a temporary folder.

GitHub Actions ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) runs
the tests on every push and pull request, on Ubuntu and Windows with Python
3.12 and 3.14. It installs the package normally (not editable) and then plays
the walkthrough with the installed `lantern` command, to check that the
bundled adventure was packaged.

`tools/screenshots.py` plays the game in the UI headlessly and saves SVG
screenshots (default: `%TEMP%\lantern-shots`).

| Folder | What's in it |
| --- | --- |
| `lantern/vocab.py` | Directions, built-in verbs and synonyms, word lists |
| `lantern/world.py` | The static world and the TOML loader/checker |
| `lantern/state.py` | Everything that changes during play |
| `lantern/parser.py` | Text to commands; noun phrases to things |
| `lantern/engine.py` | The game rules; returns styled lines, knows nothing of the UI |
| `lantern/save.py` | Save files |
| `lantern/app.py`, `lantern.tcss` | The Textual interface |
| `adventures/` | The Keeper's Light and its walkthrough (installed as `lantern.adventures`) |
