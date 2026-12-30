from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import httpx

from .cache import SongCache
from .config import Settings
from .downloader import deliver_to_output, download_and_prepare_lossy
from .models import AudioSpecs, SongResult, TrackCandidate
from .providers import build_providers, list_provider_info, search_all_providers
from .quality import select_best_variant
from .scoring import rank_candidates


class SongFetchError(RuntimeError):
    """Raised when no usable free recording could be found or downloaded."""


class SongFetcher:
    """High-level orchestrator for finding, downloading, transcoding, and delivering songs."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or Settings.from_env()
        self.cache = SongCache(self.settings.cache_dir)

    def _effective_settings(
        self,
        *,
        output_dir: str | Path | None = None,
        target_format: str | None = None,
        max_lossy_bitrate_kbps: int | None = None,
        commercial_only: bool | None = None,
        transcode_from_lossless: bool | None = None,
        keep_lossy_format: bool | None = None,
    ) -> Settings:
        overrides: dict = {}
        if output_dir is not None:
            overrides["output_dir"] = Path(output_dir)
        if target_format is not None:
            overrides["target_format"] = target_format
        if max_lossy_bitrate_kbps is not None:
            overrides["max_lossy_bitrate_kbps"] = max_lossy_bitrate_kbps
        if commercial_only is not None:
            overrides["commercial_only"] = commercial_only
        if transcode_from_lossless is not None:
            overrides["transcode_from_lossless"] = transcode_from_lossless
        if keep_lossy_format is not None:
            overrides["keep_lossy_format"] = keep_lossy_format
        return replace(self.settings, **overrides) if overrides else self.settings

    def providers_status(self) -> list[dict[str, object]]:
        return list_provider_info(self.settings)

    def search(
        self,
        query: str,
        *,
        limit: int = 10,
        limit_per_provider: int = 8,
        providers: list[str] | None = None,
        target_format: str | None = None,
        max_lossy_bitrate_kbps: int | None = None,
        commercial_only: bool | None = None,
        transcode_from_lossless: bool | None = None,
        min_duration_sec: float | None = None,
        max_duration_sec: float | None = None,
        target_duration_sec: float | None = None,
    ) -> tuple[list[TrackCandidate], dict[str, str]]:
        """Search all enabled free music providers and return ranked candidates."""
        cfg = self._effective_settings(
            target_format=target_format,
            max_lossy_bitrate_kbps=max_lossy_bitrate_kbps,
            commercial_only=commercial_only,
            transcode_from_lossless=transcode_from_lossless,
        )
        active = build_providers(cfg, enabled_names=providers)
        if not active:
            raise SongFetchError("No matching music providers are available.")

        raw, errors = search_all_providers(
            query,
            active,
            limit_per_provider=limit_per_provider,
            timeout_sec=cfg.request_timeout_sec,
        )

        ranked = rank_candidates(
            raw,
            query,
            preferred_format=cfg.target_format,
            max_lossy_bitrate_kbps=cfg.max_lossy_bitrate_kbps,
            transcode_from_lossless=cfg.transcode_from_lossless,
            min_duration_sec=min_duration_sec,
            max_duration_sec=max_duration_sec,
            target_duration_sec=target_duration_sec,
            commercial_only=cfg.commercial_only,
        )
        return ranked[:limit], errors

    def fetch(
        self,
        query: str,
        *,
        output_dir: str | Path | None = None,
        filename: str | None = None,
        target_format: str | None = None,
        max_lossy_bitrate_kbps: int | None = None,
        commercial_only: bool | None = None,
        transcode_from_lossless: bool | None = None,
        keep_lossy_format: bool | None = None,
        min_duration_sec: float | None = None,
        max_duration_sec: float | None = None,
        target_duration_sec: float | None = None,
        providers: list[str] | None = None,
        use_cache: bool = True,
        max_attempts: int = 5,
    ) -> SongResult:
        """Find the best free recording for `query`, download/transcode to max lossy quality,
        and deliver it (+ sidecar JSON) to `output_dir` for the video automation project.
        """
        cfg = self._effective_settings(
            output_dir=output_dir,
            target_format=target_format,
            max_lossy_bitrate_kbps=max_lossy_bitrate_kbps,
            commercial_only=commercial_only,
            transcode_from_lossless=transcode_from_lossless,
            keep_lossy_format=keep_lossy_format,
        )

        cache_key = self.cache.make_key(
            query=query,
            target_format=cfg.target_format,
            max_lossy_bitrate_kbps=cfg.max_lossy_bitrate_kbps,
            commercial_only=cfg.commercial_only,
            min_duration_sec=min_duration_sec,
            max_duration_sec=max_duration_sec,
            keep_lossy_format=cfg.keep_lossy_format,
        )

        if use_cache:
            cached = self.cache.get(cache_key)
            if cached is not None:
                cached_file = Path(cached.pop("_cached_file"))
                dst_audio, dst_meta = deliver_to_output(
                    cached_file,
                    cfg.output_dir,
                    candidate_title=cached["title"],
                    candidate_artist=cached["artist"],
                    preferred_filename=filename,
                    metadata=cached,
                )
                specs = AudioSpecs(**cached["specs"])
                return SongResult(
                    query=query,
                    file_path=str(dst_audio),
                    metadata_path=str(dst_meta),
                    sha256=cached["sha256"],
                    cached=True,
                    title=cached["title"],
                    artist=cached["artist"],
                    provider=cached["provider"],
                    track_id=cached["track_id"],
                    license_name=cached["license_name"],
                    license_url=cached["license_url"],
                    commercial_allowed=bool(cached["commercial_allowed"]),
                    requires_attribution=bool(cached["requires_attribution"]),
                    attribution_text=cached["attribution_text"],
                    source_url=cached["source_url"],
                    download_url=cached["download_url"],
                    specs=specs,
                    tags=list(cached.get("tags") or []),
                )

        candidates, errors = self.search(
            query,
            limit=max(10, max_attempts * 2),
            providers=providers,
            target_format=cfg.target_format,
            max_lossy_bitrate_kbps=cfg.max_lossy_bitrate_kbps,
            commercial_only=cfg.commercial_only,
            transcode_from_lossless=cfg.transcode_from_lossless,
            min_duration_sec=min_duration_sec,
            max_duration_sec=max_duration_sec,
            target_duration_sec=target_duration_sec,
        )
        if not candidates:
            err_detail = f" (provider errors: {errors})" if errors else ""
            raise SongFetchError(f"No free licensed recordings found for query '{query}'{err_detail}")

        failures: list[str] = []
        blocked_providers: set[str] = set()
        attempts = 0
        with httpx.Client(follow_redirects=True, timeout=cfg.download_timeout_sec) as client:
            for candidate in candidates:
                if attempts >= max_attempts:
                    break
                if candidate.provider in blocked_providers:
                    continue
                variant = select_best_variant(
                    candidate.variants,
                    preferred_format=cfg.target_format,
                    max_lossy_bitrate_kbps=cfg.max_lossy_bitrate_kbps,
                    transcode_from_lossless=cfg.transcode_from_lossless,
                    duration_sec=candidate.duration_sec,
                )
                if variant is None:
                    continue
                attempts += 1
                try:
                    cached_path, specs, digest = download_and_prepare_lossy(
                        candidate,
                        variant,
                        self.cache.files_dir,
                        settings=cfg,
                        client=client,
                    )
                except Exception as exc:
                    if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 403:
                        blocked_providers.add(candidate.provider)
                    failures.append(f"{candidate.canonical_id}: {exc}")
                    continue

                payload = {
                    "query": query,
                    "sha256": digest,
                    "cached": False,
                    "title": candidate.title,
                    "artist": candidate.artist,
                    "provider": candidate.provider,
                    "track_id": candidate.track_id,
                    "license_name": candidate.license_name,
                    "license_url": candidate.license_url,
                    "commercial_allowed": candidate.commercial_allowed,
                    "requires_attribution": candidate.requires_attribution,
                    "attribution_text": candidate.attribution_text(),
                    "source_url": candidate.source_url,
                    "download_url": variant.url,
                    "specs": specs.to_dict(),
                    "tags": candidate.tags,
                }
                self.cache.put(
                    cache_key=cache_key,
                    canonical_id=candidate.canonical_id,
                    query=query,
                    target_format=specs.format,
                    sha256=digest,
                    cached_file=cached_path,
                    payload=payload,
                )
                dst_audio, dst_meta = deliver_to_output(
                    cached_path,
                    cfg.output_dir,
                    candidate_title=candidate.title,
                    candidate_artist=candidate.artist,
                    preferred_filename=filename,
                    metadata=payload,
                )
                return SongResult(
                    query=query,
                    file_path=str(dst_audio),
                    metadata_path=str(dst_meta),
                    sha256=digest,
                    cached=False,
                    title=candidate.title,
                    artist=candidate.artist,
                    provider=candidate.provider,
                    track_id=candidate.track_id,
                    license_name=candidate.license_name,
                    license_url=candidate.license_url,
                    commercial_allowed=candidate.commercial_allowed,
                    requires_attribution=candidate.requires_attribution,
                    attribution_text=candidate.attribution_text(),
                    source_url=candidate.source_url,
                    download_url=variant.url,
                    specs=specs,
                    tags=candidate.tags,
                )

        raise SongFetchError(
            f"Found candidates for '{query}' but all downloads failed: {'; '.join(failures)}"
        )

    def fetch_candidate(
        self,
        candidate: TrackCandidate,
        *,
        query: str = "",
        output_dir: str | Path | None = None,
        filename: str | None = None,
        target_format: str | None = None,
        max_lossy_bitrate_kbps: int | None = None,
        transcode_from_lossless: bool | None = None,
        keep_lossy_format: bool | None = None,
    ) -> SongResult:
        """Download and deliver a specific previously discovered `TrackCandidate`."""
        cfg = self._effective_settings(
            output_dir=output_dir,
            target_format=target_format,
            max_lossy_bitrate_kbps=max_lossy_bitrate_kbps,
            transcode_from_lossless=transcode_from_lossless,
            keep_lossy_format=keep_lossy_format,
        )
        variant = select_best_variant(
            candidate.variants,
            preferred_format=cfg.target_format,
            max_lossy_bitrate_kbps=cfg.max_lossy_bitrate_kbps,
            transcode_from_lossless=cfg.transcode_from_lossless,
            duration_sec=candidate.duration_sec,
        )
        if variant is None:
            raise SongFetchError(f"No valid lossy/transcodable audio variant for {candidate.canonical_id}")

        with httpx.Client(follow_redirects=True, timeout=cfg.download_timeout_sec) as client:
            cached_path, specs, digest = download_and_prepare_lossy(
                candidate,
                variant,
                self.cache.files_dir,
                settings=cfg,
                client=client,
            )

        payload = {
            "query": query or candidate.title,
            "sha256": digest,
            "cached": False,
            "title": candidate.title,
            "artist": candidate.artist,
            "provider": candidate.provider,
            "track_id": candidate.track_id,
            "license_name": candidate.license_name,
            "license_url": candidate.license_url,
            "commercial_allowed": candidate.commercial_allowed,
            "requires_attribution": candidate.requires_attribution,
            "attribution_text": candidate.attribution_text(),
            "source_url": candidate.source_url,
            "download_url": variant.url,
            "specs": specs.to_dict(),
            "tags": candidate.tags,
        }
        dst_audio, dst_meta = deliver_to_output(
            cached_path,
            cfg.output_dir,
            candidate_title=candidate.title,
            candidate_artist=candidate.artist,
            preferred_filename=filename,
            metadata=payload,
        )
        return SongResult(
            query=payload["query"],
            file_path=str(dst_audio),
            metadata_path=str(dst_meta),
            sha256=digest,
            cached=False,
            title=candidate.title,
            artist=candidate.artist,
            provider=candidate.provider,
            track_id=candidate.track_id,
            license_name=candidate.license_name,
            license_url=candidate.license_url,
            commercial_allowed=candidate.commercial_allowed,
            requires_attribution=candidate.requires_attribution,
            attribution_text=candidate.attribution_text(),
            source_url=candidate.source_url,
            download_url=variant.url,
            specs=specs,
            tags=candidate.tags,
        )
