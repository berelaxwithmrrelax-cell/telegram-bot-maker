"""Runtime manager that launches and stops user-created child Telegram bots."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command
from aiogram.types import Message

from factory_db import ManagedBot

logger = logging.getLogger(__name__)


def build_child_dispatcher(record: ManagedBot) -> Dispatcher:
    """Create an isolated Dispatcher implementing the selected bot template."""
    dp = Dispatcher()
    router = Router()
    reply_map: dict[int, int] = {}

    @router.message(Command("start"))
    async def child_start(message: Message) -> None:
        await message.answer(record.welcome_text)

    if record.template == "welcome":

        @router.message(F.text)
        async def child_welcome_reply(message: Message) -> None:
            await message.answer(record.welcome_text)

    elif record.template == "echo":

        @router.message(F.text)
        async def child_echo(message: Message) -> None:
            await message.answer(message.text or "")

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
            await bot.send_message(chat_id=record.owner_id, text=header)
            fwd = await bot.copy_message(
                chat_id=record.owner_id,
                from_chat_id=message.chat.id,
                message_id=message.message_id,
            )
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

    def __init__(self) -> None:
        self._running: dict[int, _RunningEntry] = {}

    def is_running(self, record_id: int) -> bool:
        entry = self._running.get(record_id)
        return bool(entry and not entry.task.done())

    async def start_bot(self, record: ManagedBot) -> None:
        if self.is_running(record.id):
            return

        bot = Bot(token=record.token)
        dp = build_child_dispatcher(record)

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

    async def stop_all(self) -> None:
        for record_id in list(self._running):
            await self.stop_bot(record_id)
