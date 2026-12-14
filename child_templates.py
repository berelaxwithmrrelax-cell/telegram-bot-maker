"""Template-specific handlers, command menus, and start guides for child bots."""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path
from typing import Any, Callable

import yt_dlp
from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, FSInputFile, InlineKeyboardButton, InlineKeyboardMarkup, Message

from factory_db import FactoryStore, ManagedBot

TEMPLATE_MENU_COMMANDS: dict[str, list[tuple[str, str]]] = {
    "music": [
        ("start", "Show music menu"),
        ("play", "Play a song by name or URL"),
        ("search", "Search top 5 tracks"),
        ("help", "Show help"),
    ],
    "coupon": [
        ("start", "Open coupon store"),
        ("coupons", "Browse available coupons"),
        ("buy", "Create an order"),
        ("pay", "Submit payment reference"),
        ("myorders", "View your orders and codes"),
        ("addproduct", "Admin: Add coupon product"),
        ("addcode", "Admin: Add coupon codes"),
        ("pending", "Admin: View pending orders"),
        ("approve", "Admin: Approve an order"),
        ("reject", "Admin: Reject an order"),
    ],
    "notes": [
        ("start", "Show notes menu"),
        ("add", "Add a new note or task"),
        ("list", "List your saved notes"),
        ("done", "Mark a note done"),
        ("clear", "Clear all notes"),
    ],
    "poll": [
        ("start", "Show poll instructions"),
        ("poll", "Create a poll"),
        ("help", "Show help"),
    ],
    "fileinfo": [
        ("start", "Show your IDs and instructions"),
        ("id", "Show your User & Chat ID"),
        ("help", "Show help"),
    ],
    "faq": [("start", "Show welcome & FAQ topics"), ("help", "Show help")],
    "support": [("start", "Start support chat"), ("help", "Show help")],
    "feedback": [("start", "Send feedback"), ("help", "Show help")],
    "welcome": [("start", "Show greeting"), ("help", "Show help")],
    "echo": [("start", "Start echo bot"), ("help", "Show help")],
}

TEMPLATE_START_HINTS: dict[str, str] = {
    "music": "Commands:\n/play <song name or URL>\n/search <song name>\n(Or just send any song name directly!)",
    "coupon": (
        "Customer: /coupons, /buy <id>, /pay <order_id> <ref>, /myorders\n"
        "Owner: /addproduct <title> | <price>, /addcode <id> <c1,c2>, /pending, /approve <id>, /reject <id>"
    ),
    "notes": "Commands:\n/add <note> (or send any text directly!)\n/list\n/done <id>\n/clear",
    "poll": "Usage:\n/poll Question | Option 1 | Option 2 | Option 3\n(Or send `Question | Opt 1 | Opt 2` directly!)",
    "fileinfo": "Send any text, photo, video, audio, sticker, or document to inspect its Telegram IDs (or /id).",
    "faq": "Ask any question! (Owner can add keyword rules from the Bot Maker /mybots dashboard.)",
    "support": "Send any message here and it will be forwarded directly to support.",
    "feedback": "Send your feedback or suggestion anytime.",
    "welcome": "Send any message to receive the greeting.",
    "echo": "Send any text message and I will echo it back.",
}


def start_markup_for(template: str) -> InlineKeyboardMarkup | None:
    if template == "coupon":
        return InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(text="Browse Coupons", callback_data="cmenu:coupons"),
                    InlineKeyboardButton(text="My Orders", callback_data="cmenu:orders"),
                ]
            ]
        )
    if template == "notes":
        return InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="View My Notes", callback_data="nmenu:list")]]
        )
    return None


