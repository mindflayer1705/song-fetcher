from __future__ import annotations

import json
import random
import sqlite3
import time
from pathlib import Path
from typing import Any


class AgentMemory:
    """Persistent SQLite memory tracking generated stories & real Instagram viewer feedback.

    Learns which emotions, world settings, hook styles, and twist types drive higher
    watch-time, completion rate, shares, and saves — and prevents repeating recent plots.
    """

    def __init__(self, cache_dir: Path) -> None:
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.cache_dir / "story_agent.sqlite3"
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path, timeout=10.0)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS stories (
                    story_id TEXT PRIMARY KEY,
                    fingerprint TEXT NOT NULL,
                    title TEXT NOT NULL,
                    emotion TEXT NOT NULL,
                    world_setting TEXT NOT NULL,
                    hook_style TEXT NOT NULL,
                    twist_type TEXT NOT NULL,
                    duration_sec REAL NOT NULL,
                    song_id TEXT,
                    verification_score REAL NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at REAL NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS feedback (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    story_id TEXT NOT NULL,
                    views INTEGER DEFAULT 0,
                    avg_watch_sec REAL DEFAULT 0.0,
                    completion_rate REAL DEFAULT 0.0,
                    likes INTEGER DEFAULT 0,
                    comments INTEGER DEFAULT 0,
                    shares INTEGER DEFAULT 0,
                    saves INTEGER DEFAULT 0,
                    engagement_score REAL NOT NULL,
                    notes TEXT DEFAULT '',
                    recorded_at REAL NOT NULL,
                    FOREIGN KEY (story_id) REFERENCES stories (story_id)
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_stories_created ON stories (created_at DESC)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_feedback_story ON feedback (story_id)"
            )

    def save_story(
        self,
        *,
        story_id: str,
        fingerprint: str,
        title: str,
        emotion: str,
        world_setting: str,
        hook_style: str,
        twist_type: str,
        duration_sec: float,
        song_id: str | None,
        verification_score: float,
        payload: dict[str, Any],
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO stories (
                    story_id, fingerprint, title, emotion, world_setting,
                    hook_style, twist_type, duration_sec, song_id,
                    verification_score, payload_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    story_id,
                    fingerprint,
                    title,
                    emotion,
                    world_setting,
                    hook_style,
                    twist_type,
                    float(duration_sec),
                    song_id,
                    float(verification_score),
                    json.dumps(payload),
                    time.time(),
                ),
            )

    def get_story_payload(self, story_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM stories WHERE story_id = ?",
                (story_id,),
            ).fetchone()
        return json.loads(row[0]) if row else None

    def recent_fingerprints(self, limit: int = 20) -> set[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT fingerprint FROM stories ORDER BY created_at DESC LIMIT ?",
                (max(1, min(100, int(limit))),),
            ).fetchall()
        return {str(r[0]) for r in rows}

    def list_stories(self, limit: int = 25) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT story_id, title, emotion, world_setting, hook_style, twist_type,
                       duration_sec, song_id, verification_score, created_at
                FROM stories ORDER BY created_at DESC LIMIT ?
                """,
                (max(1, min(200, int(limit))),),
            ).fetchall()
        return [
            {
                "story_id": r[0],
                "title": r[1],
                "emotion": r[2],
                "world_setting": r[3],
                "hook_style": r[4],
                "twist_type": r[5],
                "duration_sec": r[6],
                "song_id": r[7],
                "verification_score": r[8],
                "created_at": r[9],
            }
            for r in rows
        ]

    @staticmethod
    def compute_engagement_score(
        *,
        views: int,
        completion_rate: float,
        likes: int,
        comments: int,
        shares: int,
        saves: int,
    ) -> float:
        """Compute a 0..100 composite Instagram Reels performance score."""
        v = max(1, int(views))
        like_rate = min(1.0, likes / v)
        comment_rate = min(1.0, comments / v)
        share_rate = min(1.0, shares / v)
        save_rate = min(1.0, saves / v)
        comp = max(0.0, min(1.0, float(completion_rate)))
        # Shares, saves, and completion rate weigh highest for Instagram algorithm reach
        score = (
            comp * 45.0
            + share_rate * 220.0
            + save_rate * 180.0
            + comment_rate * 150.0
            + like_rate * 60.0
        )
        return round(min(100.0, max(0.0, score)), 2)

    def record_feedback(
        self,
        *,
        story_id: str,
        views: int = 0,
        avg_watch_sec: float = 0.0,
        completion_rate: float = 0.0,
        likes: int = 0,
        comments: int = 0,
        shares: int = 0,
        saves: int = 0,
        notes: str = "",
    ) -> dict[str, Any]:
        with self._connect() as conn:
            exists = conn.execute(
                "SELECT 1 FROM stories WHERE story_id = ?", (story_id,)
            ).fetchone()
            if not exists:
                raise KeyError(f"Unknown story_id: {story_id}")
            eng = self.compute_engagement_score(
                views=views,
                completion_rate=completion_rate,
                likes=likes,
                comments=comments,
                shares=shares,
                saves=saves,
            )
            conn.execute(
                """
                INSERT INTO feedback (
                    story_id, views, avg_watch_sec, completion_rate,
                    likes, comments, shares, saves, engagement_score, notes, recorded_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    story_id,
                    int(views),
                    float(avg_watch_sec),
                    float(completion_rate),
                    int(likes),
                    int(comments),
                    int(shares),
                    int(saves),
                    eng,
                    notes,
                    time.time(),
                ),
            )
        return {
            "story_id": story_id,
            "engagement_score": eng,
            "insights": self.get_insights(),
        }

    def _group_scores(self, column: str) -> list[dict[str, Any]]:
        if column not in {"emotion", "world_setting", "hook_style", "twist_type"}:
            raise ValueError(f"Invalid column: {column}")
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT s.{column}, COUNT(f.id), AVG(f.engagement_score), AVG(f.completion_rate), SUM(f.views)
                FROM stories s
                JOIN feedback f ON f.story_id = s.story_id
                GROUP BY s.{column}
                ORDER BY AVG(f.engagement_score) DESC
                """
            ).fetchall()
        return [
            {
                "value": r[0],
                "samples": int(r[1]),
                "avg_engagement_score": round(float(r[2] or 0.0), 2),
                "avg_completion_rate": round(float(r[3] or 0.0), 3),
                "total_views": int(r[4] or 0),
            }
            for r in rows
        ]

    def get_insights(self) -> dict[str, Any]:
        with self._connect() as conn:
            story_count = conn.execute("SELECT COUNT(*) FROM stories").fetchone()[0]
            fb_count = conn.execute("SELECT COUNT(*) FROM feedback").fetchone()[0]

        emotions = self._group_scores("emotion")
        worlds = self._group_scores("world_setting")
        hooks = self._group_scores("hook_style")
        twists = self._group_scores("twist_type")

        return {
            "total_stories": int(story_count),
            "total_feedback_records": int(fb_count),
            "top_emotions": emotions,
            "top_worlds": worlds,
            "top_hook_styles": hooks,
            "top_twist_types": twists,
            "recommendation": {
                "emotion": emotions[0]["value"] if emotions else "bittersweet",
                "world_setting": worlds[0]["value"] if worlds else "everyday",
                "hook_style": hooks[0]["value"] if hooks else "cold_open_mystery",
                "twist_type": twists[0]["value"] if twists else "hidden_sacrifice",
            },
        }

    def choose_best_option(
        self,
        column: str,
        candidates: list[str],
        *,
        explore_prob: float = 0.25,
        rng: random.Random | None = None,
    ) -> str:
        """Pick the highest-performing option from viewer data with epsilon-greedy exploration."""
        chooser = rng or random
        scores = {row["value"]: row["avg_engagement_score"] for row in self._group_scores(column)}
        valid = [c for c in candidates if c]
        if not valid:
            raise ValueError("Candidate list cannot be empty")
        if not scores or chooser.random() < explore_prob:
            return chooser.choice(valid)
        # Prefer top-scoring candidate among known valid options
        ranked = sorted(valid, key=lambda c: scores.get(c, 50.0), reverse=True)
        return ranked[0]
