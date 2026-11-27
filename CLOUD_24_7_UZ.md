# JARVIS OS v3.0 — Kompyuter + 24/7 Cloud (Telegram) Yo'riqnomasi

## 1. Kompyuterda to'liq boshqaruv (Fayl ochish, dastur ochish, ovozli HUD)
1. Arxivni yangi `jarvis_os_v3` papkasiga oching va `.env` faylingizni ichiga ko'chiring.
2. `start_windows.bat` ni bosing va brauzerda **Ctrl + F5** bosing.
3. Endi quyidagi buyruqlarni bemalol bering:
   - **"Faktura faylini topib och"** / **"Desktopdagi hisobot pdf ni och"** — kompyuteringizdan faylni qidirib ochadi!
   - **"Instagramni och"**, **"Excel och"**, **"Kalkulyator och"** — sayt va dasturlarni ochadi!
   - **Istalgan murakkab topshiriq** (kod, dizayn, ssenariy, strategiya, kalendar) — JARVIS bosh agenti uni avtomatik kerakli mutaxassis agentga (`JARVIS → STARK`, `JARVIS → DIZAYNER` va b.) yuboradi!
   - **Telegramda ovozli xabar (Voice)** yuboring — Jarvis uni tushunib, kerakli agentga topshirib, o'sha agent ovozida (ayol/erkak) javob qaytaradi!

## 2. Kompyuter o'chiq bo'lsa ham Telegram 24/7 ishlashi uchun (3 daqiqada Cloud'ga qo'yish)
Kompyuter elektrdan o'chirilganda lokal dastur to'xtaydi. Doimiy 24/7 onlayn ishlashi uchun ushbu papkani **Railway.app** yoki **Render.com** (yoki arzon VPS) ga yuklang:
1. Ushbu `jarvis_os_v3` papkasini GitHub repozitoriyangizga yuklang (`.env` faylini GitHubga yuklamang!).
2. **Railway.app** (yoki **Render.com**) ga kiring → **New Project → Deploy from GitHub** → repozitoriyani tanlang (`Dockerfile` avtomatik aniqlanadi).
3. **Variables** bo'limiga `.env` dagi kalitlaringizni kiriting: `GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN`, `ALLOWED_TELEGRAM_IDS`, `ELEVENLABS_API_KEY` (ixtiyoriy), `JARVIS_CLOUD_MODE=true`.
4. Tayyor! Endi kompyuteringiz o'chiq bo'lsa ham Telegram botingiz (ovozli + matnli) va veb-HUD 24/7 to'xtovsiz ishlaydi.
