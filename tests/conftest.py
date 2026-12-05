from __future__ import annotations

import copy
from pathlib import Path

import pytest

from lantern.engine import Game
from lantern.world import World, load_world, world_from_dict

ROOT = Path(__file__).resolve().parent.parent
ADVENTURE = ROOT / "adventures" / "keepers_light.toml"
WALKTHROUGH = ROOT / "adventures" / "keepers_light.walkthrough.txt"


@pytest.fixture(autouse=True)
def save_dir(tmp_path, monkeypatch) -> Path:
    """Every test saves into its own temp folder, never into %APPDATA%."""
    d = tmp_path / "saves"
    monkeypatch.setenv("LANTERN_SAVE_DIR", str(d))
    return d


# A small world that exercises every engine feature without depending on the
# shipped story's wording.
MINI: dict = {
    "adventure": {"id": "mini", "title": "Mini", "version": 3, "start": "hall",
                  "intro": "Welcome to\nthe test.\n\nSecond paragraph."},
    "verbs": {"polish": ["buff", "shine"]},
    "rooms": {
        "hall": {
            "name": "Hall", "description": "A plain hall.",
            "exits": {
                "north": {"to": "yard", "door": "gate"},
                "down": "cellar",
                "west": {"blocked": "A wall."},
            },
        },
        "yard": {"name": "Yard", "description": "Grass.",
                 "exits": {"south": {"to": "hall", "door": "gate"}}},
        "cellar": {"name": "Cellar", "description": "Damp stone.", "dark": True,
                   "exits": {"up": "hall"}},
    },
    "doors": {
        "gate": {"name": "wooden gate", "aliases": ["door"], "description": "A gate.",
                 "locked": True, "key": "iron_key"},
    },
    "items": {
        "iron_key": {"name": "iron key", "aliases": ["key"], "description": "Iron.",
                     "location": "hall"},
        "brass_key": {"name": "brass key", "aliases": ["key"], "description": "Brass.",
                      "location": "hall", "here": "A brass key glints on the floor."},
        "torch": {"name": "torch", "description": "A torch.", "location": "hall",
                  "light_source": True, "lit_with": "matches"},
        "matches": {"name": "box of matches", "aliases": ["matches"],
                    "description": "Matches.", "location": "player"},
        "coin": {"name": "gold coin", "aliases": ["coin"], "description": "Shiny.",
                 "location": "cellar"},
        "statue": {"name": "statue", "description": "A dull statue.", "location": "hall",
                   "portable": False, "take_message": "Far too heavy."},
        "sign": {"name": "sign", "description": "A sign.", "location": ["hall", "yard"],
                 "scenery": True, "text": "KEEP OUT"},
        "cloth": {"name": "cloth", "description": "A rag.", "location": "nowhere"},
        "jar": {"name": "jar", "description": "A jar.", "location": "hall"},
    },
    "triggers": [
        {"verb": "polish", "item": "statue", "with": "cloth", "not_flag": "shiny",
         "say": "The statue gleams.", "set_flag": "shiny"},
        {"verb": "polish", "item": "statue", "flag": "shiny", "say": "Already shiny."},
        {"verb": "polish", "item": "statue", "say": "You need a cloth."},
        {"verb": "open", "item": "jar", "not_flag": "jar_open", "say": "A cloth falls out.",
         "set_flag": "jar_open", "move": [{"item": "cloth", "to": "here"}]},
        {"verb": "wait", "in_room": "yard", "say": "Birds sing."},
        {"verb": "examine", "item": "statue", "flag": "shiny", "say": "It shines."},
        {"verb": "take", "item": "coin", "in_room": "cellar", "has": "torch",
         "say": "You pocket the coin. You win!", "move": [{"item": "coin", "to": "player"}],
         "end": "win"},
    ],
}


def mini_data() -> dict:
    return copy.deepcopy(MINI)


@pytest.fixture
def mini_world() -> World:
    return world_from_dict(mini_data(), source="mini")


@pytest.fixture
def game(mini_world, save_dir) -> Game:
    g = Game(mini_world, save_dir=save_dir)
    g.start()
    return g


@pytest.fixture(scope="session")
def story() -> World:
    return load_world(ADVENTURE)


def text(lines) -> str:
    """Engine output as one string, for easy assertions."""
    return "\n".join(line.text for line in lines)
