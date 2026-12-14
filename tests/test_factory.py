"""Tests for FactoryStore, token masking, and BotManager child bot lifecycle."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from child_runner import BotManager, build_child_dispatcher
from factory_db import FactoryStore, mask_token


class TestBotFactory(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.store = FactoryStore(str(Path(self.tmpdir.name) / "test_factory.db"))

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_store_crud_and_masking(self) -> None:
        token = "123456789:AABBCCDDEEFFGGHHIIJJ"
        self.assertEqual(mask_token(token), "123456...IIJJ")

        rec = self.store.add_bot(
            owner_id=999,
            tg_bot_id=123456789,
            bot_username="my_child_bot",
            token=token,
            template="support",
            welcome_text="Hello support!",
        )
        self.assertEqual(rec.status, "running")
        self.assertEqual(len(self.store.list_running_bots()), 1)

        with self.assertRaises(ValueError):
            self.store.add_bot(999, 123456789, "dup", token, "echo", "Hi")

        stopped = self.store.set_status(rec.id, 999, "stopped")
        self.assertEqual(stopped.status, "stopped")
        self.assertEqual(len(self.store.list_running_bots()), 0)

        self.store.delete_bot(rec.id, 999)
        self.assertEqual(len(self.store.list_owner_bots(999)), 0)

    def test_build_child_dispatchers(self) -> None:
        for tpl in ("welcome", "support", "echo"):
            rec = self.store.add_bot(
                owner_id=100,
                tg_bot_id=200,
                bot_username=f"{tpl}_bot",
                token=f"11111{tpl}:TOKENVALUE12345",
                template=tpl,
                welcome_text="Hi there",
            )
            dp = build_child_dispatcher(rec)
            self.assertGreater(len(dp.sub_routers), 0)

    @patch("child_runner.Bot")
    @patch("child_runner.build_child_dispatcher")
    async def test_manager_start_and_stop(self, mock_build_dp: MagicMock, mock_bot_cls: MagicMock) -> None:
        rec = self.store.add_bot(
            owner_id=100,
            tg_bot_id=200,
            bot_username="live_test_bot",
            token="999999:AABBCCDDEEFF",
            template="echo",
            welcome_text="Hi",
        )
        fake_bot = MagicMock()
        fake_bot.session.close = AsyncMock()
        mock_bot_cls.return_value = fake_bot

        fake_dp = MagicMock()

        async def _fake_polling(*args, **kwargs):
            await __import__("asyncio").sleep(10)

        fake_dp.start_polling = AsyncMock(side_effect=_fake_polling)
        mock_build_dp.return_value = fake_dp

        manager = BotManager()
        await manager.start_bot(rec)
        self.assertTrue(manager.is_running(rec.id))

        await manager.stop_bot(rec.id)
        self.assertFalse(manager.is_running(rec.id))
        fake_bot.session.close.assert_awaited()


if __name__ == "__main__":
    unittest.main()
