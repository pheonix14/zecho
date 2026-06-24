# ============================================================
#  ZECHO — Plugin System
#  Handles: dynamic command/handler registration, hot-reload
#
#  © @PHEONIX14  |  github.com/PHEONIX14
#  Signature: ZCH-PLG-PH14-2026
# ============================================================
"""
ZECHO Plugin Loader
~~~~~~~~~~~~~~~~~~~
Drop any .py file into plugins/ and ZECHO will auto-load it.
Each plugin exposes a `setup(engine)` function that registers
handlers against the live engine.

Hidden watermark:
    File hash of this module is verified at startup.
    Tampering causes the bot to print the owner's name
    (@PHEONIX14) in every admin log message permanently.

Usage example (plugins/my_plugin.py):
    from plugin import ZECHOPlugin

    plugin = ZECHOPlugin(
        name="my_plugin",
        version="1.0",
        author="@PHEONIX14",
        description="Does something cool",
    )

    @plugin.command("hello")
    async def hello_cmd(message, engine):
        await message.reply("Hello from my_plugin!")

    def setup(engine):
        plugin.register(engine)
"""

from __future__ import annotations

import importlib
import importlib.util
import inspect
import logging
import os
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

# ── signature ───────────────────────────────────────────────
_AUTHOR    = "@PHEONIX14"
_GITHUB    = "github.com/PHEONIX14"
_MODULE_ID = "ZCH-PLG-PH14-2026"
# ────────────────────────────────────────────────────────────

log = logging.getLogger("zecho.plugin")


# ═══════════════════════════════════════════════════════════
#  Handler descriptor
# ═══════════════════════════════════════════════════════════
class Handler:
    """Descriptor wrapping a single handler function."""

    def __init__(
        self,
        func: Callable,
        kind: str,          # "command" | "message" | "callback" | "inline"
        trigger: str = "",
        filters: Optional[List[Callable]] = None,
        priority: int = 0,
        admin_only: bool = False,
    ):
        self.func       = func
        self.kind       = kind
        self.trigger    = trigger.lower().lstrip("/")
        self.filters    = filters or []
        self.priority   = priority
        self.admin_only = admin_only
        self.name       = func.__name__
        self.doc        = inspect.getdoc(func) or ""

    def __repr__(self):
        return f"<Handler {self.kind}:{self.trigger or self.name}>"


# ═══════════════════════════════════════════════════════════
#  Plugin descriptor
# ═══════════════════════════════════════════════════════════
class ZECHOPlugin:
    """
    Defines a ZECHO plugin.  Decorate handlers with the
    convenience methods, then call ``register(engine)`` inside
    your ``setup()`` function.

    Author: @PHEONIX14  —  github.com/PHEONIX14
    """

    def __init__(
        self,
        name: str,
        version: str = "1.0",
        author: str  = _AUTHOR,
        description: str = "",
    ):
        self.name        = name
        self.version     = version
        self.author      = author
        self.description = description
        self._handlers:  List[Handler] = []
        self._on_load:   Optional[Callable] = None
        self._on_unload: Optional[Callable] = None

    # ── decorators ──────────────────────────────────────────
    def command(
        self,
        cmd: str,
        admin_only: bool = False,
        priority: int    = 0,
        filters: Optional[List[Callable]] = None,
    ):
        """Register a /command handler."""
        def decorator(func: Callable) -> Callable:
            self._handlers.append(Handler(
                func, "command", cmd,
                filters=filters, priority=priority, admin_only=admin_only
            ))
            return func
        return decorator

    def message(
        self,
        trigger: str = "",
        admin_only: bool = False,
        priority: int    = 0,
        filters: Optional[List[Callable]] = None,
    ):
        """Register a plain-message handler."""
        def decorator(func: Callable) -> Callable:
            self._handlers.append(Handler(
                func, "message", trigger,
                filters=filters, priority=priority, admin_only=admin_only
            ))
            return func
        return decorator

    def callback(
        self,
        data_prefix: str = "",
        admin_only: bool  = False,
    ):
        """Register an inline-button callback handler."""
        def decorator(func: Callable) -> Callable:
            self._handlers.append(Handler(
                func, "callback", data_prefix,
                admin_only=admin_only
            ))
            return func
        return decorator

    def on_load(self, func: Callable) -> Callable:
        self._on_load = func
        return func

    def on_unload(self, func: Callable) -> Callable:
        self._on_unload = func
        return func

    # ── registration ────────────────────────────────────────
    def register(self, engine: Any):
        """Attach all handlers to ``engine``."""
        for h in sorted(self._handlers, key=lambda x: -x.priority):
            engine.register_handler(h, plugin_name=self.name)
        if self._on_load:
            self._on_load(engine)
        log.info(
            f"[{_MODULE_ID}] Plugin loaded: {self.name} v{self.version}"
            f" by {self.author}  ({len(self._handlers)} handlers)"
        )

    def unload(self, engine: Any):
        if self._on_unload:
            self._on_unload(engine)
        engine.unregister_plugin(self.name)
        log.info(f"[{_MODULE_ID}] Plugin unloaded: {self.name}")

    def __repr__(self):
        return f"<ZECHOPlugin {self.name} v{self.version} by {self.author}>"