def _register_music(router: Router, record: ManagedBot, store: FactoryStore | None, get_welcome: Callable[[], str]) -> None:
    search_cache: dict[int, list[tuple[str, str]]] = {}

    def _search_yt(query: str, limit: int = 5) -> list[tuple[str, str]]:
        opts = {"quiet": True, "no_warnings": True, "extract_flat": True, "skip_download": True}
        with yt_dlp.YoutubeDL(opts) as ydl:
            data = ydl.extract_info(f"ytsearch{limit}:{query}", download=False)
        entries = (data or {}).get("entries") or []
        return [
            (str(e.get("title") or "Track"), str(e.get("webpage_url") or e.get("url") or ""))
            for e in entries
            if e and (e.get("webpage_url") or e.get("url"))
        ][:limit]

    def _download_yt(url_or_query: str, out_dir: Path) -> tuple[Path, str, str, int]:
        opts: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "format": "bestaudio[ext=m4a]/bestaudio/best",
            "outtmpl": str(out_dir / "%(id)s.%(ext)s"),
            "max_filesize": 45 * 1024 * 1024,
        }
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url_or_query, download=True)
            if info and "entries" in info:
                info = (info.get("entries") or [None])[0]
            if not info:
                raise ValueError("No audio found.")
            path = Path(ydl.prepare_filename(info))
            return path, str(info.get("title") or "Song"), str(info.get("uploader") or "Artist"), int(info.get("duration") or 0)

    async def _send_song(chat_id: int, target: str, bot: Bot, status_msg: Message | bool | None) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            try:
                path, title, artist, dur = await asyncio.to_thread(_download_yt, target, Path(tmp))
                await bot.send_audio(
                    chat_id=chat_id,
                    audio=FSInputFile(path),
                    title=title,
                    performer=artist,
                    duration=dur or None,
                    caption=f"{title} — {artist}",
                )
                if isinstance(status_msg, Message):
                    await status_msg.delete()
            except Exception as exc:
                if isinstance(status_msg, Message):
                    await status_msg.edit_text(f"Could not fetch song: {exc}")
                else:
                    await bot.send_message(chat_id=chat_id, text=f"Could not fetch song: {exc}")

    @router.message(Command("play"))
    async def music_play(message: Message, command: CommandObject, bot: Bot) -> None:
        query = (command.args or "").strip()
        if not query:
            await message.answer("Usage: /play <song name or URL>")
            return
        status = await message.answer(f"Fetching '{query}'...")
        target = query if query.startswith(("http://", "https://")) else f"ytsearch1:{query}"
        await _send_song(message.chat.id, target, bot, status)

    @router.message(Command("search"))
    async def music_search(message: Message, command: CommandObject) -> None:
        query = (command.args or "").strip()
        if not query or not message.from_user:
            await message.answer("Usage: /search <song name>")
            return
        wait = await message.answer(f"Searching '{query}'...")
        try:
            results = await asyncio.to_thread(_search_yt, query, 5)
        except Exception as exc:
            await wait.edit_text(f"Search failed: {exc}")
            return
        if not results:
            await wait.edit_text("No songs found.")
            return
        search_cache[message.from_user.id] = results
        buttons = [
            [InlineKeyboardButton(text=f"{i + 1}. {title[:34]}", callback_data=f"mplay:{i}")]
            for i, (title, _) in enumerate(results)
        ]
        await wait.edit_text("Pick a song:", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))

    @router.callback_query(F.data.startswith("mplay:"))
    async def cb_music_pick(query: CallbackQuery, bot: Bot) -> None:
        await query.answer()
        if not query.message:
            return
        raw = (query.data or "").split(":", 1)[1]
        picks = search_cache.get(query.from_user.id, [])
        if not raw.isdigit() or int(raw) >= len(picks):
            await query.message.answer("Search expired. Run /search again.")
            return
        title, url = picks[int(raw)]
        status = await query.message.edit_text(f"Downloading {title}...")
        await _send_song(query.message.chat.id, url, bot, status)

    @router.message(F.text & ~F.text.startswith("/"))
    async def music_plain_text(message: Message, bot: Bot) -> None:
        query = (message.text or "").strip()
        if not query:
            return
        status = await message.answer(f"Fetching '{query}'...")
        target = query if query.startswith(("http://", "https://")) else f"ytsearch1:{query}"
        await _send_song(message.chat.id, target, bot, status)


