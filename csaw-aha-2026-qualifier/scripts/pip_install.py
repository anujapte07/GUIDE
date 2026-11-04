"""
Reusable installer for the oss-cad-suite bundled Python, working around the
broken SSL import (see _ssl_shim.py) so `pip install` actually works.

Usage (from the qualifier/ directory, with the toolchain on PATH):
    & "<oss-cad-suite>\\lib\\python3.exe" scripts\\pip_install.py install openai
    & "<oss-cad-suite>\\lib\\python3.exe" scripts\\pip_install.py install <anything-else>
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _ssl_shim  # noqa: F401 -- must patch _ssl before pip touches ssl

from pip._internal.cli.main import main as _pip_main

if __name__ == "__main__":
    raise SystemExit(_pip_main(sys.argv[1:]))
