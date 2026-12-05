"""Drive the UI headlessly through the adventure and save SVG screenshots.

    python tools/screenshots.py [OUTPUT_DIR] [--cols 100] [--rows 32]

Default output: %TEMP%\\lantern-shots. Saves go to a temp folder too, so
nothing touches %APPDATA%.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lantern.app import LanternApp  # noqa: E402
from lantern.engine import Game  # noqa: E402
from lantern.world import load_world  # noqa: E402

# (screenshot name, commands to type before taking it)
SCENES = [
    ("02-opening", []),
    ("03-cottage", ["north", "take lantern", "open drawer", "take matches", "light lantern"]),
    ("04-logbook", ["read logbook"]),
    ("05-cellar", ["down", "take key", "inventory"]),
    ("06-tower-door", ["up", "south", "east", "unlock door", "east"]),
    ("07-lamp-room", ["take oil can", "up", "up", "light lamp"]),
    ("08-win", ["fill lamp", "light lamp"]),
]


async def shoot(out: Path, cols: int, rows: int) -> list[Path]:
    world = load_world(ROOT / "adventures" / "keepers_light.toml")
    saves = Path(tempfile.gettempdir()) / "lantern-saves"
    app = LanternApp(Game(world, save_dir=saves))
    written: list[Path] = []
    async with app.run_test(size=(cols, rows)) as pilot:
        await pilot.pause()
        written.append(Path(app.save_screenshot("01-title.svg", str(out))))
        await pilot.press("enter")
        await pilot.pause()
        for name, commands in SCENES:
            for command in commands:
                await pilot.press(*command)
                await pilot.press("enter")
                await pilot.pause()
            await pilot.pause(0.2)
            written.append(Path(app.save_screenshot(f"{name}.svg", str(out))))
        # Shrink the window: everything already shown must re-wrap, not clip.
        for command in ("restart", "north", "save my.game"):
            await pilot.press(*command)
            await pilot.press("enter")
            await pilot.pause()
        await pilot.resize_terminal(60, 20)
        await pilot.pause(0.2)
        written.append(Path(app.save_screenshot("09-resized-60x20.svg", str(out))))
    return written


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out", nargs="?", type=Path,
                    default=Path(os.environ.get("TEMP", tempfile.gettempdir())) / "lantern-shots")
    ap.add_argument("--cols", type=int, default=100)
    ap.add_argument("--rows", type=int, default=32)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for path in asyncio.run(shoot(args.out, args.cols, args.rows)):
        print(path)


if __name__ == "__main__":
    main()
