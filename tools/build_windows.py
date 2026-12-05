"""Build the Windows download: dist\\Lantern-windows-x64.zip.

    python tools/build_windows.py

Needs Windows and the build extra:  pip install -e ".[build]"

The zip holds one folder, Lantern\\, that runs from wherever it's unzipped,
with no Python needed:

    Lantern\\lantern.exe        the game (PyInstaller, one-folder mode)
    Lantern\\_internal\\        Python and the libraries it needs
    Lantern\\adventures\\       The Keeper's Light, as a plain TOML file
    Lantern\\README.txt         how to play
    Lantern\\LICENSE.txt        copyright, and every bundled licence

One-folder mode rather than a single self-extracting exe: it starts at once
and antivirus programs flag it far less often.

Then check it with:  python tools/smoke_test_zip.py dist\\Lantern-windows-x64.zip
"""

from __future__ import annotations

import ast
import hashlib
import importlib.metadata as md
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGING = ROOT / "packaging" / "windows"
WORK = ROOT / "build" / "pyinstaller"
DIST = ROOT / "dist"
APP_DIR_NAME = "Lantern"
ZIP_NAME = "Lantern-windows-x64.zip"   # fixed name, so .../releases/latest/download/ZIP_NAME always works
ADVENTURES = ["keepers_light.toml"]     # the walkthrough stays out: it's a spoiler

sys.path.insert(0, str(ROOT))
from lantern import __version__  # noqa: E402

COMPANY = "Tiny Moosh Games Inc."
COPYRIGHT = f"Copyright (c) 2026 {COMPANY}"


def run_pyinstaller() -> Path:
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)
    version_file = WORK / "version_info.txt"
    version_file.write_text(version_resource(), encoding="utf-8")
    args = [
        sys.executable, "-m", "PyInstaller",
        str(PACKAGING / "lantern_entry.py"),
        "--name", "lantern",
        "--onedir", "--console", "--noconfirm", "--clean", "--noupx",
        "--log-level", "WARN",
        "--distpath", str(WORK / "dist"),
        "--workpath", str(WORK / "work"),
        "--specpath", str(WORK),
        "--paths", str(ROOT),                       # build from this checkout's source
        "--add-data", f"{ROOT / 'lantern' / 'lantern.tcss'}{os.pathsep}lantern",
        # Textual and Rich import parts of themselves by name at run time.
        "--collect-submodules", "textual",
        "--collect-submodules", "rich",
        "--exclude-module", "tkinter",
        "--exclude-module", "_tkinter",
        "--exclude-module", "pytest",
        "--exclude-module", "_pytest",
        "--version-file", str(version_file),
    ]
    print("Running PyInstaller...", flush=True)
    subprocess.run(args, check=True, cwd=ROOT)
    out = WORK / "dist" / "lantern"
    if not (out / "lantern.exe").is_file():
        raise SystemExit(f"PyInstaller didn't produce {out / 'lantern.exe'}")
    return out


