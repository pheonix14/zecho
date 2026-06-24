# ============================================================
#  ZECHO — Keep-Alive Web Server
#  Serves status.html so Render stays awake + UptimeRobot pings
#
#  © @PHEONIX14  |  github.com/PHEONIX14
#  Signature: ZCH-KA-PH14-2026
# ============================================================
"""
keep_alive.py
~~~~~~~~~~~~~
Spins up a lightweight Flask web server in a background thread.
On Render (free tier) this prevents the dyno from sleeping.

Point UptimeRobot at:   https://your-app.onrender.com/health
Status page lives at:   https://your-app.onrender.com/

Author : @PHEONIX14  |  github.com/PHEONIX14
"""

from __future__ import annotations

import os
import threading
import time
from datetime import datetime, timezone
from typing import Any, Dict

from flask import Flask, jsonify, render_template

# ── signature ───────────────────────────────────────────────
_AUTHOR    = "@PHEONIX14"
_GITHUB    = "github.com/PHEONIX14"
_MODULE_ID = "ZCH-KA-PH14-2026"
# ────────────────────────────────────────────────────────────

app = Flask(__name__, template_folder="templates")

# ── shared state (written by the bot, read by Flask) ────────
_state: Dict[str, Any] = {
    "alive":      True,
    "started_at": time.time(),
    "bot_name":   os.getenv("BOT_NAME",     "ZECHO"),
    "bot_user":   os.getenv("BOT_USERNAME", "WDWEFQ3BOT"),
    "author":     _AUTHOR,
    "github":     _GITHUB,
    "version":    "1.0.0",
    # filled in by the bot at runtime
    "total_users":   0,
    "active_today":  0,
    "total_messages":0,
    "broadcasts":    0,
    "uptime":        "0h 0m 0s",
    "tampered":      False,
}


def update_state(**kwargs):
    """Called by the bot to push live stats into the web layer."""
    _state.update(kwargs)


def _uptime_str() -> str:
    delta = int(time.time() - _state["started_at"])
    h, r  = divmod(delta, 3600)
    m, s  = divmod(r, 60)
    return f"{h}h {m}m {s}s"


# ── routes ───────────────────────────────────────────────────
@app.route("/")
def status_page():
    """Human-readable status page — rendered from templates/status.html."""
    ctx = dict(_state)
    ctx["uptime"]     = _uptime_str()
    ctx["timestamp"]  = datetime.now(tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    return render_template("status.html", **ctx)


@app.route("/health")
def health():
    """
    JSON health endpoint — point UptimeRobot here.
    Returns 200 while bot is running.
    """
    return jsonify({
        "status":   "alive",
        "bot":      _state["bot_name"],
        "uptime":   _uptime_str(),
        "author":   _AUTHOR,
        "tampered": _state["tampered"],
    }), 200


@app.route("/ping")
def ping():
    """Ultra-light ping for monitoring services."""
    return "pong", 200


def _self_ping_loop():
    """Background thread to ping the web app periodically so Render free tier won't sleep."""
    time.sleep(15)

    url = os.getenv("RENDER_EXTERNAL_URL") or os.getenv("WEBHOOK_URL")
    import logging
    logger = logging.getLogger("zecho.keepalive")

    if not url:
        logger.warning("Self-pinger: Neither RENDER_EXTERNAL_URL nor WEBHOOK_URL is set. Cannot ping self.")
        return

    url = url.rstrip("/")
    ping_url = f"{url}/ping"
    logger.info(f"Self-pinger: Active. Pinging {ping_url} every 10 minutes to stay awake.")

    import urllib.request
    while True:
        try:
            time.sleep(600)
            logger.info("Self-pinger: Ping target...")
            req = urllib.request.Request(
                ping_url,
                headers={"User-Agent": "ZECHO-Self-Pinger/1.0.0"}
            )
            with urllib.request.urlopen(req, timeout=10) as response:
                if response.status == 200:
                    logger.info("Self-pinger: Ping successful.")
                else:
                    logger.warning(f"Self-pinger: Ping returned status {response.status}")
        except Exception as e:
            logger.error(f"Self-pinger error: {e}")


# ── launcher ─────────────────────────────────────────────────
def keep_alive():
    """
    Start the Flask server in a daemon thread.
    Call this from zero.py before bot.run_polling().
    """
    port = int(os.getenv("PORT", 8080))

    def _run():
        # suppress Flask's noisy startup banner
        import logging as _log
        _log.getLogger("werkzeug").setLevel(_log.WARNING)
        app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False)

    thread = threading.Thread(target=_run, daemon=True, name="zecho-keepalive")
    thread.start()

    pinger = threading.Thread(target=_self_ping_loop, daemon=True, name="zecho-self-pinger")
    pinger.start()

    import logging
    logging.getLogger("zecho.keepalive").info(
        f"[{_MODULE_ID}] Keep-alive server started on :{port}  —  {_AUTHOR}"
    )
