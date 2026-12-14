"""Runtime manager that launches, tracks, and stops user-created child Telegram bots."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

from aiogram import BaseMiddleware, Bot, Dispatcher, F, Router
from aiogram.filters import Command
from aiogram.types import BotCommand, Message, TelegramObject

from child_templates import (
    TEMPLATE_BUILDERS,
    TEMPLATE_MENU_COMMANDS,
    TEMPLATE_START_HINTS,
    start_markup_for,
)
from factory_db import FactoryStore, ManagedBot

logger = logging.getLogger(__name__)


class _StatsMiddleware(BaseMiddleware):
    def __init__(self, store: FactoryStore | None, record_id: int) -> None:
        self.store = store
        self.record_id = record_id

    async def __call__(self, handler, event: TelegramObject, data: dict):
        if self.store and isinstance(event, Message) and event.from_user:
            self.store.record_interaction(self.record_id, event.from_user.id)
        return await handler(event, data)


def build_child_dispatcher(record: ManagedBot, store: FactoryStore | None = None) -> Dispatcher:
    """Create an isolated Dispatcher implementing the selected bot template."""
    dp = Dispatcher()
    router = Router()
    reply_map: dict[int, int] = {}

    if store:
        router.message.middleware(_StatsMiddleware(store, record.id))

    def _current_welcome() -> str:
        latest = store.get_bot(record.id) if store else None
        return latest.welcome_text if latest else record.welcome_text

    def _start_text() -> str:
        hint = TEMPLATE_START_HINTS.get(record.template, "")
        welcome = _current_welcome()
        return f"{welcome}\n\n{hint}" if hint else welcome

    @router.message(Command("start"))
    async def child_start(message: Message) -> None:
        await message.answer(_start_text(), reply_markup=start_markup_for(record.template))

    @router.message(Command("help"))
    async def child_help(message: Message) -> None:
        await message.answer(f"@{record.bot_username} ({record.template} bot)\n\n{_start_text()}")

    builder = TEMPLATE_BUILDERS.get(record.template)
    if builder:
        builder(router, record, store, _current_welcome)
    elif record.template == "welcome":

        @router.message(F.text)
        async def child_welcome_reply(message: Message) -> None:
            await message.answer(_current_welcome())

    elif record.template == "echo":

        @router.message(F.text)
        async def child_echo(message: Message) -> None:
            await message.answer(message.text or "")

        @router.message()
        async def child_echo_non_text(message: Message) -> None:
            await message.answer("Send any text message to echo it back.")

    elif record.template == "faq":

        @router.message(F.text)
        async def child_faq(message: Message) -> None:
            text = message.text or ""
            if store:
                matched = store.find_faq_match(record.id, text)
                if matched:
                    await message.answer(matched)
                    return
                rules = store.list_faq_rules(record.id)
                if rules:
                    topics = ", ".join(r.keyword for r in rules)
                    await message.answer(f"{_current_welcome()}\n\nAvailable FAQ keywords: {topics}")
                    return
            await message.answer(f"{_current_welcome()}\n\n(No FAQ rules configured yet.)")

    elif record.template == "feedback":

        @router.message()
        async def child_feedback(message: Message, bot: Bot) -> None:
            sender = message.from_user
            sender_tag = f"@{sender.username}" if sender and sender.username else f"User {sender.id if sender else 'unknown'}"
            await bot.send_message(
                chat_id=record.owner_id,
                text=f"New Feedback for @{record.bot_username} from {sender_tag}:\n\n{message.text or '[Media message]'}",
            )
            await message.answer("Thank you! Your feedback has been submitted.")

    elif record.template == "support":

        @router.message()
        async def child_support(message: Message, bot: Bot) -> None:
            if not message.from_user:
                return
            if message.from_user.id == record.owner_id and message.reply_to_message:
                target_user = reply_map.get(message.reply_to_message.message_id)
                if target_user:
                    await bot.copy_message(
                        chat_id=target_user,
                        from_chat_id=message.chat.id,
                        message_id=message.message_id,
                    )
                    await message.answer("Reply sent to user.")
                else:
                    await message.answer("Reply to a forwarded user message to respond.")
                return

            header = (
                f"Support message from {message.from_user.full_name} "
                f"(@{message.from_user.username or 'no_username'}, ID: {message.from_user.id}):"
            )
            hdr = await bot.send_message(chat_id=record.owner_id, text=header)
            fwd = await bot.copy_message(
                chat_id=record.owner_id,
                from_chat_id=message.chat.id,
                message_id=message.message_id,
            )
            reply_map[hdr.message_id] = message.from_user.id
            reply_map[fwd.message_id] = message.from_user.id
            await message.answer("Your message was forwarded to support.")

    dp.include_router(router)
    return dp


@dataclass
class _RunningEntry:
    bot: Bot
    dispatcher: Dispatcher
    task: asyncio.Task[None]


class BotManager:
    """Tracks and controls polling tasks for all live child bots."""

    def __init__(self, store: FactoryStore | None = None) -> None:
        self.store = store
        self._running: dict[int, _RunningEntry] = {}

    def is_running(self, record_id: int) -> bool:
        entry = self._running.get(record_id)
        return bool(entry and not entry.task.done())

    async def start_bot(self, record: ManagedBot) -> None:
        if self.is_running(record.id):
            return

        bot = Bot(token=record.token)
        dp = build_child_dispatcher(record, store=self.store)

        cmds = [BotCommand(command=c, description=d) for c, d in TEMPLATE_MENU_COMMANDS.get(record.template, [])]
        if cmds:
            try:
                await bot.set_my_commands(cmds)
            except Exception as exc:
                logger.debug("Could not set commands for @%s: %s", record.bot_username, exc)

        async def _runner() -> None:
            try:
                await dp.start_polling(bot, handle_signals=False)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("Child bot @%s stopped with error: %s", record.bot_username, exc)
            finally:
                await bot.session.close()
                self._running.pop(record.id, None)

        task = asyncio.create_task(_runner(), name=f"child-bot-{record.id}")
        self._running[record.id] = _RunningEntry(bot=bot, dispatcher=dp, task=task)

    async def stop_bot(self, record_id: int) -> None:
        entry = self._running.pop(record_id, None)
        if not entry:
            return
        entry.task.cancel()
        try:
            await entry.task
        except asyncio.CancelledError:
            pass
        await entry.bot.session.close()

    async def broadcast(self, record: ManagedBot, text: str) -> tuple[int, int]:
        """Broadcast a message from the child bot to all tracked users. Returns (sent, failed)."""
        if not self.store:
            return 0, 0
        user_ids = self.store.list_bot_user_ids(record.id)
        if not user_ids:
            return 0, 0
        entry = self._running.get(record.id)
        temp_bot = None
        bot = entry.bot if entry else Bot(token=record.token)
        if not entry:
            temp_bot = bot

        sent = 0
        failed = 0
        try:
            for uid in user_ids:
                try:
                    await bot.send_message(chat_id=uid, text=text)
                    sent += 1
                except Exception:
                    failed += 1
        finally:
            if temp_bot:
                await temp_bot.session.close()
        return sent, failed

    async def stop_all(self) -> None:
        for record_id in list(self._running):
            await self.stop_bot(record_id)