def _register_coupon(router: Router, record: ManagedBot, store: FactoryStore | None, get_welcome: Callable[[], str]) -> None:
    if not store:
        return

    def _coupons_payload() -> tuple[str, InlineKeyboardMarkup | None]:
        products = store.list_child_products(record.id)
        if not products:
            return "No coupons listed yet. Owner can add with /addproduct Name | Price", None
        lines = ["Available Coupons:\n"]
        buttons = []
        for p in products:
            lines.append(f"#{p.id} - {p.title} ({p.price:.2f}) [{p.stock} left]")
            if p.stock > 0:
                buttons.append([InlineKeyboardButton(text=f"Buy #{p.id} {p.title}", callback_data=f"cbuy:{p.id}")])
        return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=buttons) if buttons else None

    def _orders_text(user_id: int) -> str:
        orders = store.list_child_user_orders(record.id, user_id)
        if not orders:
            return "No orders yet. Use /coupons to browse."
        return "\n".join(
            f"#{o.id} {o.product_title} [{o.status}]" + (f" | Code: {o.delivered_code}" if o.delivered_code else "")
            for o in orders
        )

    @router.message(Command("coupons"))
    async def c_coupons(message: Message) -> None:
        text, markup = _coupons_payload()
        await message.answer(text, reply_markup=markup)

    @router.callback_query(F.data.startswith("cmenu:"))
    async def cb_cmenu(query: CallbackQuery) -> None:
        await query.answer()
        if not query.message:
            return
        target = (query.data or "").split(":", 1)[1]
        if target == "coupons":
            text, markup = _coupons_payload()
            await query.message.answer(text, reply_markup=markup)
        elif target == "orders":
            await query.message.answer(_orders_text(query.from_user.id))

    @router.message(Command("buy"))
    async def c_buy(message: Message, command: CommandObject) -> None:
        if not message.from_user or not (command.args or "").strip().isdigit():
            await message.answer("Usage: /buy <product_id>")
            return
        try:
            order = store.create_child_order(
                record.id,
                message.from_user.id,
                message.from_user.username or message.from_user.full_name,
                int((command.args or "").strip()),
            )
            await message.answer(f"Order #{order.id} created ({order.product_title}, {order.amount:.2f}).\nSubmit payment ref: /pay {order.id} <ref>")
        except ValueError as exc:
            await message.answer(str(exc))

    @router.callback_query(F.data.startswith("cbuy:"))
    async def cb_cbuy(query: CallbackQuery) -> None:
        await query.answer()
        if not query.message:
            return
        pid = (query.data or "").split(":", 1)[1]
        if not pid.isdigit():
            return
        try:
            order = store.create_child_order(record.id, query.from_user.id, query.from_user.username or query.from_user.full_name, int(pid))
            await query.message.answer(f"Order #{order.id} created ({order.product_title}, {order.amount:.2f}).\nSubmit payment ref: /pay {order.id} <ref>")
        except ValueError as exc:
            await query.message.answer(str(exc))

    @router.message(Command("pay"))
    async def c_pay(message: Message, command: CommandObject, bot: Bot) -> None:
        if not message.from_user:
            return
        parts = (command.args or "").split(maxsplit=1)
        if len(parts) < 2 or not parts[0].isdigit():
            await message.answer("Usage: /pay <order_id> <payment_ref>")
            return
        try:
            order = store.submit_child_payment(record.id, int(parts[0]), message.from_user.id, parts[1])
        except ValueError as exc:
            await message.answer(str(exc))
            return
        await message.answer(f"Payment ref saved for Order #{order.id}. Awaiting owner approval.")
        markup = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(text="Approve & Deliver", callback_data=f"capprove:{order.id}"),
                    InlineKeyboardButton(text="Reject", callback_data=f"creject:{order.id}"),
                ]
            ]
        )
        await bot.send_message(
            chat_id=record.owner_id,
            text=f"[@{record.bot_username}] Order #{order.id} ({order.product_title}) Ref: {order.payment_ref}",
            reply_markup=markup,
        )

    @router.message(Command("myorders"))
    async def c_orders(message: Message) -> None:
        if not message.from_user:
            return
        await message.answer(_orders_text(message.from_user.id))

    @router.message(Command("addproduct"))
    async def c_addproduct(message: Message, command: CommandObject) -> None:
        if not message.from_user or message.from_user.id != record.owner_id:
            await message.answer("Owner access required.")
            return
        parts = [p.strip() for p in (command.args or "").split("|")]
        if len(parts) < 2 or not parts[0]:
            await message.answer("Usage: /addproduct <title> | <price>")
            return
        try:
            pid = store.add_child_product(record.id, parts[0], float(parts[1]))
            await message.answer(f"Product #{pid} added. Use /addcode {pid} CODE1,CODE2")
        except ValueError:
            await message.answer("Price must be a number.")

    @router.message(Command("addcode"))
    async def c_addcode(message: Message, command: CommandObject) -> None:
        if not message.from_user or message.from_user.id != record.owner_id:
            await message.answer("Owner access required.")
            return
        parts = (command.args or "").split(maxsplit=1)
        if len(parts) < 2 or not parts[0].isdigit():
            await message.answer("Usage: /addcode <product_id> <code1,code2>")
            return
        try:
            added = store.add_child_codes(record.id, int(parts[0]), parts[1].split(","))
            await message.answer(f"Added {added} code(s).")
        except ValueError as exc:
            await message.answer(str(exc))

    @router.message(Command("pending"))
    async def c_pending(message: Message) -> None:
        if not message.from_user or message.from_user.id != record.owner_id:
            await message.answer("Owner access required.")
            return
        orders = store.list_child_pending_orders(record.id)
        if not orders:
            await message.answer("No pending orders.")
            return
        for o in orders:
            markup = InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        InlineKeyboardButton(text="Approve & Deliver", callback_data=f"capprove:{o.id}"),
                        InlineKeyboardButton(text="Reject", callback_data=f"creject:{o.id}"),
                    ]
                ]
            )
            await message.answer(
                f"Order #{o.id} - {o.product_title} ({o.amount:.2f}) | Ref: {o.payment_ref}",
                reply_markup=markup,
            )

    @router.message(Command("approve"))
    async def c_approve(message: Message, command: CommandObject, bot: Bot) -> None:
        if not message.from_user or message.from_user.id != record.owner_id:
            await message.answer("Owner access required.")
            return
        arg = (command.args or "").strip()
        if not arg.isdigit():
            await message.answer("Usage: /approve <order_id>")
            return
        try:
            order = store.approve_child_order(record.id, int(arg))
            await bot.send_message(chat_id=order.user_id, text=f"Order #{order.id} approved! Code: {order.delivered_code}")
            await message.answer(f"Order #{order.id} delivered.")
        except ValueError as exc:
            await message.answer(str(exc))

    @router.message(Command("reject"))
    async def c_reject(message: Message, command: CommandObject, bot: Bot) -> None:
        if not message.from_user or message.from_user.id != record.owner_id:
            await message.answer("Owner access required.")
            return
        arg = (command.args or "").strip()
        if not arg.isdigit():
            await message.answer("Usage: /reject <order_id>")
            return
        try:
            order = store.reject_child_order(record.id, int(arg))
            await bot.send_message(chat_id=order.user_id, text=f"Order #{order.id} ({order.product_title}) was rejected.")
            await message.answer(f"Order #{order.id} rejected.")
        except ValueError as exc:
            await message.answer(str(exc))

    @router.callback_query(F.data.startswith(("capprove:", "creject:")))
    async def cb_capproval(query: CallbackQuery, bot: Bot) -> None:
        await query.answer()
        if query.from_user.id != record.owner_id or not query.message:
            return
        action, _, oid = (query.data or "").partition(":")
        if not oid.isdigit():
            return
        try:
            if action == "capprove":
                order = store.approve_child_order(record.id, int(oid))
                await bot.send_message(chat_id=order.user_id, text=f"Order #{order.id} approved! Code: {order.delivered_code}")
                await query.message.edit_text(f"Order #{order.id} approved & delivered.")
            else:
                order = store.reject_child_order(record.id, int(oid))
                await bot.send_message(chat_id=order.user_id, text=f"Order #{order.id} ({order.product_title}) was rejected.")
                await query.message.edit_text(f"Order #{order.id} rejected.")
        except ValueError as exc:
            await query.message.answer(str(exc))

    @router.message(F.text & ~F.text.startswith("/"))
    async def c_plain_fallback(message: Message) -> None:
        await message.answer(
            "Use the buttons below or /coupons to browse deals.",
            reply_markup=start_markup_for("coupon"),
        )


