"""Command line: `lantern [ADVENTURE.toml] [--plain] [--save-dir DIR]`."""

from __future__ import annotations

import argparse
import os
import sys
import textwrap
from importlib import resources
from pathlib import Path
from typing import TextIO

from . import __version__
from .engine import Game, Line
from .save import ENV_VAR
from .world import AdventureError, load_world

DEFAULT_FILE = "keepers_light.toml"


def default_adventure() -> Path:
    """The bundled story. In the Windows download it's in adventures\\ next
    to lantern.exe; installed with pip, it lives in the lantern.adventures
    package; run straight from a checkout, it's in ../adventures."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "adventures" / DEFAULT_FILE
    try:
        bundled = resources.files("lantern.adventures") / DEFAULT_FILE
        if bundled.is_file():
            return Path(str(bundled))
    except ModuleNotFoundError:
        pass
    return Path(__file__).resolve().parent.parent / "adventures" / DEFAULT_FILE


def launched_by_double_click() -> bool:
    """True for the packaged lantern.exe started from Explorer: then it's the
    only process attached to its console window, which closes when it exits."""
    if os.name != "nt" or not getattr(sys, "frozen", False) or not sys.stdin.isatty():
        return False
    try:
        import ctypes

        processes = (ctypes.c_uint * 4)()
        return ctypes.windll.kernel32.GetConsoleProcessList(processes, 4) == 1
    except (AttributeError, OSError):
        return False


def run_plain(game: Game, stdin: TextIO, stdout: TextIO, width: int = 78) -> None:
    """The same game as plain text: for pipes, scripts and basic terminals."""

    def emit(lines: list[Line]) -> None:
        for line in lines:
            text = line.text.upper() if line.kind == "room" else line.text
            if line.kind == "banner":
                text = f"*** {text} ***".center(width)
            indent = text[: len(text) - len(text.lstrip())]
            wrapped = textwrap.fill(text, width, subsequent_indent=indent) if text.strip() else ""
            print(wrapped, file=stdout)

    emit(game.start())
    while not game.quit_requested:
        print("\n> ", end="", file=stdout, flush=True)
        command = stdin.readline()
        if not command:
            print(file=stdout)
            break
        if not stdin.isatty():
            print(command.rstrip("\n"), file=stdout)   # echo piped input so transcripts read well
        emit(game.run(command.rstrip("\n")))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="lantern", description="Play a Lantern text adventure.")
    ap.add_argument("adventure", nargs="?", type=Path, default=None,
                    help="adventure file (default: The Keeper's Light)")
    ap.add_argument("--plain", action="store_true",
                    help="plain text mode instead of the full-screen interface")
    ap.add_argument("--save-dir", type=Path, default=None,
                    help=f"where saves go (default: ${ENV_VAR}, else %%APPDATA%%\\Lantern\\saves)")
    ap.add_argument("--no-title", action="store_true", help="skip the title screen")
    ap.add_argument("--version", action="version",
                    version=f"Lantern {__version__}. Copyright (c) 2026 Tiny Moosh Games Inc.")
    # For build checks: play stdin through the real UI headlessly (see selftest.py).
    ap.add_argument("--self-test", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)

    try:
        world = load_world(args.adventure or default_adventure())
    except AdventureError as exc:
        print(exc, file=sys.stderr)
        if launched_by_double_click():
            # Otherwise the console window closes before anyone can read this.
            input("\nPress Enter to close.")
        return 2

    game = Game(world, save_dir=args.save_dir)
    if args.plain or args.self_test:
        # Piped output on Windows uses the ANSI code page; an adventure with a
        # character it can't encode should print "?", not crash the game.
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(errors="replace")
    if args.self_test:
        from .selftest import run_self_test

        return run_self_test(game, sys.stdin, sys.stdout)
    if args.plain:
        run_plain(game, sys.stdin, sys.stdout)
        return 0

    from .app import LanternApp   # imported here so --plain works without a terminal UI

    LanternApp(game, show_title=not args.no_title).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