def version_resource() -> str:
    """The Properties > Details tab of lantern.exe."""
    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo,
    )

    numbers = tuple(int(p) for p in (__version__.split(".") + ["0", "0", "0"])[:4])
    info = VSVersionInfo(
        ffi=FixedFileInfo(filevers=numbers, prodvers=numbers, mask=0x3F, flags=0x0,
                          OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
        kids=[
            StringFileInfo([StringTable("040904B0", [
                StringStruct("CompanyName", COMPANY),
                StringStruct("FileDescription", "Lantern text adventure"),
                StringStruct("FileVersion", __version__),
                StringStruct("InternalName", "lantern"),
                StringStruct("LegalCopyright", COPYRIGHT),
                StringStruct("OriginalFilename", "lantern.exe"),
                StringStruct("ProductName", "Lantern"),
                StringStruct("ProductVersion", __version__),
            ])]),
            VarFileInfo([VarStruct("Translation", [1033, 1200])]),
        ],
    )
    return str(info)


# --------------------------------------------------------------------------
# Licence notice
# --------------------------------------------------------------------------

def bundled_distributions() -> list[md.Distribution]:
    """The installed packages whose code PyInstaller actually put in the build,
    read from its own table of contents, so the notice can't miss one."""
    tocs = list((WORK / "work").rglob("PYZ-*.toc"))
    if not tocs:
        raise SystemExit("can't find PyInstaller's PYZ table of contents")
    modules: set[str] = set()
    for toc in tocs:
        data = ast.literal_eval(toc.read_text(encoding="utf-8"))
        entries = data[1] if isinstance(data, tuple) else data
        modules.update(entry[0].split(".")[0] for entry in entries)
    owners = md.packages_distributions()
    names = {dist for module in modules for dist in owners.get(module, [])}
    names.add("pyinstaller")      # its bootloader starts lantern.exe
    names.discard("lantern")      # that's us; covered at the top of the notice
    return sorted((md.distribution(n) for n in names), key=lambda d: d.metadata["Name"].lower())


def licence_texts(dist: md.Distribution) -> list[str]:
    texts = []
    for f in dist.files or []:
        name = f.name.upper()
        in_meta = ".dist-info" in str(f)
        if in_meta and (name.startswith(("LICENSE", "LICENCE", "COPYING", "NOTICE", "AUTHORS"))):
            path = Path(dist.locate_file(f))
            if path.is_file():
                texts.append(path.read_text(encoding="utf-8", errors="replace").strip())
    return texts


def licence_name(dist: md.Distribution) -> str:
    """A one-line licence name from the package's metadata."""
    meta = dist.metadata
    if meta.get("License-Expression"):
        return meta["License-Expression"]
    licence = (meta.get("License") or "").strip()
    if licence and "\n" not in licence and len(licence) <= 50:
        return licence
    for classifier in meta.get_all("Classifier") or []:
        if classifier.startswith("License :: "):
            return classifier.split(" :: ")[-1]
    return "see its licence text below"


def licence_notice() -> str:
    python_licence = Path(sys.base_prefix) / "LICENSE.txt"
    if not python_licence.is_file():
        raise SystemExit(f"Python's licence file isn't at {python_licence}")
    dists = bundled_distributions()
    rule = "=" * 78
    parts = [
        f"LANTERN {__version__}",
        f"{COPYRIGHT} All rights reserved.",
        "",
        "This download also contains the third-party software listed below.",
        "Each is the property of its authors and is included under its own",
        "licence, given in full further down.",
        "",
        f"  {'Python ' + sys.version.split()[0]:<28} Python Software Foundation License",
    ]
    missing = []
    full: list[str] = []
    for dist in dists:
        name, version = dist.metadata["Name"], dist.version
        parts.append(f"  {name + ' ' + version:<28} {licence_name(dist)}")
        texts = licence_texts(dist)
        if not texts:
            missing.append(name)
        for text in texts:
            full += [rule, f"{name} {version}", rule, "", text, ""]
    if missing:
        raise SystemExit(f"no licence file found for: {', '.join(missing)}")
    parts += [
        "",
        "lantern.exe is started by PyInstaller's bootloader. PyInstaller is GPL",
        "licensed with an exception that allows programs built with it to be",
        "distributed under any licence (see its licence text below).",
        "",
        rule, f"Python {sys.version.split()[0]}", rule, "",
        python_licence.read_text(encoding="utf-8", errors="replace").strip(), "",
        *full,
    ]
    return "\n".join(parts) + "\n"


# --------------------------------------------------------------------------
# Assemble and zip
# --------------------------------------------------------------------------

def write_text_crlf(path: Path, text: str) -> None:
    """Windows line endings, so the text files read well in any Windows editor."""
    path.write_bytes(text.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8"))


def assemble(frozen: Path) -> Path:
    app = DIST / APP_DIR_NAME
    if DIST.exists():
        shutil.rmtree(DIST)
    shutil.copytree(frozen, app)
    (app / "adventures").mkdir()
    for name in ADVENTURES:
        shutil.copy2(ROOT / "adventures" / name, app / "adventures" / name)
    readme = (PACKAGING / "README.txt").read_text(encoding="utf-8").replace("{version}", __version__)
    write_text_crlf(app / "README.txt", readme)
    write_text_crlf(app / "LICENSE.txt", licence_notice())
    return app


def make_zip(app: Path) -> Path:
    target = DIST / ZIP_NAME
    files = sorted(p for p in app.rglob("*") if p.is_file())
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for path in files:
            zf.write(path, f"{APP_DIR_NAME}/{path.relative_to(app).as_posix()}")
    return target


def main() -> int:
    if sys.platform != "win32":
        print("The Windows download has to be built on Windows.", file=sys.stderr)
        return 2
    frozen = run_pyinstaller()
    app = assemble(frozen)
    target = make_zip(app)
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    size_mb = target.stat().st_size / 1_000_000
    print(f"Built {target} ({size_mb:.1f} MB)")
    print(f"SHA-256 {digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
