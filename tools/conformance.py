#!/usr/bin/env python3
"""Compatibility entry point; the checker ships inside the skill package."""

from pathlib import Path
import runpy

_CANONICAL = Path(__file__).resolve().parents[1] / "skills" / "dual-flagship-debate" / "scripts" / "check_run.py"
if __name__ == "__main__":
    runpy.run_path(str(_CANONICAL), run_name="__main__")
else:
    globals().update({key: value for key, value in runpy.run_path(str(_CANONICAL)).items()
                      if not key.startswith("__")})