def _register_notes(router: Router, record: ManagedBot, store: FactoryStore | None, get_welcome: Callable[[], str]) -> None:
    if not store:
        return

    def _notes_text(user_id: int) -> str:
        rows = store.list_notes(record.id, user_id)
        if not rows:
            return "No notes yet. Send any text or use /add <text>"
        return "\n".join(f"{'[x]' if done else '[ ]'} #{nid}: {txt}" for nid, txt, done in rows)

    @router.message(Command("add"))
    async def n_add(message: Message, command: CommandObject) -> None:
        if not message.from_user or not (command.args or "").strip():
            await message.answer("Usage: /add <task or note>")
            return
        nid = store.add_note(record.id, message.from_user.id, command.args or "")
        await message.answer(f"Saved note #{nid}.", reply_markup=start_markup_for("notes"))

    @router.message(Command("list"))
    async def n_list(message: Message) -> None:
        if not message.from_user:
            return
        await message.answer(_notes_text(message.from_user.id))

    @router.callback_query(F.data == "nmenu:list")
    async def cb_nlist(query: CallbackQuery) -> None:
        await query.answer()
        if query.message:
            await query.message.answer(_notes_text(query.from_user.id))

    @router.message(Command("done"))
    async def n_done(message: Message, command: CommandObject) -> None:
        if not message.from_user or not (command.args or "").strip().isdigit():
            await message.answer("Usage: /done <note_id>")
            return
        ok = store.mark_note_done(record.id, message.from_user.id, int((command.args or "").strip()))
        await message.answer("Marked done!" if ok else "Note not found.")

    @router.message(Command("clear"))
    async def n_clear(message: Message) -> None:
        if not message.from_user:
            return
        removed = store.clear_notes(record.id, message.from_user.id)
        await message.answer(f"Cleared {removed} note(s).")

    @router.message(F.text & ~F.text.startswith("/"))
    async def n_plain_save(message: Message) -> None:
        if not message.from_user or not (message.text or "").strip():
            return
        nid = store.add_note(record.id, message.from_user.id, message.text or "")
        await message.answer(f"Saved note #{nid}.", reply_markup=start_markup_for("notes"))


