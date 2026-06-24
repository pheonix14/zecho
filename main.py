# -*- coding: utf-8 -*-
# ==============================================================
#  ZECHO  --  main.py
#  Render / GitHub deployment entry point
#
#  MADE BY  PHEONIX14  |  github.com/PHEONIX14
#  Signature : ZCH-MAIN-PH14-2026
# ==============================================================
"""
This is the ONLY file Render calls.
  start command : python main.py

It boots the keep-alive web server first (so Render's health
check passes immediately), then starts the Telegram bot.
"""

import io
import os
import sys

# -- Force UTF-8 everywhere (critical for Render + Windows dev)
if hasattr(sys.stdout, "buffer"):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer,
                                  encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "buffer"):
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer,
                                  encoding="utf-8", errors="replace")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

# -- Load .env (ignored on Render where vars are injected)
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    from pathlib import Path
    _e = Path(".env")
    if _e.exists():
        for _l in _e.read_text(encoding="utf-8").splitlines():
            _l = _l.strip()
            if _l and not _l.startswith("#") and "=" in _l:
                k, _, v = _l.partition("=")
                os.environ.setdefault(k.strip(), v.strip())

# -- Run
from zero import main          # noqa: E402  (env must be loaded first)

if __name__ == "__main__":
    main()
