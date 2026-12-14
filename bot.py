"""Telegram Bot Maker using Telegram (Master Bot powered by aiogram 3)."""

from __future__ import annotations

import asyncio
import logging
import os

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from dotenv import load_dotenv

from child_runner import BotManager
from factory_db import FactoryStore, mask_token

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger(__name__)


def _parse_allowed_users() -> set[int]:
    raw = os.getenv("ALLOWED_USER_IDS", "")
    return {int(p.strip()) for p in raw.split(",") if p.strip().isdigit()}


ALLOWED_USERS = _parse_allowed_users()
STORE = FactoryStore(os.getenv("DB_PATH", "bot_factory.db"))
MANAGER = BotManager()
router = Router()

DEFAULT_WELCOMES = {
    "welcome": "Hello! Thanks for messaging me.",
    "support": "Welcome to Support! Send your message here and our team will reply.",
    "echo": "Echo Bot ready! Send any text message.",
}


class CreateBotStates(StatesGroup):
    choosing_template = State()
    waiting_token = State()
    waiting_welcome = State()


def _is_allowed(user_id: int | None) -> bool:
    if not ALLOWED_USERS:
        return True
    return bool(user_id and user_id in ALLOWED_USERS)


def _template_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Welcome Bot (Auto-reply)", callback_data="tpl:welcome")],
            [InlineKeyboardButton(text="Support Forwarder Bot", callback_data="tpl:support")],
            [InlineKeyboardButton(text="Echo Bot", callback_data="tpl:echo")],
        ]
    )


async def _verify_bot_token(token: str) -> tuple[int, str]:
    probe = Bot(token=token.strip())
    try:
        me = await probe.get_me()
        return me.id, me.username or me.full_name
    finally:
        await probe.session.close()


@router.message(Command("start"))
async def cmd_start(message: Message) -> None:
    if not _is_allowed(message.from_user.id if message.from_user else None):
        await message.answer("You are not authorized to use this Bot Maker.")
        return
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Create New Bot", callback_data="factory:new")],
            [InlineKeyboardButton(text="My Bots", callback_data="factory:list")],
        ]
    )
    await message.answer(
        "Welcome to Telegram Bot Maker!\n"
        "Create and host working Telegram bots directly inside Telegram.\n\n"
        "Commands:\n"
        "/newbot - Create & launch a new bot\n"
        "/mybots - Manage your created bots\n"
        "/cancel - Cancel current setup\n"
        "/help - Show instructions",
        reply_markup=keyboard,
    )


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await cmd_start(message)


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Current bot setup cancelled.")


@router.message(Command("newbot"))
async def cmd_newbot(message: Message, state: FSMContext) -> None:
    if not _is_allowed(message.from_user.id if message.from_user else None):
        await message.answer("Access denied.")
        return
    await state.set_state(CreateBotStates.choosing_template)
    await message.answer("Step 1/3: Choose a template for your new bot:", reply_markup=_template_keyboard())


@router.callback_query(F.data == "factory:new")
async def cb_factory_new(query: CallbackQuery, state: FSMContext) -> None:
    await query.answer()
    if not _is_allowed(query.from_user.id):
        return
    await state.set_state(CreateBotStates.choosing_template)
    if query.message:
        await query.message.answer(
            "Step 1/3: Choose a template for your new bot:",
            reply_markup=_template_keyboard(),
        )


@router.callback_query(CreateBotStates.choosing_template, F.data.startswith("tpl:"))
async def cb_choose_template(query: CallbackQuery, state: FSMContext) -> None:
    await query.answer()
    template = (query.data or "").split(":", 1)[1]
    await state.update_data(template=template)
    await state.set_state(CreateBotStates.waiting_token)
    if query.message:
        await query.message.edit_text(
            f"Template selected: {template}\n\n"
            "Step 2/3: Send the bot token you got from @BotFather.\n"
            "(Send /cancel anytime to abort.)"
        )


@router.message(CreateBotStates.waiting_token, F.text)
async def step_token(message: Message, state: FSMContext) -> None:
    token = (message.text or "").strip()
    if ":" not in token:
        await message.answer("That does not look like a valid BotFather token. Please paste a valid token or /cancel.")
        return

    checking = await message.answer("Verifying token with Telegram...")
    try:
        tg_bot_id, bot_username = await _verify_bot_token(token)
    except Exception as exc:
        await checking.edit_text(f"Invalid or unreachable token: {exc}\nPlease try again or /cancel.")
        return

    await state.update_data(token=token, tg_bot_id=tg_bot_id, bot_username=bot_username)
    await state.set_state(CreateBotStates.waiting_welcome)
    await checking.edit_text(
        f"Verified @{bot_username}!\n\n"
        "Step 3/3: Send the /start welcome message for your bot (or send `skip` to use the default)."
    )


