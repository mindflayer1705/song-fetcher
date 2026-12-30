from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from song_fetcher.agent_memory import AgentMemory
from song_fetcher.api import create_app
from song_fetcher.config import Settings
from song_fetcher.lyrics import LyricsLine, LyricsResult, analyze_emotion_and_themes, parse_lrc
from song_fetcher.story_agent import StoryAgent
from song_fetcher.story_engine import (
    CORE_EMOTIONS,
    HOOK_STYLES,
    TWIST_TYPES,
    WORLD_SETTINGS,
    compute_outro_window,
    plan_song_queries,
)


def test_lyrics_lrc_parsing_and_emotion_detection() -> None:
    lrc = """
    [00:02.50] Rain falls cold against the window
    [00:18.00] I kept the empty chair beside me
    [00:42.20] Tears fade quiet in the silent dark
    [00:55.00] Goodbye until we meet again
    """
    lines = parse_lrc(lrc)
    assert len(lines) == 4
    assert lines[0].time_sec == pytest.approx(2.5)
    assert lines[-1].text == "Goodbye until we meet again"

    emo, scores, themes, key_lines = analyze_emotion_and_themes(
        plain_lyrics="\n".join(x.text for x in lines),
        title="Empty Chair in Rain",
    )
    assert emo == "sadness"
    assert "sadness" in scores
    assert len(themes) > 0
    assert len(key_lines) == 4


def test_outro_window_enforces_15_to_20s() -> None:
    s45, e45, d45 = compute_outro_window(45.0)
    assert 15.0 <= d45 <= 20.0
    assert s45 + d45 == pytest.approx(e45)

    s60, e60, d60 = compute_outro_window(60.0)
    assert 15.0 <= d60 <= 20.0
    assert e60 == pytest.approx(60.0)

    # Requested outro clamped to 15-20s for >=45s videos
    _, _, d_low = compute_outro_window(60.0, requested_outro_sec=8.0)
    _, _, d_high = compute_outro_window(60.0, requested_outro_sec=29.0)
    assert d_low == 15.0
    assert d_high == 20.0

    # Short reel (<35s) clamps proportionally
    _, _, d_short = compute_outro_window(25.0)
    assert 6.0 <= d_short <= 15.0


def test_plan_song_queries_covers_emotions_and_worlds() -> None:
    for emo in CORE_EMOTIONS:
        qs = plan_song_queries(emo, "fantasy", theme="lost letter")
        assert len(qs) >= 2
        assert all(isinstance(q, str) and len(q) > 3 for q in qs)


def test_agent_memory_learns_from_feedback(tmp_path: Path) -> None:
    mem = AgentMemory(tmp_path / "cache")
    mem.save_story(
        story_id="s1",
        fingerprint="fp1",
        title="Story 1",
        emotion="sadness",
        world_setting="everyday",
        hook_style="cold_open_mystery",
        twist_type="hidden_sacrifice",
        duration_sec=60.0,
        song_id="archive:1",
        verification_score=100.0,
        payload={"ok": True},
    )
    mem.save_story(
        story_id="s2",
        fingerprint="fp2",
        title="Story 2",
        emotion="comfort",
        world_setting="slice_of_life",
        hook_style="pov_moment",
        twist_type="unsent_message",
        duration_sec=60.0,
        song_id="archive:2",
        verification_score=100.0,
        payload={"ok": True},
    )
    mem.record_feedback(
        story_id="s1",
        views=10000,
        avg_watch_sec=52.0,
        completion_rate=0.82,
        likes=2400,
        comments=310,
        shares=900,
        saves=1200,
    )
    mem.record_feedback(
        story_id="s2",
        views=1000,
        avg_watch_sec=18.0,
        completion_rate=0.25,
        likes=40,
        comments=2,
        shares=5,
        saves=8,
    )
    insights = mem.get_insights()
    assert insights["total_stories"] == 2
    assert insights["total_feedback_records"] == 2
    assert insights["recommendation"]["emotion"] == "sadness"
    assert insights["recommendation"]["world_setting"] == "everyday"
    assert insights["recommendation"]["twist_type"] == "hidden_sacrifice"


