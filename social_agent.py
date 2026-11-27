"""
JARVIS OS v3.1 — Ijtimoiy Tarmoqlar Avtomatizatsiyasi Moduli (social_agent.py)
Rasmiy APIlar orqali xavfsiz (bloklanishsiz) monitoring va avtomatik amallar:
- Telegram Kanal/Guruh: avtomatik post joylash, rasm+matn yuborish, obunachi sonini tekshirish
- Instagram (Meta Graph API): profil statistikasi, oxirgi postlar, kommentlarni o'qish va avtomatik javob yozish, post joylash
- YouTube (Data API v3): kanal obunachilari, oxirgi videolar statistikasi va izohlarni tekshirish

Railway Variables / .env ga qo'shiladigan kalitlar:
  TELEGRAM_CHANNEL_ID=@kanalingiz_yoki_-100...
  INSTAGRAM_ACCESS_TOKEN=...
  INSTAGRAM_USER_ID=...
  YOUTUBE_API_KEY=...
  YOUTUBE_CHANNEL_ID=...
  SOCIAL_AUTO_REPLY=false   # true qilinsa kommentlarga AI o'zi avtomatik javob yozadi
"""
import os
from typing import Any, Dict, List, Optional
import httpx


class SocialMediaAgent:
    def __init__(self) -> None:
        self.tg_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        self.tg_channel = os.getenv("TELEGRAM_CHANNEL_ID", "").strip()
        self.ig_token = os.getenv("INSTAGRAM_ACCESS_TOKEN", "").strip()
        self.ig_user_id = os.getenv("INSTAGRAM_USER_ID", "").strip()
        self.yt_key = os.getenv("YOUTUBE_API_KEY", "").strip()
        self.yt_channel = os.getenv("YOUTUBE_CHANNEL_ID", "").strip()
        self.auto_reply = os.getenv("SOCIAL_AUTO_REPLY", "false").lower() == "true"

    # ==================== 1. TELEGRAM KANAL ====================
    async def telegram_publish_post(self, text: str, image_url: Optional[str] = None) -> Dict[str, Any]:
        if not self.tg_token or not self.tg_channel:
            return {"ok": False, "error": "TELEGRAM_BOT_TOKEN yoki TELEGRAM_CHANNEL_ID kiritilmagan."}
        async with httpx.AsyncClient(timeout=25.0) as client:
            if image_url:
                url = f"https://api.telegram.org/bot{self.tg_token}/sendPhoto"
                payload = {"chat_id": self.tg_channel, "photo": image_url, "caption": text[:1024], "parse_mode": "HTML"}
            else:
                url = f"https://api.telegram.org/bot{self.tg_token}/sendMessage"
                payload = {"chat_id": self.tg_channel, "text": text[:4096], "parse_mode": "HTML"}
            r = await client.post(url, json=payload)
            return r.json()

    async def telegram_channel_stats(self) -> Dict[str, Any]:
        if not self.tg_token or not self.tg_channel:
            return {"ok": False, "error": "Telegram kanal ulanmagan."}
        async with httpx.AsyncClient(timeout=15.0) as client:
            r = await client.get(
                f"https://api.telegram.org/bot{self.tg_token}/getChatMemberCount",
                params={"chat_id": self.tg_channel},
            )
            data = r.json()
            return {"ok": data.get("ok", False), "channel": self.tg_channel, "subscribers": data.get("result", 0)}

    # ==================== 2. INSTAGRAM (META GRAPH API) ====================
    async def instagram_check_overview(self) -> Dict[str, Any]:
        if not self.ig_token or not self.ig_user_id:
            return {"ok": False, "error": "INSTAGRAM_ACCESS_TOKEN yoki INSTAGRAM_USER_ID kiritilmagan."}
        async with httpx.AsyncClient(timeout=20.0) as client:
            prof = await client.get(
                f"https://graph.facebook.com/v21.0/{self.ig_user_id}",
                params={"fields": "username,followers_count,media_count", "access_token": self.ig_token},
            )
            media = await client.get(
                f"https://graph.facebook.com/v21.0/{self.ig_user_id}/media",
                params={"fields": "id,caption,like_count,comments_count,timestamp,permalink", "limit": 5, "access_token": self.ig_token},
            )
            if prof.status_code != 200:
                return {"ok": False, "error": f"Instagram API xatosi: {prof.text[:200]}"}
            return {"ok": True, "profile": prof.json(), "recent_posts": media.json().get("data", [])}

    async def instagram_get_comments(self, media_id: str) -> List[Dict[str, Any]]:
        if not self.ig_token:
            return []
        async with httpx.AsyncClient(timeout=20.0) as client:
            r = await client.get(
                f"https://graph.facebook.com/v21.0/{media_id}/comments",
                params={"fields": "id,username,text,timestamp", "limit": 15, "access_token": self.ig_token},
            )
            return r.json().get("data", []) if r.status_code == 200 else []

    async def instagram_reply_comment(self, comment_id: str, reply_text: str) -> Dict[str, Any]:
        if not self.ig_token:
            return {"ok": False, "error": "INSTAGRAM_ACCESS_TOKEN kiritilmagan."}
        async with httpx.AsyncClient(timeout=20.0) as client:
            r = await client.post(
                f"https://graph.facebook.com/v21.0/{comment_id}/replies",
                data={"message": reply_text[:500], "access_token": self.ig_token},
            )
            return {"ok": r.status_code == 200, "result": r.json()}

    async def instagram_publish_photo(self, image_url: str, caption: str) -> Dict[str, Any]:
        if not self.ig_token or not self.ig_user_id:
            return {"ok": False, "error": "Instagram token yoki User ID kiritilmagan."}
        async with httpx.AsyncClient(timeout=30.0) as client:
            # 1-bosqich: konteyner yaratish
            c = await client.post(
                f"https://graph.facebook.com/v21.0/{self.ig_user_id}/media",
                data={"image_url": image_url, "caption": caption[:2200], "access_token": self.ig_token},
            )
            if c.status_code != 200:
                return {"ok": False, "error": c.text[:220]}
            creation_id = c.json().get("id")
            # 2-bosqich: nashr etish
            pub = await client.post(
                f"https://graph.facebook.com/v21.0/{self.ig_user_id}/media_publish",
                data={"creation_id": creation_id, "access_token": self.ig_token},
            )
            return {"ok": pub.status_code == 200, "result": pub.json()}

    # ==================== 3. YOUTUBE (DATA API v3) ====================
    async def youtube_check_channel(self) -> Dict[str, Any]:
        if not self.yt_key or not self.yt_channel:
            return {"ok": False, "error": "YOUTUBE_API_KEY yoki YOUTUBE_CHANNEL_ID kiritilmagan."}
        async with httpx.AsyncClient(timeout=20.0) as client:
            r = await client.get(
                "https://www.googleapis.com/youtube/v3/channels",
                params={"part": "snippet,statistics", "id": self.yt_channel, "key": self.yt_key},
            )
            if r.status_code != 200:
                return {"ok": False, "error": r.text[:200]}
            items = r.json().get("items", [])
            if not items:
                return {"ok": False, "error": "YouTube kanal topilmadi."}
            st = items[0].get("statistics", {})
            return {
                "ok": True,
                "title": items[0]["snippet"]["title"],
                "subscribers": st.get("subscriberCount", "0"),
                "views": st.get("viewCount", "0"),
                "videos": st.get("videoCount", "0"),
            }

    # ==================== UMUMIY MONITORING HISOBOTI ====================
    async def full_social_audit(self) -> str:
        lines: List[str] = ["📊 Ijtimoiy Tarmoqlar Holati:"]

        tg = await self.telegram_channel_stats()
        if tg.get("ok"):
            lines.append(f"• Telegram ({tg['channel']}): {tg['subscribers']} obunachi")
        else:
            lines.append(f"• Telegram kanal: {tg.get('error')}")

        ig = await self.instagram_check_overview()
        if ig.get("ok"):
            p = ig["profile"]
            lines.append(
                f"• Instagram (@{p.get('username')}): {p.get('followers_count')} obunachi, "
                f"{p.get('media_count')} post, oxirgi 5 post tekshirildi"
            )
        else:
            lines.append(f"• Instagram: {ig.get('error')}")

        yt = await self.youtube_check_channel()
        if yt.get("ok"):
            lines.append(f"• YouTube ({yt['title']}): {yt['subscribers']} obunachi, {yt['views']} ko'rish")
        else:
            lines.append(f"• YouTube: {yt.get('error')}")

        return "\n".join(lines)