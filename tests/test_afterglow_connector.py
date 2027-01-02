from __future__ import annotations

from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from song_fetcher.afterglow_connector import (
    build_auth_headers,
    format_story_for_afterglow,
    write_story_for_afterglow,
)
from song_fetcher.api import create_app
from song_fetcher.config import Settings
from song_fetcher.lyrics import LyricsResult
from song_fetcher.story_agent import StoryAgent


def test_auth_headers_modes() -> None:
    assert build_auth_headers("sec_123", "bearer")["Authorization"] == "Bearer sec_123"
    assert "X-API-Key" not in build_auth_headers("sec_123", "bearer")
    assert build_auth_headers("sec_123", "x-api-key")["X-API-Key"] == "sec_123"
    both = build_auth_headers("sec_123", "both")
    assert both["Authorization"] == "Bearer sec_123"
    assert both["X-API-Key"] == "sec_123"


def test_write_story_for_afterglow_and_format(tmp_path: Path, monkeypatch) -> None:
    cfg = Settings(output_dir=tmp_path / "out", cache_dir=tmp_path / "cache")
    agent = StoryAgent(cfg)
    monkeypatch.setattr(
        agent,
        "get_lyrics",
        lambda title, artist="", **kw: LyricsResult(
            status="found_plain",
            source="lrclib",
            title=title,
            artist=artist,
            plain_lyrics="I remember when you looked at me\nCome right back tonight",
            detected_emotion="love",
            themes=["remember", "tonight"],
            key_lines=["I remember when you looked at me", "Come right back tonight"],
        ),
    )
    out = write_story_for_afterglow(
        {"song": "K. by Cigarettes After Sex", "duration_sec": 60, "visual_style": "spider_vector"},
        story_agent=agent,
    )
    assert out["writer"] == "song-fetcher"
    assert out["visual_style"] == "spider_vector"
    assert out["verification"]["passed"] is True
    assert out["verification"]["passed_count"] == 22
    assert out["song_notes"]["outro_volume_pct"] == 100
    assert out["scenes"][-1]["voiceover_volume_pct"] == 0
    assert len(out["storyboard_frames"]) >= 6


def test_api_afterglow_config_masking_checkin_and_send(tmp_path: Path, monkeypatch) -> None:
    cfg = Settings(output_dir=tmp_path / "out", cache_dir=tmp_path / "cache")
    app = create_app(cfg)
    client = TestClient(app)

    # Reject invalid URL scheme
    r_bad = client.post("/afterglow/config", json={"url": "ftp://bad.local"})
    assert r_bad.status_code == 400

    # Save valid config and ensure secret key is NEVER returned raw
    r_cfg = client.post(
        "/afterglow/config",
        json={"url": "http://127.0.0.1:8091/v1/story", "api_key": "super_secret_token_9999", "auth_mode": "both"},
    )
    assert r_cfg.status_code == 200
    st = r_cfg.json()
    assert st["has_api_key"] is True
    assert "super_secret_token_9999" not in str(st)
    assert st["masked_key"].endswith("9999")

    # Mock ONLY outbound requests to Afterglow (:8091) so TestClient keeps working normally
    real_get = httpx.Client.get
    real_post = httpx.Client.post

    def fake_get(self, url, *args, **kw):
        if "127.0.0.1:8091" in str(url):
            return httpx.Response(200, json={"status": "listening"})
        return real_get(self, url, *args, **kw)

    def fake_post(self, url, *args, **kw):
        if "127.0.0.1:8091" in str(url):
            return httpx.Response(200, json={"accepted": True})
        return real_post(self, url, *args, **kw)

    monkeypatch.setattr(httpx.Client, "get", fake_get)
    monkeypatch.setattr(httpx.Client, "post", fake_post)

    r_chk = client.post("/afterglow/checkin")
    assert r_chk.status_code == 200
    assert r_chk.json()["ok"] is True
    assert r_chk.json()["state"]["connected"] is True

    # Create a story and send it to Afterglow
    r_story = client.post(
        "/story",
        json={"song_title": "K.", "song_artist": "Cigarettes After Sex", "duration_sec": 60.0},
    )
    sid = r_story.json()["story"]["story_id"]
    r_send = client.post("/afterglow/send-story", json={"story_id": sid})
    assert r_send.status_code == 200
    assert r_send.json()["ok"] is True

    # Disconnect clears the key
    r_disc = client.post("/afterglow/disconnect")
    assert r_disc.status_code == 200
    assert r_disc.json()["has_api_key"] is False
    assert r_disc.json()["connected"] is False

    # Dashboard contains the Connect to Afterglow card
    r_home = client.get("/")
    assert "Connect to Afterglow" in r_home.text
    assert "127.0.0.1:8091/v1/story" in r_home.text
