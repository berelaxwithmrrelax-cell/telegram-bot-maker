# Telegram Bot Maker (Bot Factory)

A Python Telegram bot that lets users create, customize, host, monitor, and broadcast through live Telegram bots directly inside Telegram using tokens from [@BotFather](https://t.me/BotFather).

## Features
- Interactive `/newbot` wizard inside Telegram with live token verification (`getMe`)
- Five built-in bot templates:
  - **Welcome Bot** — Auto-replies with a customizable greeting
  - **Support Forwarder Bot** — Two-way relay between users and the bot owner
  - **FAQ Auto-Reply Bot** — Keyword-triggered replies managed from `/mybots`
  - **Feedback / Lead Collector Bot** — Collects and forwards submissions to the owner
  - **Echo Bot** — Echoes incoming text messages
- Per-bot live dashboard in `/mybots`:
  - User & message count analytics
  - Edit Welcome text live without restarting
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
