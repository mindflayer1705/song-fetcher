from __future__ import annotations

import io
import math
import struct
import wave
import xml.etree.ElementTree as ET
from pathlib import Path

from fastapi.testclient import TestClient

from song_fetcher.api import create_app
from song_fetcher.config import Settings
from song_fetcher.famous_songs import parse_song_input
from song_fetcher.lyrics import LyricsLine, LyricsResult
from song_fetcher.story_agent import StoryAgent
from song_fetcher.story_engine import (
    CORE_EMOTIONS,
    HOOK_STYLES,
    TWIST_TYPES,
    VISUAL_STYLES,
    WORLD_SETTINGS,
)


def _wav_bytes(duration_sec: float = 1.0, sample_rate: int = 44100) -> bytes:
    buf = io.BytesIO()
    n = int(duration_sec * sample_rate)
    with wave.open(buf, "w") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(n):
            v = int(10000 * math.sin(2.0 * math.pi * 440.0 * i / sample_rate))
            frames.extend(struct.pack("<hh", v, v))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


def test_parse_natural_language_song_inputs() -> None:
    assert parse_song_input("K. by Cigarettes After Sex") == ("K.", "Cigarettes After Sex")
    assert parse_song_input("make a story with the song K. by Cigarettes After Sex") == ("K.", "Cigarettes After Sex")
    assert parse_song_input("Blinding Lights - The Weeknd") == ("Blinding Lights", "The Weeknd")
    assert parse_song_input("K.", artist_hint="Cigarettes After Sex") == ("K.", "Cigarettes After Sex")


def test_30_round_famous_vector_voiceover_and_storyboard_verification(tmp_path: Path) -> None:
    """30 rounds x 22 automated checks = 660 assertions across styles, emotions, VO & storyboards."""
    cfg = Settings(output_dir=tmp_path / "out", cache_dir=tmp_path / "cache")
    agent = StoryAgent(cfg)
    styles = list(VISUAL_STYLES.keys())
    durations = [25.0, 35.0, 45.0, 60.0, 75.0, 90.0]

    for i in range(30):
        emo = CORE_EMOTIONS[i % len(CORE_EMOTIONS)]
        world = WORLD_SETTINGS[i % len(WORLD_SETTINGS)]
        hook = HOOK_STYLES[i % len(HOOK_STYLES)]
        twist = TWIST_TYPES[i % len(TWIST_TYPES)]
        vstyle = styles[i % len(styles)]
        dur = durations[i % len(durations)]
        outro = 18.0 if dur >= 45.0 else None

        lyr = LyricsResult(
            status="found_synced",
            source="lrclib",
            title="K." if i % 2 == 0 else f"Dream Track {i}",
            artist="Cigarettes After Sex" if i % 2 == 0 else "Indie Artist",
            plain_lyrics=(
                "I remember when I first noticed that you liked me back\n"
                "We were sitting down in a restaurant waiting for the check\n"
                "But I could tell that something had changed, how you looked at me then"
            ),
            synced_lines=[
                LyricsLine(42.76, "I remember when I first noticed that you liked me back"),
                LyricsLine(53.00, "We were sitting down in a restaurant waiting for the check"),
                LyricsLine(73.76, "But I could tell that something had changed, how you looked at me then"),
                LyricsLine(83.58, "Kristen, come right back"),
            ],
            detected_emotion=emo,
            themes=["remember", "restaurant", "changed", "waiting"],
            key_lines=[
                "I remember when I first noticed that you liked me back",
                "We were sitting down in a restaurant waiting for the check",
                "But I could tell that something had changed, how you looked at me then",
            ],
        )

        story, _, report = agent.create_story_for_song(
            song_title=lyr.title,
            song_artist=lyr.artist,
            song_duration_sec=320.0,
            lyrics=lyr,
            video_duration_sec=dur,
            outro_sec=outro,
            emotion=emo,
            world_setting=world,
            hook_style=hook,
            twist_type=twist,
            visual_style=vstyle,
            song_genre="Alternative",
            is_famous_song=True,
            seed=2000 + i,
        )
        failed = [c.to_dict() for c in report.checks if not c.passed]
        assert report.passed, f"Round {i + 1} failed: {failed}"
        assert report.passed_count == 22
        assert report.total_checks == 22
        assert story.visual_style == vstyle
        assert lyr.title in story.title
        assert story.scenes[-1].voiceover_volume_pct == 0
        assert story.scenes[-1].song_volume_pct == 100
        assert story.scenes[0].voiceover_volume_pct == 100
        # Validate SVG storyboard renders valid XML for scene 1 and outro scene
        for idx in (1, len(story.scenes)):
            svg = agent.render_storyboard_svg(story.story_id, idx)
            root = ET.fromstring(svg)
            assert root.attrib.get("viewBox") == "0 0 540 960"


def test_api_upload_byoa_and_storyboard_svg(tmp_path: Path) -> None:
    cfg = Settings(output_dir=tmp_path / "out", cache_dir=tmp_path / "cache")
    app = create_app(cfg)
    client = TestClient(app)

    # Story -> fetch rendered SVG storyboard frame
    r_story = client.post(
        "/story",
        json={
            "song_title": "K.",
            "song_artist": "Cigarettes After Sex",
            "duration_sec": 60.0,
            "visual_style": "spider_vector",
        },
    )
    assert r_story.status_code == 200
    body = r_story.json()
    assert body["verification"]["passed_count"] == 22
    svg_url = body["storyboard_frames"][0]
    r_svg = client.get(svg_url)
    assert r_svg.status_code == 200
    assert "image/svg+xml" in r_svg.headers["content-type"]
    ET.fromstring(r_svg.text)

    # BYOA upload (WAV -> transcoded to max-lossy MP3 320k, never lossless)
    r_up = client.post(
        "/upload-audio?filename=my_licensed_song.wav&format=mp3&max_bitrate_kbps=320",
        content=_wav_bytes(),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert r_up.status_code == 200
    up = r_up.json()
    assert up["audio_status"] == "uploaded_byoa"
    assert up["specs"]["format"] == "mp3"
    assert up["specs"]["is_lossless"] is False
    assert up["specs"]["transcoded_from"] == "wav"
    assert Path(up["file_path"]).exists()
