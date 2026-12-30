from __future__ import annotations

import math
import struct
import wave
from pathlib import Path

from fastapi.testclient import TestClient

from song_fetcher.api import create_app
from song_fetcher.config import Settings
from song_fetcher.lyrics import LyricsLine, LyricsResult
from song_fetcher.models import AudioVariant
from song_fetcher.quality import (
    get_ffmpeg_binary,
    inspect_audio_file,
    select_best_variant,
    transcode_to_max_lossy,
)
from song_fetcher.story_agent import StoryAgent
from song_fetcher.story_engine import (
    CORE_EMOTIONS,
    HOOK_STYLES,
    TWIST_TYPES,
    WORLD_SETTINGS,
)


def _write_wav(path: Path, duration_sec: float = 1.0, sample_rate: int = 44100) -> Path:
    n = int(duration_sec * sample_rate)
    with wave.open(str(path), "w") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        buf = bytearray()
        for i in range(n):
            v = int(11000 * math.sin(2.0 * math.pi * 440.0 * i / sample_rate))
            buf.extend(struct.pack("<hh", v, v))
        wf.writeframes(bytes(buf))
    return path


def test_dashboard_and_all_routes_served(tmp_path: Path) -> None:
    cfg = Settings(output_dir=tmp_path / "out", cache_dir=tmp_path / "cache")
    app = create_app(cfg)
    client = TestClient(app)

    r_home = client.get("/")
    assert r_home.status_code == 200
    assert "Song Fetcher" in r_home.text
    assert "Story Studio" in r_home.text
    assert "/story-package" in r_home.text or "/famous-story" in r_home.text
    assert "previewCanvas" in r_home.text
    # Ensure no fragile inline single-quoted onclick JSON handlers remain
    assert "onclick='copyText(" not in r_home.text

    r_docs = client.get("/docs")
    assert r_docs.status_code == 200

    r_schema = client.get("/openapi.json")
    assert r_schema.status_code == 200
    paths = set(r_schema.json()["paths"].keys())
    expected = {
        "/health", "/providers", "/search", "/fetch", "/batch", "/history",
        "/lyrics", "/story", "/story-package", "/famous-story", "/resolve-song",
        "/upload-audio", "/storyboard/{story_id}/{scene_index}.svg",
        "/stories", "/feedback", "/insights",
    }
    assert expected.issubset(paths)


def test_all_four_max_lossy_formats_transcode_cleanly(tmp_path: Path) -> None:
    if get_ffmpeg_binary() is None:
        return
    src = _write_wav(tmp_path / "master.wav", duration_sec=1.0)
    for fmt, target_br in (("mp3", 320), ("m4a", 256), ("opus", 256), ("ogg", 256)):
        out = transcode_to_max_lossy(src, tmp_path / f"out.{fmt}", target_format=fmt, bitrate_kbps=target_br)
        specs = inspect_audio_file(out, transcoded_from="wav")
        assert specs.is_lossless is False
        assert specs.size_bytes > 0
        assert specs.format == fmt
        # LDAC/FLAC never selected
        chosen = select_best_variant(
            [
                AudioVariant(url="https://x/a.ldac", format="ldac", bitrate_kbps=990, is_lossless=True),
                AudioVariant(url=f"https://x/a.{fmt}", format=fmt, bitrate_kbps=target_br, is_lossless=False),
            ],
            preferred_format=fmt,
            max_lossy_bitrate_kbps=target_br,
            transcode_from_lossless=False,
        )
        assert chosen is not None and chosen.format == fmt


