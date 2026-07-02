"""TikTok trend client — TikTokAPI.store (unofficial REST API).

Design goal: depend on **one** endpoint (a regional trending feed) and derive
everything else locally, so the only thing you may need to adjust after signing
up is a single env var (TIKTOK_TRENDING_PATH). The response parser is
deliberately defensive because unofficial scrapers return TikTok's raw `aweme`
JSON in slightly different shapes.

Setup (.env):
    TIKTOK_API_KEY=sk_live_xxxxx        # Bearer token from tiktokapi.store
Optional:
    TIKTOK_REGION=JP                    # country code for the trending feed
    TIKTOK_COUNT=30                     # how many videos to request
    TIKTOK_TRENDING_PATH=trending/feed  # endpoint path under /api/v1/ (verify in docs)
    TIKTOK_DEBUG=1                      # print raw response shape to help mapping

Quick test once you have a key:
    python tiktok_client.py
"""

from __future__ import annotations

import json
import os
import re
from collections import defaultdict

import httpx

# Matches #tag tokens, including Japanese / other non-ASCII (stops at space or #).
_HASHTAG_RE = re.compile(r"#([^\s#　]+)")

BASE_URL = "https://tiktokapi.store/api/v1/"


def is_configured() -> bool:
    return bool(os.getenv("TIKTOK_API_KEY"))


# --- low level ------------------------------------------------------------

def _get(path: str, params: dict) -> dict:
    url = BASE_URL + path.lstrip("/")
    resp = httpx.get(
        url,
        params=params,
        headers={"Authorization": f"Bearer {os.environ['TIKTOK_API_KEY']}"},
        timeout=60,
    )
    resp.raise_for_status()
    return resp.json()


def _pick(obj: dict, *paths, default=None):
    """Return the first present value among dotted key paths (e.g. 'a.b.c')."""
    for path in paths:
        cur = obj
        ok = True
        for key in path.split("."):
            if isinstance(cur, dict) and key in cur and cur[key] is not None:
                cur = cur[key]
            else:
                ok = False
                break
        if ok:
            return cur
    return default


def _find_video_list(payload: dict) -> list:
    """Locate the list of video objects regardless of the wrapper key used."""
    # Common shapes: {data:[...]}, {data:{videos:[...]}}, {aweme_list:[...]}, etc.
    candidates = [
        payload,
        payload.get("data") if isinstance(payload.get("data"), dict) else None,
    ]
    keys = ["videos", "aweme_list", "items", "list", "data", "feed", "results"]
    for c in candidates:
        if not isinstance(c, dict):
            continue
        for k in keys:
            v = c.get(k)
            if isinstance(v, list) and v:
                return v
    # data itself might already be the list
    if isinstance(payload.get("data"), list):
        return payload["data"]
    return []


def _description(v: dict) -> str:
    text = _pick(v, "title", "desc", "video_description", default="")
    if not text:
        cd = v.get("content_desc")
        if isinstance(cd, list):
            text = " ".join(str(x) for x in cd)
        elif isinstance(cd, str):
            text = cd
    return (text or "").strip()


def _extract_hashtags(v: dict) -> list[str]:
    tags: list[str] = []
    # structured shapes (other providers / TikTok raw)
    flat = _pick(v, "hashtag_names", "hashtags")
    if isinstance(flat, list):
        for t in flat:
            if isinstance(t, str):
                tags.append(t.lstrip("#"))
            elif isinstance(t, dict):
                name = _pick(t, "name", "title", "hashtag_name")
                if name:
                    tags.append(str(name).lstrip("#"))
    for key, field in (("text_extra", "hashtag_name"), ("challenges", "title")):
        arr = v.get(key)
        if isinstance(arr, list):
            for item in arr:
                if isinstance(item, dict) and item.get(field):
                    tags.append(str(item[field]).lstrip("#"))
    # TikTokAPI.store: hashtags are inline in the caption text only.
    if not tags:
        tags = _HASHTAG_RE.findall(_description(v))
    return tags


