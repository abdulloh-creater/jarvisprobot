@echo off
title JARVIS OS v3.0 Command Centre
cd /d "%~dp0"
echo [JARVIS v3.0] 7331-portdagi eski jarayonlar tekshirilmoqda...
for /f "tokens=5" %%a in ('netstat -aon ^| findstr ":7331" ^| findstr "LISTENING"') do (
    echo [JARVIS v3.0] Eski server to'xtatilmoqda PID=%%a...
    taskkill /F /PID %%a >nul 2>&1
)
if not exist ".venv" (
    echo [JARVIS v3.0] Virtual muhit yaratilmoqda...
    python -m venv .venv
)
call .venv\Scripts\activate.bat
echo [JARVIS v3.0] Kutubxonalar tekshirilmoqda...
pip install -q -r requirements.txt
if not exist ".env" (
    copy .env.example .env >nul
    echo [JARVIS v3.0] .env fayli yaratildi. API kalitlarni .env ichiga kiriting!
)
echo [JARVIS v3.0] Telegram ko'prigi ishga tushmoqda...
start "JARVIS Telegram v3.0" cmd /k "call .venv\Scripts\activate.bat && python telegram_bridge.py"
echo [JARVIS v3.0] Asosiy HUD server ishga tushmoqda: http://localhost:7331
start "" http://localhost:7331
python server.py
pause
