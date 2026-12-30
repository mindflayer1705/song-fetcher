from __future__ import annotations

import re

import httpx

from ..models import AudioVariant, TrackCandidate
from ..quality import is_lossless_format, normalize_format
from ..scoring import parse_license
from .base import MusicProvider

WIKIMEDIA_API_URL = "https://commons.wikimedia.org/w/api.php"


def _strip_html(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text or "").strip()


class WikimediaCommonsProvider(MusicProvider):
    """Searches Wikimedia Commons for Public Domain & CC audio recordings."""

    name = "wikimedia"
    requires_api_key = False
    description = "Wikimedia Commons Public Domain & CC recordings (classical, folk, historic)"

    def search(
        self,
        query: str,
        *,
        limit: int = 8,
        client: httpx.Client,
    ) -> list[TrackCandidate]:
        params = {
            "action": "query",
            "generator": "search",
            "gsrnamespace": "6",
            "gsrsearch": f"filetype:audio {query}",
            "gsrlimit": str(max(1, min(15, limit))),
            "prop": "imageinfo",
            "iiprop": "url|size|mime|extmetadata",
            "format": "json",
        }
        resp = client.get(
            WIKIMEDIA_API_URL,
            params=params,
            headers={"User-Agent": self.settings.user_agent},
            timeout=self.settings.request_timeout_sec,
        )
        resp.raise_for_status()
        payload = resp.json()
        if "error" in payload:
            # e.g., cirrussearch-too-busy-error — gracefully return empty
            return []

        pages = (payload.get("query") or {}).get("pages") or {}
        results: list[TrackCandidate] = []
        for page in pages.values():
            ii_list = page.get("imageinfo") or []
            if not ii_list:
                continue
            ii = ii_list[0]
            url = ii.get("url")
            if not url:
                continue
            mime = str(ii.get("mime") or "")
            fmt = normalize_format(url) or normalize_format(mime)
            if fmt in {"mid", "midi", ""}:
                continue

            ext = ii.get("extmetadata") or {}
            license_short = _strip_html((ext.get("LicenseShortName") or {}).get("value", ""))
            license_url = _strip_html((ext.get("LicenseUrl") or {}).get("value", ""))
            license_name, commercial, requires_attr = parse_license(license_url or license_short)
            artist = _strip_html((ext.get("Artist") or {}).get("value", "")) or "Unknown Artist"
            raw_title = str(page.get("title") or "").removeprefix("File:")
            title = re.sub(r"\.[a-z0-9]+$", "", raw_title, flags=re.IGNORECASE).replace("_", " ").strip()

            size_bytes = ii.get("size") if isinstance(ii.get("size"), int) else None
            duration_raw = ii.get("duration")
            duration_sec = float(duration_raw) if isinstance(duration_raw, (int, float)) and duration_raw > 0 else None
            bitrate_kbps = None
            if size_bytes and duration_sec and duration_sec > 1.0:
                est = int((size_bytes * 8) / duration_sec / 1000)
                if 32 <= est <= 4000:
                    bitrate_kbps = est

            results.append(
                TrackCandidate(
                    provider=self.name,
                    track_id=str(page.get("pageid") or raw_title),
                    title=title or "Untitled",
                    artist=artist[:120],
                    duration_sec=duration_sec,
                    license_name=license_name,
                    license_url=license_url,
                    commercial_allowed=commercial,
                    requires_attribution=requires_attr,
                    source_url=str(ii.get("descriptionurl") or url),
                    tags=["wikimedia", "commons"],
                    variants=[
                        AudioVariant(
                            url=url,
                            format=fmt,
                            bitrate_kbps=bitrate_kbps,
                            size_bytes=size_bytes,
                            is_lossless=is_lossless_format(fmt),
                            label=f"wikimedia:{fmt}",
                        )
                    ],
                )
            )
            if len(results) >= limit:
                break

        return results
