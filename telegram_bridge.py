"""
JARVIS OS v3.0 — Telegram Matnli va Ovozli Bot Ko'prigi
- Ovozli xabarlarni (Voice Note) qabul qilib /api/transcribe orqali matnga aylantiradi (O'zbek/Rus/Ingliz)
- Bosh agent (JARVIS) orqali kerakli agentga yo'naltiradi va o'sha agent ovozida javob qaytaradi
- Internet/DNS uzilganda avtomatik qayta ulanadi (24/7 barqaror)
"""
import asyncio
import io
import os
import httpx
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
PORT = os.getenv("PORT", os.getenv("JARVIS_PORT", "7331"))
JARVIS_API = os.getenv("JARVIS_API_URL", f"http://127.0.0.1:{PORT}").rstrip("/")
ALLOWED_IDS = {x.strip() for x in os.getenv("ALLOWED_TELEGRAM_IDS", "").split(",") if x.strip()}


async def process_and_reply(msg, user_text: str) -> None:
    from aiogram.types import BufferedInputFile

    async with httpx.AsyncClient(timeout=65.0) as client:
        r = await client.post(
            f"{JARVIS_API}/api/chat",
            json={"message": user_text, "agent_id": "auto", "source": "telegram", "lang": "uz"},
        )
        data = r.json()

    handoff = f" (JARVIS → {data.get('agent_name')})" if data.get("handoff_from") else ""
    header = f"[{data.get('agent_name', 'JARVIS')}{handoff}]"
    reply_text = data.get("response", "")
    await msg.answer(f"{header}\n{reply_text}"[:4000])

    # Agentning o'z ovozida (ayol/erkak) ovozli javob yuborish
    try:
        async with httpx.AsyncClient(timeout=25.0) as client:
            tts = await client.post(
                f"{JARVIS_API}/api/tts",
                json={"text": reply_text[:450], "lang": "uz", "agent_id": data.get("agent_id", "jarvis")},
            )
            if tts.headers.get("content-type", "").startswith("audio/"):
                await msg.answer_voice(BufferedInputFile(tts.content, filename="jarvis_reply.mp3"))
    except Exception:
        pass


async def run_bot() -> None:
    if not BOT_TOKEN:
        print("[Telegram Bridge] TELEGRAM_BOT_TOKEN kiritilmagan — Telegram bot o'chirilgan.")
        return

    from aiogram import Bot, Dispatcher, F
    from aiogram.filters import Command
    from aiogram.types import Message

    while True:
        bot = Bot(token=BOT_TOKEN)
        dp = Dispatcher()

        def is_allowed(msg: Message) -> bool:
            return (not ALLOWED_IDS) or (str(msg.from_user.id) in ALLOWED_IDS)

        @dp.message(Command("start"))
        async def cmd_start(msg: Message) -> None:
            if not is_allowed(msg):
                return
            await msg.answer(
                "JARVIS OS v3.0 faol! (24/7 Matn + Ovozli buyruqlar)\n"
                "• Matn yoki ovozli xabar (voice) yuboring — JARVIS kerakli agentga topshirib, ovozli javob qaytaradi.\n"
                "• /agents — barcha 9 ta agent holati."
            )

        @dp.message(Command("agents"))
        async def cmd_agents(msg: Message) -> None:
            if not is_allowed(msg):
                return
            async with httpx.AsyncClient(timeout=15.0) as client:
                agents = (await client.get(f"{JARVIS_API}/api/agents")).json()
            lines = [f"• {a['name']} ({'♀' if a.get('gender')=='female' else '♂'} {a['role']}) — {a.get('task_count', 0)} vazifa" for a in agents]
            await msg.answer("Faol AI Agentlar (9):\n" + "\n".join(lines))

        @dp.message(F.voice | F.audio)
        async def handle_voice(msg: Message) -> None:
            if not is_allowed(msg):
                return
            await msg.answer("🎙️ Ovozli buyruq qabul qilindi, tahlil qilinmoqda...")
            try:
                file_obj = msg.voice or msg.audio
                tg_file = await bot.get_file(file_obj.file_id)
                buf = io.BytesIO()
                await bot.download_file(tg_file.file_path, destination=buf)
                audio_bytes = buf.getvalue()

                async with httpx.AsyncClient(timeout=45.0) as client:
                    tr = await client.post(
                        f"{JARVIS_API}/api/transcribe",
                        files={"file": ("voice.ogg", audio_bytes, "audio/ogg")},
                    )
                    if tr.status_code != 200:
                        await msg.answer(f"Ovozni tanishda xato: {tr.text[:200]}")
                        return
                    text = tr.json().get("text", "").strip()

                if not text:
                    await msg.answer("Ovozli xabarda nutq aniqlanmadi, qayta yuboring.")
                    return
                await msg.answer(f"📝 Eshitilgan buyruq: {text}")
                await process_and_reply(msg, text)
            except Exception as exc:
                await msg.answer(f"Ovozli buyruq xatosi: {exc}")

        @dp.message(F.text)
        async def handle_text(msg: Message) -> None:
            if not is_allowed(msg):
                return
            await process_and_reply(msg, msg.text)

        try:
            print("[Telegram Bridge v3.0] Ulanmoqda (api.telegram.org)...")
            await dp.start_polling(bot)
        except Exception as exc:
            print(f"[Telegram Bridge v3.0] Internet/DNS xatosi: {exc} — 10s dan keyin qayta ulanadi...")
            try:
                await bot.session.close()
            except Exception:
                pass
            await asyncio.sleep(10)


if __name__ == "__main__":
    asyncio.run(run_bot())
