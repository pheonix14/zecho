# -*- coding: utf-8 -*-
# ============================================================
#  ZECHO — Zero  (Main Entry Point)
#  Telegram Bot Management System — Livegram Killer
#
#  © @PHEONIX14  |  github.com/PHEONIX14
#  Signature: ZCH-ZERO-PH14-2026
# ============================================================
from __future__ import annotations

import argparse
import asyncio
import hashlib
import io
import logging
import os
import sys
import time
from pathlib import Path

# Force UTF-8 on Windows so block-art Unicode prints correctly
if sys.platform == "win32" and getattr(sys.stdout, "encoding", "").lower() != "utf-8":
    try:
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
        sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")
    except Exception:
        pass

# ─── Load .env before anything else ─────────────────────────
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    env_path = Path(".env")
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, _, v = line.partition("=")
                os.environ.setdefault(k.strip(), v.strip())

# ── signature ───────────────────────────────────────────────
_AUTHOR    = "@PHEONIX14"
_GITHUB    = "github.com/PHEONIX14"
_MODULE_ID = "ZCH-ZERO-PH14-2026"


# ═══════════════════════════════════════════════════════════
#  ANSI colour helpers
# ═══════════════════════════════════════════════════════════
class _C:
    """ANSI colour codes — gracefully stripped if not a TTY."""
    _tty = hasattr(sys.stdout, "isatty") and sys.stdout.isatty()

    @staticmethod
    def _w(code: str, text: str) -> str:
        if _C._tty:
            return f"\033[{code}m{text}\033[0m"
        return text

    # colours
    RESET   = "\033[0m"
    BLACK   = lambda t: _C._w("30",   t)
    RED     = lambda t: _C._w("91",   t)
    GREEN   = lambda t: _C._w("92",   t)
    YELLOW  = lambda t: _C._w("93",   t)
    BLUE    = lambda t: _C._w("94",   t)
    MAGENTA = lambda t: _C._w("95",   t)
    CYAN    = lambda t: _C._w("96",   t)
    WHITE   = lambda t: _C._w("97",   t)
    BOLD    = lambda t: _C._w("1",    t)
    DIM     = lambda t: _C._w("2",    t)

    # combos
    PURPLE  = lambda t: _C._w("38;5;135", t)
    VIOLET  = lambda t: _C._w("38;5;141", t)
    TEAL    = lambda t: _C._w("38;5;51",  t)
    LIME    = lambda t: _C._w("38;5;118", t)
    ORANGE  = lambda t: _C._w("38;5;214", t)
    PINK    = lambda t: _C._w("38;5;213", t)


# ═══════════════════════════════════════════════════════════
#  Pixelized Banner  (printed once at boot)
# ═══════════════════════════════════════════════════════════
_ZECHO_PIXEL = r"""
██████╗ ██╗  ██╗███████╗ ██████╗██╗  ██╗ ██████╗
╚══███╔╝██║  ██║██╔════╝██╔════╝██║  ██║██╔═══██╗
  ███╔╝ ███████║█████╗  ██║     ███████║██║   ██║
 ███╔╝  ██╔══██║██╔══╝  ██║     ██╔══██║██║   ██║
███████╗██║  ██║███████╗╚██████╗██║  ██║╚██████╔╝
╚══════╝╚═╝  ╚═╝╚══════╝ ╚═════╝╚═╝  ╚═╝ ╚═════╝"""

_PH14_PIXEL = r"""
██████╗ ██╗  ██╗███████╗ ██████╗ ███╗   ██╗██╗██╗  ██╗ ██╗  ██╗
██╔══██╗██║  ██║██╔════╝██╔═══██╗████╗  ██║██║╚██╗██╔╝ ╚██╗██╔╝
██████╔╝███████║█████╗  ██║   ██║██╔██╗ ██║██║ ╚███╔╝   ╚███╔╝
██╔═══╝ ██╔══██║██╔══╝  ██║   ██║██║╚██╗██║██║ ██╔██╗   ██╔██╗
██║     ██║  ██║███████╗╚██████╔╝██║ ╚████║██║██╔╝ ██╗ ██╔╝ ██╗
╚═╝     ╚═╝  ╚═╝╚══════╝ ╚═════╝ ╚═╝  ╚═══╝╚═╝╚═╝  ╚═╝╚═╝  ╚═╝"""


