import json
import os
from pathlib import Path

import pytest

from lantern import save as save_mod
from lantern.engine import Game
from lantern.save import SaveError, default_save_dir, list_saves, load_game, save_game, slot_name
from lantern.state import GameState
from lantern.world import world_from_dict

from .conftest import mini_data, text


def test_env_var_overrides_default(save_dir):
    assert default_save_dir() == save_dir


def test_default_is_appdata_on_windows(monkeypatch, tmp_path):
    monkeypatch.delenv("LANTERN_SAVE_DIR")
    monkeypatch.setattr(os, "name", "nt")
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    assert default_save_dir() == tmp_path / "Roaming" / "Lantern" / "saves"
    assert not (tmp_path / "Roaming").exists()   # only created on an actual save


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
    assert out[1].text == str(save_dir / "mini--checkpoint.json")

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
