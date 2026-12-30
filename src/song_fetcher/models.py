from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(slots=True)
class AudioVariant:
    """A downloadable file variant belonging to a track candidate."""

    url: str
    format: str  # Normalized lowercase extension/format, e.g. "mp3", "ogg", "m4a", "opus", "flac", "wav"
    bitrate_kbps: int | None = None
    sample_rate: int | None = None
    channels: int | None = None
    size_bytes: int | None = None
    is_lossless: bool = False
    label: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class TrackCandidate:
    """A legally free / open-license recording discovered from a provider."""

    provider: str
    track_id: str
    title: str
    artist: str = "Unknown Artist"
    duration_sec: float | None = None
    license_name: str = ""
    license_url: str = ""
    commercial_allowed: bool = False
    requires_attribution: bool = True
    source_url: str = ""
    tags: list[str] = field(default_factory=list)
    variants: list[AudioVariant] = field(default_factory=list)
    score: float = 0.0
    score_breakdown: dict[str, float] = field(default_factory=dict)

    @property
    def canonical_id(self) -> str:
        return f"{self.provider}:{self.track_id}"

    def attribution_text(self) -> str:
        parts = [f'"{self.title}" by {self.artist}']
        if self.license_name:
            parts.append(f"({self.license_name})")
        if self.source_url:
            parts.append(f"— {self.source_url}")
        return " ".join(parts)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["canonical_id"] = self.canonical_id
        data["attribution_text"] = self.attribution_text()
        return data


@dataclass(slots=True)
class AudioSpecs:
    """Measured technical audio specifications of the delivered lossy file."""

    format: str
    codec: str
    bitrate_kbps: int | None
    sample_rate: int | None
    channels: int | None
    duration_sec: float | None
    size_bytes: int
    is_lossless: bool = False
    transcoded_from: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class SongResult:
    """Final delivered song + metadata returned to the video automation project."""

    query: str
    file_path: str
    metadata_path: str
    sha256: str
    cached: bool
    title: str
    artist: str
    provider: str
    track_id: str
    license_name: str
    license_url: str
    commercial_allowed: bool
    requires_attribution: bool
    attribution_text: str
    source_url: str
    download_url: str
    specs: AudioSpecs
    tags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "file_path": self.file_path,
            "metadata_path": self.metadata_path,
            "sha256": self.sha256,
            "cached": self.cached,
            "title": self.title,
            "artist": self.artist,
            "provider": self.provider,
            "track_id": self.track_id,
            "license_name": self.license_name,
            "license_url": self.license_url,
            "commercial_allowed": self.commercial_allowed,
            "requires_attribution": self.requires_attribution,
            "attribution_text": self.attribution_text,
            "source_url": self.source_url,
            "download_url": self.download_url,
            "specs": self.specs.to_dict(),
            "tags": self.tags,
        }
