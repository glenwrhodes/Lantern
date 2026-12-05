import json
import os
from pathlib import Path

import pytest

from lantern import save as save_mod
from lantern.engine import Game
from lantern.save import (
    SaveError, default_save_dir, friendly_path, list_saves, load_game, save_game, slot_name,
)
from lantern.state import GameState
from lantern.world import world_from_dict

from .conftest import mini_data, text


def test_env_var_overrides_default(save_dir):
    assert default_save_dir() == save_dir


# The platform is passed in rather than patched into os.name, so these run the
# same on Windows and Linux (pathlib can't build a WindowsPath on Linux).

def test_default_is_appdata_on_windows(tmp_path):
    env = {"APPDATA": str(tmp_path / "Roaming")}
    assert default_save_dir(env, "nt") == tmp_path / "Roaming" / "Lantern" / "saves"
    assert not (tmp_path / "Roaming").exists()   # only created on an actual save


def test_windows_without_appdata_uses_home():
    assert default_save_dir({}, "nt") == Path.home() / "AppData" / "Roaming" / "Lantern" / "saves"


def test_default_on_linux_uses_xdg_data_home(tmp_path):
    assert default_save_dir({"XDG_DATA_HOME": str(tmp_path)}, "posix") == tmp_path / "lantern" / "saves"


def test_default_on_linux_without_xdg():
    assert default_save_dir({}, "posix") == Path.home() / ".local" / "share" / "lantern" / "saves"


@pytest.mark.parametrize("system", ["nt", "posix"])
def test_env_var_wins_on_every_platform(tmp_path, system):
    env = {"LANTERN_SAVE_DIR": str(tmp_path / "mine"), "APPDATA": "x", "XDG_DATA_HOME": "y"}
    assert default_save_dir(env, system) == tmp_path / "mine"


def test_game_uses_env_dir_when_not_given(mini_world, save_dir):
    g = Game(mini_world)
    g.run("save")
    assert (save_dir / "mini--save.json").exists()


@pytest.mark.parametrize("typed, slot", [
    ("", "save"), ("My Game", "my-game"), ("../../etc/passwd", "etc-passwd"),
    ("before tower!", "before-tower"), ("x" * 99, "x" * 40),
])
def test_slot_names_are_safe(typed, slot):
    assert slot_name(typed) == slot


def test_round_trip_through_the_engine(game, save_dir):
    game.run("take iron key")
    game.run("unlock gate")
    game.run("open jar")
    game.run("light torch")
    before = game.state.to_dict()

    out = game.run("save checkpoint")
    assert out[0].text == 'Saved as "checkpoint".'
    assert out[1].text == f"Save folder: {friendly_path(save_dir)}"
    assert (save_dir / "mini--checkpoint.json").exists()

    game.run("drop all")
    game.run("n")
    assert game.state.to_dict() != before

    out = game.run("restore checkpoint")
    assert out[0].text == 'Restored "checkpoint".'
    assert game.state.to_dict() == before
    assert game.state.location == "hall"


def test_save_does_not_cost_a_turn(game):
    game.run("look")
    game.run("save")
    game.run("restore")
    assert game.state.turns == 1


def test_restore_default_slot(game):
    game.run("take jar")
    game.run("save")
    game.run("drop jar")
    game.run("load")
    assert game.state.is_carried("jar")


def test_restore_when_nothing_saved(game):
    assert text(game.run("restore")) == "There are no saved games yet."


def test_restore_unknown_slot_lists_saves(game):
    game.run("save alpha")
    game.run("save beta")
    assert text(game.run("restore gamma")) == 'There is no save called "gamma". Saved games: alpha, beta.'


def test_restore_after_winning(game):
    game.run("take torch")
    game.run("light torch")
    game.run("save")
    game.run("d")
    game.run("take coin")
    assert game.state.ended == "win"
    game.run("restore")
    assert game.state.ended is None


def test_save_file_contents(mini_world, save_dir):
    state = GameState.new(mini_world)
    path = save_game(mini_world, state, "one", save_dir)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["format"] == 1
    assert data["adventure"] == "mini" and data["adventure_version"] == 3
    assert data["state"]["location"] == "hall"
    # Nothing but the state: no adventure text leaks into the save.
    assert "A plain hall." not in path.read_text(encoding="utf-8")


