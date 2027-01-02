from __future__ import annotations

import threading
import time
from dataclasses import asdict, dataclass
from typing import Any
from urllib.parse import urlparse

import httpx

from .config import Settings
from .story_agent import StoryAgent

DEFAULT_AFTERGLOW_URL = "http://127.0.0.1:8091/v1/story"
VALID_AUTH_MODES = ("bearer", "x-api-key", "both")


def _mask_key(key: str | None) -> str:
    if not key:
        return ""
    if len(key) <= 6:
        return "●" * len(key)
    return "●" * 10 + key[-4:]


def _validate_url(url: str) -> str:
    cleaned = (url or "").strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Afterglow URL must be a valid http:// or https:// address.")
    return cleaned


def build_auth_headers(api_key: str | None, auth_mode: str = "bearer") -> dict[str, str]:
    headers: dict[str, str] = {
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if not api_key:
        return headers
    mode = auth_mode if auth_mode in VALID_AUTH_MODES else "bearer"
    if mode in {"bearer", "both"}:
        headers["Authorization"] = f"Bearer {api_key}"
    if mode in {"x-api-key", "both"}:
        headers["X-API-Key"] = api_key
    return headers


def format_story_for_afterglow(package: dict[str, Any]) -> dict[str, Any]:
    """Normalize a Song Fetcher story package into a clean payload for Afterglow's /v1/story."""
    story = package.get("story") or {}
    lyrics = package.get("lyrics") or {}
    famous = package.get("famous_song") or {}
    song = package.get("song") or {}
    sync = story.get("song_sync_plan") or {}
    ver = package.get("verification") or {}

    return {
        "writer": "song-fetcher",
        "story_id": story.get("story_id"),
        "title": story.get("title"),
        "logline": story.get("logline"),
        "emotion": story.get("emotion"),
        "world_setting": story.get("world_setting"),
        "visual_style": story.get("visual_style", "spider_vector"),
        "duration_sec": story.get("duration_sec"),
        "hook_line": story.get("hook_line"),
        "visual_hook": story.get("visual_hook"),
        "plot_twist": story.get("plot_twist"),
        "voiceover_script": story.get("voiceover_script"),
        "characters": story.get("characters") or [],
        "scenes": story.get("scenes") or [],
        "storyboard_frames": package.get("storyboard_frames") or [
            sc.get("storyboard_url") for sc in (story.get("scenes") or []) if sc.get("storyboard_url")
        ],
        "song_notes": {
            "title": famous.get("title") or song.get("title") or sync.get("song_title"),
            "artist": famous.get("artist") or song.get("artist") or sync.get("song_artist"),
            "genre": famous.get("genre") or "",
            "duration_sec": sync.get("song_duration_sec"),
            "song_start_offset_sec": sync.get("song_start_offset_sec", 0.0),
            "outro_start_sec": sync.get("outro_start_sec"),
            "outro_end_sec": sync.get("outro_end_sec"),
            "outro_duration_sec": sync.get("outro_duration_sec"),
            "sync_strategy": sync.get("sync_strategy"),
            "intro_volume_pct": sync.get("intro_volume_pct", 22),
            "build_volume_pct": sync.get("build_volume_pct", 34),
            "outro_volume_pct": sync.get("outro_volume_pct", 100),
            "ending_lyrics": sync.get("ending_lyrics") or [],
            "official_preview_url": famous.get("preview_url") or "",
            "official_url": famous.get("official_url") or "",
            "free_audio_path": song.get("file_path") or "",
            "lyrics_status": lyrics.get("status", "not_found"),
            "lyrics_themes": lyrics.get("themes") or [],
            "synced_lines_count": len(lyrics.get("synced_lines") or []),
            "plain_lyrics": lyrics.get("plain_lyrics") or "",
        },
        "instagram_packaging": story.get("instagram_packaging") or {},
        "verification": {
            "passed": ver.get("passed"),
            "passed_count": ver.get("passed_count"),
            "total_checks": ver.get("total_checks"),
            "score_pct": ver.get("score_pct"),
        },
    }


def write_story_for_afterglow(
    job_request: dict[str, Any],
    *,
    story_agent: StoryAgent | None = None,
) -> dict[str, Any]:
    """Drop-in writer function for Afterglow's `project_client.py`.

    Accepts a flexible dict containing any of:
      - `song` / `query` / `song_title` / `title`
      - `artist` / `song_artist`
      - `emotion` / `mood`
      - `world_setting` / `world`
      - `visual_style` / `style` (defaults to `"spider_vector"`)
      - `duration_sec` / `duration` (defaults to `60.0`)
      - `outro_sec` (defaults to `18.0` for >=45s videos)
      - `theme` / `custom_theme` / `idea`
    """
    agent = story_agent or StoryAgent()
    song_in = str(
        job_request.get("song")
        or job_request.get("query")
        or job_request.get("song_title")
        or job_request.get("prompt")
        or ""
    ).strip()
    artist = str(job_request.get("artist") or job_request.get("song_artist") or "").strip()
    duration = float(job_request.get("duration_sec") or job_request.get("duration") or 60.0)
    outro = job_request.get("outro_sec")
    outro_f = float(outro) if outro is not None else None
    emotion = job_request.get("emotion") or job_request.get("mood") or None
    world = job_request.get("world_setting") or job_request.get("world") or "everyday"
    style = str(job_request.get("visual_style") or job_request.get("style") or "spider_vector")
    theme = str(job_request.get("custom_theme") or job_request.get("theme") or job_request.get("idea") or "")

    if song_in:
        pkg = agent.create_famous_song_story(
            song_in,
            artist=artist,
            video_duration_sec=duration,
            outro_sec=outro_f,
            emotion=emotion,
            world_setting=world,
            visual_style=style,
            custom_theme=theme,
        )
    else:
        story, lyr, report = agent.create_story_for_song(
            song_title=str(job_request.get("title") or "Untitled Story"),
            song_artist=artist,
            video_duration_sec=duration,
            outro_sec=outro_f,
            emotion=emotion,
            world_setting=world,
            visual_style=style,
            custom_theme=theme,
        )
        pkg = {
            "story": story.to_dict(),
            "lyrics": lyr.to_dict(),
            "verification": report.to_dict(),
            "storyboard_frames": [sc.storyboard_url for sc in story.scenes],
        }
    return format_story_for_afterglow(pkg)


@dataclass(slots=True)
class AfterglowState:
    url: str = DEFAULT_AFTERGLOW_URL
    auth_mode: str = "bearer"
    connected: bool = False
    last_status_code: int | None = None
    last_checked_at: float | None = None
    last_message: str = "Waiting to connect"
    has_api_key: bool = False
    masked_key: str = ""
    bridge_running: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class AfterglowConnector:
    """Manages local authenticated check-ins & story handoff with Afterglow (default :8091/v1/story)."""

    def __init__(self, settings: Settings, story_agent: StoryAgent) -> None:
        self.settings = settings
        self.story_agent = story_agent
        self._lock = threading.Lock()
        self._url = _validate_url(settings.afterglow_url or DEFAULT_AFTERGLOW_URL)
        self._api_key = settings.afterglow_api_key or ""
        self._auth_mode = settings.afterglow_auth_mode if settings.afterglow_auth_mode in VALID_AUTH_MODES else "bearer"
        self._state = AfterglowState(
            url=self._url,
            auth_mode=self._auth_mode,
            has_api_key=bool(self._api_key),
            masked_key=_mask_key(self._api_key),
        )
        self._stop_evt = threading.Event()
        self._worker: threading.Thread | None = None

    def status(self) -> dict[str, Any]:
        with self._lock:
            self._state.url = self._url
            self._state.auth_mode = self._auth_mode
            self._state.has_api_key = bool(self._api_key)
            self._state.masked_key = _mask_key(self._api_key)
            self._state.bridge_running = self._worker is not None and self._worker.is_alive()
            return self._state.to_dict()

    def configure(
        self,
        *,
        url: str | None = None,
        api_key: str | None = None,
        auth_mode: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            if url is not None and url.strip():
                self._url = _validate_url(url)
            if api_key is not None:
                self._api_key = api_key.strip()
            if auth_mode is not None:
                mode = auth_mode.strip().lower()
                if mode not in VALID_AUTH_MODES:
                    raise ValueError(f"auth_mode must be one of: {', '.join(VALID_AUTH_MODES)}")
                self._auth_mode = mode
        return self.status()

    def disconnect(self) -> dict[str, Any]:
        self.stop_bridge()
        with self._lock:
            self._api_key = ""
            self._state.connected = False
            self._state.last_status_code = None
            self._state.last_message = "Disconnected — local key cleared"
        return self.status()

    def checkin(self, *, timeout_sec: float = 8.0) -> dict[str, Any]:
        """Ping Afterglow /v1/story so its badge turns green when our writer checks in."""
        with self._lock:
            url = self._url
            key = self._api_key
            mode = self._auth_mode

        headers = build_auth_headers(key, mode)
        now = time.time()
        try:
            with httpx.Client(follow_redirects=True, timeout=timeout_sec) as client:
                resp = client.get(url, headers=headers)
                code = resp.status_code
                # If endpoint is POST-only (405 Method Not Allowed), send a minimal check-in ping
                if code == 405:
                    resp = client.post(
                        url,
                        headers=headers,
                        json={"event": "checkin", "writer": "song-fetcher", "status": "ready"},
                    )
                    code = resp.status_code
                body_preview = resp.text[:240]
                ok = 200 <= code < 300
                msg = (
                    f"Connected! Afterglow responded HTTP {code}."
                    if ok
                    else f"Reached Afterglow but got HTTP {code} (check API key/header mode)."
                )
                with self._lock:
                    self._state.connected = ok
                    self._state.last_status_code = code
                    self._state.last_checked_at = now
                    self._state.last_message = msg
                return {
                    "ok": ok,
                    "status_code": code,
                    "message": msg,
                    "response_preview": body_preview,
                    "state": self.status(),
                }
        except Exception as exc:
            msg = f"Could not reach {url}: {exc}"
            with self._lock:
                self._state.connected = False
                self._state.last_status_code = None
                self._state.last_checked_at = now
                self._state.last_message = msg
            return {
                "ok": False,
                "status_code": None,
                "message": msg,
                "response_preview": "",
                "state": self.status(),
            }

    def send_story(self, package: dict[str, Any], *, timeout_sec: float = 15.0) -> dict[str, Any]:
        """POST a formatted story + storyboard + song notes payload to Afterglow."""
        with self._lock:
            url = self._url
            key = self._api_key
            mode = self._auth_mode

        payload = format_story_for_afterglow(package)
        headers = build_auth_headers(key, mode)
        with httpx.Client(follow_redirects=True, timeout=timeout_sec) as client:
            resp = client.post(url, headers=headers, json=payload)
            ok = 200 <= resp.status_code < 300
            with self._lock:
                self._state.connected = ok
                self._state.last_status_code = resp.status_code
                self._state.last_checked_at = time.time()
                self._state.last_message = (
                    f"Sent story '{payload.get('title')}' -> HTTP {resp.status_code}"
                    if ok
                    else f"Send failed with HTTP {resp.status_code}"
                )
            return {
                "ok": ok,
                "status_code": resp.status_code,
                "story_id": payload.get("story_id"),
                "response_preview": resp.text[:400],
                "state": self.status(),
            }

    def _poll_loop(self, interval_sec: float) -> None:
        while not self._stop_evt.is_set():
            res = self.checkin(timeout_sec=6.0)
            # If Afterglow returned a pending job containing a song/query, fulfill and send it back!
            if res.get("ok") and res.get("response_preview"):
                try:
                    import json

                    data = json.loads(res["response_preview"])
                    if isinstance(data, dict) and any(k in data for k in ("song", "query", "song_title")):
                        pkg_out = write_story_for_afterglow(data, story_agent=self.story_agent)
                        with self._lock:
                            url, key, mode = self._url, self._api_key, self._auth_mode
                        with httpx.Client(timeout=15.0) as client:
                            client.post(url, headers=build_auth_headers(key, mode), json=pkg_out)
                except Exception:
                    pass
            self._stop_evt.wait(max(2.0, float(interval_sec)))

    def start_bridge(self, *, interval_sec: float = 10.0) -> dict[str, Any]:
        with self._lock:
            if self._worker is not None and self._worker.is_alive():
                return self.status()
            self._stop_evt.clear()
            self._worker = threading.Thread(target=self._poll_loop, args=(interval_sec,), daemon=True)
            self._worker.start()
        return self.status()

    def stop_bridge(self) -> dict[str, Any]:
        self._stop_evt.set()
        with self._lock:
            worker = self._worker
            self._worker = None
        if worker is not None and worker.is_alive():
            worker.join(timeout=1.5)
        return self.status()
