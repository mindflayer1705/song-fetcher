from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any

import httpx

from .nlp_search import NLPSongQuery, analyze_song_query, score_itunes_candidate

ITUNES_SEARCH_URL = "https://itunes.apple.com/search"

_LEAD_IN_RE = re.compile(
    r"^(?:please\s+)?(?:make|create|write|build|generate)?\s*"
    r"(?:a\s+)?(?:story|reel|video|script)?\s*"
    r"(?:for|with|using|about|based\s+on)?\s*"
    r"(?:the\s+)?(?:famous\s+)?(?:song|track|music)?\s*",
    re.IGNORECASE,
)
_BY_SPLIT_RE = re.compile(r"\s+by\s+", re.IGNORECASE)
_DASH_SPLIT_RE = re.compile(r"\s+[-–—]\s+")
_WORD_RE = re.compile(r"[a-z0-9]+")


@dataclass(slots=True)
class FamousSongInfo:
    """Metadata resolved for a commercial/famous song via public catalog APIs."""

    title: str
    artist: str
    album: str = ""
    genre: str = ""
    release_year: str = ""
    duration_sec: float | None = None
    artwork_url: str = ""
    preview_url: str = ""  # Official legal 30-second AAC/M4A preview snippet
    official_url: str = ""
    source: str = "itunes"
    is_copyrighted_commercial: bool = True
    audio_note: str = (
        "Famous commercial recording resolved with official metadata and lyrics. "
        "This tool does not rip copyrighted full audio; preview with the official 30s snippet, "
        "upload your own licensed MP3/M4A copy (BYOA), or attach the track inside Instagram Reels."
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def parse_song_input(raw_text: str, artist_hint: str = "") -> tuple[str, str]:
    """Extract `(title, artist)` from natural language song requests using NLP."""
    nlp = analyze_song_query(raw_text, artist_override=artist_hint)
    if nlp.title_hint or nlp.artist_hint:
        return (nlp.title_hint, nlp.artist_hint)
    return (nlp.cleaned_query, nlp.artist_hint)


def search_famous_songs(
    raw_text: str,
    artist: str = "",
    *,
    limit: int = 5,
    timeout_sec: float = 10.0,
    user_agent: str = "SongFetcher/0.4 (NLP Famous Song Resolver)",
) -> tuple[list[tuple[FamousSongInfo, float, str]], NLPSongQuery]:
    """Multi-query NLP search across iTunes with fuzzy title+artist partition scoring."""
    nlp = analyze_song_query(raw_text, artist_override=artist)
    if not nlp.search_terms:
        return [], nlp

    dedup: dict[str, dict[str, Any]] = {}
    with httpx.Client(follow_redirects=True, timeout=timeout_sec) as client:
        for term in nlp.search_terms:
            try:
                resp = client.get(
                    ITUNES_SEARCH_URL,
                    params={"term": term, "entity": "song", "limit": "25"},
                    headers={"User-Agent": user_agent},
                )
                resp.raise_for_status()
                for row in resp.json().get("results", []) or []:
                    tid = str(row.get("trackId") or f"{row.get('trackName')}|{row.get('artistName')}")
                    if tid not in dedup:
                        dedup[tid] = row
            except Exception:
                continue

    if not dedup:
        return [], nlp

    scored: list[tuple[dict[str, Any], float, str]] = []
    for row in dedup.values():
        sc, reason = score_itunes_candidate(row, nlp)
        if sc >= 18.0:
            scored.append((row, sc, reason))
    scored.sort(key=lambda x: x[1], reverse=True)

    results: list[tuple[FamousSongInfo, float, str]] = []
    for best, sc, reason in scored[: max(1, limit)]:
        art = str(best.get("artworkUrl100") or "")
        if art:
            art = art.replace("100x100bb.jpg", "600x600bb.jpg")
        ms = best.get("trackTimeMillis")
        dur = round(float(ms) / 1000.0, 2) if isinstance(ms, (int, float)) and ms > 0 else None
        rel = str(best.get("releaseDate") or "")
        year = rel[:4] if len(rel) >= 4 else ""
        results.append(
            (
                FamousSongInfo(
                    title=str(best.get("trackName") or nlp.title_hint or raw_text),
                    artist=str(best.get("artistName") or nlp.artist_hint or "Unknown Artist"),
                    album=str(best.get("collectionName") or ""),
                    genre=str(best.get("primaryGenreName") or ""),
                    release_year=year,
                    duration_sec=dur,
                    artwork_url=art,
                    preview_url=str(best.get("previewUrl") or ""),
                    official_url=str(best.get("trackViewUrl") or ""),
                    source="itunes",
                    is_copyrighted_commercial=True,
                ),
                sc,
                reason,
            )
        )
    return results, nlp


def resolve_famous_song(
    raw_text: str,
    artist: str = "",
    *,
    timeout_sec: float = 10.0,
    user_agent: str = "SongFetcher/0.4 (NLP Famous Song Resolver)",
) -> FamousSongInfo | None:
    """Resolve the single best matching famous song for any natural/reversed/typo'd query."""
    matches, _ = search_famous_songs(
        raw_text,
        artist=artist,
        limit=1,
        timeout_sec=timeout_sec,
        user_agent=user_agent,
    )
    return matches[0][0] if matches else None


def find_legal_soundalike_queries(song: FamousSongInfo, emotion: str) -> list[str]:
    """Suggest legal royalty-free/CC search queries capturing a similar vibe to a famous song."""
    genre = song.genre.lower()
    queries = [f"{emotion} ambient", f"{emotion} cinematic piano"]
    if any(k in genre for k in ("alternative", "indie", "rock")):
        queries.insert(0, f"{emotion} dream indie guitar")
    elif any(k in genre for k in ("pop", "r&b", "soul")):
        queries.insert(0, f"{emotion} mellow synth")
    elif any(k in genre for k in ("hip-hop", "rap")):
        queries.insert(0, f"{emotion} atmospheric beat")
    elif any(k in genre for k in ("electronic", "dance")):
        queries.insert(0, f"{emotion} ambient electronic")
    elif any(k in genre for k in ("classical", "soundtrack")):
        queries.insert(0, f"{emotion} orchestral strings")
    return queries[:3]
