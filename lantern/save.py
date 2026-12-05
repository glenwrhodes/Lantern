"""Save files: one small JSON file per named slot.

Where saves go:
  1. the directory passed in (the --save-dir option), else
  2. the LANTERN_SAVE_DIR environment variable, else
  3. %APPDATA%\\Lantern\\saves on Windows, or $XDG_DATA_HOME/lantern/saves
     (default ~/.local/share/lantern/saves) elsewhere.

The directory is only created when something is actually saved.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path

from .state import GameState, StateError
from .world import World

SAVE_FORMAT = 1
DEFAULT_SLOT = "save"
ENV_VAR = "LANTERN_SAVE_DIR"


class SaveError(Exception):
    """A save couldn't be written or read. The message is shown to the player."""


def default_save_dir(environ: Mapping[str, str] | None = None, system: str | None = None) -> Path:
    """Where saves go when no folder is given. `environ` and `system` (an
    os.name value) default to the real ones; tests pass their own."""
    env = os.environ if environ is None else environ
    system = os.name if system is None else system
    override = env.get(ENV_VAR)
    if override:
        return Path(override)
    if system == "nt":
        base = env.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / "Lantern" / "saves"
    base = env.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "lantern" / "saves"


def friendly_path(path: Path, home: Path | None = None) -> str:
    """A path for showing on screen, with the home folder written as ~ so a
    recording or stream doesn't show the user's account name."""
    text = str(path)
    home_text = str(home if home is not None else Path.home()).rstrip("\\/")
    if not home_text:
        return text
    norm, norm_home = os.path.normcase(text), os.path.normcase(home_text)
    if norm == norm_home:
        return "~"
    # Inside home only if a separator follows: /home/glenda isn't in /home/glen.
    if norm.startswith(norm_home) and text[len(home_text)] in (os.sep, "/"):
        return "~" + text[len(home_text):]
    return text


def slot_name(name: str) -> str:
    """Turn whatever the player typed into a safe file name."""
    slug = re.sub(r"[^a-z0-9_-]+", "-", name.strip().lower()).strip("-")
    return slug[:40] or DEFAULT_SLOT


def _path(directory: Path, world: World, slot: str) -> Path:
    return directory / f"{world.id}--{slot}.json"


def save_game(world: World, state: GameState, slot: str, directory: Path) -> Path:
    slot = slot_name(slot)
    payload = {
        "format": SAVE_FORMAT,
        "adventure": world.id,
        "adventure_version": world.version,
        "saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "state": state.to_dict(),
    }
    target = _path(directory, world, slot)
    try:
        directory.mkdir(parents=True, exist_ok=True)
        # Write to a temp file and swap it in, so a crash never leaves half a save.
        fd, tmp = tempfile.mkstemp(prefix=".tmp-", suffix=".json", dir=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2)
            os.replace(tmp, target)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
    except OSError as exc:
        raise SaveError(f"Couldn't save: {exc.strerror or exc}.") from exc
    return target


def load_game(world: World, slot: str, directory: Path) -> GameState:
    slot = slot_name(slot)
    path = _path(directory, world, slot)
    if not path.exists():
        raise SaveError(f'There is no save called "{slot}".')
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SaveError(f'The save "{slot}" can\'t be read.') from exc
    if not isinstance(payload, dict) or payload.get("format") != SAVE_FORMAT:
        raise SaveError(f'The save "{slot}" is in a format this version can\'t read.')
    if payload.get("adventure") != world.id:
        raise SaveError(f'The save "{slot}" belongs to a different adventure.')
    if payload.get("adventure_version") != world.version:
        raise SaveError(
            f'The save "{slot}" was made with version {payload.get("adventure_version")} '
            f"of this adventure, and this is version {world.version}."
        )
    try:
        return GameState.from_dict(payload["state"], world)
    except (StateError, KeyError, TypeError) as exc:
        raise SaveError(f'The save "{slot}" doesn\'t fit this adventure ({exc}).') from exc


def list_saves(world: World, directory: Path) -> list[str]:
    if not directory.is_dir():
        return []
    prefix = f"{world.id}--"
    return sorted(p.stem[len(prefix):] for p in directory.glob(f"{prefix}*.json"))
