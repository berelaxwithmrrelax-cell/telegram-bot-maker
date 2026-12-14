# Telegram Bot Maker (Bot Factory)

A Python Telegram bot that lets users create, customize, host, monitor, and broadcast through live Telegram bots directly inside Telegram using tokens from [@BotFather](https://t.me/BotFather).

## 10 Built-In Bot Templates
1. **Music Player Bot** (`music`) — `/play`, `/search` audio streaming via `yt-dlp`
2. **Coupon Selling Bot** (`coupon`) — Per-bot SQLite store (`/coupons`, `/buy`, `/pay`, `/addproduct`, `/addcode`, `/approve`)
3. **Support Forwarder Bot** (`support`) — Two-way relay between users and the bot owner
4. **FAQ Auto-Reply Bot** (`faq`) — Keyword-triggered replies managed from `/mybots`
5. **Feedback / Lead Collector** (`feedback`) — Collects submissions and forwards them to the owner
6. **Notes / Todo Bot** (`notes`) — Per-user tasks (`/add`, `/list`, `/done`, `/clear`)
7. **Poll Maker Bot** (`poll`) — Create Telegram polls via `/poll Question | Opt1 | Opt2`
8. **File / ID Inspector Bot** (`fileinfo`) — Returns user ID, chat ID, and Telegram media `file_id`s
9. **Welcome Bot** (`welcome`) — Auto-replies with a customizable greeting
10. **Echo Bot** (`echo`) — Echoes incoming text messages

## Management Features (`/mybots`)
- User & message count analytics
- Edit `/start` welcome message live
- Add / view FAQ keyword rules
- Broadcast announcements to all users of a child bot
- Start / Stop / Delete controls with SQLite auto-recovery on restart

## Setup
1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and set your master `BOT_TOKEN` (and optional `ALLOWED_USER_IDS`).
3. Run the master bot:
   ```bash
   python bot.py
   ```
4. Run unit tests:
   ```bash
   python -m unittest discover -s tests -v
   ```
