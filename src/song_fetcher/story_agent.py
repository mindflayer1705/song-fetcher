from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

from .agent_memory import AgentMemory
from .config import Settings
from .downloader import sha256_file, slugify
from .famous_songs import find_legal_soundalike_queries, parse_song_input, resolve_famous_song, search_famous_songs
from .lyrics import LyricsResult, fetch_lyrics
from .models import SongResult
from .quality import inspect_audio_file, is_lossless_format, normalize_format, transcode_to_max_lossy
from .service import SongFetcher, SongFetchError
from .storyboard import render_scene_svg
from .story_engine import (
    CORE_EMOTIONS,
    HOOK_STYLES,
    TWIST_TYPES,
    WORLD_SETTINGS,
    StoryPlan,
    generate_story,
    normalize_emotion,
    normalize_visual_style,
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
        visual_style: str = "spider_vector",
        song_genre: str = "",
        is_famous_song: bool = False,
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
                visual_style=visual_style,
                song_genre=song_genre,
                is_famous_song=is_famous_song,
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

    def create_famous_song_story(
        self,
        song_input: str,
        *,
        artist: str = "",
        video_duration_sec: float = 60.0,
        outro_sec: float | None = None,
        emotion: str | None = None,
        world_setting: str | None = None,
        hook_style: str | None = None,
        twist_type: str | None = None,
        visual_style: str = "spider_vector",
        custom_theme: str = "",
        seed: int | None = None,
    ) -> dict[str, Any]:
        """Resolve ANY famous song (e.g. 'K. by Cigarettes After Sex'), fetch its real lyrics,
        and build a verified song-aware Spider-Verse vector story with voiceover + 15-20s full-volume outro.

        NOTE: Does NOT rip copyrighted full audio. Returns official metadata, album art,
        the legal 30s official preview URL (if available), legal sound-alike free-music queries,
        and supports BYOA (uploading your own licensed MP3/M4A copy via /upload-audio).
        """
        parsed_title, parsed_artist = parse_song_input(song_input, artist_hint=artist)
        matches, nlp = search_famous_songs(
            song_input,
            artist=artist,
            limit=5,
            timeout_sec=min(12.0, self.settings.request_timeout_sec),
            user_agent=self.settings.user_agent,
        )
        info = matches[0][0] if matches else None
        match_score = matches[0][1] if matches else 0.0
        match_reason = matches[0][2] if matches else "no catalog match"
        title = info.title if info else (nlp.title_hint or parsed_title)
        art_name = info.artist if info else (nlp.artist_hint or parsed_artist)
        dur_sec = info.duration_sec if info else None
        genre = info.genre if info else ""
        # Respect emotion detected in natural-language prompt (e.g. "sad story with k by cas")
        effective_emotion = emotion or nlp.detected_emotion

        tags = [g for g in (genre, info.album if info else "") if g]
        lyrics = self.get_lyrics(
            title,
            art_name,
            duration_sec=dur_sec,
            tags=tags,
            query=f"{title} {art_name}".strip(),
            fallback_emotion=normalize_emotion(effective_emotion) if effective_emotion else "bittersweet",
        )
        vstyle = normalize_visual_style(visual_style)
        story, lyr, report = self.create_story_for_song(
            song_title=title,
            song_artist=art_name,
            song_duration_sec=dur_sec,
            song_tags=tags,
            lyrics=lyrics,
            video_duration_sec=video_duration_sec,
            outro_sec=outro_sec,
            emotion=effective_emotion,
            world_setting=world_setting,
            hook_style=hook_style,
            twist_type=twist_type,
            visual_style=vstyle,
            song_genre=genre,
            is_famous_song=True,
            custom_theme=custom_theme,
            seed=seed,
        )
        soundalikes = (
            find_legal_soundalike_queries(info, story.emotion)
            if info
            else plan_song_queries(story.emotion, story.world_setting)
        )
        package = {
            "mode": "famous_song_to_story",
            "audio_status": "official_preview_30s_and_byoa",
            "nlp": {
                **nlp.to_dict(),
                "match_score": match_score,
                "match_reason": match_reason,
                "alternate_matches": [
                    {"title": m[0].title, "artist": m[0].artist, "score": m[1], "reason": m[2]}
                    for m in matches[1:4]
                ],
            },
            "famous_song": info.to_dict() if info else {
                "title": title,
                "artist": art_name,
                "album": "",
                "genre": "",
                "release_year": "",
                "duration_sec": None,
                "artwork_url": "",
                "preview_url": "",
                "official_url": "",
                "source": "parsed_only",
                "is_copyrighted_commercial": True,
                "audio_note": (
                    "Catalog lookup missed, so story was built from your song/artist input + lyrics lookup. "
                    "Upload your own licensed MP3/M4A copy or attach the track inside Instagram Reels."
                ),
            },
            "legal_soundalike_queries": soundalikes,
            "lyrics": lyr.to_dict(),
            "story": story.to_dict(),
            "verification": report.to_dict(),
            "storyboard_frames": [sc.storyboard_url for sc in story.scenes],
            "audience_insights": self.memory.get_insights(),
        }
        # Persist full package including famous_song metadata
        self.memory.save_story(
            story_id=story.story_id,
            fingerprint=story.fingerprint,
            title=story.title,
            emotion=story.emotion,
            world_setting=story.world_setting,
            hook_style=story.hook_style,
            twist_type=story.twist_type,
            duration_sec=story.duration_sec,
            song_id=f"famous:{art_name}:{title}",
            verification_score=report.score_pct,
            payload=package,
        )
        return package

    def render_storyboard_svg(self, story_id: str, scene_index: int) -> str:
        payload = self.memory.get_story_payload(story_id)
        if not payload:
            raise KeyError(f"Unknown story_id: {story_id}")
        story = payload.get("story") or {}
        scenes = story.get("scenes") or []
        match = next((s for s in scenes if int(s.get("scene_index", -1)) == int(scene_index)), None)
        if not match:
            raise KeyError(f"Scene {scene_index} not found in story {story_id}")
        return render_scene_svg(
            scene=match,
            story_title=str(story.get("title") or "Story Preview"),
            emotion=str(story.get("emotion") or "bittersweet"),
            visual_style=str(story.get("visual_style") or "spider_vector"),
        )

    def process_uploaded_audio(
        self,
        raw_bytes: bytes,
        original_filename: str,
        *,
        target_format: str | None = None,
        max_bitrate_kbps: int | None = None,
        story_id: str | None = None,
    ) -> dict[str, Any]:
        """Accept a user's own licensed audio file (BYOA), ensure max-lossy output (never FLAC/WAV),
        save into `output_dir`, and return measured specs + preview URL.
        """
        import shutil
        import tempfile

        if not raw_bytes or len(raw_bytes) < 1024:
            raise ValueError("Uploaded audio file is empty or too small.")
        max_bytes = self.settings.max_download_mb * 1024 * 1024
        if len(raw_bytes) > max_bytes:
            raise ValueError(f"Uploaded file exceeds max size ({self.settings.max_download_mb} MB).")

        src_ext = normalize_format(original_filename)
        if src_ext == "ldac":
            raise ValueError("LDAC format is not supported.")
        out_fmt = normalize_format(target_format or self.settings.target_format)
        if out_fmt not in {"mp3", "m4a", "opus", "ogg"}:
            out_fmt = "mp3"
        br = max(96, min(320, int(max_bitrate_kbps or self.settings.max_lossy_bitrate_kbps)))

        self.settings.output_dir.mkdir(parents=True, exist_ok=True)
        stem = slugify(Path(original_filename).stem, max_len=56)
        with tempfile.TemporaryDirectory(prefix="byoa_") as tmp_str:
            tmp_dir = Path(tmp_str)
            src_path = tmp_dir / f"upload.{src_ext or 'bin'}"
            src_path.write_bytes(raw_bytes)
            transcoded_from: str | None = None
            if is_lossless_format(src_ext) or src_ext != out_fmt:
                dst_tmp = tmp_dir / f"out.{out_fmt}"
                transcode_to_max_lossy(src_path, dst_tmp, target_format=out_fmt, bitrate_kbps=br)
                transcoded_from = src_ext
                final_tmp = dst_tmp
            else:
                final_tmp = src_path

            dst_name = f"byoa_{stem}.{out_fmt}" if not story_id else f"{slugify(story_id, 24)}_{stem}.{out_fmt}"
            dst_path = self.settings.output_dir / dst_name
            shutil.copy2(final_tmp, dst_path)

        specs = inspect_audio_file(dst_path, transcoded_from=transcoded_from)
        if specs.is_lossless:
            dst_path.unlink(missing_ok=True)
            raise ValueError("Failed to convert uploaded audio to a lossy format.")
        return {
            "audio_status": "uploaded_byoa",
            "file_path": str(dst_path),
            "filename": dst_path.name,
            "download_endpoint": f"/files/{dst_path.name}",
            "sha256": sha256_file(dst_path),
            "specs": specs.to_dict(),
        }

    def record_feedback(self, **kwargs: Any) -> dict[str, Any]:
        return self.memory.record_feedback(**kwargs)

    def get_insights(self) -> dict[str, Any]:
        return self.memory.get_insights()

    def list_stories(self, limit: int = 25) -> list[dict[str, Any]]:
        return self.memory.list_stories(limit=limit)
