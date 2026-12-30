from __future__ import annotations

import httpx

from ..models import AudioVariant, TrackCandidate
from ..scoring import parse_license
from .base import MusicProvider

FREESOUND_SEARCH_URL = "https://freesound.org/apiv2/search/text/"


class FreesoundProvider(MusicProvider):
    """Optional Freesound APIv2 provider (enabled when FREESOUND_API_KEY is set)."""

    name = "freesound"
    requires_api_key = True
    description = "Freesound APIv2 (optional — set FREESOUND_API_KEY for high-quality previews/stems)"

    def is_available(self) -> bool:
        return bool(self.settings.freesound_api_key)

    def search(
        self,
        query: str,
        *,
        limit: int = 8,
        client: httpx.Client,
    ) -> list[TrackCandidate]:
        if not self.settings.freesound_api_key:
            return []

        params = {
            "query": query,
            "page_size": str(max(1, min(20, limit))),
            "fields": "id,name,username,duration,license,url,tags,previews,bitrate,filesize",
            "token": self.settings.freesound_api_key,
        }
        resp = client.get(
            FREESOUND_SEARCH_URL,
            params=params,
            headers={"User-Agent": self.settings.user_agent},
            timeout=self.settings.request_timeout_sec,
        )
        resp.raise_for_status()
        rows = resp.json().get("results", []) or []

        results: list[TrackCandidate] = []
        for item in rows:
            previews = item.get("previews") or {}
            variants: list[AudioVariant] = []
            if previews.get("preview-hq-mp3"):
                variants.append(
                    AudioVariant(
                        url=previews["preview-hq-mp3"],
                        format="mp3",
                        bitrate_kbps=128,
                        is_lossless=False,
                        label="freesound:preview-hq-mp3",
                    )
                )
            if previews.get("preview-hq-ogg"):
                variants.append(
                    AudioVariant(
                        url=previews["preview-hq-ogg"],
                        format="ogg",
                        bitrate_kbps=160,
                        is_lossless=False,
                        label="freesound:preview-hq-ogg",
                    )
                )
            if not variants:
                continue

            license_url = str(item.get("license") or "")
            license_name, commercial, requires_attr = parse_license(license_url)
            dur = item.get("duration")
            duration_sec = float(dur) if isinstance(dur, (int, float)) and dur > 0 else None

            results.append(
                TrackCandidate(
                    provider=self.name,
                    track_id=str(item.get("id")),
                    title=str(item.get("name") or "Untitled").strip(),
                    artist=str(item.get("username") or "Unknown Artist").strip(),
                    duration_sec=duration_sec,
                    license_name=license_name,
                    license_url=license_url,
                    commercial_allowed=commercial,
                    requires_attribution=requires_attr,
                    source_url=str(item.get("url") or variants[0].url),
                    tags=[str(t) for t in (item.get("tags") or [])][:12],
                    variants=variants,
                )
            )
            if len(results) >= limit:
                break

        return results