def test_20_round_autonomous_story_verification(tmp_path: Path) -> None:
    """Verify 20 diverse story generations pass ALL 20 verifier checks (400 assertions total)."""
    cfg = Settings(output_dir=tmp_path / "out", cache_dir=tmp_path / "cache")
    agent = StoryAgent(cfg)

    durations = [25.0, 35.0, 45.0, 50.0, 60.0, 75.0, 90.0]
    outro_options = [None, 15.0, 17.0, 18.0, 20.0]

    for round_idx in range(20):
        emo = CORE_EMOTIONS[round_idx % len(CORE_EMOTIONS)]
        world = WORLD_SETTINGS[round_idx % len(WORLD_SETTINGS)]
        hook = HOOK_STYLES[round_idx % len(HOOK_STYLES)]
        twist = TWIST_TYPES[round_idx % len(TWIST_TYPES)]
        dur = durations[round_idx % len(durations)]
        outro = outro_options[round_idx % len(outro_options)] if dur >= 45.0 else None

        if round_idx % 3 == 0:
            # Synced lyrics case
            lyr = LyricsResult(
                status="found_synced",
                source="lrclib",
                title=f"Track {round_idx}",
                artist="Composer",
                plain_lyrics="Rain falls cold on my window\nWe promised forever under the stars\nGoodbye until tomorrow",
                synced_lines=[
                    LyricsLine(time_sec=2.0, text="Rain falls cold on my window"),
                    LyricsLine(time_sec=dur * 0.5, text="We promised forever under the stars"),
                    LyricsLine(time_sec=max(5.0, dur - 12.0), text="Goodbye until tomorrow"),
                ],
                detected_emotion=emo,
                themes=["rain", "stars", "goodbye"],
                key_lines=["Rain falls cold on my window", "Goodbye until tomorrow"],
            )
        elif round_idx % 3 == 1:
            # Instrumental case
            lyr = LyricsResult(
                status="instrumental",
                source="lrclib",
                title=f"Piano Piece {round_idx}",
                artist="Pianist",
                is_instrumental=True,
                detected_emotion=emo,
                themes=["piano", "night"],
            )
        else:
            # Plain lyrics case
            lyr = LyricsResult(
                status="found_plain",
                source="lyrics.ovh",
                title=f"Ballad {round_idx}",
                artist="Singer",
                plain_lyrics="Hold the light until morning comes\nEvery shadow remembers your name",
                detected_emotion=emo,
                themes=["light", "shadow", "name"],
                key_lines=["Hold the light until morning comes", "Every shadow remembers your name"],
            )

        story, out_lyr, report = agent.create_story_for_song(
            song_title=lyr.title,
            song_artist=lyr.artist,
            song_duration_sec=dur + 20.0,
            lyrics=lyr,
            video_duration_sec=dur,
            outro_sec=outro,
            emotion=emo,
            world_setting=world,
            hook_style=hook,
            twist_type=twist,
            seed=100 + round_idx,
        )
        failed = [c.to_dict() for c in report.checks if not c.passed]
        assert report.passed, f"Round {round_idx + 1} failed: {failed}"
        assert report.passed_count == 20
        assert report.total_checks == 20
        assert story.emotion == emo
        assert story.world_setting == world
        assert out_lyr.status == lyr.status
        if dur >= 35.0:
            assert 15.0 <= story.song_sync_plan.outro_duration_sec <= 20.0

    insights = agent.get_insights()
    assert insights["total_stories"] == 20


def test_api_story_feedback_and_insights_flow(tmp_path: Path, monkeypatch) -> None:
    cfg = Settings(output_dir=tmp_path / "out", cache_dir=tmp_path / "cache")
    app = create_app(cfg)
    monkeypatch.setattr(
        app.state.story_agent,
        "get_lyrics",
        lambda title, artist="", **kw: LyricsResult(
            status="instrumental",
            source="lrclib",
            title=title,
            artist=artist,
            is_instrumental=True,
            detected_emotion="sadness",
            themes=["rain", "piano"],
        ),
    )
    client = TestClient(app)

    r_story = client.post(
        "/story",
        json={
            "song_title": "Rainy Window",
            "song_artist": "Test Artist",
            "duration_sec": 60.0,
            "emotion": "sadness",
            "world_setting": "everyday",
        },
    )
    assert r_story.status_code == 200
    body = r_story.json()
    assert body["verification"]["passed"] is True
    assert body["verification"]["passed_count"] == 20
    story_id = body["story"]["story_id"]

    r_fb = client.post(
        "/feedback",
        json={
            "story_id": story_id,
            "views": 5000,
            "avg_watch_sec": 48.5,
            "completion_rate": 0.78,
            "likes": 900,
            "comments": 120,
            "shares": 350,
            "saves": 600,
        },
    )
    assert r_fb.status_code == 200
    assert r_fb.json()["engagement_score"] > 50.0

    r_ins = client.get("/insights")
    assert r_ins.status_code == 200
    assert r_ins.json()["total_stories"] == 1
    assert r_ins.json()["total_feedback_records"] == 1

    r_list = client.get("/stories")
    assert r_list.status_code == 200
    assert len(r_list.json()["stories"]) == 1
