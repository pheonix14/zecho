# -*- coding: utf-8 -*-
# ==============================================================
#  ZECHO  --  engine.py
#  Core bot engine: routing, forwarding, commands, rate-limit
#
#  Signature : ZCH-ENG-PH14-2026
# ==============================================================
"""
ZECHO Engine
~~~~~~~~~~~~
Central Telegram bot routing layer (python-telegram-bot 21.x).

Responsibilities:
  * Message forwarding  user -> admin inbox
  * Reply routing       admin -> user (thread map)
  * Rate-limiting       flood guard per user
  * Middleware stack
  * Broadcast engine
  * All built-in command handlers

Symbol legend used in bot messages (NO emojis):
  [◆]  general item / bullet
  [►]  action / direction
  [◈]  admin / privileged
  [⊕]  success / added
  [⊗]  error / banned / blocked
  [∞]  broadcast
  [◉]  status / live
  [▲]  warning
  [▸]  sub-item


"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from pathlib import Path
from datetime import datetime, timezone
from collections import defaultdict, deque
from typing import Any, Callable, Dict, List, Optional, Tuple

from telegram import (
    Bot,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    Update,
)
from telegram.constants import ParseMode
from telegram.error import Conflict, Forbidden, TelegramError
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from manager import Manager
from plugin import Handler, PluginLoader

# ── signature ────────────────────────────────────────────────
_AUTHOR    = "PHEONIX14"
_GITHUB    = "github.com/PHEONIX14"
_MODULE_ID = "ZCH-ENG-PH14-2026"
# ─────────────────────────────────────────────────────────────

log = logging.getLogger("zecho.engine")


def _upsert_env_admin_id(uid: int, env_path: Optional[Path] = None) -> str:
    """Persist ``uid`` into ``ADMIN_IDS`` inside the target ``.env`` file."""
    path = Path(env_path) if env_path is not None else Path(os.getenv("ENV_FILE", ".env"))
    uid_str = str(int(uid))
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []

    updated = False
    joined = uid_str
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in line:
            continue
        key, _, raw_val = line.partition("=")
        if key.strip() != "ADMIN_IDS":
            continue
        # Strip surrounding quotes when parsing existing comma-separated IDs.
        cleaned = raw_val.strip().strip("'\"")
        ids = [tok.strip() for tok in cleaned.split(",") if tok.strip()]
        if uid_str not in ids:
            ids.append(uid_str)
        joined = ",".join(ids)
        lines[idx] = f"ADMIN_IDS={joined}"
        updated = True
        break

    if not updated:
        lines.append(f"ADMIN_IDS={uid_str}")
        joined = uid_str

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.environ["ADMIN_IDS"] = joined
    return joined


# =============================================================
#  Rate-limiter  (sliding window per user)
# =============================================================
class _RateLimiter:
    def __init__(self, max_messages: int = 10, window: int = 60):
        self._max = max_messages
        self._win = window
        self._windows: Dict[int, deque] = defaultdict(deque)

    def allow(self, uid: int) -> bool:
        now = time.time()
        q   = self._windows[uid]
        while q and now - q[0] > self._win:
            q.popleft()
        if len(q) >= self._max:
            return False
        q.append(now)
        return True


# =============================================================
#  Engine
# =============================================================
class Engine:
    """
    ZECHO Core Engine.

    Module   ZCH-ENG-PH14-2026
    """

    # -- all-symbol markers (zero emojis) ---------------------
    S_BRAND   = "[✦ ZECHO]"
    S_ADMIN   = "[◈ ADMIN]"
    S_MSG     = "[◆ MSG]"
    S_BAN     = "[⊗ BAN]"
    S_UNBAN   = "[⊕ UNBAN]"
    S_BCAST   = "[∞ BROADCAST]"
    S_OK      = "[⊕]"
    S_ERR     = "[⊗]"
    S_WARN    = "[▲]"
    S_NOTE    = "[◇ NOTE]"
    S_USER    = "[◆ USER]"
    S_STAT    = "[◉ STATS]"
    S_PLG     = "[◈ PLUGIN]"
    S_SIG     = "[✦ SIG]"
    S_ALERT   = "[▲▲ ALERT]"

    def __init__(
        self,
        token:      str,
        manager:    Manager,
        loader:     PluginLoader,
        admins:     List[int],
        rate_limit: int = 10,
        flood_wait: int = 3,
    ):
        self._token   = token
        self.manager  = manager
        self.loader   = loader
        self._admins  = admins
        self._rl      = _RateLimiter(rate_limit, 60)
        self._flood   = flood_wait

        self._handlers:   Dict[str, List[Tuple[Handler, str]]] = defaultdict(list)
        self._middleware: List[Callable] = []
        self._app: Optional[Application] = None
        self._seen_updates: set = set()

    @staticmethod
    def signature() -> str:
        return f"Module: {_MODULE_ID}  Author: {_AUTHOR}  {_GITHUB}"

    # ── build PTB application ─────────────────────────────────
    def build(self) -> Application:
        try:
            timeout = max(5.0, float(os.getenv("TELEGRAM_TIMEOUT", "30") or "30"))
        except ValueError:
            timeout = 30.0
        self._app = (
            Application.builder()
            .token(self._token)
            .connect_timeout(timeout)
            .read_timeout(timeout)
            .write_timeout(timeout)
            .get_updates_connect_timeout(timeout)
            .get_updates_read_timeout(max(timeout, 45.0))
            .build()
        )
        self._app.add_error_handler(self._on_error)

        cmds = [
            ("start",     self._cmd_start),
            ("help",      self._cmd_help),
            ("stats",     self._cmd_stats),
            ("broadcast", self._cmd_broadcast),
            ("ban",       self._cmd_ban),
            ("unban",     self._cmd_unban),
            ("info",      self._cmd_info),
            ("note",      self._cmd_note),
            ("users",     self._cmd_users),
            ("plugins",   self._cmd_plugins),
            ("reload",    self._cmd_reload),
            ("promote",   self._cmd_promote),
            ("demote",    self._cmd_demote),
            ("sig",       self._cmd_sig),
            ("id",        self._cmd_id),
            ("notreply",  self._cmd_notreply),
            ("unreplied", self._cmd_unreplied),
            ("unread",    self._cmd_unreplied),
            ("send",      self._cmd_send),
            ("history",   self._cmd_history),
        ]
        for name, handler in cmds:
            self._app.add_handler(CommandHandler(name, handler))

        self._app.add_handler(CallbackQueryHandler(self._on_callback))
        self._app.add_handler(
            MessageHandler(filters.ALL & ~filters.COMMAND, self._on_message)
        )

        log.info(f"[{_MODULE_ID}] Application built")
        return self._app

    # ── plugin registry ───────────────────────────────────────
    def register_handler(self, handler: Handler, plugin_name: str = "core"):
        self._handlers[handler.kind].append((handler, plugin_name))

    def unregister_plugin(self, plugin_name: str):
        for kind in self._handlers:
            self._handlers[kind] = [
                (h, p) for h, p in self._handlers[kind] if p != plugin_name
            ]

    # ── middleware ────────────────────────────────────────────
    def use(self, func: Callable):
        self._middleware.append(func)

    async def _run_middleware(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> bool:
        for mw in self._middleware:
            result = mw(update, ctx)
            if asyncio.iscoroutine(result):
                result = await result
            if result is False:
                return False
        return True

    # ── helpers ───────────────────────────────────────────────
    def _is_admin(self, uid: int) -> bool:
        return self.manager.is_admin(uid)

    async def _safe_send(self, bot: Bot, uid: int, text: str, **kwargs) -> Optional[Message]:
        try:
            return await bot.send_message(uid, text, **kwargs)
        except Forbidden:
            self.manager.set_blocked(uid, True)
        except TelegramError as e:
            log.error(f"Send to {uid} failed: {e}")
        return None

    # ── error handler ──────────────────────────────────────────
    async def _on_error(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        exc = ctx.error
        if isinstance(exc, Conflict):
            log.debug(f"Bot instance conflict — {exc}")
        elif isinstance(exc, TelegramError):
            log.warning(f"Telegram API error: {exc}")

    # ==========================================================
    #  Message handler  (user -> admin inbox)
    # ==========================================================
    async def _on_message(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        msg  = update.effective_message
        user = update.effective_user
        if not user or not msg:
            return

        uid = user.id

        # deduplicate — same update_id means same message delivered twice
        if update.update_id in self._seen_updates:
            log.warning(f"Dropped duplicate update {update.update_id} from {uid}")
            return
        self._seen_updates.add(update.update_id)

        self.manager.touch_user(user)
        log.debug(f"Message from {uid} (admin={self._is_admin(uid)}) — update_id={update.update_id}")

        # admin replying via thread
        if self._is_admin(uid) and msg.reply_to_message:
            await self._admin_reply(msg, ctx)
            return

        # ban / flood guard
        if self.manager.is_banned(uid):
            await msg.reply_text(f"{self.S_BAN} You are banned from using this bot.")
            return
        if not self._rl.allow(uid):
            await msg.reply_text(f"{self.S_WARN} Slow down -- you are sending too fast.")
            return

        # middleware
        if not await self._run_middleware(update, ctx):
            return

        # plugin message handlers (first match wins)
        for handler, _ in self._handlers.get("message", []):
            if handler.admin_only and not self._is_admin(uid):
                continue
            if all(f(msg) for f in handler.filters):
                result = handler.func(msg, self)
                if asyncio.iscoroutine(result):
                    await result
                return

        # forward to admins
        self.manager.increment_messages(uid)
        if not self._is_admin(uid):
            self.manager.set_unreplied(uid, True)
            self.manager.add_history(uid, {
                "role": "user", "text": msg.text or msg.caption or "",
                "time": time.time(),
            })
        await self._forward_to_admins(msg, user, ctx.bot)

    async def _forward_to_admins(self, msg: Message, user: Any, bot: Bot):
        uid   = user.id
        card  = self.manager.user_card(uid)

        # try to get profile photo
        pfp = None
        try:
            photos = await bot.get_user_profile_photos(uid, limit=1)
            if photos and photos.photos:
                pfp = photos.photos[0][-1].file_id
        except TelegramError:
            pass

        header = (
            f"{self.S_MSG} *New Message Received*\n\n"
            f"{card}\n"
            f"{'─'*28}"
        )
        keyboard = InlineKeyboardMarkup([[
            InlineKeyboardButton("[ Reply ]", callback_data=f"reply:{uid}"),
            InlineKeyboardButton("[ Ban ]",   callback_data=f"ban:{uid}"),
            InlineKeyboardButton("[ Info ]",  callback_data=f"info:{uid}"),
        ]])

        for aid in self._admins:
            try:
                if pfp:
                    hdr = await bot.send_photo(
                        aid, pfp, caption=header,
                        parse_mode=ParseMode.MARKDOWN,
                        reply_markup=keyboard,
                    )
                else:
                    hdr = await bot.send_message(
                        aid, header,
                        parse_mode=ParseMode.MARKDOWN,
                        reply_markup=keyboard,
                    )
                self.manager.set_thread(hdr.message_id, uid, msg.message_id)
                log.debug(f"Header sent to admin {aid} (msg_id={hdr.message_id}) for user {uid}")
            except Forbidden:
                log.warning(f"Admin {aid} blocked the bot")
                continue
            except TelegramError as e:
                log.error(f"Send header to admin {aid} failed: {e}")
                continue
            try:
                fwd = await msg.forward(aid, read_timeout=60)
                if fwd:
                    self.manager.set_thread(fwd.message_id, uid, msg.message_id)
                    log.debug(f"Forward sent to admin {aid} (fwd_id={fwd.message_id}) for user {uid}")
            except Forbidden:
                log.warning(f"Forward to admin {aid} blocked")
            except TelegramError as e:
                log.error(f"Forward message to admin {aid} failed: {e}")

    async def _admin_reply(self, msg: Message, ctx: ContextTypes.DEFAULT_TYPE):
        uid = self.manager.get_thread(msg.reply_to_message.message_id)
        log.debug(f"Admin reply: reply_to={msg.reply_to_message.message_id} → uid={uid}")
        if not uid:
            log.warning(f"No thread for msg {msg.reply_to_message.message_id}")
            await msg.reply_text(f"{self.S_WARN} Cannot find user for this message.")
            return
        orig_id = self.manager.get_thread_orig(msg.reply_to_message.message_id)
        u    = self.manager.get_user(uid)
        name = u.get("first_name", str(uid)) if u else str(uid)
        try:
            if orig_id:
                await msg.copy(uid, reply_to_message_id=orig_id)
            else:
                await msg.copy(uid)
            self.manager.set_unreplied(uid, False)
            self.manager.add_history(uid, {
                "role": "admin", "text": msg.text or msg.caption or "",
                "time": time.time(),
            })
            log.info(f"Replied to {uid} via thread (orig={orig_id})")
            await msg.reply_text(
                f"{self.S_OK} Replied to *{name}* (`{uid}`)",
                parse_mode=ParseMode.MARKDOWN,
            )
        except Forbidden:
            self.manager.set_blocked(uid, True)
            await msg.reply_text(
                f"{self.S_ERR} User `{uid}` has blocked the bot.",
                parse_mode=ParseMode.MARKDOWN,
            )
        except TelegramError as e:
            await msg.reply_text(f"{self.S_ERR} Error: {e}")

    # ==========================================================
    #  Callback handler  (inline buttons)
    # ==========================================================
    async def _handle_help_admin_callback(self, query, clicker_uid: int, data: str):
        """Handle Yes/No inline buttons from /help admin ID setup."""
        parts = data.split(":")
        if len(parts) != 3 or parts[1] not in ("yes", "no") or not parts[2].isdigit():
            await query.answer(f"{self.S_ERR} Invalid action.", show_alert=True)
            return

        action = parts[1]
        target_uid = int(parts[2])
        if clicker_uid != target_uid:
            await query.answer(f"{self.S_ERR} This button is not for you.", show_alert=True)
            return

        await query.answer()

        if action == "no":
            await query.edit_message_text(
                f"{self.S_WARN} Cancelled. User ID `{target_uid}` was not set.",
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=None,
            )
            return

        try:
            _upsert_env_admin_id(target_uid)
        except OSError as exc:
            log.error(f"Failed to update ADMIN_IDS in .env for {target_uid}: {exc}")
            await query.edit_message_text(
                f"{self.S_ERR} Failed to save admin ID `{target_uid}` to `.env`.",
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=None,
            )
            return

        if query.from_user:
            self.manager.touch_user(query.from_user)
        self.manager.promote(target_uid)
        if hasattr(self.manager, "_admin_ids") and target_uid not in self.manager._admin_ids:
            self.manager._admin_ids.append(target_uid)
        if target_uid not in self._admins:
            self._admins.append(target_uid)

        log.info(f"Admin ID set via /help callback: {target_uid}")
        await query.edit_message_text(
            f"{self.S_OK} Admin ID set to `{target_uid}`.",
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=None,
        )

    async def _on_callback(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        query     = update.callback_query
        uid_admin = update.effective_user.id

        # deduplicate
        if update.update_id in self._seen_updates:
            await query.answer()
            return
        self._seen_updates.add(update.update_id)

        data = query.data or ""
        if data.startswith("help_admin:"):
            await self._handle_help_admin_callback(query, uid_admin, data)
            return

        await query.answer()

        if not self._is_admin(uid_admin):
            await query.answer(f"{self.S_ERR} Admins only.", show_alert=True)
            return

        data = query.data or ""
        log.debug(f"Callback from admin {uid_admin}: {data}  (update_id={update.update_id})")

        # plugin callbacks first
        for handler, _ in self._handlers.get("callback", []):
            if data.startswith(handler.trigger):
                result = handler.func(query, self)
                if asyncio.iscoroutine(result):
                    await result
                return

        # built-in
        if data.startswith("reply:"):
            uid = int(data.split(":")[1])
            u   = self.manager.get_user(uid)
            n   = u.get("first_name", str(uid)) if u else str(uid)
            self.manager.set_thread(query.message.message_id, uid)
            log.info(f"Reply thread set: msg={query.message.message_id} → user={uid}")
            await query.message.reply_text(
                f"{self.S_MSG} Reply to *{n}* (`{uid}`) -- send your message now.",
                parse_mode=ParseMode.MARKDOWN,
            )

        elif data.startswith("ban:"):
            uid = int(data.split(":")[1])
            self.manager.ban_user(uid)
            await query.edit_message_reply_markup(None)
            await query.message.reply_text(
                f"{self.S_BAN} User `{uid}` banned.",
                parse_mode=ParseMode.MARKDOWN,
            )

        elif data.startswith("info:"):
            uid  = int(data.split(":")[1])
            card = self.manager.user_card(uid)
            try:
                photos = await ctx.bot.get_user_profile_photos(uid, limit=1)
                if photos and photos.photos:
                    pfp = photos.photos[0][-1].file_id
                    await query.message.reply_photo(pfp, caption=card, parse_mode=ParseMode.MARKDOWN)
                    return
            except TelegramError:
                pass
            await query.message.reply_text(card, parse_mode=ParseMode.MARKDOWN)

    # ==========================================================
    #  Commands
    # ==========================================================
    async def _cmd_start(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        self.manager.touch_user(user)
        uid  = user.id
        name = user.first_name or "there"

        if self._is_admin(uid):
            text = (
                f"{self.S_BRAND} *ZECHO Admin Panel*\n\n"
                f"Welcome back, *{name}*\n\n"
                f"*Commands*\n"
                f"  /stats       -- Bot statistics\n"
                f"  /broadcast   -- Send to all users\n"
                f"  /info <id>   -- User card\n"
                f"  /note <id>   -- Add note\n"
                f"  /users       -- List users\n"
            )
        else:
            text = (
                f"{self.S_BRAND} *Welcome to ZECHO*\n\n"
                f"Hello *{name}* -- send me your message and "
                f"we will reply as soon as possible.\n\n"
                f"  ▸ Just type and hit send."
            )
        await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)

    async def _cmd_help(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        msg = update.effective_message
        user = update.effective_user
        if not msg or not user:
            return

        self.manager.touch_user(user)
        uid = user.id
        keyboard = InlineKeyboardMarkup([[
            InlineKeyboardButton("[ Yes ]", callback_data=f"help_admin:yes:{uid}"),
            InlineKeyboardButton("[ No ]",  callback_data=f"help_admin:no:{uid}"),
        ]])
        await msg.reply_text(
            f"{self.S_BRAND} *Help — Admin Setup*\n\n"
            f"This is your user ID: `{uid}`\n\n"
            f"Shall I set it?",
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=keyboard,
        )

    async def _cmd_stats(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        if not self._is_admin(update.effective_user.id):
            return
        s = self.manager.stats()
        text = (
            f"{self.S_STAT} *ZECHO Statistics*\n\n"
            f"  ▸ Total users    : `{s['total_users']}`\n"
            f"  ▸ Active today   : `{s['active_today']}`\n"
            f"  ▸ Banned         : `{s['banned']}`\n"
            f"  ▸ Blocked bot    : `{s['blocked']}`\n"
            f"  ▸ Total messages : `{s['total_messages']}`\n"
            f"  ▸ Broadcasts     : `{s['broadcasts']}`\n"
        )
        await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)

    async def _cmd_broadcast(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        uid = update.effective_user.id
        if not self._is_admin(uid):
            return
        if not ctx.args:
            await update.message.reply_text(
                f"Usage: `/broadcast <message>`", parse_mode=ParseMode.MARKDOWN
            )
            return
        text   = " ".join(ctx.args)
        users  = self.manager.all_users()
        sent   = 0
        failed = 0
        msg    = await update.message.reply_text(
            f"{self.S_BCAST} Broadcasting to {len(users)} users..."
        )
        for u in users:
            if u.get("is_blocked"):
                failed += 1
                continue
            result = await self._safe_send(ctx.bot, u["id"], text)
            if result:
                sent += 1
            else:
                failed += 1
            await asyncio.sleep(0.05)
        self.manager.log_broadcast(text, sent, failed, uid)
        await msg.edit_text(
            f"{self.S_BCAST} *Broadcast complete*\n"
            f"  ▸ Sent   : `{sent}`\n"
            f"  ▸ Failed : `{failed}`",
            parse_mode=ParseMode.MARKDOWN,
        )

    async def _cmd_ban(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        if not self._is_admin(update.effective_user.id):
            return
        if not ctx.args:
            await update.message.reply_text(
                "Usage: `/ban <user_id> [reason]`", parse_mode=ParseMode.MARKDOWN
            )
            return
        try:
            uid    = int(ctx.args[0])
            reason = " ".join(ctx.args[1:]) or "No reason given"
            self.manager.ban_user(uid, reason)
            await self._safe_send(
                ctx.bot, uid,
                f"{self.S_BAN} You have been banned from this bot."
            )
            await update.message.reply_text(
                f"{self.S_BAN} User `{uid}` banned.\n  ▸ Reason: _{reason}_",
                parse_mode=ParseMode.MARKDOWN,
            )
        except (ValueError, IndexError):
            await update.message.reply_text(f"{self.S_ERR} Invalid user ID.")

    async def _cmd_unban(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        if not self._is_admin(update.effective_user.id):
            return
        if not ctx.args:
            await update.message.reply_text(
                "Usage: `/unban <user_id>`", parse_mode=ParseMode.MARKDOWN
            )
            return
        try:
            uid = int(ctx.args[0])
            self.manager.unban_user(uid)
            await self._safe_send(
                ctx.bot, uid,
                f"{self.S_UNBAN} You have been unbanned. Welcome back!"
            )
            await update.message.reply_text(
                f"{self.S_OK} User `{uid}` unbanned.", parse_mode=ParseMode.MARKDOWN
            )
        except ValueError:
            await update.message.reply_text(f"{self.S_ERR} Invalid user ID.")

    async def _cmd_info(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        if not self._is_admin(update.effective_user.id):
            return
        if not ctx.args:
            await update.message.reply_text(
                "Usage: `/info <user_id>`", parse_mode=ParseMode.MARKDOWN
            )
            return
        try:
            uid  = int(ctx.args[0])
            card = self.manager.user_card(uid)
            try:
                photos = await ctx.bot.get_user_profile_photos(uid, limit=1)
                if photos and photos.photos:
                    pfp = photos.photos[0][-1].file_id
                    await update.message.reply_photo(pfp, caption=card, parse_mode=ParseMode.MARKDOWN)
                    return
            except TelegramError:
                pass
            await update.message.reply_text(card, parse_mode=ParseMode.MARKDOWN)
        except ValueError:
            await update.message.reply_text(f"{self.S_ERR} Invalid user ID.")

    async def _cmd_note(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        if not self._is_admin(update.effective_user.id):
            return
        if len(ctx.args) < 2:
            await update.message.reply_text(
                "Usage: `/note <user_id> <text>`", parse_mode=ParseMode.MARKDOWN
            )
            return
        try:
            uid  = int(ctx.args[0])
            note = " ".join(ctx.args[1:])
            self.manager.set_note(uid, note)
            await update.message.reply_text(
                f"{self.S_NOTE} Note set for `{uid}`.", parse_mode=ParseMode.MARKDOWN
            )
        except ValueError:
            await update.message.reply_text(f"{self.S_ERR} Invalid user ID.")

    async def _cmd_users(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        if not self._is_admin(update.effective_user.id):
            return
        users = self.manager.all_users()
        if not users:
            await update.message.reply_text("No users yet.")
            return
        lines = []
        for u in users[:30]:
            name  = u.get("first_name", "?")
            uname = f"@{u['username']}" if u.get("username") else str(u["id"])
            flags = ""
            if u.get("is_banned"):  flags += " [BAN]"
            if u.get("is_admin"):   flags += " [ADM]"
            if u.get("is_blocked"): flags += " [BLK]"
            lines.append(f"  ▸ `{u['id']}` {name} ({uname}){flags}")
        text = f"{self.S_USER} *Users* ({len(users)} total):\n\n" + "\n".join(lines)
        if len(users) > 30:
            text += f"\n\n  ▸ ...and {len(users)-30} more"
        await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)

    async def _cmd_plugins(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        if not self._is_admin(update.effective_user.id):
            return
        plugins = self.loader.list_plugins()
        if not plugins:
            await update.message.reply_text("No plugins loaded.")
            return
        lines = [f"  ▸ *{p['name']}* v{p['version']}" for p in plugins]
        await update.message.reply_text(
            f"{self.S_PLG} *Plugins* ({len(plugins)}):\n\n" + "\n".join(lines),
            parse_mode=ParseMode.MARKDOWN,
        )

    async def _cmd_reload(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        if not self._is_admin(update.effective_user.id):
            return
        if not ctx.args:
            await update.message.reply_text(
                "Usage: `/reload <plugin_name>`", parse_mode=ParseMode.MARKDOWN
            )
            return
        name = ctx.args[0]
        ok   = self.loader.reload(name, self)
        sym  = self.S_OK if ok else self.S_ERR
        await update.message.reply_text(
            f"{sym} Plugin `{name}` {'reloaded' if ok else 'failed to reload'}.",
            parse_mode=ParseMode.MARKDOWN,
        )

    async def _cmd_promote(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        if not self._is_admin(update.effective_user.id):
            return
        if not ctx.args:
            await update.message.reply_text(
                "Usage: `/promote <user_id>`", parse_mode=ParseMode.MARKDOWN
            )
            return
        try:
            uid = int(ctx.args[0])
            self.manager.promote(uid)
            if uid not in self._admins:
                self._admins.append(uid)
            await update.message.reply_text(
                f"{self.S_ADMIN} User `{uid}` promoted to admin.",
                parse_mode=ParseMode.MARKDOWN,
            )
        except ValueError:
            await update.message.reply_text(f"{self.S_ERR} Invalid user ID.")

    async def _cmd_demote(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        if not self._is_admin(update.effective_user.id):
            return
        if not ctx.args:
            await update.message.reply_text(
                "Usage: `/demote <user_id>`", parse_mode=ParseMode.MARKDOWN
            )
            return
        try:
            uid = int(ctx.args[0])
            self.manager.demote(uid)
            if uid in self._admins:
                self._admins.remove(uid)
            await update.message.reply_text(
                f"{self.S_OK} User `{uid}` demoted.",
                parse_mode=ParseMode.MARKDOWN,
            )
        except ValueError:
            await update.message.reply_text(f"{self.S_ERR} Invalid user ID.")

    async def _cmd_sig(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        """Show all module signatures -- admin only."""
        if not self._is_admin(update.effective_user.id):
            return
        text = (
            f"{self.S_SIG} *ZECHO Signatures*\n\n"
            f"  ▸ Engine   : `ZCH-ENG-PH14-2026`\n"
            f"  ▸ Manager  : `ZCH-MGR-PH14-2026`\n"
            f"  ▸ Plugin   : `ZCH-PLG-PH14-2026`\n"
            f"  ▸ ZeroEng  : `ZCH-ZEG-PH14-2026`\n"
            f"  ▸ Zero     : `ZCH-ZERO-PH14-2026`\n"
            f"  ▸ Main     : `ZCH-MAIN-PH14-2026`\n"
            f"  ▸ KeepAlive: `ZCH-KA-PH14-2026`\n"
        )
        await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)

    async def _cmd_id(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        """Get Telegram User ID. Open to all users."""
        msg = update.effective_message
        if not msg:
            return

        # 1. Replying to a message
        if msg.reply_to_message:
            rep = msg.reply_to_message
            uid = self.manager.get_thread(rep.message_id)
            if uid:
                await msg.reply_text(
                    f"{self.S_OK} Target User ID: `{uid}`",
                    parse_mode=ParseMode.MARKDOWN
                )
                return
            if rep.forward_from:
                await msg.reply_text(
                    f"{self.S_OK} Target User ID: `{rep.forward_from.id}`",
                    parse_mode=ParseMode.MARKDOWN
                )
                return
            if rep.from_user:
                await msg.reply_text(
                    f"{self.S_OK} Target User ID: `{rep.from_user.id}`",
                    parse_mode=ParseMode.MARKDOWN
                )
                return

        # 2. Username lookup
        if ctx.args:
            target = ctx.args[0]
            clean_uname = target.lstrip("@").strip().lower()
            users = self.manager.all_users()
            found_user = None
            for u in users:
                uname = u.get("username")
                if uname and uname.lower() == clean_uname:
                    found_user = u
                    break
            
            if found_user:
                await msg.reply_text(
                    f"{self.S_OK} User `@{found_user['username']}` ID: `{found_user['id']}`",
                    parse_mode=ParseMode.MARKDOWN
                )
            else:
                await msg.reply_text(
                    f"{self.S_ERR} User `@{target.lstrip('@')}` not found in database.",
                    parse_mode=ParseMode.MARKDOWN
                )
            return

        # 3. Own ID
        await msg.reply_text(
            f"{self.S_OK} Your Telegram ID: `{update.effective_user.id}`",
            parse_mode=ParseMode.MARKDOWN
        )

    async def _cmd_notreply(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        """Reply to user message WITHOUT tagging/quoting in PM. Admin only."""
        msg = update.effective_message
        if not msg:
            return
        uid_admin = update.effective_user.id
        if not self._is_admin(uid_admin):
            return

        if not msg.reply_to_message:
            await msg.reply_text(
                f"{self.S_WARN} Use this command by replying to a forwarded message.",
                parse_mode=ParseMode.MARKDOWN
            )
            return

        uid = self.manager.get_thread(msg.reply_to_message.message_id)
        if not uid:
            await msg.reply_text(
                f"{self.S_WARN} Cannot find user for this message.",
                parse_mode=ParseMode.MARKDOWN
            )
            return

        text = msg.text or ""
        caption = msg.caption or ""
        cmd_len = len(text.split()[0]) if text else (len(caption.split()[0]) if caption else 0)
        clean_text = text[cmd_len:].strip() if text else ""
        clean_caption = caption[cmd_len:].strip() if caption else ""

        u = self.manager.get_user(uid)
        name = u.get("first_name", str(uid)) if u else str(uid)

        try:
            if msg.text:
                if not clean_text:
                    await msg.reply_text(f"{self.S_WARN} Please provide a message to send.")
                    return
                await ctx.bot.send_message(uid, clean_text)
            else:
                if caption:
                    await msg.copy(uid, caption=clean_caption)
                else:
                    await msg.copy(uid)
            
            self.manager.set_unreplied(uid, False)
            await msg.reply_text(
                f"{self.S_OK} Replied to *{name}* (`{uid}`) [Not Tagged]",
                parse_mode=ParseMode.MARKDOWN,
            )
        except Forbidden:
            self.manager.set_blocked(uid, True)
            await msg.reply_text(
                f"{self.S_ERR} User `{uid}` blocked the bot.",
                parse_mode=ParseMode.MARKDOWN,
            )
        except TelegramError as e:
            await msg.reply_text(f"{self.S_ERR} Error: {e}")

    async def _cmd_unreplied(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        """List all users with unreplied messages. Admin only."""
        if not self._is_admin(update.effective_user.id):
            return
        users = self.manager.all_users()
        unreplied_users = [u for u in users if u.get("has_unreplied") and not u.get("is_admin")]
        if not unreplied_users:
            await update.effective_message.reply_text(
                f"{self.S_OK} No unreplied messages.",
                parse_mode=ParseMode.MARKDOWN
            )
            return

        lines = []
        for u in unreplied_users:
            name  = u.get("first_name", "?")
            uname = f"@{u['username']}" if u.get("username") else "—"
            lines.append(f"  ▸ `{u['id']}` {name} ({uname})")
        text = f"{self.S_USER} *Unreplied Users* ({len(unreplied_users)} total):\n\n" + "\n".join(lines)
        await update.effective_message.reply_text(text, parse_mode=ParseMode.MARKDOWN)

    async def _cmd_send(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        """Send a direct message to a user by username or ID. Admin only."""
        if not self._is_admin(update.effective_user.id):
            return
        if len(ctx.args) < 2:
            await update.effective_message.reply_text(
                "Usage: `/send <@username or userid> <message>`",
                parse_mode=ParseMode.MARKDOWN
            )
            return
        
        target = ctx.args[0]
        text_to_send = " ".join(ctx.args[1:])
        
        # Resolve target to uid
        uid = None
        if target.startswith("@"):
            clean_uname = target.lstrip("@").strip().lower()
            users = self.manager.all_users()
            for u in users:
                uname = u.get("username")
                if uname and uname.lower() == clean_uname:
                    uid = u["id"]
                    break
            if not uid:
                await update.effective_message.reply_text(
                    f"{self.S_ERR} Username `@{clean_uname}` not found in database.",
                    parse_mode=ParseMode.MARKDOWN
                )
                return
        else:
            if target.isdigit():
                uid = int(target)
            else:
                await update.effective_message.reply_text(
                    f"{self.S_ERR} Target must be @username or numeric user ID.",
                    parse_mode=ParseMode.MARKDOWN
                )
                return

        u = self.manager.get_user(uid)
        name = u.get("first_name", str(uid)) if u else str(uid)
        try:
            await ctx.bot.send_message(uid, text_to_send)
            self.manager.set_unreplied(uid, False)
            await update.effective_message.reply_text(
                f"{self.S_OK} Direct message sent to *{name}* (`{uid}`)",
                parse_mode=ParseMode.MARKDOWN
            )
        except Forbidden:
            self.manager.set_blocked(uid, True)
            await update.effective_message.reply_text(
                f"{self.S_ERR} User `{uid}` blocked the bot.",
                parse_mode=ParseMode.MARKDOWN,
            )
        except TelegramError as e:
            await update.effective_message.reply_text(f"{self.S_ERR} Error: {e}")

    async def _cmd_history(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        """Show recent chat history with a user. Admin only."""
        if not self._is_admin(update.effective_user.id):
            return

        uid = None
        # if replying to a message, look up the user from thread
        if update.effective_message.reply_to_message:
            uid = self.manager.get_thread(
                update.effective_message.reply_to_message.message_id
            )

        # if @username provided
        if not uid and ctx.args:
            target = ctx.args[0].lstrip("@").lower()
            u = self.manager.find_by_username(target)
            if u:
                uid = u["id"]
            else:
                await update.effective_message.reply_text(
                    f"{self.S_ERR} User `@{target}` not found.",
                    parse_mode=ParseMode.MARKDOWN
                )
                return

        if not uid:
            await update.effective_message.reply_text(
                f"{self.S_ERR} Reply to a message or provide @username.",
                parse_mode=ParseMode.MARKDOWN
            )
            return

        u = self.manager.get_user(uid)
        if not u:
            await update.effective_message.reply_text(
                f"{self.S_ERR} User `{uid}` not found.",
                parse_mode=ParseMode.MARKDOWN
            )
            return

        name = f"{u.get('first_name','')} {u.get('last_name','') or ''}".strip() or str(uid)
        uname = f"@{u['username']}" if u.get("username") else ""
        history = self.manager.get_history(uid, limit=20)

        if not history:
            await update.effective_message.reply_text(
                f"{self.S_NOTE} No chat history for *{name}*{ ' ('+uname+')' if uname else '' }.",
                parse_mode=ParseMode.MARKDOWN
            )
            return

        lines = [f"{self.S_USER} *Chat History*  —  {name}{' ('+uname+')' if uname else ''}"]
        lines.append(f"{'─'*28}")
        for entry in history:
            ts = datetime.fromtimestamp(entry["time"], tz=timezone.utc).strftime("%H:%M")
            icon = "◗" if entry["role"] == "user" else "◖"
            text = entry.get("text", "") or ""
            if len(text) > 100:
                text = text[:100] + "…"
            lines.append(f"  {icon} [{ts}] {text}")
        lines.append(f"{'─'*28}")
        lines.append(f"  ▸ Total: {len(history)} messages")

        await update.effective_message.reply_text(
            "\n".join(lines), parse_mode=ParseMode.MARKDOWN
        )
