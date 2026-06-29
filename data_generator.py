"""Generates realistic-looking dummy TikTok trend data.

State is kept between runs (module-level ``_state``) so successive snapshots
*drift* rather than being random noise — that makes the history charts and the
real-time "rank up / rank down" deltas look believable.
"""

from __future__ import annotations

import random

REGIONS = ["JP", "US", "KR", "UK", "BR", "ID", "FR", "DE"]

AUTHORS = [
    "@dance_yuki", "@foodie_mei", "@tech_ken", "@glow_aoi", "@gamer_riku",
    "@travel_sora", "@fit_haru", "@diy_nana", "@cat_momo", "@beauty_rin",
    "@comedy_taro", "@music_lily", "@art_kai", "@vlog_emma", "@pet_choco",
]

DESCRIPTIONS = [
    "この振り付け覚えた人いる？🔥 #ダンスチャレンジ",
    "3分で作れる神レシピ🍳 保存推奨！",
    "知らないと損するiPhone裏技📱",
    "最新メイクトレンド💄 春バージョン",
    "神回避すぎたゲーム実況🎮",
    "絶景すぎる隠れスポット見つけた🌅",
    "毎日5分の宅トレで激変💪",
    "100均DIYでこのクオリティ✨",
    "うちの猫が天才すぎる件🐱",
    "Get Ready With Me 朝ルーティン🌸",
    "オチが読めないコント😂",
    "歌ってみた cover ver.🎤",
    "デジタルアートのメイキング🎨",
    "海外旅行 vlog day1✈️",
    "保護犬を迎えた日のはなし🐶",
]

HASHTAGS = [
    ("ダンスチャレンジ", "Dance"), ("料理", "Food"), ("ライフハック", "Tips"),
    ("メイク", "Beauty"), ("ゲーム実況", "Gaming"), ("旅行", "Travel"),
    ("筋トレ", "Fitness"), ("DIY", "DIY"), ("ねこ", "Pets"),
    ("モーニングルーティン", "Lifestyle"), ("コント", "Comedy"),
    ("歌ってみた", "Music"), ("お絵描き", "Art"), ("vlog", "Lifestyle"),
    ("ASMR", "Relax"), ("ファッション", "Fashion"), ("カフェ巡り", "Food"),
    ("勉強法", "Education"), ("ペット", "Pets"), ("コーデ", "Fashion"),
]

SOUNDS = [
    ("Sparkle Beat", "Neon Pulse"), ("夜明けのうた", "AURORA"),
    ("Hype Drop", "DJ Volt"), ("Lo-fi Rain", "chill.exe"),
    ("Summer Rush", "Mango Wave"), ("Heartbeat", "Lumi"),
    ("Tokyo Nights", "Synthkid"), ("Bounce!", "Pop Tart"),
    ("Cloud Nine", "Aria"), ("Retro Funk", "Disco Bot"),
    ("Whisper", "Mellow"), ("Galaxy", "Star Field"),
    ("Run It Up", "BassLab"), ("Cherry Blossom", "Haru"),
    ("Midnight Drive", "Cruise"),
]

# Persisted drift state, keyed by entity name.
_state: dict[str, dict] = {"videos": {}, "hashtags": {}, "sounds": {}}


def _drift(current: int, pct: float = 0.12, floor: int = 0) -> int:
    """Nudge a metric up or down by up to ``pct``, with slight upward bias."""
    delta = current * random.uniform(-pct, pct + 0.03)
    return max(floor, int(current + delta))


def generate_videos(count: int = 15) -> list[dict]:
    rows = []
    for i in range(count):
        author = AUTHORS[i % len(AUTHORS)]
        st = _state["videos"].get(author)
        if st is None:
            views = random.randint(800_000, 12_000_000)
            st = {"views": views}
            _state["videos"][author] = st
        else:
            st["views"] = _drift(st["views"], floor=500_000)
        views = st["views"]
        likes = int(views * random.uniform(0.08, 0.22))
        comments = int(likes * random.uniform(0.02, 0.08))
        shares = int(likes * random.uniform(0.03, 0.12))
        rows.append({
            "video_id": f"v{7_000_000 + i}_{random.randint(100, 999)}",
            "author": author,
            "description": DESCRIPTIONS[i % len(DESCRIPTIONS)],
            "region": random.choice(REGIONS),
            "views": views,
            "likes": likes,
            "comments": comments,
            "shares": shares,
        })
    rows.sort(key=lambda r: r["views"], reverse=True)
    for rank, r in enumerate(rows, start=1):
        r["rank"] = rank
    return rows


def generate_hashtags(count: int = 15) -> list[dict]:
    rows = []
    for name, category in HASHTAGS[:count]:
        st = _state["hashtags"].get(name)
        if st is None:
            st = {"post_count": random.randint(50_000, 2_000_000)}
            _state["hashtags"][name] = st
        else:
            st["post_count"] = _drift(st["post_count"], floor=10_000)
        post_count = st["post_count"]
        rows.append({
            "name": name,
            "category": category,
            "post_count": post_count,
            "view_count": int(post_count * random.uniform(40, 120)),
        })
    rows.sort(key=lambda r: r["view_count"], reverse=True)
    for rank, r in enumerate(rows, start=1):
        r["rank"] = rank
    return rows


def generate_sounds(count: int = 12) -> list[dict]:
    rows = []
    for title, artist in SOUNDS[:count]:
        st = _state["sounds"].get(title)
        if st is None:
            st = {"video_count": random.randint(5_000, 800_000)}
            _state["sounds"][title] = st
        else:
            st["video_count"] = _drift(st["video_count"], floor=1_000)
        rows.append({
            "title": title,
            "artist": artist,
            "video_count": st["video_count"],
        })
    rows.sort(key=lambda r: r["video_count"], reverse=True)
    for rank, r in enumerate(rows, start=1):
        r["rank"] = rank
    return rows
