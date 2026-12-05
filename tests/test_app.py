"""The Textual UI, driven headlessly with Textual's Pilot."""

import asyncio
import io
import sys

import pytest
from textual.widgets import RichLog, Static

import lantern

from lantern.__main__ import default_adventure, main, run_plain
from lantern.app import CommandInput, GameScreen, LanternApp, TitleScreen, Transcript, block_letters
from lantern.engine import Game
from lantern.world import load_world, world_from_dict

from .conftest import ADVENTURE, WALKTHROUGH, mini_data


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
        assert app.screen.query_one("#command", CommandInput).disabled
        # The app exits by itself shortly after; poll rather than guess a delay.
        for _ in range(50):
            if app.return_code is not None:
                break
            await asyncio.sleep(0.1)
        assert app.return_code == 0


async def test_long_lines_wrap_in_narrow_window(story):
    app = LanternApp(Game(story), show_title=False)
    async with app.run_test(size=(50, 30)) as pilot:
        await pilot.pause()
        log = app.screen.query_one("#transcript", RichLog)
        assert max(len(strip.text.rstrip()) for strip in log.lines) <= 48


def _laid_out(app) -> tuple[list[str], int]:
    log = app.screen.query_one("#transcript", Transcript)
    return [strip.text.rstrip() for strip in log.lines], log.scrollable_content_region.width


async def test_text_rewraps_when_window_narrows(story):
    app = LanternApp(Game(story), show_title=False)
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        await type_command(pilot, "north")
        await pilot.resize_terminal(60, 20)
        await pilot.pause()

        lines, width = _laid_out(app)
        assert width <= 58
        # Nothing runs past the visible width...
        assert max(len(line) for line in lines) <= width
        # ...and no words are lost: the cottage description is all there.
        flowing = " ".join(" ".join(lines).split())
        assert story.rooms["cottage"].description in flowing
        assert "by the window holds the keeper's logbook" in flowing

        # The hint row is cut down to fit as well.
        hints = str(app.screen.query_one("#hints", Static).render())
        assert 0 < len(hints) <= 58

        # Widening again lays the text out wider, not stuck at the narrow width.
        await pilot.resize_terminal(100, 30)
        await pilot.pause()
        lines, width = _laid_out(app)
        assert max(len(line) for line in lines) > 58
        assert max(len(line) for line in lines) <= width


async def test_typing_after_resize_keeps_wrapping(story):
    app = LanternApp(Game(story), show_title=False)
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        await pilot.resize_terminal(45, 20)
        await pilot.pause()
        await type_command(pilot, "north")
        await type_command(pilot, "read logbook")
        lines, width = _laid_out(app)
        assert max(len(line) for line in lines) <= width
        assert "FILL THE LAMP BEFORE YOU LIGHT IT" in " ".join(" ".join(lines).split())


async def test_title_screen_on_a_tiny_terminal(story):
    app = LanternApp(Game(story))
    async with app.run_test(size=(40, 16)) as pilot:
        await pilot.pause()
        logo = str(app.screen.query_one("#logo", Static).render())
        assert logo == "L  A  N  T  E  R  N"
        await pilot.resize_terminal(80, 24)
        await pilot.pause()
        assert "|_____|" in str(app.screen.query_one("#logo", Static).render())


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


def test_default_adventure_is_the_keepers_light():
    # From a checkout or an editable install this is adventures/ in the repo;
    # from a normal install it's inside the package. Either way, same story.
    path = default_adventure()
    assert path.is_file()
    assert path.read_bytes() == ADVENTURE.read_bytes()
    assert load_world(path).id == "keepers-light"


def test_packaged_exe_finds_adventure_beside_it(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "Lantern" / "lantern.exe"))
    assert default_adventure() == tmp_path / "Lantern" / "adventures" / "keepers_light.toml"


def test_not_treated_as_double_click_outside_the_exe():
    from lantern.__main__ import launched_by_double_click
    assert not launched_by_double_click()     # pytest isn't a frozen exe


def test_double_clicked_exe_waits_before_closing_on_error(monkeypatch, tmp_path, capsys):
    import lantern.__main__ as cli

    bad = tmp_path / "bad.toml"
    bad.write_text('[adventure]\nid = "x"\n', encoding="utf-8")
    monkeypatch.setattr(cli, "launched_by_double_click", lambda: True)
    prompts = []
    monkeypatch.setattr("builtins.input", lambda prompt="": prompts.append(prompt) or "")
    assert cli.main([str(bad)]) == 2
    assert prompts == ["\nPress Enter to close."]
    assert 'missing "title"' in capsys.readouterr().err


def _walkthrough_commands() -> str:
    return WALKTHROUGH.read_text(encoding="utf-8")


def test_self_test_wins_through_the_real_interface(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO(_walkthrough_commands()))
    assert main(["--self-test"]) == 0
    out = capsys.readouterr().out
    assert "SELF-TEST PASSED: 18 commands typed into the interface, story won in 18 turns." in out
    assert "THE LIGHT IS KEPT" in out


def test_self_test_fails_when_story_not_won(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO("north\nlook\n"))
    assert main(["--self-test"]) == 1
    assert "SELF-TEST FAILED" in capsys.readouterr().out


def test_self_test_reports_a_broken_interface(monkeypatch, capsys):
    import lantern.app

    def broken(*args, **kwargs):
        raise RuntimeError("stylesheet missing")

    monkeypatch.setattr(lantern.app.LanternApp, "__init__", broken)
    monkeypatch.setattr("sys.stdin", io.StringIO("north\n"))
    assert main(["--self-test"]) == 2
    assert "SELF-TEST ERROR" in capsys.readouterr().out


def test_version_flag(capsys):
    with pytest.raises(SystemExit) as info:
        main(["--version"])
    assert info.value.code == 0
    assert capsys.readouterr().out.strip() == (
        f"Lantern {lantern.__version__}. Copyright (c) 2026 Tiny Moosh Games Inc.")


def test_plain_mode_survives_unencodable_output(story, tmp_path):
    # Like a piped Windows console: cp1252 can't encode the arrow.
    out = io.TextIOWrapper(io.BytesIO(), encoding="cp1252", errors="replace")
    data = mini_data()
    data["adventure"]["intro"] = "An arrow → points north."
    game = Game(world_from_dict(data))
    run_plain(game, io.StringIO("quit\n"), out)
    out.flush()
    assert b"An arrow ? points north." in out.buffer.getvalue()


def test_main_sets_replace_on_plain_output(monkeypatch, capsys):
    calls = []

    class FakeOut(io.StringIO):
        def reconfigure(self, **kwargs):
            calls.append(kwargs)

    monkeypatch.setattr("sys.stdin", io.StringIO("quit\n"))
    monkeypatch.setattr("sys.stdout", FakeOut())
    assert main(["--plain"]) == 0
    assert {"errors": "replace"} in calls
