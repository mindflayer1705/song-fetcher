from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any

import httpx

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
    """Extract `(title, artist)` from natural language song requests.

    Examples:
      - "K. by Cigarettes After Sex" -> ("K.", "Cigarettes After Sex")
      - "make a story with the song K. by Cigarettes After Sex" -> ("K.", "Cigarettes After Sex")
      - "Blinding Lights - The Weeknd" -> ("Blinding Lights", "The Weeknd")
      - ("K.", "Cigarettes After Sex") -> ("K.", "Cigarettes After Sex")
    """
    raw = " ".join((raw_text or "").strip().split())
    hint = " ".join((artist_hint or "").strip().split())
    if not raw:
        return ("", hint)

    if hint:
        cleaned = raw.strip('"\' ')
        return (cleaned, hint)

    # Strip conversational lead-in phrases carefully without eating short song titles like "K."
    stripped = _LEAD_IN_RE.sub("", raw).strip()
    if not stripped:
        stripped = raw
    stripped = stripped.strip('"\' ')

    # Prefer explicit "Title by Artist"
    parts = _BY_SPLIT_RE.split(stripped, maxsplit=1)
    if len(parts) == 2 and parts[0].strip() and parts[1].strip():
        return (parts[0].strip('"\' ,'), parts[1].strip('"\' ,'))

    # Secondary: "Title - Artist"
    dparts = _DASH_SPLIT_RE.split(stripped, maxsplit=1)
    if len(dparts) == 2 and dparts[0].strip() and dparts[1].strip():
        return (dparts[0].strip('"\' ,'), dparts[1].strip('"\' ,'))

    return (stripped, "")


def _norm_tokens(text: str) -> set[str]:
    return set(_WORD_RE.findall((text or "").lower()))


def _match_score(item: dict[str, Any], target_title: str, target_artist: str) -> float:
    t_item = str(item.get("trackName") or "")
    a_item = str(item.get("artistName") or "")

    t_low = target_title.strip().lower().rstrip(".")
    ti_low = t_item.strip().lower().rstrip(".")
    if t_low and t_low == ti_low:
        t_score = 60.0
    else:
        ta = _norm_tokens(target_title)
        tb = _norm_tokens(t_item)
        t_score = (len(ta & tb) / max(1, len(ta | tb))) * 45.0 if ta and tb else 0.0

    a_score = 0.0
    if target_artist:
        a_low = target_artist.strip().lower()
        ai_low = a_item.strip().lower()
        if a_low == ai_low:
            a_score = 40.0
        elif a_low in ai_low or ai_low in a_low:
            a_score = 30.0
        else:
            aa = _norm_tokens(target_artist)
            ab = _norm_tokens(a_item)
            a_score = (len(aa & ab) / max(1, len(aa))) * 30.0 if aa and ab else -15.0

    # Mild boost for exact studio album originals over karaoke/covers/tributes
    penalty = 0.0
    combo = f"{t_item} {a_item} {item.get('collectionName') or ''}".lower()
    if any(k in combo for k in ("karaoke", "tribute", "cover version", "instrumental version", "lullaby")):
        if not any(k in target_title.lower() for k in ("karaoke", "cover", "instrumental")):
            penalty = -25.0

    return t_score + a_score + penalty


def resolve_famous_song(
    raw_text: str,
    artist: str = "",
    *,
    timeout_sec: float = 10.0,
    user_agent: str = "SongFetcher/0.3 (Famous Song Resolver)",
) -> FamousSongInfo | None:
    """Resolve any commercial/famous song via the public iTunes Search API (zero API key)."""
    title_q, artist_q = parse_song_input(raw_text, artist_hint=artist)
    if not title_q:
        return None

    term = f"{title_q} {artist_q}".strip()
    try:
        with httpx.Client(follow_redirects=True, timeout=timeout_sec) as client:
            resp = client.get(
                ITUNES_SEARCH_URL,
                params={"term": term, "entity": "song", "limit": "12"},
                headers={"User-Agent": user_agent},
            )
            resp.raise_for_status()
            rows = resp.json().get("results", []) or []
    except Exception:
        return None

    if not rows:
        return None

    best = max(rows, key=lambda it: _match_score(it, title_q, artist_q))
    if _match_score(best, title_q, artist_q) < 15.0:
        # If user wrote "Artist - Title" reversed, try swapped check
        if artist_q:
            best_sw = max(rows, key=lambda it: _match_score(it, artist_q, title_q))
            if _match_score(best_sw, artist_q, title_q) >= 15.0:
                best = best_sw
            else:
                return None
        else:
            return None

    art = str(best.get("artworkUrl100") or "")
    if art:
        art = art.replace("100x100bb.jpg", "600x600bb.jpg")

    ms = best.get("trackTimeMillis")
    dur = round(float(ms) / 1000.0, 2) if isinstance(ms, (int, float)) and ms > 0 else None
    rel = str(best.get("releaseDate") or "")
    year = rel[:4] if len(rel) >= 4 else ""

    return FamousSongInfo(
        title=str(best.get("trackName") or title_q),
        artist=str(best.get("artistName") or artist_q or "Unknown Artist"),
        album=str(best.get("collectionName") or ""),
        genre=str(best.get("primaryGenreName") or ""),
        release_year=year,
        duration_sec=dur,
        artwork_url=art,
        preview_url=str(best.get("previewUrl") or ""),
        official_url=str(best.get("trackViewUrl") or ""),
        source="itunes",
        is_copyrighted_commercial=True,
    )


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
