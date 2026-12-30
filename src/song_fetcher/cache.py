from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any


class SongCache:
    """SQLite cache mapping normalized queries & track IDs to delivered lossy files."""

    def __init__(self, cache_dir: Path) -> None:
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.files_dir = self.cache_dir / "files"
        self.files_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.cache_dir / "cache.sqlite3"
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path, timeout=10.0)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS entries (
                    cache_key TEXT PRIMARY KEY,
                    canonical_id TEXT NOT NULL,
                    query TEXT NOT NULL,
                    target_format TEXT NOT NULL,
                    sha256 TEXT NOT NULL,
                    cached_file TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at REAL NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_entries_canonical ON entries (canonical_id, target_format)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_entries_created ON entries (created_at DESC)"
            )

    def make_key(
        self,
        *,
        query: str,
        target_format: str,
        max_lossy_bitrate_kbps: int,
        commercial_only: bool,
        min_duration_sec: float | None,
        max_duration_sec: float | None,
        keep_lossy_format: bool,
    ) -> str:
        norm = " ".join(query.strip().lower().split())
        return json.dumps(
            {
                "q": norm,
                "fmt": target_format,
                "br": max_lossy_bitrate_kbps,
                "comm": bool(commercial_only),
                "min_d": min_duration_sec,
                "max_d": max_duration_sec,
                "keep": bool(keep_lossy_format),
            },
            sort_keys=True,
        )

    def get(self, cache_key: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT cached_file, payload_json FROM entries WHERE cache_key = ?",
                (cache_key,),
            ).fetchone()
        if not row:
            return None
        cached_file, payload_json = row
        if not Path(cached_file).exists():
            self.delete(cache_key)
            return None
        data = json.loads(payload_json)
        data["_cached_file"] = cached_file
        return data

    def put(
        self,
        *,
        cache_key: str,
        canonical_id: str,
        query: str,
        target_format: str,
        sha256: str,
        cached_file: Path,
        payload: dict[str, Any],
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO entries
                    (cache_key, canonical_id, query, target_format, sha256, cached_file, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    cache_key,
                    canonical_id,
                    query,
                    target_format,
                    sha256,
                    str(cached_file),
                    json.dumps(payload),
                    time.time(),
                ),
            )

    def delete(self, cache_key: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM entries WHERE cache_key = ?", (cache_key,))

    def list_recent(self, limit: int = 25) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT payload_json, created_at FROM entries ORDER BY created_at DESC LIMIT ?",
                (max(1, min(200, int(limit))),),
            ).fetchall()
        out: list[dict[str, Any]] = []
        for payload_json, created_at in rows:
            item = json.loads(payload_json)
            item["cached_at"] = created_at
            out.append(item)
        return out

    def stats(self) -> dict[str, Any]:
        with self._connect() as conn:
            count = conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
        total_bytes = sum(
            p.stat().st_size for p in self.files_dir.rglob("*") if p.is_file()
        )
        return {
            "entries": int(count),
            "cache_dir": str(self.cache_dir),
            "total_mb": round(total_bytes / (1024 * 1024), 2),
        }

    def clear(self) -> int:
        with self._connect() as conn:
            count = conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
            conn.execute("DELETE FROM entries")
        for p in self.files_dir.rglob("*"):
            if p.is_file():
                p.unlink(missing_ok=True)
        return int(count)