# --- normalisation into our row schema ------------------------------------

def _to_videos(raw: list[dict], limit: int = 15, sort_by_views: bool = True) -> list[dict]:
    rows = []
    for v in raw:
        vid = _pick(v, "video_id", "aweme_id", "id", default="")
        username = _pick(v, "author.unique_id", "author.uniqueId",
                         "author.nickname", "username", "author_name",
                         default="unknown")
        rows.append({
            "video_id": str(vid),
            "author": f"@{username}",
            "description": _description(v) or "（説明なし）",
            "region": _pick(v, "region", "author.region", default="—"),
            "views": int(_pick(v, "play_count", "statistics.play_count",
                               "view_count", default=0) or 0),
            "likes": int(_pick(v, "digg_count", "statistics.digg_count",
                               "like_count", default=0) or 0),
            "comments": int(_pick(v, "comment_count", "statistics.comment_count",
                                  default=0) or 0),
            "shares": int(_pick(v, "share_count", "statistics.share_count",
                               default=0) or 0),
        })
    if sort_by_views:
        rows.sort(key=lambda r: r["views"], reverse=True)
    rows = rows[:limit]
    for rank, r in enumerate(rows, start=1):
        r["rank"] = rank
    return rows


def _to_hashtags(raw: list[dict], limit: int = 15) -> list[dict]:
    posts: dict[str, int] = defaultdict(int)
    views: dict[str, int] = defaultdict(int)
    region: dict[str, str] = {}
    for v in raw:
        vc = int(_pick(v, "play_count", "statistics.play_count",
                       "view_count", default=0) or 0)
        rc = _pick(v, "region", "author.region", default="—")
        for tag in _extract_hashtags(v):
            posts[tag] += 1
            views[tag] += vc
            region.setdefault(tag, rc)
    rows = [
        {"name": t, "category": region.get(t, "—"),
         "post_count": posts[t], "view_count": views[t]}
        for t in posts
    ]
    rows.sort(key=lambda r: r["view_count"], reverse=True)
    rows = rows[:limit]
    for rank, r in enumerate(rows, start=1):
        r["rank"] = rank
    return rows


def _to_sounds(raw: list[dict], limit: int = 12) -> list[dict]:
    counts: dict[str, int] = defaultdict(int)
    meta: dict[str, dict] = {}
    for v in raw:
        mid = _pick(v, "music_info.id", "music.id", "music.mid", "music_id")
        if not mid:
            continue
        mid = str(mid)
        counts[mid] += 1
        meta.setdefault(mid, {
            "title": _pick(v, "music_info.title", "music.title",
                           "music.music_name", default=f"楽曲 #{mid}"),
            "artist": _pick(v, "music_info.author", "music.author",
                            "music.author_name", default="TikTok Sound"),
        })
    rows = [
        {"title": meta[mid]["title"], "artist": meta[mid]["artist"],
         "video_count": n}
        for mid, n in counts.items()
    ]
    rows.sort(key=lambda r: r["video_count"], reverse=True)
    rows = rows[:limit]
    for rank, r in enumerate(rows, start=1):
        r["rank"] = rank
    return rows


def search_videos(keywords: str, count: int = 20, limit: int = 20) -> list[dict]:
    """Keyword search (e.g. '女の子 ダンス'). Returns normalised video rows."""
    path = os.getenv("TIKTOK_SEARCH_PATH", "search/video")
    payload = _get(path, {"keywords": keywords, "count": count})
    raw = _find_video_list(payload)
    # keep the API's relevance ordering rather than re-sorting by views.
    return _to_videos(raw, limit=limit, sort_by_views=False)


_NUMERIC_ID_RE = re.compile(r"(\d{8,})")


def _numeric_id(*vals) -> str | None:
    for v in vals:
        if v and str(v).isdigit():
            return str(v)
    return None


