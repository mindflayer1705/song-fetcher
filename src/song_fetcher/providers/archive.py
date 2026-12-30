from __future__ import annotations

import re
from urllib.parse import quote

import httpx

from ..models import AudioVariant, TrackCandidate
from ..quality import is_lossless_format, normalize_format
from ..scoring import parse_license
from .base import MusicProvider

ARCHIVE_SEARCH_URL = "https://archive.org/advancedsearch.php"
ARCHIVE_META_URL = "https://archive.org/metadata/{identifier}"
ARCHIVE_DOWNLOAD_URL = "https://archive.org/download/{identifier}/{filename}"

# Open/free music collections on Internet Archive with clear CC/PD licensing
_OPEN_COLLECTIONS = (
    "(collection:jamendo OR collection:freemusicarchive OR collection:netlabels OR collection:audio_music)"
)
_SUPPORTED_FORMATS = ("mp3", "m4a", "aac", "ogg", "oga", "opus", "flac", "wav", "aiff", "alac")


def _parse_duration(raw: object) -> float | None:
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        pass
    parts = text.split(":")
    try:
        if len(parts) == 2:
            return float(parts[0]) * 60 + float(parts[1])
        if len(parts) == 3:
            return float(parts[0]) * 3600 + float(parts[1]) * 60 + float(parts[2])
    except ValueError:
        return None
    return None


def _parse_int(raw: object) -> int | None:
    if raw is None:
        return None
    m = re.search(r"\d+", str(raw))
    return int(m.group(0)) if m else None


class ArchiveOrgProvider(MusicProvider):
    """Searches Internet Archive's open-license audio collections with multi-format variants."""

    name = "archive"
    requires_api_key = False
    description = "Internet Archive open-license music (Jamendo, Free Music Archive, Netlabels, PD)"

    def search(
        self,
        query: str,
        *,
        limit: int = 8,
        client: httpx.Client,
    ) -> list[TrackCandidate]:
        cleaned = re.sub(r'["\\]', " ", query).strip()
        if not cleaned:
            return []

        lucene = f'mediatype:audio AND {cleaned} AND ({_OPEN_COLLECTIONS} OR licenseurl:*creativecommons* OR licenseurl:*publicdomain*)'
        params = [
            ("q", lucene),
            ("fl[]", "identifier"),
            ("fl[]", "title"),
            ("fl[]", "creator"),
            ("fl[]", "licenseurl"),
            ("fl[]", "subject"),
            ("rows", str(max(1, min(15, limit)))),
            ("page", "1"),
            ("output", "json"),
            ("sort[]", "downloads desc"),
        ]
        resp = client.get(
            ARCHIVE_SEARCH_URL,
            params=params,
            headers={"User-Agent": self.settings.user_agent},
            timeout=self.settings.request_timeout_sec,
        )
        resp.raise_for_status()
        docs = resp.json().get("response", {}).get("docs", [])

        candidates: list[TrackCandidate] = []
        for doc in docs:
            identifier = doc.get("identifier")
            if not identifier:
                continue
            try:
                candidate = self._fetch_item(doc, client=client)
            except Exception:
                continue
            if candidate is not None:
                candidates.append(candidate)
            if len(candidates) >= limit:
                break

        return candidates

    def _fetch_item(self, doc: dict, *, client: httpx.Client) -> TrackCandidate | None:
        identifier = str(doc["identifier"])
        meta_resp = client.get(
            ARCHIVE_META_URL.format(identifier=quote(identifier)),
            headers={"User-Agent": self.settings.user_agent},
            timeout=self.settings.request_timeout_sec,
        )
        meta_resp.raise_for_status()
        data = meta_resp.json()
        meta = data.get("metadata", {}) or {}
        files = data.get("files", []) or []

        # Group files by track stem so multi-track albums still yield usable variants
        variants: list[AudioVariant] = []
        duration_sec: float | None = None
        for f in files:
            name = str(f.get("name") or "")
            raw_fmt = str(f.get("format") or "")
            fmt = normalize_format(raw_fmt) or normalize_format(name)
            if fmt not in _SUPPORTED_FORMATS:
                continue
            # Skip tiny preview/sample clips if full tracks exist
            if "sample" in name.lower() or "preview" in name.lower():
                continue

            size_bytes = _parse_int(f.get("size"))
            bitrate_kbps = _parse_int(f.get("bitrate"))
            dur = _parse_duration(f.get("length"))
            if duration_sec is None and dur and dur > 10:
                duration_sec = dur
            if bitrate_kbps is None and size_bytes and dur and dur > 1:
                est = int((size_bytes * 8) / dur / 1000)
                if 32 <= est <= 4000:
                    bitrate_kbps = est

            url = ARCHIVE_DOWNLOAD_URL.format(identifier=quote(identifier), filename=quote(name, safe="/"))
            variants.append(
                AudioVariant(
                    url=url,
                    format=fmt,
                    bitrate_kbps=bitrate_kbps,
                    size_bytes=size_bytes,
                    is_lossless=is_lossless_format(fmt),
                    label=f"archive:{raw_fmt or fmt}",
                )
            )
            if len(variants) >= 20:
                break

        if not variants:
            return None

        license_url = str(meta.get("licenseurl") or doc.get("licenseurl") or "")
        license_name, commercial, requires_attr = parse_license(license_url)
        # Skip items with no declared license unless they come from a known open collection
        if license_name == "Unknown":
            collections = meta.get("collection") or []
            if isinstance(collections, str):
                collections = [collections]
            if not any(c in {"jamendo", "freemusicarchive", "netlabels"} for c in collections):
                return None

        raw_creator = meta.get("creator") or doc.get("creator") or "Unknown Artist"
        artist = ", ".join(str(x) for x in raw_creator) if isinstance(raw_creator, list) else str(raw_creator)

        raw_title = meta.get("title") or doc.get("title") or identifier
        title = raw_title[0] if isinstance(raw_title, list) else str(raw_title)

        raw_tags = meta.get("subject") or doc.get("subject") or []
        if isinstance(raw_tags, str):
            tags = [t.strip() for t in re.split(r"[;,]", raw_tags) if t.strip()]
        else:
            tags = [str(t).strip() for t in raw_tags if str(t).strip()]

        return TrackCandidate(
            provider=self.name,
            track_id=identifier,
            title=str(title).strip(),
            artist=artist.strip(),
            duration_sec=duration_sec,
            license_name=license_name,
            license_url=license_url,
            commercial_allowed=commercial,
            requires_attribution=requires_attr,
            source_url=f"https://archive.org/details/{quote(identifier)}",
            tags=tags[:12],
            variants=variants,
        )
