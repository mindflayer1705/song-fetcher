from __future__ import annotations

import hashlib
import json
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

import httpx

from .config import Settings
from .models import AudioSpecs, AudioVariant, TrackCandidate
from .quality import (
    LOSSY_FORMATS,
    REJECTED_FINAL_FORMATS,
    inspect_audio_file,
    is_lossless_format,
    normalize_format,
    transcode_to_max_lossy,
)

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def slugify(text: str, max_len: int = 64) -> str:
    slug = _SLUG_RE.sub("_", (text or "").lower()).strip("_")
    return (slug[:max_len].strip("_")) or "track"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _detect_html_payload(path: Path) -> bool:
    try:
        head = path.read_bytes()[:256].lstrip().lower()
    except OSError:
        return False
    return head.startswith((b"<!doctype html", b"<html", b"<head", b"<body", b'{"error"'))


def _download_stream(
    url: str,
    dst: Path,
    *,
    settings: Settings,
    client: httpx.Client,
) -> None:
    max_bytes = settings.max_download_mb * 1024 * 1024
    part = dst.with_suffix(dst.suffix + ".part")
    total = 0

    try:
        with client.stream(
            "GET",
            url,
            headers={"User-Agent": settings.user_agent},
            timeout=settings.download_timeout_sec,
            follow_redirects=True,
        ) as resp:
            resp.raise_for_status()
            ctype = (resp.headers.get("content-type") or "").lower()
            if "text/html" in ctype or "application/json" in ctype:
                raise RuntimeError(f"Expected audio stream but got content-type '{ctype}'")

            with part.open("wb") as out:
                for chunk in resp.iter_bytes(chunk_size=65536):
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > max_bytes:
                        raise RuntimeError(f"Download exceeded max_download_mb ({settings.max_download_mb} MB)")
                    out.write(chunk)

        if total < 1024:
            raise RuntimeError(f"Downloaded file too small ({total} bytes)")
        if _detect_html_payload(part):
            raise RuntimeError("Downloaded payload looks like HTML/error text instead of audio")
        part.replace(dst)
    except Exception:
        part.unlink(missing_ok=True)
        raise


def download_and_prepare_lossy(
    candidate: TrackCandidate,
    variant: AudioVariant,
    cache_files_dir: Path,
    *,
    settings: Settings,
    client: httpx.Client,
) -> tuple[Path, AudioSpecs, str]:
    """Download a variant into a temp folder, guarantee MAX LOSSY output, and store in cache.

    If `variant` is lossless (FLAC/WAV/AIFF/ALAC), it is downloaded ONLY into a temporary
    directory, transcoded once to maximum lossy quality, and deleted immediately.
    Returns `(cached_lossy_path, specs, sha256)`.
    """
    cache_files_dir.mkdir(parents=True, exist_ok=True)
    src_fmt = normalize_format(variant.format)
    target_fmt = normalize_format(settings.target_format)
    source_is_lossless = variant.is_lossless or is_lossless_format(src_fmt)

    with tempfile.TemporaryDirectory(prefix="song_fetcher_") as tmp_str:
        tmp_dir = Path(tmp_str)
        raw_path = tmp_dir / f"source.{src_fmt or 'bin'}"
        _download_stream(variant.url, raw_path, settings=settings, client=client)

        transcoded_from: str | None = None
        needs_transcode = source_is_lossless or (
            not settings.keep_lossy_format and src_fmt != target_fmt
        )

        if needs_transcode:
            final_fmt = target_fmt
            processed_path = tmp_dir / f"final.{final_fmt}"
            transcode_to_max_lossy(
                raw_path,
                processed_path,
                target_format=final_fmt,
                bitrate_kbps=settings.max_lossy_bitrate_kbps,
                title=candidate.title,
                artist=candidate.artist,
                comment=candidate.attribution_text(),
            )
            transcoded_from = src_fmt
        else:
            if src_fmt not in LOSSY_FORMATS:
                raise RuntimeError(f"Refusing non-lossy output format: {src_fmt}")
            final_fmt = src_fmt
            processed_path = raw_path

        if final_fmt in REJECTED_FINAL_FORMATS:
            raise RuntimeError(f"Final format '{final_fmt}' is lossless/rejected; refusing to deliver.")

        digest = sha256_file(processed_path)
        cached_path = cache_files_dir / f"{digest[:16]}.{final_fmt}"
        if not cached_path.exists():
            shutil.copy2(processed_path, cached_path)

        specs = inspect_audio_file(cached_path, transcoded_from=transcoded_from)
        if specs.is_lossless:
            cached_path.unlink(missing_ok=True)
            raise RuntimeError("Output verification failed: resulting file is lossless.")

    return cached_path, specs, digest


def deliver_to_output(
    cached_path: Path,
    output_dir: Path,
    *,
    candidate_title: str,
    candidate_artist: str,
    preferred_filename: str | None = None,
    metadata: dict[str, Any],
) -> tuple[Path, Path]:
    """Copy a cached lossy song and write its JSON attribution/specs sidecar to `output_dir`."""
    output_dir.mkdir(parents=True, exist_ok=True)
    ext = cached_path.suffix.lstrip(".").lower()

    if preferred_filename:
        base = slugify(Path(preferred_filename).stem, max_len=96)
    else:
        artist_slug = slugify(candidate_artist, max_len=30)
        title_slug = slugify(candidate_title, max_len=50)
        base = f"{artist_slug}-{title_slug}" if artist_slug != "unknown_artist" else title_slug

    dst_audio = output_dir / f"{base}.{ext}"
    if dst_audio.exists() and preferred_filename is None:
        # Reuse if identical content, otherwise suffix with short hash
        if sha256_file(dst_audio) != metadata.get("sha256"):
            short_hash = str(metadata.get("sha256") or "")[:8]
            dst_audio = output_dir / f"{base}_{short_hash}.{ext}"

    if not dst_audio.exists() or dst_audio.stat().st_size != cached_path.stat().st_size or preferred_filename:
        shutil.copy2(cached_path, dst_audio)

    dst_meta = dst_audio.with_suffix(".json")
    meta_out = dict(metadata)
    meta_out["file_path"] = str(dst_audio)
    meta_out["metadata_path"] = str(dst_meta)
    dst_meta.write_text(json.dumps(meta_out, indent=2, ensure_ascii=False), encoding="utf-8")

    return dst_audio, dst_meta