@router.message(CreateBotStates.waiting_welcome, F.text)
async def step_welcome(message: Message, state: FSMContext) -> None:
    if not message.from_user:
        return
    data = await state.get_data()
    template = data["template"]
    raw_welcome = (message.text or "").strip()
    welcome_text = DEFAULT_WELCOMES[template] if raw_welcome.lower() == "skip" else raw_welcome

    try:
        record = STORE.add_bot(
            owner_id=message.from_user.id,
            tg_bot_id=data["tg_bot_id"],
            bot_username=data["bot_username"],
            token=data["token"],
            template=template,
            welcome_text=welcome_text,
        )
    except ValueError as exc:
        await state.clear()
        await message.answer(f"Could not create bot: {exc}")
        return

    await MANAGER.start_bot(record)
    await state.clear()
    await message.answer(
        f"Your bot @{record.bot_username} is now LIVE!\n"
        f"Template: {record.template}\n"
        f"Manage it anytime with /mybots."
    )


async def _send_my_bots(target_message: Message, owner_id: int) -> None:
    bots = STORE.list_owner_bots(owner_id)
    if not bots:
        await target_message.answer("You haven't created any bots yet. Use /newbot to build one.")
        return
    for b in bots:
        live = "running" if MANAGER.is_running(b.id) else b.status
        toggle_text = "Stop" if live == "running" else "Start"
        toggle_action = "stop" if live == "running" else "start"
        markup = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(text=toggle_text, callback_data=f"bot:{toggle_action}:{b.id}"),
                    InlineKeyboardButton(text="Delete", callback_data=f"bot:delete:{b.id}"),
                ]
            ]
        )
        await target_message.answer(
            f"@{b.bot_username} (#{b.id})\n"
            f"Template: {b.template} | Status: {live}\n"
            f"Token: {mask_token(b.token)}",
            reply_markup=markup,
        )


@router.message(Command("mybots"))
async def cmd_mybots(message: Message) -> None:
    if not message.from_user or not _is_allowed(message.from_user.id):
        return
    await _send_my_bots(message, message.from_user.id)


@router.callback_query(F.data == "factory:list")
async def cb_factory_list(query: CallbackQuery) -> None:
    await query.answer()
    if query.message and _is_allowed(query.from_user.id):
        await _send_my_bots(query.message, query.from_user.id)


@router.callback_query(F.data.startswith("bot:"))
async def cb_bot_control(query: CallbackQuery) -> None:
    await query.answer()
    parts = (query.data or "").split(":")
    if len(parts) != 3 or not parts[2].isdigit():
        return
    _, action, raw_id = parts
    record_id = int(raw_id)
    owner_id = query.from_user.id

    try:
        if action == "stop":
            await MANAGER.stop_bot(record_id)
            record = STORE.set_status(record_id, owner_id, "stopped")
            msg = f"Stopped @{record.bot_username}."
        elif action == "start":
            record = STORE.set_status(record_id, owner_id, "running")
            await MANAGER.start_bot(record)
            msg = f"Started @{record.bot_username}."
        elif action == "delete":
            await MANAGER.stop_bot(record_id)
            STORE.delete_bot(record_id, owner_id)
            msg = f"Deleted bot #{record_id}."
        else:
            return
    except ValueError as exc:
        msg = str(exc)

    if query.message:
        await query.message.edit_text(msg)


async def on_startup() -> None:
    running = STORE.list_running_bots()
    for record in running:
        await MANAGER.start_bot(record)
    logger.info("Restored %d child bot(s) on startup.", len(running))


async def on_shutdown() -> None:
    await MANAGER.stop_all()
    logger.info("All child bots stopped.")


async def main() -> None:
    token = os.getenv("BOT_TOKEN")
    if not token:
        raise RuntimeError("BOT_TOKEN environment variable is not set.")

    bot = Bot(token=token)
    dp = Dispatcher()
    dp.include_router(router)
    dp.startup.register(on_startup)
    dp.shutdown.register(on_shutdown)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