def test_40_round_full_revalidation_and_feedback_adaptation(tmp_path: Path) -> None:
    """40 refined rounds x 20 automated checks = 800 assertions across all combinations."""
    cfg = Settings(output_dir=tmp_path / "out", cache_dir=tmp_path / "cache")
    agent = StoryAgent(cfg)

    durations = [12.0, 18.0, 25.0, 30.0, 35.0, 40.0, 45.0, 50.0, 60.0, 75.0, 90.0, 120.0, 150.0]
    outro_choices = [None, 15.0, 16.0, 17.0, 18.0, 19.0, 20.0]
    lyrics_modes = ["found_synced", "found_plain", "instrumental", "not_found"]

    story_ids: list[tuple[str, str]] = []
    for i in range(40):
        emo = CORE_EMOTIONS[i % len(CORE_EMOTIONS)]
        world = WORLD_SETTINGS[(i * 3) % len(WORLD_SETTINGS)]
        hook = HOOK_STYLES[(i * 2) % len(HOOK_STYLES)]
        twist = TWIST_TYPES[(i * 4 + 1) % len(TWIST_TYPES)]
        dur = durations[i % len(durations)]
        outro = outro_choices[i % len(outro_choices)] if dur >= 45.0 else None
        lmode = lyrics_modes[i % len(lyrics_modes)]

        if lmode == "found_synced":
            lyr = LyricsResult(
                status="found_synced",
                source="lrclib",
                title=f"Synced Song {i}",
                artist="Artist",
                plain_lyrics="Rain falls down\nWe held on tight\nThe stars stay awake",
                synced_lines=[
                    LyricsLine(1.0, "Rain falls down"),
                    LyricsLine(round(dur * 0.45, 2), "We held on tight"),
                    LyricsLine(round(max(dur * 0.78, dur * 0.45 + 0.5), 2), "The stars stay awake"),
                ],
                detected_emotion=emo,
                themes=["rain", "stars"],
                key_lines=["Rain falls down", "The stars stay awake"],
            )
        elif lmode == "found_plain":
            lyr = LyricsResult(
                status="found_plain",
                source="lyrics.ovh",
                title=f"Plain Song {i}",
                artist="Artist",
                plain_lyrics="Stay one more breath\nDawn will find us home",
                detected_emotion=emo,
                themes=["dawn", "home"],
                key_lines=["Stay one more breath", "Dawn will find us home"],
            )
        elif lmode == "instrumental":
            lyr = LyricsResult(
                status="instrumental",
                source="lrclib",
                title=f"Instrumental {i}",
                artist="Composer",
                is_instrumental=True,
                detected_emotion=emo,
                themes=["piano"],
            )
        else:
            lyr = LyricsResult(
                status="not_found",
                source="none",
                title=f"Ambient {i}",
                artist="Unknown",
                is_instrumental=False,
                detected_emotion=emo,
                themes=["night"],
            )

        song_dur = dur + 15.0 if i % 2 == 0 else max(10.0, dur - 5.0)
        story, _, report = agent.create_story_for_song(
            song_title=lyr.title,
            song_artist=lyr.artist,
            song_duration_sec=song_dur,
            lyrics=lyr,
            video_duration_sec=dur,
            outro_sec=outro,
            emotion=emo,
            world_setting=world,
            hook_style=hook,
            twist_type=twist,
            seed=1000 + i,
        )
        failed = [c.to_dict() for c in report.checks if not c.passed]
        assert report.passed, f"Round {i + 1} (dur={dur}, emo={emo}, world={world}, lmode={lmode}) failed: {failed}"
        assert report.passed_count == 22
        assert report.total_checks == 22
        assert story.scenes[0].start_sec == 0.0
        assert abs(story.scenes[-1].end_sec - dur) <= 0.1
        if dur >= 35.0:
            assert 15.0 <= story.song_sync_plan.outro_duration_sec <= 20.0
        story_ids.append((story.story_id, emo))

    # Record feedback favoring heartbreak/surprise stories and verify adaptation
    for sid, emo in story_ids[:10]:
        if emo == "heartbreak":
            agent.record_feedback(
                story_id=sid, views=25000, avg_watch_sec=55.0, completion_rate=0.89,
                likes=5200, comments=620, shares=2100, saves=2900,
            )
        else:
            agent.record_feedback(
                story_id=sid, views=1200, avg_watch_sec=14.0, completion_rate=0.22,
                likes=50, comments=3, shares=4, saves=6,
            )

    ins = agent.get_insights()
    assert ins["total_stories"] == 40
    assert ins["total_feedback_records"] == 10
    assert ins["recommendation"]["emotion"] == "heartbreak"