def _register_poll(router: Router, record: ManagedBot, store: FactoryStore | None, get_welcome: Callable[[], str]) -> None:
    async def _send_poll(message: Message, raw: str) -> None:
        parts = [p.strip() for p in raw.split("|") if p.strip()]
        if len(parts) < 3:
            await message.answer("Usage: /poll Question | Option 1 | Option 2 | ...")
            return
        options = [opt[:100] for opt in parts[1:11]]
        await message.answer_poll(question=parts[0][:300], options=options, is_anonymous=False)

    @router.message(Command("poll"))
    async def p_poll(message: Message, command: CommandObject) -> None:
        await _send_poll(message, command.args or "")

    @router.message(F.text & ~F.text.startswith("/"))
    async def p_plain_poll(message: Message) -> None:
        await _send_poll(message, message.text or "")


def _register_fileinfo(router: Router, record: ManagedBot, store: FactoryStore | None, get_welcome: Callable[[], str]) -> None:
    async def _reply_ids(message: Message) -> None:
        uid = message.from_user.id if message.from_user else "unknown"
        lines = [f"User ID: {uid}", f"Chat ID: {message.chat.id}", f"Chat Type: {message.chat.type}"]
        if message.document:
            lines.append(f"Document File ID: {message.document.file_id}")
        elif message.photo:
            lines.append(f"Photo File ID: {message.photo[-1].file_id}")
        elif message.video:
            lines.append(f"Video File ID: {message.video.file_id}")
        elif message.audio:
            lines.append(f"Audio File ID: {message.audio.file_id}")
        elif message.sticker:
            lines.append(f"Sticker File ID: {message.sticker.file_id}")
        await message.answer("\n".join(lines))

    @router.message(Command("id"))
    async def f_id(message: Message) -> None:
        await _reply_ids(message)

    @router.message(~Command("start", "help"))
    async def f_inspect(message: Message) -> None:
        await _reply_ids(message)


TEMPLATE_BUILDERS = {
    "music": _register_music,
    "coupon": _register_coupon,
    "notes": _register_notes,
    "poll": _register_poll,
    "fileinfo": _register_fileinfo,
}
