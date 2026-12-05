"""Check the Windows download really works on its own.

    python tools/smoke_test_zip.py dist\\Lantern-windows-x64.zip

Unzips into a new empty folder and runs Lantern\\lantern.exe with no Python
on the PATH and no PYTHON* variables, so a build that secretly leans on the
build machine's Python fails here. Checks, in order:

  1. the zip holds just the Lantern\\ folder, with the files a player needs
  2. plain mode, started in that folder: the walkthrough (piped in) wins the
     game, and a save lands in the save folder, not next to the exe
  3. the full-screen interface, run headless by `--self-test` from an
     unrelated folder: the same walkthrough wins there too
  4. `--version` reports the copyright
  5. nothing was written into the game folder

Exits 0 only if everything passed.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WALKTHROUGH = ROOT / "adventures" / "keepers_light.walkthrough.txt"
EXPECTED = ["lantern.exe", "README.txt", "LICENSE.txt", "adventures/keepers_light.toml", "_internal"]
TIMEOUT = 180


class SmokeFailure(Exception):
    pass


def check(condition: bool, message: str, detail: str = "") -> None:
    if not condition:
        raise SmokeFailure(f"{message}\n{detail}".rstrip())
    print(f"  ok: {message}")


def clean_env(saves: Path) -> dict[str, str]:
    """Just what Windows itself needs: no Python on PATH, no PYTHON* settings."""
    keep = ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
            "HOMEDRIVE", "HOMEPATH", "COMSPEC", "PATHEXT", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE")
    env = {k: v for k, v in os.environ.items() if k.upper() in keep}
    system_root = os.environ.get("SYSTEMROOT", r"C:\Windows")
    env["PATH"] = os.pathsep.join([str(Path(system_root) / "System32"), system_root])
    env["LANTERN_SAVE_DIR"] = str(saves)
    return env


def run(exe: Path, args: list[str], stdin: str, cwd: Path, env: dict[str, str]) -> tuple[int, str]:
    result = subprocess.run(
        [str(exe), *args], input=stdin.encode("utf-8"), cwd=cwd, env=env,
        capture_output=True, timeout=TIMEOUT,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    output = (result.stdout + result.stderr).decode("utf-8", errors="replace")
    return result.returncode, output


def snapshot(folder: Path) -> dict[str, tuple[int, int]]:
    return {str(p.relative_to(folder)): (p.stat().st_size, p.stat().st_mtime_ns)
            for p in folder.rglob("*") if p.is_file()}


def smoke_test(zip_path: Path) -> None:
    walkthrough = WALKTHROUGH.read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="lantern-smoke-") as tmp:
        tmp_dir = Path(tmp)
        unzip_to = tmp_dir / "download"
        unzip_to.mkdir()
        saves = tmp_dir / "saves"
        elsewhere = tmp_dir / "somewhere-else"
        elsewhere.mkdir()
        env = clean_env(saves)

        print(f"1. Unzipping {zip_path.name} into an empty folder")
        with zipfile.ZipFile(zip_path) as zf:
            names = zf.namelist()
            check(all(n.startswith("Lantern/") and ".." not in Path(n).parts for n in names),
                  f"all {len(names)} entries are inside Lantern/")
            zf.extractall(unzip_to)
        check(sorted(p.name for p in unzip_to.iterdir()) == ["Lantern"], "the zip holds one folder, Lantern")
        game_dir = unzip_to / "Lantern"
        for rel in EXPECTED:
            check((game_dir / rel).exists(), f"Lantern/{rel} is there")
        check("Tiny Moosh Games Inc." in (game_dir / "LICENSE.txt").read_text(encoding="utf-8"),
              "LICENSE.txt has the copyright line")
        exe = game_dir / "lantern.exe"
        before = snapshot(game_dir)

        print("2. Plain mode from the unzipped folder, walkthrough piped in")
        code, out = run(exe, ["--plain"], "save smoke-test\n" + walkthrough, game_dir, env)
        tail = "\n".join(out.strip().splitlines()[-8:])
        check(code == 0, f"exit code 0 (got {code})", tail)
        check("THE LIGHT IS KEPT" in out, "the game was won", tail)
        check("You finished in 18 turns." in out, "in 18 turns", tail)
        check((saves / "keepers-light--smoke-test.json").is_file(), "the save went to the save folder")

        print("3. Full-screen interface, headless, from another folder")
        code, out = run(exe, ["--self-test"], walkthrough, elsewhere, env)
        tail = "\n".join(out.strip().splitlines()[-8:])
        check(code == 0, f"exit code 0 (got {code})", tail)
        check("SELF-TEST PASSED" in out, "the interface won the game", tail)

        print("4. Version")
        code, out = run(exe, ["--version"], "", elsewhere, env)
        check(code == 0 and "Tiny Moosh Games Inc." in out, out.strip())

        print("5. Nothing written into the game folder")
        check(snapshot(game_dir) == before, "the game folder is unchanged")
        check(not any(elsewhere.iterdir()), "nothing written to the working folder either")


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    zip_path = Path(sys.argv[1]).resolve()
    if not zip_path.is_file():
        print(f"No such file: {zip_path}")
        return 2
    try:
        smoke_test(zip_path)
    except SmokeFailure as exc:
        print(f"\nSMOKE TEST FAILED: {exc}")
        return 1
    except subprocess.TimeoutExpired as exc:
        print(f"\nSMOKE TEST FAILED: lantern.exe didn't finish within {exc.timeout} seconds")
        return 1
    print("\nSMOKE TEST PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
