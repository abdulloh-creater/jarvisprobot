#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi
source .venv/bin/activate
pip install -q -r requirements.txt
if [ ! -f ".env" ]; then
  cp .env.example .env
  echo "[JARVIS] .env yaratildi. API kalitlarni .env ichiga kiriting!"
fi
python telegram_bridge.py &
echo "[JARVIS] HUD ishga tushdi: http://localhost:7331"
python server.py
