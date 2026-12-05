"""Plays the shipped adventure from start to finish."""

from lantern.engine import Game

from .conftest import WALKTHROUGH, text


def walkthrough() -> list[str]:
    lines = WALKTHROUGH.read_text(encoding="utf-8").splitlines()
    return [ln.strip() for ln in lines if ln.strip() and not ln.lstrip().startswith("#")]


def test_walkthrough_wins(story):
    game = Game(story)
    game.start()
    for command in walkthrough():
        assert game.state.ended is None, f"game ended early, before {command!r}"
        out = text(game.run(command))
        assert "I don't know the word" not in out, command
        assert "You can't see any such thing" not in out, command
    assert game.state.ended == "win"
    assert game.state.turns == len(walkthrough())


def test_every_room_is_visited_on_the_way(story):
    game = Game(story)
    for command in walkthrough():
        game.run(command)
    assert game.state.visited == set(story.rooms)


def test_dark_cellar_needs_the_lantern(story):
    game = Game(story)
    game.run("north")
    game.run("down")
    assert game.status()[0] == "Darkness"
    assert "too dark" in text(game.run("take key"))


def test_lamp_needs_oil_before_light(story):
    game = Game(story)
    for command in walkthrough()[:-2]:   # stop before "fill lamp"
        game.run(command)
    assert "needs oil first" in text(game.run("light lamp"))
    assert game.state.ended is None
    assert "already full" not in text(game.run("pour the oil into the lamp"))
    assert "already full" in text(game.run("fill lamp"))
    game.run("light the great lamp with the matches")
    assert game.state.ended == "win"


def test_save_midway_and_finish_from_restore(story, save_dir):
    game = Game(story, save_dir=save_dir)
    steps = walkthrough()
    half = len(steps) // 2
    for command in steps[:half]:
        game.run(command)
    game.run("save halfway")

    fresh = Game(story, save_dir=save_dir)
    fresh.run("restore halfway")
    for command in steps[half:]:
        fresh.run(command)
    assert fresh.state.ended == "win"
