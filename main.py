"""TikTok Trend Research — real-time dashboard backend.

Run with:  uvicorn main:app --reload
Then open: http://127.0.0.1:8000
"""

from __future__ import annotations

import asyncio
import json
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from dotenv import load_dotenv
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

load_dotenv(Path(__file__).parent / ".env")  # read TikTok API key if present

import database as db
import data_generator as gen
import tiktok_client

STATIC_DIR = Path(__file__).parent / "static"
REFRESH_MINUTES = 15

# Which source produced the latest snapshot: "live" (TikTok API) or "demo".
DATA_SOURCE = "demo"
# Last live-fetch error message (for /api/debug), None if last fetch was OK.
LAST_FETCH_ERROR: str | None = None


class ConnectionManager:
    """Tracks live WebSocket clients and broadcasts snapshots to all of them."""

    def __init__(self) -> None:
        self.active: set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.active.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self.active.discard(ws)

    async def broadcast(self, message: dict) -> None:
        payload = json.dumps(message, ensure_ascii=False)
        dead = []
        for ws in self.active:
            try:
                await ws.send_text(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)


manager = ConnectionManager()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def refresh_data() -> str:
    """Generate a fresh snapshot and persist it. Returns the captured_at ts.

    Uses the live TikTok Research API when credentials are configured, and
    falls back to demo data if keys are missing or the API call fails.
    """
    global DATA_SOURCE, LAST_FETCH_ERROR
    captured_at = _now_iso()

    videos = hashtags = sounds = None
    if tiktok_client.is_configured():
        try:
            videos, hashtags, sounds = tiktok_client.fetch_snapshot()
            DATA_SOURCE = "live"
            LAST_FETCH_ERROR = None
        except Exception as exc:  # noqa: BLE001 — degrade gracefully, keep app up
            LAST_FETCH_ERROR = f"{type(exc).__name__}: {exc}"
            print(f"[tiktok] live fetch failed, using demo data: {exc}")
            videos = hashtags = sounds = None

    if videos is None:
        videos = gen.generate_videos()
        hashtags = gen.generate_hashtags()
        sounds = gen.generate_sounds()
        DATA_SOURCE = "demo"

    db.insert_videos(videos, captured_at)
    db.insert_hashtags(hashtags, captured_at)
    db.insert_sounds(sounds, captured_at)
    return captured_at


def _stats_with_source() -> dict:
    return {**db.get_stats(), "data_source": DATA_SOURCE}


def _snapshot_payload(event: str) -> dict:
    return {
        "event": event,
        "videos": db.get_latest_videos(),
        "hashtags": db.get_latest_hashtags(),
        "sounds": db.get_latest_sounds(),
        "stats": _stats_with_source(),
    }


async def scheduled_refresh() -> None:
    """APScheduler job: refresh data, then push it to every connected client."""
    # DB work is sync/blocking — keep the event loop free.
    await asyncio.to_thread(refresh_data)
    await manager.broadcast(_snapshot_payload("update"))


scheduler = AsyncIOScheduler()


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    # Seed immediately so the dashboard is never empty on first load.
    if not db.get_latest_videos():
        refresh_data()
    scheduler.add_job(
        scheduled_refresh,
        "interval",
        minutes=REFRESH_MINUTES,
        id="refresh",
        replace_existing=True,
    )
    scheduler.start()
    yield
    scheduler.shutdown(wait=False)


app = FastAPI(title="TikTok Trend Dashboard", lifespan=lifespan)


# --- REST API -------------------------------------------------------------

@app.get("/api/videos")
def api_videos(limit: int = 20):
    return db.get_latest_videos(limit)


@app.get("/api/hashtags")
def api_hashtags(limit: int = 20):
    return db.get_latest_hashtags(limit)


@app.get("/api/sounds")
def api_sounds(limit: int = 20):
    return db.get_latest_sounds(limit)


@app.get("/api/hashtags/{name}/history")
def api_hashtag_history(name: str, limit: int = 24):
    return db.get_hashtag_history(name, limit)


@app.get("/api/search")
def api_search(q: str = "", limit: int = 20):
    """Keyword video search (e.g. ?q=女の子 ダンス)."""
    q = (q or "").strip()
    if not q:
        return {"query": q, "videos": [], "data_source": DATA_SOURCE}
    if tiktok_client.is_configured():
        try:
            vids = tiktok_client.search_videos(q, count=max(limit, 20), limit=limit)
            return {"query": q, "videos": vids, "data_source": "live"}
        except Exception as exc:  # noqa: BLE001
            return JSONResponse(
                status_code=502,
                content={"query": q, "videos": [],
                         "error": f"{type(exc).__name__}: {exc}"},
            )
    # demo fallback: substring filter over generated dummy videos
    ql = q.lower()
    demo = [v for v in gen.generate_videos(30)
            if ql in v["description"].lower() or ql in v["author"].lower()]
    for i, v in enumerate(demo[:limit], start=1):
        v["rank"] = i
    return {"query": q, "videos": demo[:limit], "data_source": "demo"}


@app.get("/api/video")
def api_video(url: str = ""):
    """Look up a single video by TikTok URL or numeric id."""
    url = (url or "").strip()
    if not url:
        return JSONResponse(status_code=400, content={"error": "url is required"})
    if not tiktok_client.is_configured():
        return JSONResponse(status_code=503,
                            content={"error": "APIキーが未設定です（LIVEのみ対応）"})
    try:
        return {"video": tiktok_client.get_video(url), "data_source": "live"}
    except Exception as exc:  # noqa: BLE001
        return JSONResponse(status_code=502,
                            content={"error": f"{type(exc).__name__}: {exc}"})


@app.get("/api/user/{username}")
def api_user(username: str):
    """Fetch a user's profile + recent posts by @handle."""
    if not tiktok_client.is_configured():
        return JSONResponse(status_code=503,
                            content={"error": "APIキーが未設定です（LIVEのみ対応）"})
    try:
        return {**tiktok_client.get_user(username), "data_source": "live"}
    except Exception as exc:  # noqa: BLE001
        return JSONResponse(status_code=502,
                            content={"error": f"{type(exc).__name__}: {exc}"})


@app.get("/api/stats")
def api_stats():
    return _stats_with_source()


@app.get("/api/debug")
def api_debug():
    """Diagnose why data is live vs demo (does NOT expose the key itself)."""
    key = os.getenv("TIKTOK_API_KEY")
    return {
        "configured": tiktok_client.is_configured(),
        "key_len": len(key) if key else 0,
        "region": os.getenv("TIKTOK_REGION"),
        "count": os.getenv("TIKTOK_COUNT"),
        "trending_path": os.getenv("TIKTOK_TRENDING_PATH"),
        "data_source": DATA_SOURCE,
        "last_fetch_error": LAST_FETCH_ERROR,
    }


@app.post("/api/refresh")
async def api_refresh():
    """Manual refresh trigger (the dashboard's 'Refresh now' button)."""
    await scheduled_refresh()
    return JSONResponse({"status": "ok", "refreshed_at": db.get_stats()["last_updated"]})


# --- WebSocket ------------------------------------------------------------

@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await manager.connect(ws)
    try:
        # Send the current state right away on connect.
        await ws.send_text(
            json.dumps(_snapshot_payload("init"), ensure_ascii=False)
        )
        while True:
            # Keep the connection open; respond to client pings/manual refresh.
            msg = await ws.receive_text()
            if msg == "refresh":
                await scheduled_refresh()
    except WebSocketDisconnect:
        manager.disconnect(ws)
    except Exception:
        manager.disconnect(ws)


# --- Frontend -------------------------------------------------------------

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")
