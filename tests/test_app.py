"""The Textual UI, driven headlessly with Textual's Pilot."""

import io

from textual.widgets import RichLog, Static

from lantern.__main__ import main, run_plain
from lantern.app import CommandInput, GameScreen, LanternApp, TitleScreen, block_letters
from lantern.engine import Game

from .conftest import ADVENTURE, WALKTHROUGH


def transcript(app) -> str:
    log = app.screen.query_one("#transcript", RichLog)
    return "\n".join(strip.text for strip in log.lines)


async def type_command(pilot, command: str) -> None:
    await pilot.press(*command) if command else None
    await pilot.press("enter")
    await pilot.pause()


async def test_title_screen_then_game(story):
    app = LanternApp(Game(story))
    async with app.run_test(size=(100, 34)) as pilot:
        await pilot.pause()
        assert isinstance(app.screen, TitleScreen)
        shown = " ".join(str(w.render()) for w in app.screen.query(Static))
        assert "THE KEEPER'S LIGHT" in shown
        assert "Tiny Moosh Games Inc." in shown
        await pilot.press("enter")
        await pilot.pause()
        assert isinstance(app.screen, GameScreen)
        assert "STORM BEACH" in transcript(app)
        assert app.focused is app.screen.query_one("#command", CommandInput)


async def test_typing_commands_updates_transcript_and_status(story):
    app = LanternApp(Game(story), show_title=False)
    async with app.run_test(size=(100, 34)) as pilot:
        await pilot.pause()
        await type_command(pilot, "north")
        out = transcript(app)
        assert "> north" in out
        assert "KEEPER'S COTTAGE" in out
        status = str(app.screen.query_one("#topbar-status", Static).render())
        assert status == "KEEPER'S COTTAGE   TURN 1"


async def test_history_with_arrow_keys(story):
    app = LanternApp(Game(story), show_title=False)
    async with app.run_test(size=(100, 34)) as pilot:
        await pilot.pause()
        box = app.screen.query_one("#command", CommandInput)
        await type_command(pilot, "look")
        await type_command(pilot, "inventory")
        await pilot.press("up")
        assert box.value == "inventory"
        await pilot.press("up")
        assert box.value == "look"
        await pilot.press("up")
        assert box.value == "look"
        await pilot.press("down", "down")
        assert box.value == ""


async def test_whole_game_through_the_ui(story):
    game = Game(story)
    app = LanternApp(game, show_title=False)
    commands = [ln for ln in WALKTHROUGH.read_text(encoding="utf-8").splitlines()
                if ln.strip() and not ln.startswith("#")]
    async with app.run_test(size=(100, 34)) as pilot:
        await pilot.pause()
        for command in commands:
            await type_command(pilot, command)
        assert game.state.ended == "win"
        assert "THE LIGHT IS KEPT" in transcript(app)


async def test_quit_command_exits(story):
    app = LanternApp(Game(story), show_title=False)
    async with app.run_test(size=(100, 34)) as pilot:
        await pilot.pause()
        await type_command(pilot, "quit")
        await pilot.pause(1.0)
    assert app.return_code == 0


async def test_long_lines_wrap_in_narrow_window(story):
    app = LanternApp(Game(story), show_title=False)
    async with app.run_test(size=(50, 30)) as pilot:
        await pilot.pause()
        log = app.screen.query_one("#transcript", RichLog)
        assert max(len(strip.text.rstrip()) for strip in log.lines) <= 48


def test_block_letters():
    rows = block_letters("LANTERN").splitlines()
    assert len(rows) == 5
    assert rows[1].startswith("| |")


def test_plain_mode_plays_the_walkthrough(story):
    game = Game(story)
    commands = [ln for ln in WALKTHROUGH.read_text(encoding="utf-8").splitlines()
                if ln.strip() and not ln.startswith("#")]
    stdin = io.StringIO("\n".join(commands) + "\n")
    out = io.StringIO()
    run_plain(game, stdin, out)
    assert game.state.ended == "win"
    text = out.getvalue()
    assert "STORM BEACH" in text and "*** THE LIGHT IS KEPT ***" in text
    assert max(len(line) for line in text.splitlines()) <= 78


def test_bad_adventure_file_exits_with_message(tmp_path, capsys):
    bad = tmp_path / "bad.toml"
    bad.write_text('[adventure]\nid = "x"\n', encoding="utf-8")
    assert main([str(bad), "--plain"]) == 2
    err = capsys.readouterr().err
    assert "problem(s)" in err and 'missing "title"' in err


def test_default_adventure_exists():
    from lantern.__main__ import DEFAULT_ADVENTURE
    assert DEFAULT_ADVENTURE == ADVENTURE
