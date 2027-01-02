from __future__ import annotations

import xml.etree.ElementTree as ET

from song_fetcher.nlp_search import analyze_song_query, score_itunes_candidate
from song_fetcher.storyboard import render_scene_svg


def test_nlp_understands_reversed_typos_aliases_and_emotions() -> None:
    q1 = analyze_song_query("Cigarettes After Sex K.")
    assert "k" in q1.cleaned_query.lower()
    assert any("k" in t.lower() and "cigarettes after sex" in t.lower() for t in q1.search_terms)

    q2 = analyze_song_query("make a sad story with k by cas")
    assert q2.detected_emotion == "sadness"
    assert q2.used_alias is True
    assert "cigarettes after sex" in q2.artist_hint.lower()
    assert q2.title_hint.lower() == "k"

    q3 = analyze_song_query("cigarets after sex k")
    assert "cigarettes after sex" in q3.cleaned_query.lower()
    assert q3.used_alias is True

    q4 = analyze_song_query("wknd blinding lights")
    assert "the weeknd" in q4.cleaned_query.lower()
    assert q4.used_alias is True


def test_nlp_cross_scorer_beats_random_song_named_cigarettes_after_sex() -> None:
    real_k = {
        "trackName": "K.",
        "artistName": "Cigarettes After Sex",
        "collectionName": "Cigarettes After Sex",
    }
    wrong_same_title = {
        "trackName": "Cigarettes After Sex",
        "artistName": "Random Indie Dude",
        "collectionName": "Random Album",
    }
    wrong_other_cas = {
        "trackName": "Apocalypse",
        "artistName": "Cigarettes After Sex",
        "collectionName": "Cigarettes After Sex",
    }
    karaoke_k = {
        "trackName": "K. (Karaoke Version)",
        "artistName": "Karaoke Kings",
        "collectionName": "Karaoke Hits",
    }

    for raw in (
        "Cigarettes After Sex K.",
        "Cigarettes After Sex K",
        "K. by Cigarettes After Sex",
        "make a sad story with k by cas",
        "cigarets after sex k",
    ):
        nlp = analyze_song_query(raw)
        s_real, reason = score_itunes_candidate(real_k, nlp)
        s_wrong, _ = score_itunes_candidate(wrong_same_title, nlp)
        s_other, _ = score_itunes_candidate(wrong_other_cas, nlp)
        s_kar, _ = score_itunes_candidate(karaoke_k, nlp)
        assert s_real > s_wrong, f"{raw}: real={s_real} <= wrong_same_title={s_wrong}"
        assert s_real > s_other, f"{raw}: real={s_real} <= other_cas={s_other}"
        assert s_real > s_kar, f"{raw}: real={s_real} <= karaoke={s_kar}"
        assert "title" in reason or "partition" in reason


def test_upgraded_svg_storyboard_renders_rich_vector_layers() -> None:
    for phase, is_outro in (("hook", False), ("setup", False), ("twist", False), ("outro_song", True)):
        svg = render_scene_svg(
            scene={
                "scene_index": 1,
                "phase": phase,
                "start_sec": 0.0,
                "end_sec": 18.0,
                "is_song_outro": is_outro,
                "song_volume_pct": 100 if is_outro else 26,
                "voiceover_volume_pct": 0 if is_outro else 100,
                "on_screen_text": "Wait for the final twist before the song drops!",
                "lyric_cue": "Kristen, come right back",
                "camera_motion": "whip-in dolly zoom + RGB smear frame",
            },
            story_title="When 'K.' Plays Again",
            emotion="sadness" if phase != "setup" else "love",
            visual_style="spider_vector",
        )
        root = ET.fromstring(svg)
        assert root.attrib.get("viewBox") == "0 0 540 960"
        assert "halftone" in svg
        assert "SPIDER-VERSE VECTOR" in svg
