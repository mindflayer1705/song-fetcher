from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(_PROJECT_ROOT / ".env")
load_dotenv()

SUPPORTED_TARGET_FORMATS = ("mp3", "m4a", "opus", "ogg")


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(slots=True)
class Settings:
    """Runtime configuration loaded from environment variables or overrides."""

    output_dir: Path
    cache_dir: Path
    target_format: str = "mp3"
    max_lossy_bitrate_kbps: int = 320
    commercial_only: bool = False
    transcode_from_lossless: bool = True
    keep_lossy_format: bool = False
    request_timeout_sec: float = 15.0
    download_timeout_sec: float = 90.0
    max_download_mb: int = 120
    user_agent: str = "SongFetcher/0.1 (Free-Music AI Video Automation)"
    jamendo_client_id: str | None = None
    freesound_api_key: str | None = None
    gemini_api_key: str | None = None
    openai_api_key: str | None = None
    story_llm_base_url: str | None = None
    story_llm_model: str | None = None
    afterglow_url: str = "http://127.0.0.1:8091/v1/story"
    afterglow_api_key: str | None = None
    afterglow_auth_mode: str = "bearer"
    host: str = "127.0.0.1"
    port: int = 8765

    def __post_init__(self) -> None:
        self.output_dir = Path(self.output_dir).expanduser().resolve()
        self.cache_dir = Path(self.cache_dir).expanduser().resolve()
        fmt = self.target_format.lower().lstrip(".")
        if fmt not in SUPPORTED_TARGET_FORMATS:
            raise ValueError(
                f"Unsupported target format '{fmt}'. Must be one of: {', '.join(SUPPORTED_TARGET_FORMATS)}"
            )
        self.target_format = fmt
        self.max_lossy_bitrate_kbps = max(96, min(320, int(self.max_lossy_bitrate_kbps)))

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            output_dir=Path(os.getenv("VIDEO_PROJECT_AUDIO_DIR", "./output")),
            cache_dir=Path(os.getenv("SONG_FETCHER_CACHE_DIR", "./.cache")),
            target_format=os.getenv("SONG_FETCHER_FORMAT", "mp3"),
            max_lossy_bitrate_kbps=int(os.getenv("SONG_FETCHER_MAX_LOSSY_BITRATE", "320")),
            commercial_only=_env_bool("SONG_FETCHER_COMMERCIAL_ONLY", False),
            transcode_from_lossless=_env_bool("SONG_FETCHER_TRANSCODE_FROM_LOSSLESS", True),
            keep_lossy_format=_env_bool("SONG_FETCHER_KEEP_LOSSY_FORMAT", False),
            jamendo_client_id=os.getenv("JAMENDO_CLIENT_ID") or None,
            freesound_api_key=os.getenv("FREESOUND_API_KEY") or None,
            gemini_api_key=os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or None,
            openai_api_key=os.getenv("OPENAI_API_KEY") or None,
            story_llm_base_url=os.getenv("STORY_LLM_BASE_URL") or os.getenv("OLLAMA_BASE_URL") or None,
            story_llm_model=os.getenv("STORY_LLM_MODEL") or None,
            afterglow_url=os.getenv("AFTERGLOW_URL", "http://127.0.0.1:8091/v1/story"),
            afterglow_api_key=os.getenv("AFTERGLOW_API_KEY") or None,
            afterglow_auth_mode=os.getenv("AFTERGLOW_AUTH_MODE", "bearer"),
            host=os.getenv("SONG_FETCHER_HOST", "127.0.0.1"),
            port=int(os.getenv("SONG_FETCHER_PORT", "8765")),
        )
