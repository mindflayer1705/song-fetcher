from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

from .agent_memory import AgentMemory
from .config import Settings
from .lyrics import LyricsResult, fetch_lyrics
from .models import SongResult
from .service import SongFetcher, SongFetchError
from .story_engine import (
    CORE_EMOTIONS,
    HOOK_STYLES,
    TWIST_TYPES,
    WORLD_SETTINGS,
    StoryPlan,
    generate_story,
    normalize_emotion,
    normalize_world,
    plan_song_queries,
)
from .verifier import VerificationReport, verify_story_package


class StoryAgent:
    """Autonomous Song + Lyrics + Instagram Anime Story Agent with memory & 20-point self-verification."""

    def __init__(self, settings: Settings | None = None, fetcher: SongFetcher | None = None) -> None:
        self.settings = settings or Settings.from_env()
        self.fetcher = fetcher or SongFetcher(self.settings)
        self.memory = AgentMemory(self.settings.cache_dir)

    def get_lyrics(
        self,
        title: str,
        artist: str = "",
        *,
        duration_sec: float | None = None,
        tags: list[str] | None = None,
        query: str = "",
        fallback_emotion: str = "bittersweet",
    ) -> LyricsResult:
        return fetch_lyrics(
            title,
            artist,
            duration_sec=duration_sec,
            tags=tags,
            query=query,
            fallback_emotion=fallback_emotion,
            timeout_sec=min(12.0, self.settings.request_timeout_sec),
            user_agent=self.settings.user_agent,
        )

    def _choose_profile(
        self,
        *,
        emotion: str | None,
        world_setting: str | None,
        hook_style: str | None,
        twist_type: str | None,
        lyrics_emotion: str,
        rng: random.Random | None = None,
    ) -> tuple[str, str, str, str]:
        emo = normalize_emotion(emotion) if emotion else lyrics_emotion
        if emo not in CORE_EMOTIONS:
            emo = self.memory.choose_best_option("emotion", list(CORE_EMOTIONS), rng=rng)
        world = (
            normalize_world(world_setting)
            if world_setting
            else self.memory.choose_best_option("world_setting", list(WORLD_SETTINGS), rng=rng)
        )
        hook = (
            hook_style
            if hook_style in HOOK_STYLES
            else self.memory.choose_best_option("hook_style", list(HOOK_STYLES), rng=rng)
        )
        twist = (
            twist_type
            if twist_type in TWIST_TYPES
            else self.memory.choose_best_option("twist_type", list(TWIST_TYPES), rng=rng)
        )
        return emo, world, hook, twist

    def create_story_for_song(
        self,
        *,
        song_title: str,
        song_artist: str = "",
        song_duration_sec: float | None = None,
        song_tags: list[str] | None = None,
        song_result: SongResult | None = None,
        lyrics: LyricsResult | None = None,
        video_duration_sec: float = 60.0,
        outro_sec: float | None = None,
        emotion: str | None = None,
        world_setting: str | None = None,
        hook_style: str | None = None,
        twist_type: str | None = None,
        custom_theme: str = "",
        query: str = "",
        max_verify_attempts: int = 3,
        seed: int | None = None,
    ) -> tuple[StoryPlan, LyricsResult, VerificationReport]:
        """Generate a verified Instagram anime story for a given song and lyrics."""
        rng = random.Random(seed) if seed is not None else random.Random()
        lyr = lyrics or self.get_lyrics(
            song_title,
            song_artist,
            duration_sec=song_duration_sec,
            tags=song_tags,
            query=query,
            fallback_emotion=normalize_emotion(emotion) if emotion else "bittersweet",
        )
        emo, world, hook, twist = self._choose_profile(
            emotion=emotion,
            world_setting=world_setting,
            hook_style=hook_style,
            twist_type=twist_type,
            lyrics_emotion=lyr.detected_emotion,
            rng=rng,
        )
        avoid = self.memory.recent_fingerprints(limit=25)
        insights = self.memory.get_insights()

        story: StoryPlan | None = None
        report: VerificationReport | None = None
        attempts = 0
        for attempt in range(1, max(1, max_verify_attempts) + 1):
            attempts = attempt
            story = generate_story(
                settings=self.settings,
                song_title=song_title,
                song_artist=song_artist or "Unknown Artist",
                song_duration_sec=song_duration_sec,
                lyrics=lyr,
                video_duration_sec=video_duration_sec,
                outro_sec=outro_sec,
                emotion=emo,
                world_setting=world,
                hook_style=hook,
                twist_type=twist,
                custom_theme=custom_theme,
                audience_hint=insights.get("recommendation"),
                avoid_fingerprints=avoid,
                rng=rng,
            )
            report = verify_story_package(
                story,
                lyrics=lyr,
                song=song_result,
                target_duration_sec=video_duration_sec,
                attempts=attempt,
                repaired=attempt > 1,
            )
            if report.passed:
                break

        assert story is not None and report is not None

        song_id = f"{song_result.provider}:{song_result.track_id}" if song_result else None
        payload = {
            "story": story.to_dict(),
            "lyrics": lyr.to_dict(),
            "verification": report.to_dict(),
            "song": song_result.to_dict() if song_result else None,
        }
        self.memory.save_story(
            story_id=story.story_id,
            fingerprint=story.fingerprint,
            title=story.title,
            emotion=story.emotion,
            world_setting=story.world_setting,
            hook_style=story.hook_style,
            twist_type=story.twist_type,
            duration_sec=story.duration_sec,
            song_id=song_id,
            verification_score=report.score_pct,
            payload=payload,
        )
        return story, lyr, report

    def create_story_package(
        self,
        *,
        query: str | None = None,
        video_duration_sec: float = 60.0,
        outro_sec: float | None = None,
        emotion: str | None = None,
        world_setting: str | None = None,
        hook_style: str | None = None,
        twist_type: str | None = None,
        custom_theme: str = "",
        output_dir: str | Path | None = None,
        filename: str | None = None,
        target_format: str | None = None,
        max_lossy_bitrate_kbps: int | None = None,
        commercial_only: bool | None = None,
        providers: list[str] | None = None,
        use_cache: bool = True,
        seed: int | None = None,
    ) -> dict[str, Any]:
        """End-to-end autonomous pipeline:

        - **Song -> Story** mode (when `query` is provided): fetches the best max-lossy song,
          retrieves lyrics, builds a timed emotional Instagram anime story, verifies (20 checks),
          and writes `<stem>.story.json` next to the downloaded audio file.
        - **Emotion/Story -> Song -> Story** mode (when `query` is omitted): uses learned
          audience preferences + requested `emotion`/`world`/`theme` to choose ideal song search
          queries, downloads the best matching free recording, fetches lyrics, and delivers the
          complete verified package.
        """
        rng = random.Random(seed) if seed is not None else random.Random()

        if query and query.strip():
            candidate_queries = [query.strip()]
            mode = "song_to_story"
        else:
            mode = "story_to_song"
            chosen_emo = (
                normalize_emotion(emotion)
                if emotion
                else self.memory.choose_best_option("emotion", list(CORE_EMOTIONS), rng=rng)
            )
            chosen_world = (
                normalize_world(world_setting)
                if world_setting
                else self.memory.choose_best_option("world_setting", list(WORLD_SETTINGS), rng=rng)
            )
            emotion = chosen_emo
            world_setting = chosen_world
            candidate_queries = plan_song_queries(chosen_emo, chosen_world, theme=custom_theme)

        song_result: SongResult | None = None
        last_err: Exception | None = None
        used_query = candidate_queries[0]
        # Prefer tracks long enough to cover the video duration (if available)
        min_dur = max(12.0, video_duration_sec * 0.65)
        for q in candidate_queries:
            try:
                song_result = self.fetcher.fetch(
                    q,
                    output_dir=output_dir,
                    filename=filename,
                    target_format=target_format,
                    max_lossy_bitrate_kbps=max_lossy_bitrate_kbps,
                    commercial_only=commercial_only,
                    min_duration_sec=min_dur,
                    providers=providers,
                    use_cache=use_cache,
                )
                used_query = q
                break
            except SongFetchError as exc:
                last_err = exc
                continue

        # Fallback without min_duration constraint if strict duration matched nothing
        if song_result is None:
            for q in candidate_queries:
                try:
                    song_result = self.fetcher.fetch(
                        q,
                        output_dir=output_dir,
                        filename=filename,
                        target_format=target_format,
                        max_lossy_bitrate_kbps=max_lossy_bitrate_kbps,
                        commercial_only=commercial_only,
                        providers=providers,
                        use_cache=use_cache,
                    )
                    used_query = q
                    break
                except SongFetchError as exc:
                    last_err = exc
                    continue

        if song_result is None:
            raise SongFetchError(f"Could not fetch a matching song for queries {candidate_queries}: {last_err}")

        story, lyrics, report = self.create_story_for_song(
            song_title=song_result.title,
            song_artist=song_result.artist,
            song_duration_sec=song_result.specs.duration_sec,
            song_tags=song_result.tags,
            song_result=song_result,
            video_duration_sec=video_duration_sec,
            outro_sec=outro_sec,
            emotion=emotion,
            world_setting=world_setting,
            hook_style=hook_style,
            twist_type=twist_type,
            custom_theme=custom_theme,
            query=used_query,
            seed=seed,
        )

        # Write full story package sidecar next to the delivered audio file
        audio_path = Path(song_result.file_path)
        story_path = audio_path.with_suffix(".story.json")
        package = {
            "mode": mode,
            "query_used": used_query,
            "story_file_path": str(story_path),
            "song": song_result.to_dict(),
            "lyrics": lyrics.to_dict(),
            "story": story.to_dict(),
            "verification": report.to_dict(),
            "audience_insights": self.memory.get_insights(),
        }
        story_path.write_text(json.dumps(package, indent=2, ensure_ascii=False), encoding="utf-8")
        return package

    def record_feedback(self, **kwargs: Any) -> dict[str, Any]:
        return self.memory.record_feedback(**kwargs)

    def get_insights(self) -> dict[str, Any]:
        return self.memory.get_insights()

    def list_stories(self, limit: int = 25) -> list[dict[str, Any]]:
        return self.memory.list_stories(limit=limit)
