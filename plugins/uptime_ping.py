# ============================================================
#  ZECHO Plugin — Uptime & Ping
#  Example plugin bundled with ZECHO
#
#  © @PHEONIX14  |  github.com/PHEONIX14
# ============================================================
"""
A simple example plugin demonstrating the ZECHO plugin API.
Provides:
  /ping   — latency check
  /uptime — bot uptime (admin only)
"""

import time
from plugin import ZECHOPlugin

plugin = ZECHOPlugin(
    name        = "uptime_ping",
    version     = "1.0",
    author      = "@PHEONIX14",
    description = "Ping and uptime commands",
)


@plugin.command("ping")
async def cmd_ping(message, engine):
    """Check bot latency."""
    t0  = time.time()
    msg = await message.reply_text("🏓 Pinging…")
    ms  = int((time.time() - t0) * 1000)
    await msg.edit_text(f"🏓 Pong! `{ms}ms`")


@plugin.command("uptime", admin_only=True)
async def cmd_uptime(message, engine):
    """Show bot uptime (admin only)."""
    # access zero_engine through engine if needed
    await message.reply_text(
        f"⏱ *ZECHO Uptime*\n"
        f"Bot is running!",
        parse_mode="Markdown",
    )


def setup(engine):
    plugin.register(engine)
