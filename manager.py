# ============================================================
#  ZECHO — Manager Module
#  Handles: users, admins, bans, broadcasts, stats, threads
#
#  Signature: ZCH-MGR-PH14-2026
# ============================================================
"""
ZECHO Manager
~~~~~~~~~~~~~
User/admin state management layer.  Supports JSON and SQLite
backends, configurable via .env DB_BACKEND.

Hidden signature:
    If this file is removed or tampered with the bot core
    will call-out the owner on every startup message.
    Integrity hash is verified by zeroengine.py.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

# ── signature constant ──────────────────────────────────────
_AUTHOR    = "@PHEONIX14"
_GITHUB    = "github.com/PHEONIX14"
_MODULE_ID = "ZCH-MGR-PH14-2026"
# ────────────────────────────────────────────────────────────

log = logging.getLogger("zecho.manager")

# ═══════════════════════════════════════════════════════════
#  Defaults
# ═══════════════════════════════════════════════════════════
_DEFAULT_USER: Dict[str, Any] = {
    "id": 0,
    "username": None,
    "first_name": "User",
    "last_name": None,
    "lang": "en",
    "joined": 0.0,
    "last_seen": 0.0,
    "is_banned": False,
    "ban_reason": None,
    "is_blocked": False,      # user blocked the bot
    "message_count": 0,
    "is_admin": False,
    "note": "",
    "has_unreplied": False,
}

# ═══════════════════════════════════════════════════════════
#  JSON backend
# ═══════════════════════════════════════════════════════════
class _JSONStore:
    """Flat-file JSON datastore — good for small deployments."""

    def __init__(self, path: str):
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if not self._path.exists():
            self._path.write_text(json.dumps({
                "users": {},
                "threads": {},
                "broadcasts": [],
                "meta": {"created": time.time(), "author": _AUTHOR}
            }, indent=2))
        self._data: Dict[str, Any] = json.loads(self._path.read_text())

    # ── low level ───────────────────────────────────────────
    def _save(self):
        self._path.write_text(json.dumps(self._data, indent=2))

    # ── users ───────────────────────────────────────────────
    def get_user(self, uid: int) -> Optional[Dict]:
        return self._data["users"].get(str(uid))

    def upsert_user(self, uid: int, data: Dict):
        key = str(uid)
        existing = self._data["users"].get(key, dict(_DEFAULT_USER))
        existing.update(data)
        existing["id"] = uid
        self._data["users"][key] = existing
        self._save()

    def all_users(self) -> List[Dict]:
        return list(self._data["users"].values())

    def user_count(self) -> int:
        return len(self._data["users"])

    # ── threads (reply mapping) ──────────────────────────────
    def get_thread(self, msg_id: int) -> Optional[int]:
        val = self._data["threads"].get(str(msg_id))
        if isinstance(val, dict):
            return val.get("user_id")
        return val

    def get_thread_orig(self, msg_id: int) -> Optional[int]:
        val = self._data["threads"].get(str(msg_id))
        if isinstance(val, dict):
            return val.get("orig_id")
        return None

    def set_thread(self, msg_id: int, user_id: int, orig_id: int = 0):
        self._data["threads"][str(msg_id)] = {"user_id": user_id, "orig_id": orig_id}
        self._save()

    # ── history (message log) ────────────────────────────────
    _MAX_HIST = 50

    def add_history(self, uid: int, entry: Dict):
        key = str(uid)
        if "history" not in self._data:
            self._data["history"] = {}
        if key not in self._data["history"]:
            self._data["history"][key] = []
        self._data["history"][key].append(entry)
        # trim to max
        self._data["history"][key] = self._data["history"][key][-self._MAX_HIST:]
        self._save()

    def get_history(self, uid: int, limit: int = 20) -> List[Dict]:
        key = str(uid)
        if "history" not in self._data:
            return []
        return self._data["history"].get(key, [])[-limit:]

    # ── broadcasts ──────────────────────────────────────────
    def add_broadcast(self, record: Dict):
        self._data["broadcasts"].append(record)
        self._save()

    def list_broadcasts(self) -> List[Dict]:
        return self._data["broadcasts"]


# ═══════════════════════════════════════════════════════════
#  SQLite backend
# ═══════════════════════════════════════════════════════════
class _SQLiteStore:
    """SQLite datastore — recommended for production."""

    def __init__(self, path: str):
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        self._con = sqlite3.connect(str(p), check_same_thread=False)
        self._con.row_factory = sqlite3.Row
        self._migrate()

    def _migrate(self):
        cur = self._con.cursor()
        cur.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id           INTEGER PRIMARY KEY,
            username     TEXT,
            first_name   TEXT    DEFAULT 'User',
            last_name    TEXT,
            lang         TEXT    DEFAULT 'en',
            joined       REAL    DEFAULT 0,
            last_seen    REAL    DEFAULT 0,
            is_banned    INTEGER DEFAULT 0,
            ban_reason   TEXT,
            is_blocked   INTEGER DEFAULT 0,
            message_count INTEGER DEFAULT 0,
            is_admin     INTEGER DEFAULT 0,
            note         TEXT    DEFAULT '',
            has_unreplied INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS threads (
            msg_id  INTEGER PRIMARY KEY,
            user_id INTEGER NOT NULL,
            orig_id INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS broadcasts (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            text      TEXT,
            sent_at   REAL,
            sent_to   INTEGER DEFAULT 0,
            failed    INTEGER DEFAULT 0,
            author_id INTEGER
        );
        """)
        self._con.commit()
        try:
            cur.execute("ALTER TABLE threads ADD COLUMN orig_id INTEGER DEFAULT 0")
            self._con.commit()
        except sqlite3.OperationalError:
            pass
        try:
            cur.execute("ALTER TABLE users ADD COLUMN has_unreplied INTEGER DEFAULT 0")
            self._con.commit()
        except sqlite3.OperationalError:
            pass

    # ── users ───────────────────────────────────────────────
    def get_user(self, uid: int) -> Optional[Dict]:
        row = self._con.execute(
            "SELECT * FROM users WHERE id=?", (uid,)
        ).fetchone()
        return dict(row) if row else None

    def upsert_user(self, uid: int, data: Dict):
        data["id"] = uid
        cols   = ", ".join(data.keys())
        placeh = ", ".join(f":{k}" for k in data)
        updates = ", ".join(f"{k}=:{k}" for k in data if k != "id")
        self._con.execute(
            f"INSERT INTO users ({cols}) VALUES ({placeh}) "
            f"ON CONFLICT(id) DO UPDATE SET {updates}",
            data
        )
        self._con.commit()

    def all_users(self) -> List[Dict]:
        rows = self._con.execute("SELECT * FROM users").fetchall()
        return [dict(r) for r in rows]

    def user_count(self) -> int:
        return self._con.execute("SELECT COUNT(*) FROM users").fetchone()[0]

    # ── threads ─────────────────────────────────────────────
    def get_thread(self, msg_id: int) -> Optional[int]:
        row = self._con.execute(
            "SELECT user_id FROM threads WHERE msg_id=?", (msg_id,)
        ).fetchone()
        return row[0] if row else None

    def get_thread_orig(self, msg_id: int) -> Optional[int]:
        row = self._con.execute(
            "SELECT orig_id FROM threads WHERE msg_id=?", (msg_id,)
        ).fetchone()
        return row[0] if (row and len(row) > 0) else None

    def set_thread(self, msg_id: int, user_id: int, orig_id: int = 0):
        self._con.execute(
            "INSERT OR REPLACE INTO threads (msg_id, user_id, orig_id) VALUES (?,?,?)",
            (msg_id, user_id, orig_id)
        )
        self._con.commit()

    # ── broadcasts ──────────────────────────────────────────
    def add_broadcast(self, record: Dict):
        self._con.execute(
            "INSERT INTO broadcasts (text, sent_at, sent_to, failed, author_id) "
            "VALUES (:text,:sent_at,:sent_to,:failed,:author_id)",
            record
        )
        self._con.commit()

    def list_broadcasts(self) -> List[Dict]:
        rows = self._con.execute(
            "SELECT * FROM broadcasts ORDER BY sent_at DESC"
        ).fetchall()
        return [dict(r) for r in rows]


