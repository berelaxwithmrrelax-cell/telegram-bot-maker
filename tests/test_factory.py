"""Tests for FactoryStore, FAQ/stats/users, and BotManager child bot lifecycle."""

import asyncio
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

    def test_store_crud_faq_stats_and_masking(self) -> None:
        token = "123456789:AABBCCDDEEFFGGHHIIJJ"
        self.assertEqual(mask_token(token), "123456...IIJJ")

        rec = self.store.add_bot(
            owner_id=999,
            tg_bot_id=123456789,
            bot_username="my_child_bot",
            token=token,
            template="faq",
            welcome_text="Hello FAQ!",
        )
        self.assertEqual(rec.status, "running")
        self.assertEqual(len(self.store.list_running_bots()), 1)

        updated = self.store.update_welcome(rec.id, 999, "Updated greeting!")
        self.assertEqual(updated.welcome_text, "Updated greeting!")

        rule = self.store.add_faq_rule(rec.id, 999, "Price", "Plans start at 199 INR")
        self.assertEqual(rule.keyword, "price")
        self.assertEqual(
            self.store.find_faq_match(rec.id, "What is the price today?"),
            "Plans start at 199 INR",
        )

        self.store.record_interaction(rec.id, 5001)
        self.store.record_interaction(rec.id, 5001)
        self.store.record_interaction(rec.id, 5002)
        self.assertEqual(self.store.get_user_count(rec.id), 2)
        refetched = self.store.get_bot(rec.id)
        assert refetched is not None
        self.assertEqual(refetched.message_count, 3)

        with self.assertRaises(ValueError):
            self.store.add_bot(999, 123456789, "dup", token, "echo", "Hi")

        stopped = self.store.set_status(rec.id, 999, "stopped")
        self.assertEqual(stopped.status, "stopped")

        self.store.delete_bot(rec.id, 999)
        self.assertEqual(len(self.store.list_owner_bots(999)), 0)

    def test_build_child_dispatchers(self) -> None:
        for tpl in ("welcome", "support", "echo", "faq", "feedback"):
            rec = self.store.add_bot(
                owner_id=100,
                tg_bot_id=200,
                bot_username=f"{tpl}_bot",
                token=f"11111{tpl}:TOKENVALUE12345",
                template=tpl,
                welcome_text="Hi there",
            )
            dp = build_child_dispatcher(rec, store=self.store)
            self.assertGreater(len(dp.sub_routers), 0)

    @patch("child_runner.Bot")
    @patch("child_runner.build_child_dispatcher")
    async def test_manager_start_stop_and_broadcast(
        self,
        mock_build_dp: MagicMock,
        mock_bot_cls: MagicMock,
    ) -> None:
        rec = self.store.add_bot(
            owner_id=100,
            tg_bot_id=200,
            bot_username="live_test_bot",
            token="999999:AABBCCDDEEFF",
            template="echo",
            welcome_text="Hi",
        )
        self.store.record_interaction(rec.id, 7001)
        self.store.record_interaction(rec.id, 7002)

        fake_bot = MagicMock()
        fake_bot.send_message = AsyncMock()
        fake_bot.session.close = AsyncMock()
        mock_bot_cls.return_value = fake_bot

        fake_dp = MagicMock()

        async def _fake_polling(*args, **kwargs):
            await asyncio.sleep(10)

        fake_dp.start_polling = AsyncMock(side_effect=_fake_polling)
        mock_build_dp.return_value = fake_dp

        manager = BotManager(store=self.store)
        await manager.start_bot(rec)
        self.assertTrue(manager.is_running(rec.id))

        sent, failed = await manager.broadcast(rec, "Hello users!")
        self.assertEqual((sent, failed), (2, 0))

        await manager.stop_bot(rec.id)
        self.assertFalse(manager.is_running(rec.id))
        fake_bot.session.close.assert_awaited()


if __name__ == "__main__":
    unittest.main()
