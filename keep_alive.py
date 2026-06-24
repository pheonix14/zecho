# ============================================================
#  ZECHO — Keep-Alive Web Server
#  Serves status.html so Render stays awake + UptimeRobot pings
#
#  Signature: ZCH-KA-PH14-2026
# ============================================================
"""
keep_alive.py
~~~~~~~~~~~~~
Spins up a lightweight Flask web server in a background thread.
On Render (free tier) this prevents the dyno from sleeping.

Point UptimeRobot at:   https://your-app.onrender.com/health
Status page lives at:   https://your-app.onrender.com/

Also launches the AWAKE multi-pulse engine (pings other sites + itself)
on a separate WSGI server (port 8085) so the bot never sleeps.
"""

from __future__ import annotations

import os
import sys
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
        "tampered": _state["tampered"],
    }), 200


@app.route("/ping")
def ping():
    """Ultra-light ping for monitoring services."""
    return "pong", 200


# ── AWAKE integration ───────────────────────────────────────
_AWAKE_PORT = 8085
_awake_ready = False

def _start_awake(awake_port: int):
    """Import awake.main to start its ping engine, then launch its WSGI server."""
    global _awake_ready

    awake_dir = os.path.join(os.path.dirname(__file__), "awake")
    if not os.path.isdir(awake_dir):
        _log("AWAKE: Directory not found, skipping")
        return

    sys.path.insert(0, os.path.dirname(awake_dir))
    try:
        import awake.main as awake_mod

        # threads already started at import — PingLoop & SelfPingLoop
        _log("AWAKE: Ping engine threads started (PingLoop + SelfPingLoop)")

        # launch awake WSGI on its own port
        def _run_awake_wsgi():
            from wsgiref.simple_server import make_server
            import logging as _log2
            _log2.getLogger("werkzeug").setLevel(_log2.WARNING)
            _log(f"AWAKE: Dashboard → http://0.0.0.0:{awake_port}")
            with make_server("0.0.0.0", awake_port, awake_mod.app) as srv:
                _awake_ready = True
                srv.serve_forever()

        t = threading.Thread(target=_run_awake_wsgi, daemon=True, name="zecho-awake-wsgi")
        t.start()

    except Exception as e:
        _log(f"AWAKE: Failed to start — {e}")


def _log(msg: str):
    import logging
    logging.getLogger("zecho.keepalive").info(msg)


# ── keep-alive self-pinger ──────────────────────────────────
def _self_ping_loop():
    """Background thread to ping the web app periodically so Render free tier won't sleep."""
    import logging
    logger = logging.getLogger("zecho.keepalive")

    port = int(os.getenv("PORT", 8080))
    time.sleep(15)

    url = os.getenv("RENDER_EXTERNAL_URL") or os.getenv("WEBHOOK_URL") or f"http://127.0.0.1:{port}"
    url = url.rstrip("/")
    ping_url = f"{url}/ping"
    logger.info(f"Self-pinger: Pinging {ping_url} every 10 min")

    import urllib.request
    while True:
        try:
            time.sleep(600)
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
    Start Flask server + AWAKE multi-pulse engine + self-pinger.
    Call this from zero.py before bot.run_polling().
    """
    port = int(os.getenv("PORT", 8080))

    # 1. Flask status server (port 8080)
    def _run():
        import logging as _log
        _log.getLogger("werkzeug").setLevel(_log.WARNING)
        app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False)

    thread = threading.Thread(target=_run, daemon=True, name="zecho-keepalive")
    thread.start()

    # 2. Self-pinger (pings our own /ping)
    pinger = threading.Thread(target=_self_ping_loop, daemon=True, name="zecho-self-pinger")
    pinger.start()

    # 3. AWAKE multi-pulse engine (pings other sites + itself every second)
    _start_awake(_AWAKE_PORT)

    import logging
    logging.getLogger("zecho.keepalive").info(
        f"[{_MODULE_ID}] Keep-alive servers: "
        f"Flask=:{port}  AWAKE=:{_AWAKE_PORT}  PingLoop=active"
    )