def test_save_overwrites_cleanly(mini_world, save_dir):
    state = GameState.new(mini_world)
    save_game(mini_world, state, "one", save_dir)
    state.turns = 7
    save_game(mini_world, state, "one", save_dir)
    assert load_game(mini_world, "one", save_dir).turns == 7
    assert [p.name for p in save_dir.iterdir()] == ["mini--one.json"]   # no temp files left


def test_failed_write_leaves_old_save(mini_world, save_dir, monkeypatch):
    state = GameState.new(mini_world)
    save_game(mini_world, state, "one", save_dir)

    def broken_dump(*args, **kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(save_mod.json, "dump", broken_dump)
    state.turns = 99
    with pytest.raises(SaveError, match="No space left"):
        save_game(mini_world, state, "one", save_dir)
    monkeypatch.undo()
    assert load_game(mini_world, "one", save_dir).turns == 0
    assert [p.name for p in save_dir.iterdir()] == ["mini--one.json"]


def test_save_error_is_shown_not_raised(mini_world, tmp_path):
    blocker = tmp_path / "file-not-dir"
    blocker.write_text("x")
    g = Game(mini_world, save_dir=blocker / "saves")
    [line] = g.run("save")
    assert line.kind == "error" and line.text.startswith("Couldn't save")


def test_saves_are_per_adventure(mini_world, save_dir):
    save_game(mini_world, GameState.new(mini_world), "shared", save_dir)
    other_data = mini_data()
    other_data["adventure"]["id"] = "other"
    other = world_from_dict(other_data)
    assert list_saves(other, save_dir) == []
    assert list_saves(mini_world, save_dir) == ["shared"]


def _write_save(save_dir: Path, world, slot: str, payload) -> None:
    save_dir.mkdir(parents=True, exist_ok=True)
    (save_dir / f"{world.id}--{slot}.json").write_text(
        payload if isinstance(payload, str) else json.dumps(payload), encoding="utf-8")


def _good_payload(world) -> dict:
    return {"format": 1, "adventure": world.id, "adventure_version": world.version,
            "state": GameState.new(world).to_dict()}


def test_refuses_other_version(mini_world, save_dir):
    payload = _good_payload(mini_world)
    payload["adventure_version"] = 2
    _write_save(save_dir, mini_world, "old", payload)
    with pytest.raises(SaveError, match="version 2 of this adventure, and this is version 3"):
        load_game(mini_world, "old", save_dir)


def test_refuses_other_adventure(mini_world, save_dir):
    payload = _good_payload(mini_world)
    payload["adventure"] = "someone-else"
    _write_save(save_dir, mini_world, "x", payload)
    with pytest.raises(SaveError, match="different adventure"):
        load_game(mini_world, "x", save_dir)


def test_refuses_corrupt_json(mini_world, save_dir):
    _write_save(save_dir, mini_world, "bad", "{not json")
    with pytest.raises(SaveError, match="can't be read"):
        load_game(mini_world, "bad", save_dir)


@pytest.mark.parametrize("change", [
    lambda s: s.update(location="attic"),
    lambda s: s["items"].pop("jar"),
    lambda s: s["items"].update(jar="attic"),
    lambda s: s.update(lit=["jar"]),
    lambda s: s.pop("turns"),
    lambda s: s.update(ended="draw"),
])
def test_refuses_state_that_does_not_fit(mini_world, save_dir, change):
    payload = _good_payload(mini_world)
    change(payload["state"])
    _write_save(save_dir, mini_world, "odd", payload)
    with pytest.raises(SaveError, match="doesn't fit this adventure"):
        load_game(mini_world, "odd", save_dir)


def test_bad_save_leaves_game_untouched(game, save_dir, mini_world):
    _write_save(save_dir, mini_world, "bad", "{not json")
    game.run("take jar")
    [line] = game.run("restore bad")
    assert line.kind == "error"
    assert game.state.is_carried("jar")


# -- names typed into the game (they go through the command splitter) ---------

def test_save_name_with_a_dot(game, save_dir):
    out = game.run("save my.game")
    assert [l.kind for l in out] == ["text", "note"]
    assert out[0].text == 'Saved as "my-game".'
    assert [p.name for p in save_dir.iterdir()] == ["mini--my-game.json"]


def test_restore_name_with_a_dot(game):
    game.run("take jar")
    game.run("save my.game")
    game.run("drop jar")
    out = game.run("restore my.game")
    assert out[0].text == 'Restored "my-game".'
    assert not any(l.kind == "error" for l in out)
    assert game.state.is_carried("jar")


def test_path_in_save_name_cannot_escape_or_hit_default_slot(game, save_dir, tmp_path):
    out = game.run("save ../../escape")
    assert out[0].text == 'Saved as "escape".'
    assert [p.name for p in save_dir.iterdir()] == ["mini--escape.json"]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["saves"]   # nothing written beside it


def test_dot_and_space_after_save_name_starts_next_command(story, save_dir):
    # The reported case: "save my.game. s" saved as "my-game-s" and lost the move.
    game = Game(story, save_dir=save_dir)
    game.run("north")
    out = text(game.run("save my.game. s"))
    assert out.startswith('Saved as "my-game".')
    assert "STORM BEACH" not in out and "Storm Beach" in out   # the room after moving south
    assert game.state.location == "beach"
    assert [p.name for p in save_dir.iterdir()] == ["keepers-light--my-game.json"]


def test_restore_name_then_next_command(game, save_dir):
    game.run("save my.game")
    game.run("take jar")
    out = game.run("restore my.game. d")
    assert out[0].text == 'Restored "my-game".'
    assert not game.state.is_carried("jar")
    assert game.state.location == "cellar"


def test_trailing_dot_and_semicolon_end_the_name(game, save_dir):
    game.run("save first.")
    game.run("save second; d")
    assert sorted(p.name for p in save_dir.iterdir()) == ["mini--first.json", "mini--second.json"]
    assert game.state.location == "cellar"


def test_then_ends_the_save_name(game, save_dir):
    game.run("save before the cellar then down")
    assert [p.name for p in save_dir.iterdir()] == ["mini--before-the-cellar.json"]
    assert game.state.location == "cellar"


def test_command_then_save_with_dotted_name(game, save_dir):
    out = game.run("take jar. save my.game")
    assert out[0].text == "Taken."
    assert (save_dir / "mini--my-game.json").exists()


def test_bare_save_then_another_command(game, save_dir):
    game.run("save. down")
    assert (save_dir / "mini--save.json").exists()
    assert game.state.location == "cellar"


# -- the save folder shown on screen -------------------------------------------

def test_friendly_path_replaces_home_with_tilde(tmp_path):
    home = tmp_path / "home" / "glen"
    folder = home / "AppData" / "Roaming" / "Lantern" / "saves"
    expected = "~" + os.sep + os.path.join("AppData", "Roaming", "Lantern", "saves")
    assert friendly_path(folder, home=home) == expected
    assert friendly_path(home, home=home) == "~"


def test_friendly_path_leaves_other_folders_alone(tmp_path):
    home = tmp_path / "home" / "glen"
    other = tmp_path / "games" / "saves"
    assert friendly_path(other, home=home) == str(other)
    # A sibling whose name merely starts with the home folder's name isn't inside it.
    assert friendly_path(tmp_path / "home" / "glenda", home=home) == str(tmp_path / "home" / "glenda")


@pytest.mark.skipif(os.name != "nt", reason="Windows paths are case-insensitive")
def test_friendly_path_ignores_case_on_windows():
    home = Path("C:/Users/Glen")
    assert friendly_path(Path("c:/users/glen/AppData/Saves"), home=home) == r"~\AppData\Saves"


def test_save_message_does_not_show_the_home_folder(mini_world, tmp_path, monkeypatch):
    fake_home = tmp_path / "Users" / "someone"
    monkeypatch.setattr(Path, "home", lambda: fake_home)
    save_dir = fake_home / "AppData" / "Roaming" / "Lantern" / "saves"
    out = Game(mini_world, save_dir=save_dir).run("save")
    shown = "\n".join(l.text for l in out)
    assert "someone" not in shown and str(tmp_path) not in shown
    assert out[1].text == "Save folder: ~" + os.sep + os.path.join("AppData", "Roaming", "Lantern", "saves")