def _print_banner():
    """Print the glorious coloured pixelized boot banner."""
    tty = hasattr(sys.stdout, "isatty") and sys.stdout.isatty()

    def col(code, text):
        return f"\033[{code}m{text}\033[0m" if tty else text

    width = 62
    sep   = col("38;5;240", "─" * width)

    print()
    print(sep)
    print()

    # ZECHO in purple-to-cyan gradient (line by line)
    lines = _ZECHO_PIXEL.strip("\n").splitlines()
    colours = ["38;5;135", "38;5;141", "38;5;147", "38;5;153",
               "38;5;159", "38;5;51"]
    for i, line in enumerate(lines):
        c = colours[min(i, len(colours)-1)]
        print(col(c, "  " + line))

    print()
    # PHEONIX14 in pink gradient
    ph_lines = _PH14_PIXEL.strip("\n").splitlines()
    ph_cols  = ["38;5;213", "38;5;219", "38;5;225", "38;5;219",
                "38;5;213", "38;5;207"]
    for i, line in enumerate(ph_lines):
        c = ph_cols[min(i, len(ph_cols)-1)]
        print(col(c, "  " + line))

    print()
    print(col("38;5;240", "  " + "─" * (width - 2)))

    # taglines
    made   = col("38;5;141", "  ★ MADE BY ")
    author = col("1;38;5;213", "@PHEONIX14")
    gh     = col("38;5;51",  "  github.com/PHEONIX14")
    ver    = col("38;5;240", "  v1.0.0  |  ZCH-ZERO-PH14-2026")
    desc   = col("38;5;147", "  Telegram Bot Management System")
    print(made + author)
    print(gh)
    print(desc)
    print(ver)

    print()
    print(sep)
    print()


# ═══════════════════════════════════════════════════════════
#  Coloured log formatter
# ═══════════════════════════════════════════════════════════
class ZECHOFormatter(logging.Formatter):
    """
    Beautiful colour-coded log formatter.
    ZECHO by @PHEONIX14.
    """

    _LEVEL_CFG = {
        logging.DEBUG:    ("\033[38;5;240m", "DBG",  "38;5;240"),
        logging.INFO:     ("\033[38;5;51m",  "INF",  "38;5;51"),
        logging.WARNING:  ("\033[38;5;214m", "WRN",  "38;5;214"),
        logging.ERROR:    ("\033[91m",        "ERR",  "91"),
        logging.CRITICAL: ("\033[1;91m",      "CRT",  "1;91"),
    }

    _MODULE_COLOUR = "38;5;141"   # purple for module names
    _TIME_COLOUR   = "38;5;240"   # dim grey for timestamps
    _MSG_COLOUR    = "97"         # bright white for messages
    _RESET         = "\033[0m"

    def __init__(self, use_colour: bool = True):
        super().__init__()
        self._col = use_colour and hasattr(sys.stdout, "isatty") and sys.stdout.isatty()

    def _c(self, code: str, text: str) -> str:
        if self._col:
            return f"\033[{code}m{text}{self._RESET}"
        return text

    def format(self, record: logging.LogRecord) -> str:
        level_col, level_tag, lcol = self._LEVEL_CFG.get(
            record.levelno,
            ("\033[97m", "LOG", "97")
        )

        # timestamp
        ts   = self.formatTime(record, "%H:%M:%S")
        ts_s = self._c(self._TIME_COLOUR, ts)

        # level badge
        badge = self._c(lcol, f"[{level_tag}]")

        # module name (strip zecho. prefix for cleanliness)
        name = record.name.replace("zecho.", "")
        name_s = self._c(self._MODULE_COLOUR, f"{name:<20}")

        # message
        msg_s = self._c(self._MSG_COLOUR, record.getMessage())

        # exception
        exc = ""
        if record.exc_info:
            exc = "\n" + self.formatException(record.exc_info)

        return f"{ts_s}  {badge}  {name_s}  {msg_s}{exc}"


