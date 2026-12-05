"""Entry point PyInstaller freezes into lantern.exe (the package's own
__main__.py uses relative imports, so it can't be the script itself)."""

import sys

from lantern.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