def get_video(url_or_id: str) -> dict:
    """Look up a single video by TikTok URL or numeric id. Returns one row."""
    s = (url_or_id or "").strip()
    m = _NUMERIC_ID_RE.search(s)
    numeric = m.group(1) if m else None
    if s.startswith("http"):
        url = s
    elif numeric:
        url = f"https://www.tiktok.com/@x/video/{numeric}"
    else:
        raise ValueError("TikTokの動画URLまたは動画IDを入力してください")

    payload = _get(os.getenv("TIKTOK_VIDEO_PATH", "video"), {"url": url})
    data = payload.get("data")
    if not isinstance(data, dict) or not data:
        raise RuntimeError("動画が見つかりませんでした（URLをご確認ください）")
    row = _to_videos([data], limit=1)[0]
    # ensure an embeddable numeric id (the single-video endpoint puts the
    # internal id in video_id; the numeric one is under id/aweme_id).
    num = numeric or _numeric_id(data.get("id"), data.get("aweme_id"),
                                 data.get("video_id"))
    if num:
        row["video_id"] = num
    return row


def get_user(username: str) -> dict:
    """Fetch a user's profile + recent posts by @handle."""
    handle = (username or "").strip().lstrip("@")
    if not handle:
        raise ValueError("ユーザー名（@ハンドル）を入力してください")

    info = _get(os.getenv("TIKTOK_USERINFO_PATH", "user/info"),
                {"unique_id": handle})
    idata = info.get("data") or {}
    user = idata.get("user") or {}
    stats = idata.get("stats") or idata.get("statsV2") or {}
    profile = {
        "unique_id": user.get("uniqueId", handle),
        "nickname": user.get("nickname", handle),
        "verified": bool(user.get("verified")),
        "signature": user.get("signature", "") or "",
        "avatar": user.get("avatarThumb", "") or "",
        "followers": int(stats.get("followerCount") or 0),
        "hearts": int(stats.get("heartCount") or stats.get("heart") or 0),
        "video_count": int(stats.get("videoCount") or 0),
    }
    posts = _get(os.getenv("TIKTOK_USERPOSTS_PATH", "user/posts"),
                 {"unique_id": handle, "count": 20})
    raw = _find_video_list(posts)
    videos = _to_videos(raw, limit=20, sort_by_views=False)
    return {"profile": profile, "videos": videos}


def fetch_snapshot() -> tuple[list[dict], list[dict], list[dict]]:
    """Fetch the trending feed and derive videos / hashtags / sounds."""
    path = os.getenv("TIKTOK_TRENDING_PATH", "feed")
    params = {
        "region": os.getenv("TIKTOK_REGION", "JP"),
        "count": int(os.getenv("TIKTOK_COUNT", "30")),
    }
    payload = _get(path, params)
    raw = _find_video_list(payload)

    if os.getenv("TIKTOK_DEBUG"):
        top_keys = list(payload.keys())
        sample_keys = list(raw[0].keys()) if raw else []
        print(f"[tiktok] payload keys={top_keys} | found {len(raw)} videos | "
              f"video keys={sample_keys}")

    if not raw:
        raise RuntimeError(
            "trending feed returned no videos — check TIKTOK_TRENDING_PATH / "
            "params against your tiktokapi.store dashboard (set TIKTOK_DEBUG=1)"
        )
    return _to_videos(raw), _to_hashtags(raw), _to_sounds(raw)


if __name__ == "__main__":
    # Manual smoke test: `python tiktok_client.py` (needs TIKTOK_API_KEY in env or .env)
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    if not is_configured():
        raise SystemExit("Set TIKTOK_API_KEY (e.g. in .env) first.")
    videos, hashtags, sounds = fetch_snapshot()
    print(json.dumps({
        "videos": videos[:3], "hashtags": hashtags[:3], "sounds": sounds[:3],
    }, ensure_ascii=False, indent=2))