class _PlainFormatter(logging.Formatter):
    """Plain formatter for log files (no ANSI codes)."""
    def format(self, record: logging.LogRecord) -> str:
        ts  = self.formatTime(record, "%Y-%m-%d %H:%M:%S")
        lvl = record.levelname[:3]
        return f"{ts}  [{lvl}]  {record.name:<28}  {record.getMessage()}"


# ═══════════════════════════════════════════════════════════
#  Logging setup
# ═══════════════════════════════════════════════════════════
def _setup_logging():
    level_name = os.getenv("LOG_LEVEL", "INFO").upper()
    level      = getattr(logging, level_name, logging.INFO)
    log_file   = os.getenv("LOG_FILE", "logs/zecho.log")

    Path(log_file).parent.mkdir(parents=True, exist_ok=True)

    root = logging.getLogger()
    root.setLevel(level)
    root.handlers.clear()

    # ── console handler (colour) ─────────────────────────────
    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(level)
    ch.setFormatter(ZECHOFormatter(use_colour=True))
    root.addHandler(ch)

    # ── file handler (plain) ─────────────────────────────────
    try:
        fh = logging.FileHandler(log_file, encoding="utf-8")
        fh.setLevel(level)
        fh.setFormatter(_PlainFormatter())
        root.addHandler(fh)
    except OSError:
        pass

    # suppress noisy third-party loggers
    for noisy in ("httpx", "telegram", "urllib3", "werkzeug"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


log = logging.getLogger("zecho.zero")


# ═══════════════════════════════════════════════════════════
#  Self-integrity check
# ═══════════════════════════════════════════════════════════
def _self_check():
    required = ["engine.py", "zeroengine.py", "manager.py", "plugin.py"]
    missing  = [f for f in required if not Path(f).exists()]
    if missing:
        msg = (
            f"\n{'━'*60}\n"
            f"  ZECHO INTEGRITY VIOLATION\n"
            f"  Missing files: {missing}\n"
            f"  This bot is protected by {_AUTHOR}\n"
            f"  {_GITHUB}\n"
            f"  Module: {_MODULE_ID}\n"
            f"{'━'*60}\n"
        )
        print(msg, file=sys.stderr)
        raise RuntimeError(
            f"Missing critical files {missing} — "
            f"This bot is owned by {_AUTHOR} ({_GITHUB})"
        )


# ═══════════════════════════════════════════════════════════
#  Startup info lines (printed after banner)
# ═══════════════════════════════════════════════════════════
def _startup_lines():
    tty  = hasattr(sys.stdout, "isatty") and sys.stdout.isatty()
    def c(code, t): return f"\033[{code}m{t}\033[0m" if tty else t

    token = os.getenv("BOT_TOKEN", "")
    masked = token[:10] + "…" + token[-5:] if len(token) > 15 else "NOT SET"
    admins = os.getenv("ADMIN_IDS", "NOT SET")
    port   = os.getenv("PORT", "8080")

    log.info(c("38;5;51",  f"┌── ZECHO starting ──────────────────────────────────────"))
    log.info(c("38;5;141", f"│  Author  : {_AUTHOR}"))
    log.info(c("38;5;51",  f"│  GitHub  : {_GITHUB}"))
    log.info(c("38;5;240", f"│  Module  : {_MODULE_ID}"))
    log.info(c("38;5;51",  f"│  Token   : {masked}"))
    log.info(c("38;5;141", f"│  Admins  : {admins}"))
    log.info(c("38;5;240", f"│  Port    : {port}  (keep-alive)"))
    log.info(c("38;5;51",  f"└────────────────────────────────────────────────────────"))


# ═══════════════════════════════════════════════════════════
#  Main bot orchestrator
# ═══════════════════════════════════════════════════════════
class ZECHO:
    """
    Root orchestrator for the ZECHO bot system.

    Author    : @PHEONIX14  |  github.com/PHEONIX14
    Module ID : ZCH-ZERO-PH14-2026
    """

    def __init__(self):
        # ── Required config ──────────────────────────────────
        self._token = os.getenv("BOT_TOKEN", "")
        if not self._token:
            raise ValueError(
                f"BOT_TOKEN is not set in .env — {_AUTHOR} requires a valid token."
            )

        raw_admins   = os.getenv("ADMIN_IDS", "")
        self._admins = [
            int(x.strip()) for x in raw_admins.split(",") if x.strip().isdigit()
        ]

        # ── Optional config (hardcoded sensible defaults) ────
        self._db_back = "json"
        self._db_path = "data/zecho.json"
        self._rate    = 10
        self._flood   = 3
        self._wh_url  = os.getenv("WEBHOOK_URL", "")
        self._wh_port = int(os.getenv("PORT", "8080"))

        # ── Build components ─────────────────────────────────
        from manager      import Manager
        from plugin       import PluginLoader
        from engine       import Engine
        from zeroengine   import ZeroEngine

        self._manager  = Manager(self._db_back, self._db_path)
        self._loader   = PluginLoader("plugins")
        self._engine   = Engine(
            token      = self._token,
            manager    = self._manager,
            loader     = self._loader,
            admins     = self._admins,
            rate_limit = self._rate,
            flood_wait = self._flood,
        )
        self._zero_eng = ZeroEngine(self._engine, base_dir=".")

    # ── lifecycle ────────────────────────────────────────────
    async def _post_init(self, application):
        from telegram.ext import Application

        # integrity snapshot (taken AFTER all files are loaded)
        self._zero_eng.snapshot()

        # push initial stats to the web status page
        self._push_stats()

        # load plugins
        self._loader.load_all(self._engine)

        # startup notification to admins
        await self._zero_eng.on_startup(application.bot, self._admins)

        log.info(
            f"┌── BOT LIVE ─────────────────────────────────────────\n"
            f"│  {_AUTHOR}  |  {_GITHUB}\n"
            f"└────────────────────────────────────────────────────"
        )

    async def _post_shutdown(self, application):
        await self._zero_eng.on_shutdown()

    def _push_stats(self):
        """Sync bot stats into the keep-alive web layer."""
        try:
            from keep_alive import update_state
            s = self._manager.stats()
            update_state(**s, tampered=self._zero_eng.is_tampered())
        except Exception:
            pass

    # ── run ──────────────────────────────────────────────────
    def run(self, webhook: bool = False):
        # ── 1. Beautiful banner ──────────────────────────────
        _print_banner()

        # ── 2. Integrity check ───────────────────────────────
        _self_check()

        # ── 3. Startup info lines ────────────────────────────
        _startup_lines()

        # ── 4. Keep-alive web server ─────────────────────────
        try:
            from keep_alive import keep_alive
            keep_alive()
            log.info("Keep-alive server started — status page is live")
        except Exception as e:
            log.warning(f"Keep-alive unavailable: {e}")

        # ── 5. Build PTB application ─────────────────────────
        app = self._engine.build()
        app.post_init     = self._post_init
        app.post_shutdown = self._post_shutdown

        # ── 6. Run ───────────────────────────────────────────
        if webhook and self._wh_url:
            log.info(f"Starting WEBHOOK mode  |  port={self._wh_port}")
            app.run_webhook(
                listen      = "0.0.0.0",
                port        = self._wh_port,
                url_path    = self._token,
                webhook_url = f"{self._wh_url}/{self._token}",
            )
        else:
            log.info("Starting POLLING mode — bot is listening for updates")
            app.run_polling(drop_pending_updates=True)

    @staticmethod
    def signature() -> str:
        return f"Module: {_MODULE_ID}  Author: {_AUTHOR}  {_GITHUB}"


# ═══════════════════════════════════════════════════════════
#  Entry point
# ═══════════════════════════════════════════════════════════
def main():
    _setup_logging()

    parser = argparse.ArgumentParser(
        description="ZECHO — Telegram Bot Management System",
        epilog=f"Made by {_AUTHOR} ({_GITHUB})",
    )
    parser.add_argument(
        "--webhook",
        action="store_true",
        help="Run in webhook mode instead of polling",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"ZECHO v1.0.0 by {_AUTHOR}",
    )
    args = parser.parse_args()

    try:
        bot = ZECHO()
        bot.run(webhook=args.webhook)
    except KeyboardInterrupt:
        log.info(f"Stopped by user — {_AUTHOR}")
    except Exception as exc:
        log.critical(f"Fatal: {exc} — {_AUTHOR}", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
