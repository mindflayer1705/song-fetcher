from __future__ import annotations

import httpx

from ..models import AudioVariant, TrackCandidate
from ..quality import is_lossless_format, normalize_format
from ..scoring import parse_license
from .base import MusicProvider

OPENVERSE_AUDIO_URL = "https://api.openverse.org/v1/audio/"


class OpenverseProvider(MusicProvider):
    """Searches Openverse's CC/Public Domain audio index (Jamendo, Freesound, Wikimedia)."""

    name = "openverse"
    requires_api_key = False
    description = "Creative Commons & Public Domain audio aggregator (Jamendo, Wikimedia, Freesound)"

    def search(
        self,
        query: str,
        *,
        limit: int = 8,
        client: httpx.Client,
    ) -> list[TrackCandidate]:
        params = {
            "q": query,
            "page_size": max(1, min(20, limit * 2)),
            "mature": "false",
        }
        resp = client.get(
            OPENVERSE_AUDIO_URL,
            params=params,
            headers={"User-Agent": self.settings.user_agent},
            timeout=self.settings.request_timeout_sec,
        )
        resp.raise_for_status()
        payload = resp.json()

        results: list[TrackCandidate] = []
        for item in payload.get("results", []):
            url = item.get("url")
            if not url:
                continue

            raw_fmt = str(item.get("filetype") or "").lower()
            fmt = normalize_format(raw_fmt or url)
            if not fmt:
                continue

            source = str(item.get("source") or "openverse").lower()
            duration_ms = item.get("duration")
            duration_sec = float(duration_ms) / 1000.0 if isinstance(duration_ms, (int, float)) and duration_ms > 0 else None

            bit_rate_bps = item.get("bit_rate")
            bitrate_kbps = int(round(bit_rate_bps / 1000)) if isinstance(bit_rate_bps, (int, float)) and bit_rate_bps > 0 else None
            # Jamendo mp32 is VBR high-bitrate MP3 (~192-320 kbps)
            if source == "jamendo" and raw_fmt == "mp32" and bitrate_kbps is None:
                bitrate_kbps = 224

            license_code = str(item.get("license") or "")
            license_version = str(item.get("license_version") or "").strip()
            license_url = str(item.get("license_url") or "")
            license_name, commercial, requires_attr = parse_license(license_url or license_code)
            if license_version and license_name.startswith("CC ") and license_version not in license_name:
                license_name = f"{license_name} {license_version}"

            variants = [
                AudioVariant(
                    url=url,
                    format=fmt,
                    bitrate_kbps=bitrate_kbps,
                    size_bytes=item.get("filesize") if isinstance(item.get("filesize"), int) else None,
                    is_lossless=is_lossless_format(fmt),
                    label=f"openverse:{source}:{raw_fmt or fmt}",
                )
            ]

            # Add Jamendo Ogg Vorbis alternative if this is a Jamendo track URL
            if source == "jamendo" and "format=mp32" in url:
                ogg_url = url.replace("format=mp32", "format=ogg")
                variants.append(
                    AudioVariant(
                        url=ogg_url,
                        format="ogg",
                        bitrate_kbps=192,
                        is_lossless=False,
                        label="openverse:jamendo:ogg",
                    )
                )

            tags = [str(t.get("name", "")).strip() for t in (item.get("tags") or []) if isinstance(t, dict) and t.get("name")]
            if item.get("category"):
                tags.append(str(item["category"]))
            tags.append(source)

            results.append(
                TrackCandidate(
                    provider=self.name,
                    track_id=str(item.get("id") or url),
                    title=str(item.get("title") or "Untitled").strip(),
                    artist=str(item.get("creator") or "Unknown Artist").strip(),
                    duration_sec=duration_sec,
                    license_name=license_name,
                    license_url=license_url,
                    commercial_allowed=commercial,
                    requires_attribution=requires_attr,
                    source_url=str(item.get("foreign_landing_url") or url),
                    tags=tags[:12],
                    variants=variants,
                )
            )
            if len(results) >= limit:
                break

        return results
