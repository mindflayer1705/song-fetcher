from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed

import httpx

from ..config import Settings
from ..models import TrackCandidate
from .archive import ArchiveOrgProvider
from .base import MusicProvider
from .ccmixter import CcMixterProvider
from .freesound import FreesoundProvider
from .jamendo import JamendoProvider
from .openverse import OpenverseProvider
from .wikimedia import WikimediaCommonsProvider

ALL_PROVIDER_CLASSES: list[type[MusicProvider]] = [
    OpenverseProvider,
    ArchiveOrgProvider,
    CcMixterProvider,
    WikimediaCommonsProvider,
    JamendoProvider,
    FreesoundProvider,
]


def build_providers(
    settings: Settings,
    enabled_names: list[str] | None = None,
) -> list[MusicProvider]:
    """Instantiate available providers, optionally filtered by name."""
    allowed = {n.strip().lower() for n in enabled_names} if enabled_names else None
    providers: list[MusicProvider] = []
    for cls in ALL_PROVIDER_CLASSES:
        if allowed is not None and cls.name not in allowed:
            continue
        inst = cls(settings)
        if inst.is_available():
            providers.append(inst)
    return providers


def list_provider_info(settings: Settings) -> list[dict[str, object]]:
    info: list[dict[str, object]] = []
    for cls in ALL_PROVIDER_CLASSES:
        inst = cls(settings)
        info.append(
            {
                "name": inst.name,
                "available": inst.is_available(),
                "requires_api_key": inst.requires_api_key,
                "description": inst.description,
            }
        )
    return info


def search_all_providers(
    query: str,
    providers: list[MusicProvider],
    *,
    limit_per_provider: int = 8,
    timeout_sec: float = 15.0,
) -> tuple[list[TrackCandidate], dict[str, str]]:
    """Query all enabled providers concurrently; returns (candidates, errors_by_provider)."""
    candidates: list[TrackCandidate] = []
    errors: dict[str, str] = {}

    def _run(provider: MusicProvider) -> list[TrackCandidate]:
        with httpx.Client(follow_redirects=True, timeout=timeout_sec) as client:
            return provider.search(query, limit=limit_per_provider, client=client)

    with ThreadPoolExecutor(max_workers=max(1, len(providers))) as pool:
        future_map = {pool.submit(_run, p): p.name for p in providers}
        for future in as_completed(future_map):
            name = future_map[future]
            try:
                candidates.extend(future.result())
            except Exception as exc:
                errors[name] = str(exc)

    return candidates, errors
