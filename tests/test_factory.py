"""Tests for FactoryStore, all 10 bot templates, coupon/notes stores, and BotManager."""

import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from child_runner import BotManager, build_child_dispatcher
from factory_db import VALID_TEMPLATES, FactoryStore, mask_token


class TestBotFactory(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.store = FactoryStore(str(Path(self.tmpdir.name) / "test_factory.db"))

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_store_crud_faq_stats_and_masking(self) -> None:
        token = "123456789:AABBCCDDEEFFGGHHIIJJ"
        self.assertEqual(mask_token(token), "123456...IIJJ")

        rec = self.store.add_bot(999, 123456789, "my_child_bot", token, "faq", "Hello FAQ!")
        self.assertEqual(rec.status, "running")
        self.assertEqual(len(self.store.list_running_bots()), 1)

        updated = self.store.update_welcome(rec.id, 999, "Updated greeting!")
        self.assertEqual(updated.welcome_text, "Updated greeting!")

        rule = self.store.add_faq_rule(rec.id, 999, "Price", "Plans start at 199 INR")
        self.assertEqual(rule.keyword, "price")
        self.assertEqual(self.store.find_faq_match(rec.id, "What is the price today?"), "Plans start at 199 INR")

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

    def test_child_notes_and_coupon_stores(self) -> None:
        notes_bot = self.store.add_bot(10, 20, "notes_bot", "111:NOTESTOKEN12345", "notes", "Hi")
        nid = self.store.add_note(notes_bot.id, 55, "Buy milk")
        self.assertEqual(len(self.store.list_notes(notes_bot.id, 55)), 1)
        self.assertTrue(self.store.mark_note_done(notes_bot.id, 55, nid))
        self.assertEqual(self.store.clear_notes(notes_bot.id, 55), 1)

        coupon_bot = self.store.add_bot(10, 21, "coupon_bot", "222:COUPONTOKEN1234", "coupon", "Hi")
        pid = self.store.add_child_product(coupon_bot.id, "Spotify 1M", 99.0)
        self.assertEqual(self.store.add_child_codes(coupon_bot.id, pid, ["SPOT-1", "SPOT-2"]), 2)
        order = self.store.create_child_order(coupon_bot.id, 77, "buyer", pid)
        self.store.submit_child_payment(coupon_bot.id, order.id, 77, "UTR777")
        self.assertEqual(len(self.store.list_child_pending_orders(coupon_bot.id)), 1)
        delivered = self.store.approve_child_order(coupon_bot.id, order.id)
        self.assertEqual(delivered.status, "delivered")
        self.assertEqual(delivered.delivered_code, "SPOT-1")

        order2 = self.store.create_child_order(coupon_bot.id, 78, "buyer2", pid)
        rejected = self.store.reject_child_order(coupon_bot.id, order2.id)
        self.assertEqual(rejected.status, "rejected")
        self.assertTrue(self.store.token_exists("222:COUPONTOKEN1234"))

    def test_build_all_10_child_dispatchers(self) -> None:
        self.assertEqual(len(VALID_TEMPLATES), 10)
        for idx, tpl in enumerate(VALID_TEMPLATES):
            rec = self.store.add_bot(
                owner_id=100,
                tg_bot_id=200 + idx,
                bot_username=f"{tpl}_bot",
                token=f"1111{idx}{tpl}:TOKENVALUE12345",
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
        rec = self.store.add_bot(100, 200, "live_test_bot", "999999:AABBCCDDEEFF", "echo", "Hi")
        self.store.record_interaction(rec.id, 7001)
        self.store.record_interaction(rec.id, 7002)

        fake_bot = MagicMock()
        fake_bot.send_message = AsyncMock()
        fake_bot.set_my_commands = AsyncMock()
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
