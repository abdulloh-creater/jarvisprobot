"""
JARVIS OS v3.0 — 24/7 Cloud Runner (Railway / Render / Fly.io / VPS)
Kompyuter o'chiq bo'lganda ham Web HUD + Telegram Ovozli/Matnli Bot 24/7 ishlashi uchun.
"""
import asyncio
import os
import uvicorn
from server import app
from telegram_bridge import run_bot


async def main() -> None:
    port = int(os.getenv("PORT", os.getenv("JARVIS_PORT", "7331")))
    config = uvicorn.Config(app, host="0.0.0.0", port=port, log_level="info")
    server = uvicorn.Server(config)

    # Web server va Telegram botni parallel 24/7 ishga tushiramiz
    await asyncio.gather(
        server.serve(),
        run_bot(),
    )


if __name__ == "__main__":
    asyncio.run(main())