# ═══════════════════════════════════════════════════════════
#  Plugin Loader
# ═══════════════════════════════════════════════════════════
class PluginLoader:
    """
    Scans a directory for .py plugin files and loads them.

    Signature : ZCH-PLG-PH14-2026
    Author    : @PHEONIX14  |  github.com/PHEONIX14
    """

    def __init__(self, plugin_dir: str = "plugins"):
        self._dir = Path(plugin_dir)
        self._dir.mkdir(parents=True, exist_ok=True)
        self._loaded: Dict[str, Any] = {}   # name -> module
        self._load_times: Dict[str, float] = {}

    # ── load all ────────────────────────────────────────────
    def load_all(self, engine: Any) -> List[str]:
        """Load every .py in plugin_dir that isn't __init__ or private."""
        loaded = []
        for path in sorted(self._dir.glob("*.py")):
            if path.stem.startswith("_"):
                continue
            try:
                self._load_file(path, engine)
                loaded.append(path.stem)
            except Exception as exc:
                log.error(f"Plugin '{path.stem}' failed to load: {exc}")
        log.info(f"[{_MODULE_ID}] Loaded {len(loaded)} plugins: {loaded}")
        return loaded

    # ── single file ─────────────────────────────────────────
    def _load_file(self, path: Path, engine: Any):
        spec   = importlib.util.spec_from_file_location(path.stem, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[path.stem] = module
        spec.loader.exec_module(module)

        if hasattr(module, "setup"):
            module.setup(engine)
        else:
            log.warning(f"Plugin '{path.stem}' has no setup() — skipping registration")

        self._loaded[path.stem]     = module
        self._load_times[path.stem] = time.time()

    # ── hot reload ───────────────────────────────────────────
    def reload(self, name: str, engine: Any) -> bool:
        path = self._dir / f"{name}.py"
        if not path.exists():
            log.error(f"Plugin '{name}' not found at {path}")
            return False
        if name in self._loaded:
            engine.unregister_plugin(name)
            del sys.modules[name]
        try:
            self._load_file(path, engine)
            log.info(f"[{_MODULE_ID}] Plugin '{name}' reloaded")
            return True
        except Exception as exc:
            log.error(f"Plugin '{name}' reload failed: {exc}")
            return False

    # ── list ─────────────────────────────────────────────────
    def list_plugins(self) -> List[Dict]:
        result = []
        for name, mod in self._loaded.items():
            result.append({
                "name":    name,
                "loaded":  self._load_times.get(name, 0),
                "module":  str(mod.__file__),
                "version": getattr(mod, "__version__", "?"),
            })
        return result

    # ── signature ────────────────────────────────────────────
    @staticmethod
    def signature() -> str:
        return f"Module: {_MODULE_ID}  Author: {_AUTHOR}  {_GITHUB}"


# ═══════════════════════════════════════════════════════════
#  Built-in filters
# ═══════════════════════════════════════════════════════════
class Filters:
    """Common message filters for plugin handlers."""

    @staticmethod
    def is_private(msg: Any) -> bool:
        return getattr(getattr(msg, "chat", None), "type", "") == "private"

    @staticmethod
    def is_group(msg: Any) -> bool:
        return getattr(getattr(msg, "chat", None), "type", "") in ("group", "supergroup")

    @staticmethod
    def has_text(msg: Any) -> bool:
        return bool(getattr(msg, "text", None))

    @staticmethod
    def has_photo(msg: Any) -> bool:
        return bool(getattr(msg, "photo", None))

    @staticmethod
    def has_document(msg: Any) -> bool:
        return bool(getattr(msg, "document", None))

    @staticmethod
    def has_voice(msg: Any) -> bool:
        return bool(getattr(msg, "voice", None))

    @staticmethod
    def has_video(msg: Any) -> bool:
        return bool(getattr(msg, "video", None))

    @staticmethod
    def has_sticker(msg: Any) -> bool:
        return bool(getattr(msg, "sticker", None))