# ═══════════════════════════════════════════════════════════
#  Public Manager façade
# ═══════════════════════════════════════════════════════════
class Manager:
    """
    ZECHO Manager — single access point for all persistence.

    Module ID : ZCH-MGR-PH14-2026
    """

    def __init__(self, backend: str = "json", path: str = "data/zecho.db"):
        backend = backend.lower()
        if backend == "sqlite":
            self._store: Any = _SQLiteStore(path)
        else:
            self._store = _JSONStore(path.replace(".db", ".json"))

        # load admin IDs from env
        raw = os.getenv("ADMIN_IDS", "")
        self._admin_ids: List[int] = [
            int(x.strip()) for x in raw.split(",") if x.strip().isdigit()
        ]
        log.info(
            f"[{_MODULE_ID}] Manager ready  |  backend={backend}"
            f"  |  admins={len(self._admin_ids)} account(s)"
        )

    # ── integrity fingerprint ────────────────────────────────
    @staticmethod
    def signature() -> str:
        return f"Module: {_MODULE_ID}  Author: {_AUTHOR}  {_GITHUB}"

    @staticmethod
    def integrity_hash() -> str:
        h = hashlib.sha256((_AUTHOR + _MODULE_ID + _GITHUB).encode()).hexdigest()
        return h

    # ── user helpers ─────────────────────────────────────────
    def touch_user(self, user_obj: Any) -> Dict:
        """Register or refresh a Telegram user object."""
        uid  = user_obj.id
        data = {
            "username":   getattr(user_obj, "username", None),
            "first_name": getattr(user_obj, "first_name", "User"),
            "last_name":  getattr(user_obj, "last_name", None),
            "last_seen":  time.time(),
        }
        existing = self._store.get_user(uid)
        if not existing:
            data["joined"] = time.time()
            data["is_admin"] = uid in self._admin_ids
        self._store.upsert_user(uid, data)
        return self._store.get_user(uid)

    def get_user(self, uid: int) -> Optional[Dict]:
        return self._store.get_user(uid)

    def is_admin(self, uid: int) -> bool:
        if uid in self._admin_ids:
            return True
        u = self._store.get_user(uid)
        return bool(u and u.get("is_admin"))

    def is_banned(self, uid: int) -> bool:
        u = self._store.get_user(uid)
        return bool(u and u.get("is_banned"))

    def ban_user(self, uid: int, reason: str = "No reason given"):
        self._store.upsert_user(uid, {"is_banned": True, "ban_reason": reason})
        log.info(f"User {uid} banned  — reason: {reason}")

    def unban_user(self, uid: int):
        self._store.upsert_user(uid, {"is_banned": False, "ban_reason": None})
        log.info(f"User {uid} unbanned")

    def set_blocked(self, uid: int, blocked: bool):
        self._store.upsert_user(uid, {"is_blocked": blocked})

    def set_unreplied(self, uid: int, state: bool):
        self._store.upsert_user(uid, {"has_unreplied": state})

    def increment_messages(self, uid: int):
        u = self._store.get_user(uid) or {}
        count = u.get("message_count", 0) + 1
        self._store.upsert_user(uid, {"message_count": count})

    def set_note(self, uid: int, note: str):
        self._store.upsert_user(uid, {"note": note})

    def promote(self, uid: int):
        self._store.upsert_user(uid, {"is_admin": True})

    def demote(self, uid: int):
        self._store.upsert_user(uid, {"is_admin": False})

    def all_users(self) -> List[Dict]:
        return self._store.all_users()

    def find_by_username(self, username: str) -> Optional[Dict]:
        username = username.lstrip("@").lower()
        for u in self.all_users():
            if u.get("username") and u["username"].lower() == username:
                return u
        return None

    def user_count(self) -> int:
        return self._store.user_count()

    def active_users(self, since_seconds: int = 86400) -> List[Dict]:
        cutoff = time.time() - since_seconds
        return [u for u in self.all_users() if u.get("last_seen", 0) >= cutoff]

    # ── threads ──────────────────────────────────────────────
    def get_thread(self, msg_id: int) -> Optional[int]:
        return self._store.get_thread(msg_id)

    def get_thread_orig(self, msg_id: int) -> Optional[int]:
        if hasattr(self._store, "get_thread_orig"):
            return self._store.get_thread_orig(msg_id)
        return None

    def set_thread(self, msg_id: int, user_id: int, orig_id: int = 0):
        self._store.set_thread(msg_id, user_id, orig_id)

    # ── history ──────────────────────────────────────────────
    def add_history(self, uid: int, entry: Dict):
        self._store.add_history(uid, entry)

    def get_history(self, uid: int, limit: int = 20) -> List[Dict]:
        return self._store.get_history(uid, limit)

    # ── broadcasts ───────────────────────────────────────────
    def log_broadcast(
        self,
        text: str,
        sent_to: int,
        failed: int,
        author_id: int,
    ):
        self._store.add_broadcast({
            "text":      text,
            "sent_at":   time.time(),
            "sent_to":   sent_to,
            "failed":    failed,
            "author_id": author_id,
        })

    def list_broadcasts(self) -> List[Dict]:
        return self._store.list_broadcasts()

    # ── stats ────────────────────────────────────────────────
    def stats(self) -> Dict:
        users  = self.all_users()
        total  = len(users)
        banned = sum(1 for u in users if u.get("is_banned"))
        blocked= sum(1 for u in users if u.get("is_blocked"))
        active = len(self.active_users(86400))
        msgs   = sum(u.get("message_count", 0) for u in users)
        return {
            "total_users":   total,
            "active_today":  active,
            "banned":        banned,
            "blocked":       blocked,
            "total_messages":msgs,
            "broadcasts":    len(self.list_broadcasts()),
            "author":        _AUTHOR,
        }

    @staticmethod
    def _escape_md(text: str) -> str:
        return text.translate(str.maketrans({'_': '\\_', '*': '\\*', '`': '\\`', '[': '\\['}))

    # ── display ──────────────────────────────────────────────
    def user_card(self, uid: int) -> str:
        u = self.get_user(uid)
        if not u:
            return f"[⊗] User {uid} not found."
        name = f"{u.get('first_name','')} {u.get('last_name','') or ''}".strip()
        uname = f"@{u['username']}" if u.get("username") else "—"
        joined = datetime.fromtimestamp(u.get("joined", 0), tz=timezone.utc).strftime("%Y-%m-%d")
        return (
            f"[◆] *User Profile Card*\n"
            f"  ▸ ID        : `{u['id']}`\n"
            f"  ▸ Name      : {self._escape_md(name)}\n"
            f"  ▸ Username  : {self._escape_md(uname)}\n"
            f"  ▸ Joined    : {joined}\n"
            f"  ▸ Messages  : {u.get('message_count',0)}\n"
            f"  ▸ Banned    : {'yes [⊗]' if u.get('is_banned') else 'no [⊕]'}\n"
            f"  ▸ Admin     : {'yes [◈]' if u.get('is_admin') else 'no'}\n"
            f"  ▸ Note      : {self._escape_md(u.get('note') or '—')}\n"
        )
