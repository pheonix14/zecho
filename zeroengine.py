# ============================================================
#  ZECHO — Zero Engine  (Advanced Orchestration Layer)
#  Handles: integrity checks, middleware, hooks, telemetry
#
#  © @PHEONIX14  |  github.com/PHEONIX14
#  Signature: ZCH-ZEG-PH14-2026
# ============================================================
"""
ZECHO ZeroEngine
~~~~~~~~~~~~~~~~
Advanced orchestration on top of Engine.  Responsible for:

  • Startup integrity verification of all ZECHO modules
  • Tamper detection & owner broadcast
  • Async hook system  (pre/post message, pre/post command)
  • Telemetry & uptime tracking
  • Graceful shutdown with state persistence
  • Scheduled task runner

Anti-tamper clause:
    If any core file hash mismatches, every admin message
    will be prefixed with:
        "⚠️ ZECHO TAMPER DETECTED — @PHEONIX14"
    until hashes are restored.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from telegram import Bot
from telegram.constants import ParseMode
from telegram.error import TelegramError

# ── signature ───────────────────────────────────────────────
_AUTHOR    = "@PHEONIX14"
_GITHUB    = "github.com/PHEONIX14"
_MODULE_ID = "ZCH-ZEG-PH14-2026"
_OWNER_TAG = "@PHEONIX14  |  github.com/PHEONIX14"
# ────────────────────────────────────────────────────────────

log = logging.getLogger("zecho.zeroengine")


# ═══════════════════════════════════════════════════════════
#  File integrity
# ═══════════════════════════════════════════════════════════
_CORE_FILES = [
    "zero.py",
    "engine.py",
    "zeroengine.py",
    "manager.py",
    "plugin.py",
]

def _file_hash(path: str) -> str:
    p = Path(path)
    if not p.exists():
        return "MISSING"
    return hashlib.sha256(p.read_bytes()).hexdigest()

def _build_manifest(base: str = ".") -> Dict[str, str]:
    return {f: _file_hash(os.path.join(base, f)) for f in _CORE_FILES}


# ═══════════════════════════════════════════════════════════
#  Scheduled Task
# ═══════════════════════════════════════════════════════════
class ScheduledTask:
    def __init__(self, name: str, coro: Callable, interval: float):
        self.name     = name
        self.coro     = coro
        self.interval = interval
        self._task: Optional[asyncio.Task] = None

    async def _loop(self):
        while True:
            try:
                await self.coro()
            except Exception as e:
                log.error(f"ScheduledTask '{self.name}' error: {e}")
            await asyncio.sleep(self.interval)

    def start(self):
        self._task = asyncio.ensure_future(self._loop())
        log.info(f"[{_MODULE_ID}] ScheduledTask '{self.name}' started  (every {self.interval}s)")

    def stop(self):
        if self._task:
            self._task.cancel()


# ═══════════════════════════════════════════════════════════
#  ZeroEngine
# ═══════════════════════════════════════════════════════════
class ZeroEngine:
    """
    ZECHO ZeroEngine — Advanced orchestration & integrity layer.

    Author    : @PHEONIX14  |  github.com/PHEONIX14
    Module ID : ZCH-ZEG-PH14-2026
    """

    def __init__(self, engine: Any, base_dir: str = "."):
        self._engine    = engine
        self._base      = base_dir
        self._start_ts  = time.time()
        self._tampered  = False
        self._manifest: Dict[str, str] = {}
        self._tasks:    List[ScheduledTask] = []
        self._hooks: Dict[str, List[Callable]] = {
            "pre_message":  [],
            "post_message": [],
            "pre_command":  [],
            "post_command": [],
            "startup":      [],
            "shutdown":     [],
        }

    # ── signature ────────────────────────────────────────────
    @staticmethod
    def signature() -> str:
        return f"Module: {_MODULE_ID}  Author: {_AUTHOR}  {_GITHUB}"

    # ═══════════════════════════════════════════════════════
    #  Integrity
    # ═══════════════════════════════════════════════════════
    def snapshot(self):
        """Take a baseline integrity snapshot."""
        self._manifest = _build_manifest(self._base)
        log.info(f"[{_MODULE_ID}] Integrity snapshot taken — {len(self._manifest)} files")
        for fname, h in self._manifest.items():
            log.debug(f"  {fname}: {h[:16]}…")

    def verify(self) -> Tuple[bool, List[str]]:
        """
        Verify current hashes against snapshot.
        Returns (ok, list_of_changed_files).
        """
        if not self._manifest:
            return True, []   # no baseline yet
        current = _build_manifest(self._base)
        changed = []
        for fname in _CORE_FILES:
            if current.get(fname) != self._manifest.get(fname):
                changed.append(fname)
                if current.get(fname) == "MISSING":
                    log.critical(
                        f"[TAMPER] {fname} is MISSING — "
                        f"Owner: {_OWNER_TAG}"
                    )
                else:
                    log.warning(
                        f"[TAMPER] {fname} modified — "
                        f"Owner: {_OWNER_TAG}"
                    )
        ok = len(changed) == 0
        if not ok:
            self._tampered = True
        return ok, changed

    def is_tampered(self) -> bool:
        return self._tampered

    def tamper_banner(self) -> str:
        return (
            f"⚠️ *ZECHO INTEGRITY VIOLATION*\n"
            f"Unauthorized modification detected.\n"
            f"This bot is owned by *{_AUTHOR}*\n"
            f"🔗 {_GITHUB}"
        )

    async def broadcast_tamper_alert(self, bot: Bot, admins: List[int], changed: List[str]):
        text = (
            f"🚨 *ZECHO TAMPER ALERT*\n\n"
            f"Modified/missing files:\n"
            + "\n".join(f"  • `{f}`" for f in changed)
            + f"\n\n*This bot is protected by {_AUTHOR}*\n"
            f"🔗 `{_GITHUB}`\n"
            f"Module: `{_MODULE_ID}`"
        )
        for aid in admins:
            try:
                await bot.send_message(aid, text, parse_mode=ParseMode.MARKDOWN)
            except TelegramError:
                pass

    # ═══════════════════════════════════════════════════════
    #  Hook system
    # ═══════════════════════════════════════════════════════
    def hook(self, event: str):
        """Decorator to register a hook for a lifecycle event."""
        def decorator(func: Callable) -> Callable:
            if event in self._hooks:
                self._hooks[event].append(func)
            else:
                log.warning(f"Unknown hook event: '{event}'")
            return func
        return decorator

    async def _fire(self, event: str, *args, **kwargs):
        for fn in self._hooks.get(event, []):
            try:
                result = fn(*args, **kwargs)
                if asyncio.iscoroutine(result):
                    await result
            except Exception as e:
                log.error(f"Hook '{event}' error in {fn.__name__}: {e}")

    # ═══════════════════════════════════════════════════════
    #  Scheduled tasks
    # ═══════════════════════════════════════════════════════
    def schedule(self, name: str, interval: float):
        """Decorator to schedule a coroutine as a recurring task."""
        def decorator(func: Callable) -> Callable:
            self._tasks.append(ScheduledTask(name, func, interval))
            return func
        return decorator

    def add_task(self, name: str, coro: Callable, interval: float):
        self._tasks.append(ScheduledTask(name, coro, interval))

    def start_tasks(self):
        for t in self._tasks:
            t.start()

    def stop_tasks(self):
        for t in self._tasks:
            t.stop()

    # ═══════════════════════════════════════════════════════
    #  Uptime & telemetry
    # ═══════════════════════════════════════════════════════
    def uptime(self) -> str:
        delta = int(time.time() - self._start_ts)
        h, r  = divmod(delta, 3600)
        m, s  = divmod(r, 60)
        return f"{h}h {m}m {s}s"

    def uptime_seconds(self) -> float:
        return time.time() - self._start_ts

    def telemetry(self) -> Dict[str, Any]:
        stats = self._engine.manager.stats()
        return {
            "uptime":         self.uptime(),
            "started_at":     datetime.fromtimestamp(self._start_ts, tz=timezone.utc).isoformat(),
            "tampered":       self._tampered,
            "author":         _AUTHOR,
            "github":         _GITHUB,
            "module_id":      _MODULE_ID,
            **stats,
        }

    # ═══════════════════════════════════════════════════════
    #  Startup / shutdown
    # ═══════════════════════════════════════════════════════
    async def on_startup(self, bot: Bot, admins: List[int]):
        log.info(f"[{_MODULE_ID}] ZeroEngine startup  —  {_OWNER_TAG}")

        # integrity check
        ok, changed = self.verify()
        if not ok:
            await self.broadcast_tamper_alert(bot, admins, changed)

        # fire startup hooks
        await self._fire("startup", self._engine)

        # start scheduled tasks
        self.start_tasks()

        # notify admins
        tel = self.telemetry()
        msg = (
            f"⚡ *ZECHO Online*\n\n"
            f"• Uptime    : `{tel['uptime']}`\n"
            f"• Users     : `{tel['total_users']}`\n"
            f"• Integrity : {'✅ OK' if not self._tampered else '⚠️ VIOLATED'}\n"
            f"• Author    : `{_AUTHOR}`\n"
            f"\n_Type /help for commands_"
        )
        for aid in admins:
            try:
                await bot.send_message(aid, msg, parse_mode=ParseMode.MARKDOWN)
            except TelegramError:
                pass

    async def on_shutdown(self):
        log.info(f"[{_MODULE_ID}] ZeroEngine shutdown  —  {_OWNER_TAG}")
        await self._fire("shutdown", self._engine)
        self.stop_tasks()

    # ═══════════════════════════════════════════════════════
    #  Integrity-aware message prefix
    # ═══════════════════════════════════════════════════════
    def wrap_text(self, text: str) -> str:
        """Prepend tamper banner to every admin notification when tampered."""
        if self._tampered:
            return f"{self.tamper_banner()}\n\n{text}"
        return text
