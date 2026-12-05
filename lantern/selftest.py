"""`lantern --self-test`: play commands from stdin through the real UI, headless.

Plain mode never imports Textual, so it can't show that a packaged build's
full-screen interface works (its stylesheet found, its widgets importable).
This runs the same LanternApp the player sees, in Textual's headless mode
(no window, no terminal needed), types each command into it, and reports
whether the story was won.

Exit status: 0 if the game was won, 1 if not, 2 if the UI failed to run.
"""

from __future__ import annotations

import asyncio
import sys
from typing import TextIO

from .engine import Game

WIN_TIMEOUT = 120.0


def read_commands(stream: TextIO) -> list[str]:
    """Non-blank lines that aren't # comments: the walkthrough file format."""
    return [ln.strip() for ln in stream.read().splitlines()
            if ln.strip() and not ln.lstrip().startswith("#")]


async def _play(game: Game, commands: list[str]) -> list[str]:
    from .app import GameScreen, LanternApp, Transcript, TitleScreen

    app = LanternApp(game)
    async with app.run_test(size=(100, 32)) as pilot:
        await pilot.pause()
        if not isinstance(app.screen, TitleScreen):
            raise RuntimeError("the title screen didn't appear")
        await pilot.press("enter")
        await pilot.pause()
        if not isinstance(app.screen, GameScreen):
            raise RuntimeError("Enter didn't start the game")
        for command in commands:
            await pilot.press(*command)
            await pilot.press("enter")
            await pilot.pause()
        log = app.screen.query_one("#transcript", Transcript)
        return [strip.text.rstrip() for strip in log.lines]


def run_self_test(game: Game, stdin: TextIO, stdout: TextIO) -> int:
    commands = read_commands(stdin)
    try:
        lines = asyncio.run(asyncio.wait_for(_play(game, commands), WIN_TIMEOUT))
    except Exception as exc:  # report any failure as a result, not a traceback
        print(f"SELF-TEST ERROR: the interface failed: {exc!r}", file=stdout)
        return 2
    for line in lines[-6:]:
        print(line, file=stdout)
    if game.state.ended == "win":
        print(f"SELF-TEST PASSED: {len(commands)} commands typed into the interface, "
              f"story won in {game.state.turns} turns.", file=stdout)
        return 0
    print(f"SELF-TEST FAILED: {len(commands)} commands typed, story not won.", file=stdout)
    return 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit("run it as: lantern --self-test < walkthrough.txt")
