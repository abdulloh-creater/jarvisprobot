"""
JARVIS OS Command Centre — FastAPI Backend (v3.0)
- Kompyuterdagi fayl va papkalarni aqlli qidirish va ochish (Desktop, Documents, Downloads, D:\ va b.)
- Bosh agent (JARVIS) tomonidan aqlli AI topshiriq uzatish (Smart Handoff -> 9 ta agent)
- Telegram ovozli xabarlarini tushunish (/api/transcribe — Gemini 3.0 multimodal audio STT, o'zbek/rus/ingliz)
- 24/7 Cloud (Railway/Render/VPS) + Lokal Kompyuter gibrid ishlash rejimi
"""
import base64
import json
import os
import platform
import re
import shutil
import sqlite3
import subprocess
import tempfile
import time
import urllib.parse
import webbrowser
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"
STATIC_DIR = BASE_DIR / "static"
OUTPUTS_DIR = BASE_DIR / "outputs"
OUTPUTS_DIR.mkdir(exist_ok=True)
DB_PATH = BASE_DIR / "jarvis.db"
AGENTS_FILE = BASE_DIR / "agents_config.json"

load_dotenv(ENV_PATH, override=True)

app = FastAPI(title="JARVIS OS Command Centre", version="3.1.0")

allowed_origins = os.getenv("JARVIS_ALLOWED_ORIGINS", "*").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in allowed_origins if o.strip()] or ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

GENDER_VOICE_MAP = {
    "uz": {"male": "uz-UZ-SardorNeural", "female": "uz-UZ-MadinaNeural"},
    "ru": {"male": "ru-RU-DmitryNeural", "female": "ru-RU-SvetlanaNeural"},
    "en": {"male": "en-GB-RyanNeural", "female": "en-US-JennyNeural"},
}

ELEVEN_GENDER_MAP = {
    "male": "JBFqnCBsd6RMkjVDRZzb",
    "female": "Xb7hH8MSUJpSbSDYk0k2",
}

SITE_MAP = {
    "instagram": "https://www.instagram.com/",
    "youtube": "https://www.youtube.com/",
    "telegram": "https://web.telegram.org/",
    "google": "https://www.google.com/",
    "gmail": "https://mail.google.com/",
    "pochta": "https://mail.google.com/",
    "kalendar": "https://calendar.google.com/",
    "calendar": "https://calendar.google.com/",
    "github": "https://github.com/",
    "chatgpt": "https://chatgpt.com/",
    "gemini": "https://gemini.google.com/",
    "yandex": "https://yandex.uz/",
    "kun.uz": "https://kun.uz/",
    "olx": "https://www.olx.uz/",
}

WIN_APP_MAP = {
    "kalkulyator": "calc.exe",
    "calculator": "calc.exe",
    "bloknot": "notepad.exe",
    "notepad": "notepad.exe",
    "word": "winword",
    "excel": "excel",
    "powerpoint": "powerpnt",
    "chrome": "chrome",
    "explorer": "explorer.exe",
    "cmd": "cmd.exe",
    "terminal": "cmd.exe",
    "vscode": "code",
    "vs code": "code",
}

STOP_WORDS = {
    "menga", "mening", "kompyuterdan", "kompyuterimdan", "kompyuterdagi", "fayl", "faylni",
    "faylini", "hujjat", "hujjatni", "papka", "papkani", "och", "ochib", "ber", "top",
    "topib", "qidir", "qidirib", "ko'rsat", "korsat", "открой", "найди", "файл", "папку",
    "open", "find", "file", "folder", "ni", "dagi", "ga", "dan", "va", "bilan", "uchun",
}


def reload_env() -> None:
    if ENV_PATH.exists():
        load_dotenv(ENV_PATH, override=True)


