"""SQLite layer for the TikTok trend dashboard.

Each scheduler run writes a *snapshot* (a batch of rows sharing the same
``captured_at`` timestamp). The latest snapshot represents the current trend
ranking; older snapshots are kept so we can show how a video / hashtag / sound
moved over time.
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterable

# Override with DB_PATH env var to point at a Railway Volume (e.g. /data/trends.db)
# so the history survives redeploys/restarts. Defaults to a local file.
DB_PATH = Path(os.getenv("DB_PATH", Path(__file__).parent / "trends.db"))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    # WAL keeps the writer (scheduler) from blocking readers (API requests).
    conn.execute("PRAGMA journal_mode=WAL")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS videos (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                video_id    TEXT    NOT NULL,
                author      TEXT    NOT NULL,
                description TEXT    NOT NULL,
                region      TEXT    NOT NULL,
                views       INTEGER NOT NULL,
                likes       INTEGER NOT NULL,
                comments    INTEGER NOT NULL,
                shares      INTEGER NOT NULL,
                rank        INTEGER NOT NULL,
                captured_at TEXT    NOT NULL
            );

            CREATE TABLE IF NOT EXISTS hashtags (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                name        TEXT    NOT NULL,
                category    TEXT    NOT NULL,
                post_count  INTEGER NOT NULL,
                view_count  INTEGER NOT NULL,
                rank        INTEGER NOT NULL,
                captured_at TEXT    NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sounds (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                title       TEXT    NOT NULL,
                artist      TEXT    NOT NULL,
                video_count INTEGER NOT NULL,
                rank        INTEGER NOT NULL,
                captured_at TEXT    NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_videos_captured   ON videos(captured_at);
            CREATE INDEX IF NOT EXISTS idx_hashtags_captured ON hashtags(captured_at);
            CREATE INDEX IF NOT EXISTS idx_sounds_captured   ON sounds(captured_at);
            """
        )


# --- writes ---------------------------------------------------------------

def insert_videos(rows: Iterable[dict], captured_at: str) -> None:
    with get_conn() as conn:
        conn.executemany(
            """INSERT INTO videos
               (video_id, author, description, region, views, likes,
                comments, shares, rank, captured_at)
               VALUES (:video_id, :author, :description, :region, :views,
                       :likes, :comments, :shares, :rank, :captured_at)""",
            [{**r, "captured_at": captured_at} for r in rows],
        )


def insert_hashtags(rows: Iterable[dict], captured_at: str) -> None:
    with get_conn() as conn:
        conn.executemany(
            """INSERT INTO hashtags
               (name, category, post_count, view_count, rank, captured_at)
               VALUES (:name, :category, :post_count, :view_count,
                       :rank, :captured_at)""",
            [{**r, "captured_at": captured_at} for r in rows],
        )


def insert_sounds(rows: Iterable[dict], captured_at: str) -> None:
    with get_conn() as conn:
        conn.executemany(
            """INSERT INTO sounds
               (title, artist, video_count, rank, captured_at)
               VALUES (:title, :artist, :video_count, :rank, :captured_at)""",
            [{**r, "captured_at": captured_at} for r in rows],
        )


# --- reads ----------------------------------------------------------------

def _latest_captured_at(conn, table: str) -> str | None:
    row = conn.execute(f"SELECT MAX(captured_at) AS ts FROM {table}").fetchone()
    return row["ts"] if row else None


def get_latest_videos(limit: int = 20) -> list[dict]:
    with get_conn() as conn:
        ts = _latest_captured_at(conn, "videos")
        if ts is None:
            return []
        rows = conn.execute(
            "SELECT * FROM videos WHERE captured_at = ? ORDER BY rank LIMIT ?",
            (ts, limit),
        ).fetchall()
        return [dict(r) for r in rows]


def get_latest_hashtags(limit: int = 20) -> list[dict]:
    with get_conn() as conn:
        ts = _latest_captured_at(conn, "hashtags")
        if ts is None:
            return []
        rows = conn.execute(
            "SELECT * FROM hashtags WHERE captured_at = ? ORDER BY rank LIMIT ?",
            (ts, limit),
        ).fetchall()
        return [dict(r) for r in rows]


def get_latest_sounds(limit: int = 20) -> list[dict]:
    with get_conn() as conn:
        ts = _latest_captured_at(conn, "sounds")
        if ts is None:
            return []
        rows = conn.execute(
            "SELECT * FROM sounds WHERE captured_at = ? ORDER BY rank LIMIT ?",
            (ts, limit),
        ).fetchall()
        return [dict(r) for r in rows]


def get_hashtag_history(name: str, limit: int = 24) -> list[dict]:
    """Snapshots for one hashtag, oldest → newest, for sparkline/trend views."""
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT captured_at, post_count, view_count, rank
               FROM hashtags WHERE name = ?
               ORDER BY captured_at DESC LIMIT ?""",
            (name, limit),
        ).fetchall()
        return [dict(r) for r in reversed(rows)]


def get_stats() -> dict:
    """Headline numbers shown in the dashboard summary bar."""
    with get_conn() as conn:
        ts = _latest_captured_at(conn, "videos")
        snapshots = conn.execute(
            "SELECT COUNT(DISTINCT captured_at) AS n FROM videos"
        ).fetchone()["n"]
        total_views = 0
        if ts is not None:
            total_views = conn.execute(
                "SELECT COALESCE(SUM(views), 0) AS v FROM videos WHERE captured_at = ?",
                (ts,),
            ).fetchone()["v"]
        return {
            "last_updated": ts,
            "snapshot_count": snapshots,
            "total_views": total_views,
        }
