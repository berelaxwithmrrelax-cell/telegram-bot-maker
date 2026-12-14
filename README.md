# Telegram Bot Maker (Bot Factory)

A Python Telegram bot that lets users create, configure, start, stop, and delete live Telegram bots directly inside Telegram using tokens from [@BotFather](https://t.me/BotFather).

## Features
- Interactive `/newbot` wizard inside Telegram
- Live token verification via Telegram `getMe` API
- Three ready-to-use bot templates:
  - **Welcome Bot** — Auto-replies with a custom greeting
  - **Support Forwarder Bot** — Forwards user messages to the bot owner and relays replies back
  - **Echo Bot** — Echoes incoming text messages
- Concurrent child bot hosting in one `asyncio` runtime
- Persistent SQLite registry with automatic child bot recovery on restart (`/mybots` to Start/Stop/Delete)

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
   python -m unittest discover -s tests
   ```