def init_db() -> None:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            agent_id TEXT NOT NULL,
            prompt TEXT NOT NULL,
            response TEXT NOT NULL,
            source TEXT DEFAULT 'hud',
            handoff_from TEXT DEFAULT '',
            duration_ms INTEGER DEFAULT 0,
            created_at TEXT NOT NULL
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            event_time TEXT NOT NULL,
            category TEXT DEFAULT 'Uchrashuv',
            status TEXT DEFAULT 'rejalashtirilgan'
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS agent_knowledge (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            agent_id TEXT NOT NULL,
            trend_summary TEXT NOT NULL,
            proactive_idea TEXT NOT NULL,
            source_headline TEXT DEFAULT '',
            created_at TEXT NOT NULL
        )
        """
    )
    # Eski bazaga handoff_from ustuni qo'shilmagan bo'lsa qo'shamiz
    cols = [r[1] for r in cur.execute("PRAGMA table_info(tasks)").fetchall()]
    if "handoff_from" not in cols:
        cur.execute("ALTER TABLE tasks ADD COLUMN handoff_from TEXT DEFAULT ''")
    conn.commit()
    conn.close()


def load_agents() -> List[Dict[str, Any]]:
    if AGENTS_FILE.exists():
        return json.loads(AGENTS_FILE.read_text(encoding="utf-8"))
    return []


def save_agents(agents: List[Dict[str, Any]]) -> None:
    AGENTS_FILE.write_text(json.dumps(agents, ensure_ascii=False, indent=2), encoding="utf-8")


class ConnectionManager:
    def __init__(self) -> None:
        self.active: List[WebSocket] = []

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.active.append(ws)

    def disconnect(self, ws: WebSocket) -> None:
        if ws in self.active:
            self.active.remove(ws)

    async def broadcast(self, payload: Dict[str, Any]) -> None:
        dead: List[WebSocket] = []
        for ws in self.active:
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)


manager = ConnectionManager()
init_db()


class ChatRequest(BaseModel):
    message: str
    agent_id: str = "auto"
    source: str = "hud"
    provider: Optional[str] = None
    lang: str = "uz"


class TTSRequest(BaseModel):
    text: str
    lang: str = "uz"
    agent_id: str = "jarvis"
    voice_engine: str = "edge"
    voice_id: Optional[str] = None


class EventRequest(BaseModel):
    title: str
    event_time: str
    category: str = "Uchrashuv"


class AgentGenderUpdate(BaseModel):
    gender: str


class EvolveRequest(BaseModel):
    agent_id: Optional[str] = None
    lang: str = "uz"


def open_path_on_os(target: Path) -> bool:
    try:
        sys_name = platform.system().lower()
        if sys_name == "windows":
            os.startfile(str(target))  # type: ignore[attr-defined]
            return True
        if sys_name == "darwin":
            subprocess.Popen(["open", str(target)])
            return True
        subprocess.Popen(["xdg-open", str(target)])
        return True
    except Exception as exc:
        print(f"[JARVIS OS OPEN XATO] {exc}")
        return False


def get_search_roots() -> List[Path]:
    home = Path.home()
    roots = [
        home / "Desktop",
        home / "Downloads",
        home / "Documents",
        home / "Pictures",
        home / "Videos",
        OUTPUTS_DIR,
    ]
    extra = os.getenv("JARVIS_SEARCH_DIRS", "").strip()
    if extra:
        for item in extra.split(";"):
            p = Path(item.strip())
            if p.exists():
                roots.append(p)
    # Windows D: diski bo'lsa yuqori darajasini ham qo'shamiz
    if platform.system().lower() == "windows":
        for drv in ["D:\\", "E:\\"]:
            dp = Path(drv)
            if dp.exists():
                roots.append(dp)
    return [r for r in roots if r.exists()]


def search_pc_files(query_words: List[str], max_results: int = 5) -> List[Path]:
    if not query_words:
        return []
    matches: List[Tuple[int, Path]] = []
    skip_dirs = {".git", "node_modules", ".venv", "__pycache__", "AppData", "Windows", "Program Files", "$RECYCLE.BIN"}

    for root in get_search_roots():
        root_depth = len(root.parts)
        for cur_dir, dirs, files in os.walk(root):
            cur_path = Path(cur_dir)
            # Chuqurlikni 3 daraja bilan cheklaymiz (tez ishlashi uchun)
            if len(cur_path.parts) - root_depth > 3:
                dirs[:] = []
                continue
            dirs[:] = [d for d in dirs if d not in skip_dirs and not d.startswith(".")]

            # Papka nomlarini ham tekshiramiz
            for dname in dirs:
                low = dname.lower()
                score = sum(2 for w in query_words if w in low)
                if score > 0:
                    matches.append((score, cur_path / dname))

            for fname in files:
                low = fname.lower()
                score = sum(3 if low.startswith(w) else (2 if w in low else 0) for w in query_words)
                if score > 0:
                    matches.append((score, cur_path / fname))
            if len(matches) > 60:
                break

    matches.sort(key=lambda x: (-x[0], len(x[1].name)))
    seen = set()
    result: List[Path] = []
    for _, p in matches:
        if str(p) not in seen:
            seen.add(str(p))
            result.append(p)
        if len(result) >= max_results:
            break
    return result


def try_local_pc_action(message: str) -> Optional[Tuple[str, str]]:
    """
    Kompyuterdagi saytlar, dasturlar, papkalar, fayllarni qidirish/ochish va kalendar qo'shish.
    Cloud (Linux server) rejimida fayl ochish so'ralsa, buni aniq bildiradi.
    """
    m = message.lower().strip()
    is_cloud = os.getenv("JARVIS_CLOUD_MODE", "false").lower() == "true"

    # 1. Kalendarga vaqt bilan vazifa qo'shish
    time_match = re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", m)
    if time_match and any(w in m for w in ["qo'sh", "qosh", "eslat", "uchrashuv", "добавь", "add"]):
        ev_time = time_match.group(0)
        title = re.sub(r"(soat\s*)?\b([01]?\d|2[0-3]):([0-5]\d)\b(\s*ga)?", "", message, flags=re.I).strip(" ,.-")
        title = re.sub(r"\b(qo'sh|qosh|qo'shib qo'y|eslatma|добавь|add)\b", "", title, flags=re.I).strip(" ,.-")
        title = title or "Rejalashtirilgan vazifa"
        conn = sqlite3.connect(DB_PATH)
        conn.execute("INSERT INTO events (title, event_time, category) VALUES (?, ?, ?)", (title, ev_time, "FRIDAY"))
        conn.commit()
        conn.close()
        return "friday", f"Kun tartibiga qo'shildi: {ev_time} — {title}."

    is_open_or_find = any(w in m for w in ["och", "ochib ber", "topib ber", "topib och", "qidir", "открой", "найди", "open", "find", "ishga tushir"])
    if not is_open_or_find:
        return None

    # 2. Saytlar va URL
    url_match = re.search(r"(https?://\S+|www\.\S+|\b[a-z0-9-]+\.(?:com|uz|ru|org|net|io|ai)\b)", m)
    if url_match:
        raw_url = url_match.group(1)
        url = raw_url if raw_url.startswith("http") else f"https://{raw_url}"
        if not is_cloud:
            webbrowser.open(url)
            return "jarvis", f"Bajarildi! Brauzerda {url} ochildi."
        return "jarvis", f"Havola tayyor: {url} (24/7 bulut rejimida brauzer ochilmaydi, havolani telefonda bosing)."

    for name, url in SITE_MAP.items():
        if name in m:
            if not is_cloud:
                webbrowser.open(url)
                return "jarvis", f"Bajarildi! {name.capitalize()} ({url}) brauzeringizda ochildi."
            return "jarvis", f"{name.capitalize()} havolasi: {url}"

    if is_cloud:
        return None

    # 3. Standart papkalar
    home = Path.home()
    folder_map = {
        "desktop": home / "Desktop",
        "rabochiy stol": home / "Desktop",
        "ish stoli": home / "Desktop",
        "downloads": home / "Downloads",
        "zagruzki": home / "Downloads",
        "yuklanmalar": home / "Downloads",
        "documents": home / "Documents",
        "hujjatlar": home / "Documents",
        "outputs": OUTPUTS_DIR,
    }
    for fname, fpath in folder_map.items():
        if fname in m and any(w in m for w in ["papka", "och", "открой", "open"]) and not any(w in m for w in ["fayl", "pdf", "docx", "xlsx", "rasm"]):
            if fpath.exists() and open_path_on_os(fpath):
                return "jarvis", f"Bajarildi! {fpath} papkasi ochildi."

    # 4. Windows dasturlari
    if platform.system().lower() == "windows":
        for name, exe in WIN_APP_MAP.items():
            if re.search(rf"\b{re.escape(name)}\b", m):
                try:
                    subprocess.Popen(exe, shell=True)
                    return "jarvis", f"Bajarildi! Kompyuterda {name.capitalize()} ishga tushirildi."
                except Exception as exc:
                    return "jarvis", f"{name} dasturini ochishda xato: {exc}"

    # 5. Kompyuterdan fayl yoki papkani qidirib ochish!
    wants_file = any(w in m for w in ["fayl", "hujjat", "papka", "pdf", "docx", "xlsx", "xls", "txt", "mp4", "jpg", "png", "rasm", "video", "file", "файл", "topib", "kompyuter"])
    if wants_file or any(w in m for w in ["ochib ber", "och", "открой"]):
        tokens = re.findall(r"[a-zA-Zа-яА-ЯёЁ0-9_.-]{2,}", m)
        keywords = [t.strip(".,!?;:") for t in tokens if t.strip(".,!?;:") not in STOP_WORDS]
        if keywords:
            found = search_pc_files(keywords, max_results=5)
            if found:
                best = found[0]
                opened = open_path_on_os(best)
                others = "\n".join(f"• {p}" for p in found[1:4])
                extra = f"\n\nBoshqa topilganlar:\n{others}" if others else ""
                if opened:
                    return "jarvis", f"Topildi va ochildi: {best.name}\nManzil: {best}{extra}"
                return "jarvis", f"Fayl topildi: {best}{extra}"
            elif wants_file:
                return "jarvis", f"Kompyuterda '{' '.join(keywords)}' bo'yicha fayl topilmadi (Desktop, Downloads, Documents, D: tekshirildi)."

    return None



async def try_social_action(message: str) -> Optional[Tuple[str, str]]:
    """Ijtimoiy tarmoqlarni tekshirish va avtomatik post joylash (social_agent.py orqali)."""
    try:
        from social_agent import SocialMediaAgent
    except Exception:
        return None

    m = message.lower().strip()
    sm = SocialMediaAgent()

    # 1. Ijtimoiy tarmoqlarni tekshirish / statistika
    if any(w in m for w in ["ijtimoiy tarmoq", "statistika", "obunachi", "instagramni tekshir", "youtube tekshir", "kanalni tekshir", "social audit"]):
        report = await sm.full_social_audit()
        return "strateg", report

    # 2. Telegram kanalga avtomatik post joylash (masalan: "telegram kanalga post joyla: Assalomu alaykum...")
    if ("kanal" in m or "telegram" in m) and any(w in m for w in ["post joyla", "post chiqar", "yubor", "nashr"]):
        parts = message.split(":", 1)
        post_text = parts[1].strip() if len(parts) > 1 else re.sub(
            r".*?(post joyla|post chiqar|nashr qil|yubor)", "", message, flags=re.I
        ).strip(" :,-")
        if not post_text:
            return "strateg", "Post matnini ikki nuqtadan keyin yozing. Masalan: Telegram kanalga post joyla: Bugungi yangiliklar!"
        res = await sm.telegram_publish_post(post_text)
        if res.get("ok"):
            return "strateg", f"Telegram kanalga post muvaffaqiyatli joylandi!\nMatn: {post_text[:180]}"
        return "strateg", f"Telegram kanalga joylashda xato: {res.get('error') or res.get('description')}"

    return None


def get_system_audit_text() -> str:
    reload_env()
    total, used, free = shutil.disk_usage(BASE_DIR)
    free_gb = round(free / (1024**3), 1)
    total_gb = round(total / (1024**3), 1)
    keys_status = {
        "Gemini": bool(os.getenv("GEMINI_API_KEY", "").strip()),
        "OpenAI": bool(os.getenv("OPENAI_API_KEY", "").strip()),
        "Claude": bool(os.getenv("ANTHROPIC_API_KEY", "").strip()),
        "ElevenLabs": bool(os.getenv("ELEVENLABS_API_KEY", "").strip()),
        "Telegram": bool(os.getenv("TELEGRAM_BOT_TOKEN", "").strip()),
    }
    ks = ", ".join(f"{k}: {'OK' if v else 'YOQ'}" for k, v in keys_status.items())
    return f"Tizim: {platform.system()} {platform.release()} | Bo'sh disk: {free_gb}/{total_gb} GB | API: {ks}"


async def _try_gemini(client: httpx.AsyncClient, system_prompt: str, user_message: str, inline_audio: Optional[Tuple[str, str]] = None) -> str:
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("GEMINI_API_KEY bo'sh")

    env_model = os.getenv("GEMINI_MODEL", "gemini-3.0-flash").strip()
    candidate_models = ["gemini-3.0-flash", "gemini-3-flash-preview", "gemini-2.5-flash-lite", "gemini-2.5-flash"]
    if env_model and env_model not in candidate_models:
        candidate_models.insert(0, env_model)

    parts: List[Dict[str, Any]] = [{"text": user_message}]
    if inline_audio:
        mime, b64 = inline_audio
        parts.append({"inline_data": {"mime_type": mime, "data": b64}})

    body = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": parts}],
    }

    last_err = ""
    for model in candidate_models:
        urls = (
            [
                f"https://aiplatform.googleapis.com/v1/publishers/google/models/{model}:generateContent?key={key}",
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}",
            ]
            if key.startswith("AQ.")
            else [
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
            ]
        )
        for url in urls:
            r = await client.post(url, json=body)
            if r.status_code == 200:
                data = r.json()
                return data["candidates"][0]["content"]["parts"][0]["text"]
            last_err = f"{model} HTTP {r.status_code}: {r.text[:160]}"
    raise RuntimeError(last_err)


async def _try_openai(client: httpx.AsyncClient, system_prompt: str, user_message: str) -> str:
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("OPENAI_API_KEY bo'sh")
    model = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
    r = await client.post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json={"model": model, "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_message}]},
    )
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:160]}")
    return r.json()["choices"][0]["message"]["content"]


async def _try_claude(client: httpx.AsyncClient, system_prompt: str, user_message: str) -> str:
    key = os.getenv("ANTHROPIC_API_KEY", "").strip()
    if not key:
        raise RuntimeError("ANTHROPIC_API_KEY bo'sh")
    model = os.getenv("CLAUDE_MODEL", "claude-3-5-sonnet-latest").strip() or "claude-3-5-sonnet-latest"
    r = await client.post(
        "https://api.anthropic.com/v1/messages",
        headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
        json={"model": model, "max_tokens": 1024, "system": system_prompt, "messages": [{"role": "user", "content": user_message}]},
    )
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:160]}")
    return r.json()["content"][0]["text"]


async def _try_ollama(client: httpx.AsyncClient, system_prompt: str, user_message: str) -> str:
    ollama_url = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").strip()
    ollama_model = os.getenv("OLLAMA_MODEL", "llama3.2").strip() or "llama3.2"
    r = await client.post(
        f"{ollama_url.rstrip('/')}/api/chat",
        json={"model": ollama_model, "stream": False, "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_message}]},
        timeout=8.0,
    )
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:140]}")
    return r.json()["message"]["content"]


async def call_llm(system_prompt: str, user_message: str, provider: Optional[str] = None) -> Tuple[str, str]:
    reload_env()
    primary = (provider or os.getenv("LLM_PROVIDER", "gemini")).strip().lower()
    all_providers = ["gemini", "openai", "claude", "ollama"]
    order = [primary] + [p for p in all_providers if p != primary]
    handlers = {"gemini": _try_gemini, "openai": _try_openai, "claude": _try_claude, "ollama": _try_ollama}
    errors: List[str] = []
    async with httpx.AsyncClient(timeout=45.0) as client:
        for prov in order:
            fn = handlers.get(prov)
            if not fn:
                continue
            try:
                text = await fn(client, system_prompt, user_message)
                if text:
                    return text, prov
            except Exception as exc:
                msg = f"{prov.upper()}: {exc}"
                print(f"[JARVIS LLM XATO] {msg}")
                errors.append(msg)
    return "[API XATO] " + " | ".join(errors[:3]), "error"


async def smart_director_route(message: str, agents: List[Dict[str, Any]]) -> str:
    """
    JARVIS (Bosh agent) topshiriqni tahlil qilib, eng mos mutaxassis agentga yuboradi!
    Avval tezkor kalit so'zlar, agar aniq bo'lmasa Gemini 3.0 orqali 1 so'zda agent ID ni aniqlaydi.
    """
    m = message.lower()
    keywords = {
        "friday": ["kalendar", "uchrashuv", "ertaga", "reja", "eslatma", "brief", "pochta", "kunlik", "jadval"],
        "stark": ["kod", "code", "python", "javascript", "html", "css", "fastapi", "dastur yoz", "skript", "script", "sql", "react", "bot yoz", "algoritm", "debug", "sayt yarat"],
        "strateg": ["strateg", "biznes", "voronka", "trend", "bozor", "reklama", "sotuv", "marketing", "mijoz"],
        "dizayner": ["dizayn", "rasm", "karusel", "post", "logo", "banner", "ui", "rang", "vizual"],
        "ssenarist": ["ssenariy", "reels", "shorts", "video g'oya", "hook", "matn yoz", "stori"],
        "montajer": ["montaj", "ffmpeg", "subtitr", "video kes", "audio", "capcut"],
        "ultron": ["xavfsiz", "server", "log", "xato", "tekshir", "monitoring", "audit", "disk"],
        "hulk": ["oflayn", "offline", "lokal", "ollama"],
    }
    valid_ids = [a["id"] for a in agents]
    for aid, words in keywords.items():
        if aid in valid_ids and any(w in m for w in words):
            return aid

    # AI-router (agar kalit so'z aniq tushmasa, JARVIS o'zi o'ylab agent tanlaydi)
    roles_desc = "\n".join(f"- {a['id']}: {a['role']}" for a in agents)
    router_sys = (
        "Sen JARVIS bosh direktorisan. Foydalanuvchi topshirig'ini quyidagi agentlardan "
        "faqat BITTA eng mos agent ID siga yo'naltir. Faqat agent ID sini (bitta so'z, kichik harfda) yoz, boshqa hech narsa yozma.\n"
        f"Agentlar:\n{roles_desc}"
    )
    try:
        chosen, prov = await call_llm(router_sys, message, "gemini")
        if prov != "error":
            clean = re.sub(r"[^a-z]", "", chosen.strip().lower())
            if clean in valid_ids:
                return clean
    except Exception:
        pass
    return "jarvis"


@app.post("/api/transcribe")
async def transcribe_audio(file: UploadFile = File(...), lang: str = "uz") -> Dict[str, Any]:
    """Telegram ovozli xabarlarini (.ogg/.mp3/.wav) Gemini 3.0 orqali matnga aylantiradi."""
    reload_env()
    raw = await file.read()
    b64 = base64.b64encode(raw).decode("ascii")
    mime = file.content_type or "audio/ogg"
    if file.filename and file.filename.endswith(".ogg"):
        mime = "audio/ogg"
    prompt = (
        "Ushbu ovozli xabarni aynan so'zma-so'z matnga aylantirib ber (o'zbek, rus yoki ingliz tilida qanday aytilgan bo'lsa shunday). "
        "Faqat aytilgan matnni yoz, izoh qo'shma."
    )
    try:
        async with httpx.AsyncClient(timeout=45.0) as client:
            text = await _try_gemini(client, "Sen aniq audio transkripsiya tizimisan.", prompt, inline_audio=(mime, b64))
        return {"text": text.strip()}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Ovozni matnga aylantirishda xato: {exc}")


async def fetch_rss_headlines(query: str, limit: int = 4) -> List[str]:
    q = urllib.parse.quote(query)
    url = f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"
    try:
        async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as client:
            r = await client.get(url)
            if r.status_code != 200:
                return []
            root = ET.fromstring(r.text)
            return [item.findtext("title").strip() for item in root.findall(".//item")[:limit] if item.findtext("title")]
    except Exception:
        return []


async def evolve_single_agent(agent: Dict[str, Any], lang: str = "uz") -> Dict[str, Any]:
    headlines = await fetch_rss_headlines(agent.get("news_query", agent["role"]), limit=4)
    headlines_txt = "; ".join(headlines) if headlines else "Sohadagi so'nggi AI va avtomatizatsiya trendlari"
    lang_label = {"uz": "O'zbek tilida (lotin)", "ru": "Rus tilida", "en": "Ingliz tilida"}.get(lang[:2], "O'zbek tilida")

    prompt = (
        f"Sohang: {agent['role']}.\nBugungi yangiliklar: {headlines_txt}\n"
        f"Vazifa ({lang_label}, qisqa 2 qator):\n"
        "1) O'ZLASHTIRILGAN YANGILIK: Bugungi eng muhim 1 ta yangilik xulosasi.\n"
        "2) YANGI G'OYA: Foydalanuvchi uchun 1 ta amaliy g'oya."
    )
    text, used = await call_llm(agent["system_prompt"], prompt, None)
    trend, idea = text, text
    if "YANGI G'OYA:" in text.upper() or "2)" in text:
        parts = re.split(r"2\)|YANGI G'OYA:", text, maxsplit=1, flags=re.I)
        trend = parts[0].replace("1)", "").replace("O'ZLASHTIRILGAN YANGILIK:", "").strip(" :\n-")
        idea = parts[1].strip(" :\n-") if len(parts) > 1 else text

    now = datetime.now().isoformat(timespec="seconds")
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO agent_knowledge (agent_id, trend_summary, proactive_idea, source_headline, created_at) VALUES (?, ?, ?, ?, ?)",
        (agent["id"], trend[:400], idea[:400], headlines[0][:180] if headlines else "", now),
    )
    kid = cur.lastrowid
    conn.commit()
    conn.close()

    item = {
        "id": kid, "agent_id": agent["id"], "agent_name": agent["name"], "color": agent["color"],
        "trend_summary": trend[:400], "proactive_idea": idea[:400], "provider_used": used, "created_at": now,
    }
    await manager.broadcast({"type": "agent_evolved", "item": item})
    return item


@app.get("/api/health")
async def health() -> Dict[str, Any]:
    reload_env()
    return {
        "version": "3.1.0",
        "status": "online",
        "cloud_mode": os.getenv("JARVIS_CLOUD_MODE", "false").lower() == "true",
        "provider": os.getenv("LLM_PROVIDER", "gemini"),
        "gemini_set": bool(os.getenv("GEMINI_API_KEY", "").strip()),
        "openai_set": bool(os.getenv("OPENAI_API_KEY", "").strip()),
        "claude_set": bool(os.getenv("ANTHROPIC_API_KEY", "").strip()),
        "elevenlabs": bool(os.getenv("ELEVENLABS_API_KEY", "").strip()),
        "telegram": bool(os.getenv("TELEGRAM_BOT_TOKEN", "").strip()),
        "timestamp": datetime.now().isoformat(),
    }


@app.get("/api/agents")
async def get_agents() -> List[Dict[str, Any]]:
    agents = load_agents()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    for a in agents:
        cur.execute("SELECT COUNT(*), COALESCE(AVG(duration_ms), 0) FROM tasks WHERE agent_id = ?", (a["id"],))
        cnt, avg_ms = cur.fetchone()
        cur.execute("SELECT prompt FROM tasks WHERE agent_id = ? ORDER BY id DESC LIMIT 6", (a["id"],))
        hist = [row[0][:60] for row in cur.fetchall()]
        cur.execute("SELECT COUNT(*) FROM agent_knowledge WHERE agent_id = ?", (a["id"],))
        kcnt = cur.fetchone()[0]
        a["task_count"] = cnt
        a["avg_seconds"] = round((avg_ms or 0) / 1000.0, 1) if cnt else 0
        a["history"] = hist
        a["knowledge_count"] = kcnt
        a.setdefault("gender", "female" if a["id"] in ("friday", "dizayner") else "male")
    conn.close()
    return agents


@app.post("/api/agents/{agent_id}/gender")
async def set_agent_gender(agent_id: str, req: AgentGenderUpdate) -> Dict[str, Any]:
    agents = load_agents()
    for a in agents:
        if a["id"] == agent_id:
            a["gender"] = "female" if req.gender == "female" else "male"
            save_agents(agents)
            return {"agent_id": agent_id, "gender": a["gender"]}
    raise HTTPException(status_code=404, detail="Agent topilmadi")


@app.get("/api/knowledge")
async def get_knowledge(limit: int = 20) -> List[Dict[str, Any]]:
    agents_map = {a["id"]: a for a in load_agents()}
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT * FROM agent_knowledge ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    conn.close()
    out = []
    for r in rows:
        d = dict(r)
        ag = agents_map.get(d["agent_id"], {})
        d["agent_name"] = ag.get("name", d["agent_id"].upper())
        d["color"] = ag.get("color", "#38bdf8")
        out.append(d)
    return out


@app.post("/api/evolve")
async def trigger_evolve(req: EvolveRequest) -> Dict[str, Any]:
    agents = load_agents()
    targets = [a for a in agents if a["id"] == req.agent_id] if req.agent_id else [a for a in agents if a["id"] in ("stark", "strateg", "dizayner", "ssenarist", "friday")]
    results = [await evolve_single_agent(ag, req.lang) for ag in targets]
    return {"evolved": len(results), "items": results}


@app.get("/api/tasks")
async def get_tasks(limit: int = 30) -> List[Dict[str, Any]]:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT * FROM tasks ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.delete("/api/tasks")
async def clear_tasks() -> Dict[str, Any]:
    conn = sqlite3.connect(DB_PATH)
    conn.execute("DELETE FROM tasks")
    conn.commit()
    conn.close()
    return {"cleared": True}


@app.get("/api/events")
async def get_events() -> List[Dict[str, Any]]:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT * FROM events ORDER BY id DESC LIMIT 20").fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.post("/api/events")
async def add_event(req: EventRequest) -> Dict[str, Any]:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("INSERT INTO events (title, event_time, category) VALUES (?, ?, ?)", (req.title, req.event_time, req.category))
    eid = cur.lastrowid
    conn.commit()
    conn.close()
    event = {"id": eid, "title": req.title, "event_time": req.event_time, "category": req.category}
    await manager.broadcast({"type": "event_added", "event": event})
    return event


@app.delete("/api/events/{event_id}")
async def delete_event(event_id: int) -> Dict[str, Any]:
    conn = sqlite3.connect(DB_PATH)
    conn.execute("DELETE FROM events WHERE id = ?", (event_id,))
    conn.commit()
    conn.close()
    return {"deleted": event_id}


@app.post("/api/chat")
async def chat(req: ChatRequest) -> Dict[str, Any]:
    agents = load_agents()
    t0 = time.perf_counter()
    handoff_from = ""

    # 1. Avval ijtimoiy tarmoq va real kompyuter amallarini tekshiramiz
    social_act = await try_social_action(req.message)
    local_act = None if social_act else try_local_pc_action(req.message)
    if social_act:
        target_id, reply = social_act
        used_provider = "social-api"
    elif local_act:
        target_id, reply = local_act
        used_provider = "pc-action"
    else:
        target_id = req.agent_id
        # Agar bosh agent (jarvis) yoki auto bo'lsa, aqlli AI direktor kerakli agentga yuboradi!
        if target_id in ("auto", "jarvis"):
            routed = await smart_director_route(req.message, agents)
            if routed != "jarvis":
                handoff_from = "JARVIS"
            target_id = routed

        agent = next((a for a in agents if a["id"] == target_id), agents[0] if agents else None)
        if not agent:
            raise HTTPException(status_code=404, detail="Agent topilmadi")

        lang_hint = {"uz": "O'zbek tilida (lotin)", "ru": "Rus tilida", "en": "Ingliz tilida"}.get(
            req.lang[:2].lower(), "Foydalanuvchi tilida"
        )
        conn = sqlite3.connect(DB_PATH)
        learned = conn.execute(
            "SELECT trend_summary, proactive_idea FROM agent_knowledge WHERE agent_id = ? ORDER BY id DESC LIMIT 2",
            (agent["id"],),
        ).fetchall()
        evs = conn.execute("SELECT event_time, title FROM events ORDER BY event_time ASC").fetchall() if target_id == "friday" else []
        conn.close()

        mem_txt = "\nO'zlashtirilgan so'nggi bilimlarim: " + " | ".join(f"{t} (G'oya: {i})" for t, i in learned) if learned else ""
        extra_context = ""
        if target_id == "ultron":
            extra_context = f"\nReal tizim ma'lumotlari: {get_system_audit_text()}"
        elif target_id == "friday":
            ev_txt = ", ".join(f"{t} {ttl}" for t, ttl in evs) if evs else "Hozircha rejalashtirilgan tadbir yo'q."
            extra_context = f"\nMavjud kun tartibi: {ev_txt}"

        full_sys = f"{agent['system_prompt']}\nJavob tili: {lang_hint}.{mem_txt}{extra_context}"
        await manager.broadcast({"type": "agent_working", "agent_id": agent["id"], "prompt": req.message, "handoff_from": handoff_from})

        if target_id == "hulk":
            reply, used_provider = await call_llm(full_sys, req.message, "ollama")
        else:
            reply, used_provider = await call_llm(full_sys, req.message, req.provider)

        if target_id in ("stark", "strateg", "dizayner", "ssenarist", "montajer") and used_provider != "error":
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            out_file = OUTPUTS_DIR / f"{target_id}_{ts}.md"
            out_file.write_text(f"# {agent['name']} — {req.message}\n\n{reply}\n", encoding="utf-8")
            reply += f"\n\n[Fayl saqlandi: outputs/{out_file.name}]"

    agent = next((a for a in agents if a["id"] == target_id), agents[0])
    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    now = datetime.now().isoformat(timespec="seconds")

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO tasks (agent_id, prompt, response, source, handoff_from, duration_ms, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (agent["id"], req.message, reply, req.source, handoff_from, elapsed_ms, now),
    )
    task_id = cur.lastrowid
    conn.commit()
    conn.close()

    result = {
        "task_id": task_id,
        "agent_id": agent["id"],
        "agent_name": agent["name"],
        "handoff_from": handoff_from,
        "agent_gender": agent.get("gender", "female" if agent["id"] in ("friday", "dizayner") else "male"),
        "provider_used": used_provider,
        "response": reply,
        "duration_ms": elapsed_ms,
        "source": req.source,
        "created_at": now,
    }
    await manager.broadcast({"type": "agent_done", "result": result})
    return result


@app.post("/api/tts")
async def text_to_speech(req: TTSRequest) -> Response:
    reload_env()
    agents = load_agents()
    agent = next((a for a in agents if a["id"] == req.agent_id), None)
    gender = agent.get("gender", "female" if req.agent_id in ("friday", "dizayner") else "male") if agent else "male"
    lang_code = req.lang[:2].lower() if req.lang else "uz"
    if lang_code not in GENDER_VOICE_MAP:
        lang_code = "uz"

    el_key = os.getenv("ELEVENLABS_API_KEY", "").strip()
    engine = (req.voice_engine or "edge").lower()

    if engine == "elevenlabs" and el_key:
        vid = req.voice_id or ELEVEN_GENDER_MAP.get(gender, ELEVEN_GENDER_MAP["male"])
        try:
            async with httpx.AsyncClient(timeout=25.0) as client:
                r = await client.post(
                    f"https://api.elevenlabs.io/v1/text-to-speech/{vid}",
                    headers={"xi-api-key": el_key, "accept": "audio/mpeg"},
                    json={"text": req.text[:600], "model_id": "eleven_multilingual_v2"},
                )
                if r.status_code == 200:
                    return Response(content=r.content, media_type="audio/mpeg")
        except Exception as exc:
            print(f"[JARVIS ElevenLabs XATO] {exc}")

    try:
        import edge_tts

        chosen_voice = GENDER_VOICE_MAP[lang_code][gender]
        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
            tmp_path = tmp.name
        communicate = edge_tts.Communicate(req.text[:600], chosen_voice)
        await communicate.save(tmp_path)
        audio_bytes = Path(tmp_path).read_bytes()
        Path(tmp_path).unlink(missing_ok=True)
        return Response(content=audio_bytes, media_type="audio/mpeg")
    except Exception as exc:
        print(f"[JARVIS Edge-TTS XATO] {exc}")
        return JSONResponse({"error": str(exc), "fallback": "browser_tts"}, status_code=200)


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    await manager.connect(ws)
    try:
        await ws.send_json({"type": "connected", "message": "JARVIS OS v3.0 WebSocket faol"})
        while True:
            data = await ws.receive_text()
            if data == "ping":
                await ws.send_text("pong")
    except WebSocketDisconnect:
        manager.disconnect(ws)


if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(
        STATIC_DIR / "index.html",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
    )


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", os.getenv("JARVIS_PORT", "7331")))
    uvicorn.run("server:app", host="0.0.0.0", port=port, reload=False)