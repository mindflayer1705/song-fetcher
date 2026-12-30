from __future__ import annotations

import httpx

from ..models import AudioVariant, TrackCandidate
from ..scoring import parse_license
from .base import MusicProvider

JAMENDO_TRACKS_URL = "https://api.jamendo.com/v3.0/tracks/"


class JamendoProvider(MusicProvider):
    """Optional Jamendo API v3 provider (enabled when JAMENDO_CLIENT_ID is set)."""

    name = "jamendo"
    requires_api_key = True
    description = "Jamendo API v3 (optional — set JAMENDO_CLIENT_ID for full catalog + mood tags)"

    def is_available(self) -> bool:
        return bool(self.settings.jamendo_client_id)

    def search(
        self,
        query: str,
        *,
        limit: int = 8,
        client: httpx.Client,
    ) -> list[TrackCandidate]:
        if not self.settings.jamendo_client_id:
            return []

        params = {
            "client_id": self.settings.jamendo_client_id,
            "format": "json",
            "limit": str(max(1, min(20, limit))),
            "search": query,
            "audioformat": "mp32",
            "audiodlformat": "flac",
            "include": "licenses+musicinfo",
            "order": "relevance",
        }
        resp = client.get(
            JAMENDO_TRACKS_URL,
            params=params,
            headers={"User-Agent": self.settings.user_agent},
            timeout=self.settings.request_timeout_sec,
        )
        resp.raise_for_status()
        rows = resp.json().get("results", []) or []

        results: list[TrackCandidate] = []
        for item in rows:
            audio_url = item.get("audio")
            dl_url = item.get("audiodownload")
            variants: list[AudioVariant] = []
            if audio_url:
                variants.append(
                    AudioVariant(
                        url=audio_url,
                        format="mp3",
                        bitrate_kbps=224,
                        is_lossless=False,
                        label="jamendo:mp32",
                    )
                )
            if dl_url and item.get("audiodownload_allowed", True):
                # Jamendo FLAC download enables single-gen transcode to 320k MP3 / 256k AAC
                variants.append(
                    AudioVariant(
                        url=dl_url,
                        format="flac",
                        is_lossless=True,
                        label="jamendo:flac-master",
                    )
                )
            if not variants:
                continue

            license_url = str(item.get("license_ccurl") or "")
            license_name, commercial, requires_attr = parse_license(license_url)
            dur = item.get("duration")
            duration_sec = float(dur) if isinstance(dur, (int, float)) and dur > 0 else None

            musicinfo = item.get("musicinfo") or {}
            tags_dict = musicinfo.get("tags") or {}
            tags: list[str] = []
            for key in ("genres", "instruments", "vartags"):
                vals = tags_dict.get(key) or []
                if isinstance(vals, list):
                    tags.extend(str(v) for v in vals if v)

            results.append(
                TrackCandidate(
                    provider=self.name,
                    track_id=str(item.get("id")),
                    title=str(item.get("name") or "Untitled").strip(),
                    artist=str(item.get("artist_name") or "Unknown Artist").strip(),
                    duration_sec=duration_sec,
                    license_name=license_name,
                    license_url=license_url,
                    commercial_allowed=commercial,
                    requires_attribution=requires_attr,
                    source_url=str(item.get("shareurl") or audio_url or dl_url),
                    tags=tags[:12],
                    variants=variants,
                )
            )
            if len(results) >= limit:
                break

        return results
