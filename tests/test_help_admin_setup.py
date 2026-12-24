import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from engine import Engine, _upsert_env_admin_id
from manager import Manager
from plugin import PluginLoader


class _FakeMessage:
    def __init__(self, message_id: int = 10):
        self.message_id = message_id
        self.replies = []

    async def reply_text(self, text: str, **kwargs):
        self.replies.append((text, kwargs))
        return self


class _FakeCallbackQuery:
    def __init__(self, data: str, from_user, message: _FakeMessage):
        self.data = data
        self.from_user = from_user
        self.message = message
        self.answers = []
        self.edits = []

    async def answer(self, text: str = None, show_alert: bool = False):
        self.answers.append((text, show_alert))

    async def edit_message_text(self, text: str, **kwargs):
        self.edits.append((text, kwargs))


class TestEnvAdminUpsert(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.env_path = Path(self._tmp.name) / ".env"
        self._env_patch = patch.dict(os.environ, {}, clear=False)
        self._env_patch.start()
        self.addCleanup(self._env_patch.stop)

    def test_sets_empty_admin_ids_and_preserves_other_keys(self):
        self.env_path.write_text(
            "# comment\nBOT_TOKEN=123:ABC\nADMIN_IDS=\nPORT=8080\n",
            encoding="utf-8",
        )
        result = _upsert_env_admin_id(99887766, self.env_path)
        self.assertEqual(result, "99887766")
        content = self.env_path.read_text(encoding="utf-8")
        self.assertIn("# comment\n", content)
        self.assertIn("BOT_TOKEN=123:ABC\n", content)
        self.assertIn("ADMIN_IDS=99887766\n", content)
        self.assertIn("PORT=8080\n", content)

    def test_appends_to_existing_admin_ids_without_duplicating(self):
        self.env_path.write_text("ADMIN_IDS=111, 222\n", encoding="utf-8")
        result = _upsert_env_admin_id(333, self.env_path)
        self.assertEqual(result, "111,222,333")
        self.assertEqual(
            self.env_path.read_text(encoding="utf-8"),
            "ADMIN_IDS=111,222,333\n",
        )
        result_again = _upsert_env_admin_id(333, self.env_path)
        self.assertEqual(result_again, "111,222,333")
        self.assertEqual(
            self.env_path.read_text(encoding="utf-8"),
            "ADMIN_IDS=111,222,333\n",
        )

    def test_appends_key_when_missing_and_no_trailing_newline(self):
        self.env_path.write_text("BOT_TOKEN=123:ABC", encoding="utf-8")
        result = _upsert_env_admin_id(555, self.env_path)
        self.assertEqual(result, "555")
        self.assertEqual(
            self.env_path.read_text(encoding="utf-8"),
            "BOT_TOKEN=123:ABC\nADMIN_IDS=555\n",
        )

    def test_creates_env_file_when_missing(self):
        missing = Path(self._tmp.name) / "missing.env"
        result = _upsert_env_admin_id(4242, missing)
        self.assertEqual(result, "4242")
        self.assertEqual(missing.read_text(encoding="utf-8"), "ADMIN_IDS=4242\n")


class TestHelpAdminSetup(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp_dir = Path(self._tmp.name)
        self.env_path = tmp_dir / ".env"
        self.env_path.write_text("BOT_TOKEN=0:TEST\nADMIN_IDS=\n", encoding="utf-8")
        self.db_path = str(tmp_dir / "zecho.json")
        self.plugin_dir = str(tmp_dir / "plugins")

        self._env_patch = patch.dict(
            os.environ,
            {"ENV_FILE": str(self.env_path), "ADMIN_IDS": ""},
            clear=False,
        )
        self._env_patch.start()
        self.addCleanup(self._env_patch.stop)

        self.manager = Manager("json", self.db_path)
        self.loader = PluginLoader(self.plugin_dir)
        self.admins = []
        self.engine = Engine(
            token="0:TEST",
            manager=self.manager,
            loader=self.loader,
            admins=self.admins,
        )

    @staticmethod
    def _user(uid: int = 987654321, name: str = "Alice"):
        return SimpleNamespace(
            id=uid,
            username="alice",
            first_name=name,
            last_name=None,
        )

    async def test_help_displays_user_id_and_yes_no_buttons(self):
        user = self._user(987654321)
        msg = _FakeMessage()
        update = SimpleNamespace(
            effective_user=user,
            effective_message=msg,
            message=msg,
        )

        await self.engine._cmd_help(update, SimpleNamespace())

        self.assertEqual(len(msg.replies), 1)
        text, kwargs = msg.replies[0]
        self.assertIn("987654321", text)
        self.assertIn("Shall I set it?", text)
        markup = kwargs["reply_markup"]
        buttons = [btn for row in markup.inline_keyboard for btn in row]
        self.assertEqual(
            [(b.text, b.callback_data) for b in buttons],
            [
                ("[ Yes ]", "help_admin:yes:987654321"),
                ("[ No ]", "help_admin:no:987654321"),
            ],
        )

    async def test_clicking_yes_promotes_user_and_updates_env(self):
        user = self._user(987654321)
        msg = _FakeMessage()
        query = _FakeCallbackQuery("help_admin:yes:987654321", user, msg)
        update = SimpleNamespace(
            update_id=101,
            effective_user=user,
            callback_query=query,
        )

        await self.engine._on_callback(update, SimpleNamespace())

        self.assertTrue(self.manager.is_admin(987654321))
        self.assertIn(987654321, self.engine._admins)
        self.assertEqual(self.engine._admins.count(987654321), 1)
        self.assertIn("ADMIN_IDS=987654321\n", self.env_path.read_text(encoding="utf-8"))
        # Reload Manager from disk to verify persistence
        reloaded = Manager("json", self.db_path)
        self.assertTrue(reloaded.is_admin(987654321))
        self.assertEqual(len(query.edits), 1)
        edited_text, edit_kwargs = query.edits[0]
        self.assertIn("987654321", edited_text)
        self.assertIsNone(edit_kwargs.get("reply_markup"))

    async def test_clicking_no_cancels_without_changing_env_or_admins(self):
        user = self._user(987654321)
        msg = _FakeMessage()
        query = _FakeCallbackQuery("help_admin:no:987654321", user, msg)
        update = SimpleNamespace(
            update_id=102,
            effective_user=user,
            callback_query=query,
        )

        await self.engine._on_callback(update, SimpleNamespace())

        self.assertFalse(self.manager.is_admin(987654321))
        self.assertNotIn(987654321, self.engine._admins)
        self.assertIn("ADMIN_IDS=\n", self.env_path.read_text(encoding="utf-8"))
        self.assertEqual(len(query.edits), 1)
        edited_text, edit_kwargs = query.edits[0]
        self.assertIn("Cancelled", edited_text)
        self.assertIsNone(edit_kwargs.get("reply_markup"))

    async def test_mismatched_user_cannot_click_another_users_button(self):
        attacker = self._user(111222, name="Eve")
        msg = _FakeMessage()
        query = _FakeCallbackQuery("help_admin:yes:987654321", attacker, msg)
        update = SimpleNamespace(
            update_id=103,
            effective_user=attacker,
            callback_query=query,
        )

        await self.engine._on_callback(update, SimpleNamespace())

        self.assertFalse(self.manager.is_admin(111222))
        self.assertFalse(self.manager.is_admin(987654321))
        self.assertEqual(self.engine._admins, [])
        self.assertEqual(query.edits, [])
        self.assertTrue(
            any("not for you" in (txt or "").lower() and alert for txt, alert in query.answers)
        )

    async def test_malformed_help_callback_rejected_safely(self):
        user = self._user(987654321)
        for idx, bad_data in enumerate(
            ["help_admin:yes", "help_admin:yes:abc", "help_admin:maybe:987654321"]
        ):
            msg = _FakeMessage()
            query = _FakeCallbackQuery(bad_data, user, msg)
            update = SimpleNamespace(
                update_id=200 + idx,
                effective_user=user,
                callback_query=query,
            )
            await self.engine._on_callback(update, SimpleNamespace())
            self.assertEqual(query.edits, [])
            self.assertTrue(
                any("invalid" in (txt or "").lower() and alert for txt, alert in query.answers)
            )
        self.assertFalse(self.manager.is_admin(987654321))

    async def test_unrelated_callback_still_blocked_for_non_admin(self):
        user = self._user(987654321)
        msg = _FakeMessage()
        query = _FakeCallbackQuery("reply:1", user, msg)
        update = SimpleNamespace(
            update_id=301,
            effective_user=user,
            callback_query=query,
        )

        await self.engine._on_callback(update, SimpleNamespace())

        self.assertEqual(msg.replies, [])
        self.assertTrue(
            any("Admins only" in (txt or "") and alert for txt, alert in query.answers)
        )

    async def test_env_write_error_surfaces_failure(self):
        user = self._user(987654321)
        msg = _FakeMessage()
        query = _FakeCallbackQuery("help_admin:yes:987654321", user, msg)
        update = SimpleNamespace(
            update_id=401,
            effective_user=user,
            callback_query=query,
        )

        with patch("engine._upsert_env_admin_id", side_effect=OSError("disk full")):
            await self.engine._on_callback(update, SimpleNamespace())

        self.assertEqual(len(query.edits), 1)
        edited_text, _ = query.edits[0]
        self.assertIn("Failed", edited_text)
        self.assertFalse(self.manager.is_admin(987654321))
        self.assertNotIn(987654321, self.engine._admins)
