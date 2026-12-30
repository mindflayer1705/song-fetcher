from __future__ import annotations

import re

import httpx

from ..models import AudioVariant, TrackCandidate
from ..quality import is_lossless_format, normalize_format
from ..scoring import parse_license
from .base import MusicProvider

CCMIXTER_API_URL = "https://ccmixter.org/api/query"


def _parse_mmss(raw: str | None) -> float | None:
    if not raw:
        return None
    parts = raw.strip().split(":")
    try:
        if len(parts) == 2:
            return float(parts[0]) * 60 + float(parts[1])
        if len(parts) == 3:
            return float(parts[0]) * 3600 + float(parts[1]) * 60 + float(parts[2])
    except ValueError:
        return None
    return None


def _parse_sample_rate(raw: str | None) -> int | None:
    if not raw:
        return None
    m = re.match(r"(\d+(?:\.\d+)?)\s*k?", raw.strip().lower())
    if not m:
        return None
    val = float(m.group(1))
    return int(val * 1000) if val < 1000 else int(val)


def _parse_bitrate(raw: str | None, size_bytes: int | None, duration_sec: float | None) -> int | None:
    if raw:
        m = re.search(r"\d+", raw)
        if m:
            br = int(m.group(0))
            if 32 <= br <= 4000:
                return br
    if size_bytes and duration_sec and duration_sec > 1.0:
        est = int((size_bytes * 8) / duration_sec / 1000)
        if 32 <= est <= 4000:
            return est
    return None


class CcMixterProvider(MusicProvider):
    """Searches ccMixter for Creative Commons songs & instrumentals (MP3 + FLAC masters)."""

    name = "ccmixter"
    requires_api_key = False
    description = "ccMixter Creative Commons music & stems (often includes FLAC master for 320k transcode)"

    def search(
        self,
        query: str,
        *,
        limit: int = 8,
        client: httpx.Client,
    ) -> list[TrackCandidate]:
        params = {
            "f": "json",
            "search": query,
            "limit": str(max(1, min(20, limit))),
        }
        resp = client.get(
            CCMIXTER_API_URL,
            params=params,
            headers={"User-Agent": self.settings.user_agent},
            timeout=self.settings.request_timeout_sec,
        )
        resp.raise_for_status()
        payload = resp.json()
        if not isinstance(payload, list):
            return []

        results: list[TrackCandidate] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            files = item.get("files") or []
            if not files:
                continue

            variants: list[AudioVariant] = []
            duration_sec: float | None = None
            for f in files:
                url = f.get("download_url")
                if not url:
                    continue
                fmt_info = f.get("file_format_info") or {}
                raw_fmt = str(fmt_info.get("default-ext") or f.get("file_nicname") or f.get("file_name") or "")
                fmt = normalize_format(raw_fmt)
                if not fmt:
                    continue

                dur = _parse_mmss(fmt_info.get("ps"))
                if duration_sec is None and dur:
                    duration_sec = dur
                size_bytes = f.get("file_rawsize") if isinstance(f.get("file_rawsize"), int) else None
                bitrate_kbps = _parse_bitrate(str(fmt_info.get("br") or ""), size_bytes, dur)
                sr = _parse_sample_rate(fmt_info.get("sr"))
                ch_raw = str(fmt_info.get("ch") or "").lower()
                channels = 2 if "stereo" in ch_raw else (1 if "mono" in ch_raw else None)

                variants.append(
                    AudioVariant(
                        url=url,
                        format=fmt,
                        bitrate_kbps=bitrate_kbps,
                        sample_rate=sr,
                        channels=channels,
                        size_bytes=size_bytes,
                        is_lossless=is_lossless_format(fmt),
                        label=f"ccmixter:{f.get('file_nicname') or fmt}",
                    )
                )

            if not variants:
                continue

            license_url = str(item.get("license_url") or "")
            license_name, commercial, requires_attr = parse_license(license_url or str(item.get("license_name") or ""))

            tags_raw = str(item.get("upload_tags") or "")
            tags = [t.strip() for t in tags_raw.split(",") if t.strip()][:12]

            results.append(
                TrackCandidate(
                    provider=self.name,
                    track_id=str(item.get("upload_id") or item.get("upload_name") or len(results)),
                    title=str(item.get("upload_name") or "Untitled").strip(),
                    artist=str(item.get("user_real_name") or item.get("user_name") or "Unknown Artist").strip(),
                    duration_sec=duration_sec,
                    license_name=license_name,
                    license_url=license_url,
                    commercial_allowed=commercial,
                    requires_attribution=requires_attr,
                    source_url=str(item.get("file_page_url") or variants[0].url),
                    tags=tags,
                    variants=variants,
                )
            )
            if len(results) >= limit:
                break

        return results
