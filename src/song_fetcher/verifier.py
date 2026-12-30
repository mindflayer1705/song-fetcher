from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .lyrics import LyricsResult
from .models import SongResult
from .story_engine import CORE_EMOTIONS, StoryPlan

_PLACEHOLDER_MARKERS = ("todo", "tbd", "lorem ipsum", "{a}", "{b}", "{setting_detail}", "{motif}")
_VALID_LYRICS_STATUS = {"found_synced", "found_plain", "instrumental", "not_found"}


@dataclass(slots=True)
class CheckResult:
    name: str
    passed: bool
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class VerificationReport:
    passed: bool
    passed_count: int
    total_checks: int
    score_pct: float
    checks: list[CheckResult]
    attempts: int = 1
    repaired: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "passed_count": self.passed_count,
            "total_checks": self.total_checks,
            "score_pct": self.score_pct,
            "attempts": self.attempts,
            "repaired": self.repaired,
            "checks": [c.to_dict() for c in self.checks],
        }


def verify_story_package(
    story: StoryPlan,
    *,
    lyrics: LyricsResult | None = None,
    song: SongResult | None = None,
    target_duration_sec: float | None = None,
    attempts: int = 1,
    repaired: bool = False,
) -> VerificationReport:
    """Run a strict 20-point automated quality & readiness verification on a story package."""
    checks: list[CheckResult] = []
    expected_dur = float(target_duration_sec or story.duration_sec)
    scenes = story.scenes
    sync = story.song_sync_plan

    def add(name: str, ok: bool, detail: str) -> None:
        checks.append(CheckResult(name=name, passed=bool(ok), detail=detail))

    # 1. duration_positive
    add("duration_positive", story.duration_sec >= 10.0, f"duration_sec={story.duration_sec}")
    # 2. scenes_non_empty
    add("scenes_non_empty", len(scenes) >= 4, f"scene_count={len(scenes)}")
    # 3. starts_at_zero
    add("starts_at_zero", bool(scenes) and abs(scenes[0].start_sec) <= 0.05, f"first_start={scenes[0].start_sec if scenes else 'none'}")
    # 4. ends_at_target_duration
    add(
        "ends_at_target_duration",
        bool(scenes) and abs(scenes[-1].end_sec - expected_dur) <= 0.1,
        f"last_end={scenes[-1].end_sec if scenes else 'none'} vs expected={expected_dur}",
    )
    # 5. timeline_contiguous
    gaps = [
        round(scenes[i + 1].start_sec - scenes[i].end_sec, 3)
        for i in range(max(0, len(scenes) - 1))
        if abs(scenes[i + 1].start_sec - scenes[i].end_sec) > 0.06
    ]
    add("timeline_contiguous", not gaps, f"gaps={gaps}" if gaps else "contiguous")
    # 6. scene_durations_positive
    bad_durs = [sc.scene_index for sc in scenes if sc.duration_sec <= 0]
    add("scene_durations_positive", not bad_durs, f"invalid_scenes={bad_durs}" if bad_durs else "all > 0s")
    # 7. hook_present_within_3s
    add(
        "hook_present_within_3s",
        bool(scenes) and scenes[0].phase == "hook" and scenes[0].end_sec <= 3.5 and len(story.hook_line.strip()) >= 12,
        f"hook_end={scenes[0].end_sec if scenes else 'none'}s len={len(story.hook_line.strip())}",
    )
    # 8. hook_has_visual_and_text
    add(
        "hook_has_visual_and_text",
        len(story.visual_hook.strip()) >= 15 and bool(scenes and scenes[0].on_screen_text.strip()),
        "hook visual + on-screen text checked",
    )
    # 9. emotion_consistent
    intensities = [sc.emotion_intensity for sc in scenes]
    rises = bool(intensities) and max(intensities[-2:]) >= intensities[0]
    add(
        "emotion_consistent",
        story.emotion in CORE_EMOTIONS and rises,
        f"emotion={story.emotion} arc={intensities}",
    )
    # 10. outro_window_exact
    if expected_dur >= 35.0:
        ok_outro = 14.95 <= sync.outro_duration_sec <= 20.05
        outro_detail = f"outro_duration={sync.outro_duration_sec}s (required 15-20s)"
    else:
        ok_outro = 5.5 <= sync.outro_duration_sec <= expected_dur * 0.6
        outro_detail = f"outro_duration={sync.outro_duration_sec}s (short-clip proportional)"
    add("outro_window_exact", ok_outro, outro_detail)
    # 11. outro_scenes_flagged
    outro_scenes = [sc for sc in scenes if sc.start_sec >= sync.outro_start_sec - 0.06]
    ok_flagged = bool(outro_scenes) and all(sc.is_song_outro and sc.song_volume_pct >= 90 for sc in outro_scenes)
    add(
        "outro_scenes_flagged",
        ok_flagged,
        f"{len(outro_scenes)} outro scene(s) flagged with >=90% song volume",
    )
    # 12. song_runs_start_to_end
    add(
        "song_runs_start_to_end",
        abs(sync.video_duration_sec - expected_dur) <= 0.1
        and abs(sync.outro_end_sec - expected_dur) <= 0.1
        and sync.intro_volume_pct > 0
        and sync.outro_volume_pct >= 95,
        f"offset={sync.song_start_offset_sec}s intro={sync.intro_volume_pct}% outro={sync.outro_volume_pct}%",
    )
    # 13. twist_present
    twist_scenes = [sc for sc in scenes if sc.phase == "twist" and sc.end_sec <= sync.outro_start_sec + 0.06]
    add(
        "twist_present",
        len(story.plot_twist.strip()) >= 20 and bool(twist_scenes),
        f"twist_scenes={len(twist_scenes)}",
    )
    # 14. characters_present
    add(
        "characters_present",
        bool(story.characters) and all(len(c.visual_description.strip()) >= 15 for c in story.characters),
        f"characters={len(story.characters)}",
    )
    # 15. all_scenes_have_visual_prompts
    missing_vis = [sc.scene_index for sc in scenes if len(sc.anime_visual_prompt.strip()) < 25]
    add("all_scenes_have_visual_prompts", not missing_vis, f"missing={missing_vis}" if missing_vis else "all complete")
    # 16. all_scenes_have_camera_and_audio_cue
    missing_cue = [sc.scene_index for sc in scenes if not sc.camera_motion.strip() or not sc.audio_cue.strip()]
    add("all_scenes_have_camera_and_audio_cue", not missing_cue, f"missing={missing_cue}" if missing_cue else "all complete")
    # 17. instagram_packaging_complete
    pkg = story.instagram_packaging
    ok_pkg = (
        len(pkg.caption.strip()) >= 20
        and len(pkg.pinned_comment.strip()) >= 10
        and len(pkg.hashtags) >= 5
        and len(pkg.cover_frame_prompt.strip()) >= 20
    )
    add("instagram_packaging_complete", ok_pkg, f"hashtags={len(pkg.hashtags)}")
    # 18. no_placeholder_text
    blob = " ".join(
        [story.title, story.logline, story.hook_line, story.plot_twist]
        + [sc.narration + " " + sc.anime_visual_prompt for sc in scenes]
    ).lower()
    found_ph = [m for m in _PLACEHOLDER_MARKERS if m in blob]
    add("no_placeholder_text", not found_ph, f"found={found_ph}" if found_ph else "clean")
    # 19. audio_lossy_verified
    if song is None:
        add("audio_lossy_verified", True, "story-only mode (no audio file attached)")
    else:
        p = Path(song.file_path)
        ok_audio = (
            p.exists()
            and p.stat().st_size > 1024
            and song.specs.is_lossless is False
            and song.specs.format in {"mp3", "m4a", "opus", "ogg", "oga", "aac"}
        )
        add(
            "audio_lossy_verified",
            ok_audio,
            f"format={song.specs.format} bitrate={song.specs.bitrate_kbps}k is_lossless={song.specs.is_lossless}",
        )
    # 20. lyrics_structure_valid
    if lyrics is None:
        ok_lyr = True
        lyr_detail = "no lyrics object attached"
    else:
        mono = all(
            lyrics.synced_lines[i].time_sec <= lyrics.synced_lines[i + 1].time_sec
            for i in range(max(0, len(lyrics.synced_lines) - 1))
        )
        ok_attr = True if song is None else bool(song.attribution_text.strip() and song.license_name.strip())
        ok_lyr = lyrics.status in _VALID_LYRICS_STATUS and mono and ok_attr
        lyr_detail = f"status={lyrics.status} synced_lines={len(lyrics.synced_lines)} attribution_ok={ok_attr}"
    add("lyrics_structure_valid", ok_lyr, lyr_detail)

    # 21. voiceover_and_mix_valid
    non_outro = [sc for sc in scenes if not sc.is_song_outro]
    ok_vo_build = bool(non_outro) and all(sc.voiceover_volume_pct >= 80 and bool(sc.narration.strip()) for sc in non_outro)
    ok_vo_outro = bool(outro_scenes) and all(sc.voiceover_volume_pct == 0 and sc.song_volume_pct >= 95 for sc in outro_scenes)
    add(
        "voiceover_and_mix_valid",
        ok_vo_build and ok_vo_outro and len(story.voiceover_script.strip()) >= 40,
        f"vo_build_ok={ok_vo_build} outro_vo_muted={ok_vo_outro}",
    )

    # 22. visual_style_and_storyboard_valid
    style_marker = "vector" if story.visual_style in {"spider_vector", "comic_noir"} else "anime"
    ok_style = bool(scenes) and all(style_marker in sc.anime_visual_prompt.lower() for sc in scenes)
    ok_boards = bool(scenes) and all(sc.storyboard_url.startswith("/storyboard/") and sc.storyboard_url.endswith(".svg") for sc in scenes)
    add(
        "visual_style_and_storyboard_valid",
        ok_style and ok_boards,
        f"style={story.visual_style} marker_ok={ok_style} storyboards={len(scenes)}",
    )

    passed_count = sum(1 for c in checks if c.passed)
    total = len(checks)
    return VerificationReport(
        passed=passed_count == total,
        passed_count=passed_count,
        total_checks=total,
        score_pct=round((passed_count / total) * 100.0, 1),
        checks=checks,
        attempts=attempts,
        repaired=repaired,
    )
