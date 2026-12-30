from __future__ import annotations

from abc import ABC, abstractmethod

import httpx

from ..config import Settings
from ..models import TrackCandidate


class MusicProvider(ABC):
    """Base interface for legally free / open-license music recording providers."""

    name: str
    requires_api_key: bool = False
    description: str = ""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def is_available(self) -> bool:
        return True

    @abstractmethod
    def search(
        self,
        query: str,
        *,
        limit: int = 8,
        client: httpx.Client,
    ) -> list[TrackCandidate]:
        """Search this provider and return discovered track candidates."""
