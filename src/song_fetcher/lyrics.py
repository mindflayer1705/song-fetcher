from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any
from urllib.parse import quote

import httpx

LRCLIB_GET_URL = "https://lrclib.net/api/get"
LRCLIB_SEARCH_URL = "https://lrclib.net/api/search"
LYRICS_OVH_URL = "https://api.lyrics.ovh/v1/{artist}/{title}"

_LRC_LINE_RE = re.compile(r"\[(\d{1,2}):(\d{2})(?:\.(\d{1,3}))?\]\s*(.*)")
_WORD_RE = re.compile(r"[a-z]{3,}")
_SHORT_TITLE_RE = re.compile(r"[a-z0-9]+")

EMOTION_KEYWORDS: dict[str, set[str]] = {
    "sadness": {
        "cry", "cried", "crying", "tears", "tear", "alone", "lonely", "empty", "gone", "goodbye",
        "hurt", "pain", "broken", "rain", "cold", "dark", "fade", "lost", "grief", "sad",
        "sorrow", "miss", "missing", "silent", "silence", "ghost", "shadow", "weep", "leave",
        "left", "never", "without", "melancholic", "melancholy", "elegy", "funeral", "blue",
    },
    "heartbreak": {
        "heartbreak", "shattered", "apart", "walked", "away", "stranger", "unloved", "regret",
        "sorry", "over", "ended", "goodbye", "forget", "forgotten", "ache", "bleed", "scars",
        "scar", "let", "fade", "break", "broke", "torn", "apart", "divorce", "ex", "moved",
    },
    "love": {
        "love", "heart", "kiss", "hold", "forever", "always", "darling", "baby", "sweet", "warm",
        "together", "smile", "eyes", "touch", "dream", "romance", "romantic", "adore", "mine",
        "yours", "belong", "soul", "glow", "dance", "tender", "embrace", "affection", "wedding",
        "liked", "back", "come", "looked", "strings", "attached",
    },
    "bittersweet": {
        "bittersweet", "almost", "used", "maybe", "someday", "still", "quiet", "window", "train",
        "autumn", "sunset", "dusk", "gentle", "soft", "whisper", "drifting", "fading", "calm",
        "peaceful", "slow", "breathing", "between", "pause", "echo", "bittersweet", "sentimental",
    },
    "nostalgia": {
        "remember", "memory", "memories", "yesterday", "childhood", "home", "street", "summer",
        "photo", "photograph", "old", "back", "time", "years", "ago", "youth", "school", "hometown",
        "vintage", "retro", "cassette", "letter", "letters", "diary", "nostalgic", "nostalgia",
    },
    "hope": {
        "hope", "rise", "rising", "light", "morning", "sunrise", "dawn", "tomorrow", "shine",
        "bright", "fly", "wings", "alive", "strong", "survive", "heal", "healing", "new", "begin",
        "open", "sky", "sun", "stars", "believe", "dream", "uplifting", "inspiring", "triumph",
    },
    "surprise": {
        "secret", "sudden", "twist", "truth", "hidden", "revealed", "never", "knew", "shock",
        "wait", "mirror", "mask", "behind", "mystery", "strange", "unexpected", "door", "key",
        "puzzle", "riddle", "magic", "blink", "freeze", "rewind", "turn", "impossible",
    },
    "betrayal": {
        "lie", "lies", "lied", "liar", "betray", "betrayed", "knife", "back", "trust", "fake",
        "poison", "cheat", "cheated", "revenge", "anger", "angry", "burn", "ash", "enemy",
        "cold", "cruel", "trap", "shadow", "dark", "suspense", "tense", "danger", "blood",
    },
    "wonder": {
        "wonder", "cosmos", "galaxy", "starlight", "magic", "magical", "fantasy", "castle",
        "ocean", "forest", "clouds", "floating", "celestial", "ethereal", "epic", "journey",
        "adventure", "world", "universe", "myth", "dragon", "spirit", "aurora", "moon", "moonlight",
    },
    "comfort": {
        "safe", "home", "rest", "sleep", "lullaby", "calm", "breathe", "peace", "gentle", "warmth",
        "shelter", "stay", "beside", "hand", "quiet", "cozy", "coffee", "rain", "soft", "kind",
        "heal", "stillness", "relax", "relaxing", "ambient", "soothing", "serene",
    },
}

_STOP_WORDS = {
    "the", "and", "for", "that", "this", "with", "you", "your", "from", "have", "will", "not",
    "but", "are", "was", "were", "been", "into", "out", "all", "can", "just", "like", "know",
    "want", "get", "got", "one", "two", "now", "when", "what", "who", "how", "why", "here",
    "there", "their", "they", "them", "our", "she", "her", "him", "his", "its", "too", "very",
    "yeah", "ooh", "ahh", "whoa", "lalala", "instrumental", "version", "remix", "edit", "feat",
    "mp3", "flac", "audio", "track", "song", "music", "loop",
}


@dataclass(slots=True)
class LyricsLine:
    time_sec: float
    text: str

    def to_dict(self) -> dict[str, Any]:
        return {"time_sec": round(self.time_sec, 2), "text": self.text}


@dataclass(slots=True)
class LyricsResult:
    status: str  # "found_synced" | "found_plain" | "instrumental" | "not_found"
    source: str  # "lrclib" | "lyrics.ovh" | "none"
    title: str
    artist: str
    is_instrumental: bool = False
    plain_lyrics: str = ""
    synced_lines: list[LyricsLine] = field(default_factory=list)
    detected_emotion: str = "bittersweet"
    emotion_scores: dict[str, float] = field(default_factory=dict)
    themes: list[str] = field(default_factory=list)
    key_lines: list[str] = field(default_factory=list)
    source_url: str = ""

    def lines_in_window(self, start_sec: float, end_sec: float) -> list[LyricsLine]:
        if not self.synced_lines:
            return []
        return [ln for ln in self.synced_lines if start_sec - 0.5 <= ln.time_sec <= end_sec + 0.5]

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "source": self.source,
            "title": self.title,
            "artist": self.artist,
            "is_instrumental": self.is_instrumental,
            "plain_lyrics": self.plain_lyrics,
            "synced_lines": [ln.to_dict() for ln in self.synced_lines],
            "detected_emotion": self.detected_emotion,
            "emotion_scores": self.emotion_scores,
            "themes": self.themes,
            "key_lines": self.key_lines,
            "source_url": self.source_url,
        }


def parse_lrc(lrc_text: str) -> list[LyricsLine]:
    """Parse LRC synced lyrics string into chronologically sorted LyricsLine objects."""
    lines: list[LyricsLine] = []
    for raw in (lrc_text or "").splitlines():
        m = _LRC_LINE_RE.match(raw.strip())
        if not m:
            continue
        mins = int(m.group(1))
        secs = int(m.group(2))
        frac_str = m.group(3) or "0"
        if len(frac_str) == 1:
            frac = int(frac_str) / 10.0
        elif len(frac_str) == 2:
            frac = int(frac_str) / 100.0
        else:
            frac = int(frac_str) / 1000.0
        text = m.group(4).strip()
        if not text or text in {"♪", "♫", "..."}:
            continue
        lines.append(LyricsLine(time_sec=mins * 60 + secs + frac, text=text))
    lines.sort(key=lambda x: x.time_sec)
    return lines


def _clean_query_part(text: str) -> str:
    cleaned = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", text or "")
    cleaned = re.sub(r"[-_]+", " ", cleaned)
    return " ".join(cleaned.split()).strip()


def _title_overlap(a: str, b: str) -> float:
    na = (a or "").strip().lower().rstrip(".")
    nb = (b or "").strip().lower().rstrip(".")
    if na and nb and na == nb:
        return 1.0
    ta = set(_SHORT_TITLE_RE.findall(na))
    tb = set(_SHORT_TITLE_RE.findall(nb))
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / max(len(ta), len(tb))


def analyze_emotion_and_themes(
    *,
    plain_lyrics: str = "",
    title: str = "",
    tags: list[str] | None = None,
    query: str = "",
    fallback_emotion: str = "bittersweet",
) -> tuple[str, dict[str, float], list[str], list[str]]:
    """Infer emotional tone, scores, themes, and key lines from lyrics + metadata."""
    tag_text = " ".join(tags or [])
    # Weight lyrics heaviest when present, then title/tags/query
    lyric_words = _WORD_RE.findall((plain_lyrics or "").lower())
    meta_words = _WORD_RE.findall(f"{title} {tag_text} {query}".lower())

    scores: dict[str, float] = {}
    for emotion, kw in EMOTION_KEYWORDS.items():
        l_hits = sum(1.0 for w in lyric_words if w in kw)
        m_hits = sum(1.5 for w in meta_words if w in kw)
        val = round(l_hits + m_hits, 2)
        if val > 0:
            scores[emotion] = val

    if scores:
        detected = max(scores.items(), key=lambda kv: kv[1])[0]
    else:
        detected = fallback_emotion if fallback_emotion in EMOTION_KEYWORDS else "bittersweet"

    # Extract top thematic keywords
    freq: dict[str, int] = {}
    for w in lyric_words + meta_words:
        if w in _STOP_WORDS or len(w) < 4:
            continue
        freq[w] = freq.get(w, 0) + 1
    themes = [w for w, _ in sorted(freq.items(), key=lambda kv: (-kv[1], kv[0]))[:8]]

    # Pick concise, evocative key lines from plain lyrics
    key_lines: list[str] = []
    if plain_lyrics:
        seen: set[str] = set()
        for raw in plain_lyrics.splitlines():
            line = " ".join(raw.split()).strip()
            if not (12 <= len(line) <= 95):
                continue
            low = line.lower()
            if low in seen:
                continue
            seen.add(low)
            key_lines.append(line)
            if len(key_lines) >= 6:
                break

    return detected, dict(sorted(scores.items(), key=lambda kv: -kv[1])[:5]), themes, key_lines


def fetch_lyrics(
    title: str,
    artist: str = "",
    *,
    duration_sec: float | None = None,
    tags: list[str] | None = None,
    query: str = "",
    fallback_emotion: str = "bittersweet",
    timeout_sec: float = 10.0,
    user_agent: str = "SongFetcher/0.2 (Lyrics & Story Agent)",
) -> LyricsResult:
    """Fetch synced/plain lyrics from LRCLIB (primary) and lyrics.ovh (fallback).

    Never fabricates lyrics: returns `status="instrumental"` or `status="not_found"`
    when none exist, while still analyzing title/tags for emotion and themes.
    """
    clean_title = _clean_query_part(title)
    clean_artist = _clean_query_part(artist)
    if clean_artist.lower() in {"unknown artist", "unknown", "various artists"}:
        clean_artist = ""

    headers = {"User-Agent": user_agent}
    status = "not_found"
    source = "none"
    is_instrumental = False
    plain_lyrics = ""
    synced_lines: list[LyricsLine] = []
    source_url = ""

    with httpx.Client(follow_redirects=True, timeout=timeout_sec) as client:
        # 1. Exact lookup on LRCLIB when artist + title are available
        if clean_title and clean_artist:
            try:
                params: dict[str, str | int] = {
                    "track_name": clean_title,
                    "artist_name": clean_artist,
                }
                if duration_sec and duration_sec > 5:
                    params["duration"] = int(round(duration_sec))
                r = client.get(LRCLIB_GET_URL, params=params, headers=headers)
                if r.status_code == 200:
                    data = r.json()
                    if isinstance(data, dict):
                        if data.get("instrumental"):
                            is_instrumental = True
                            status = "instrumental"
                            source = "lrclib"
                            source_url = f"https://lrclib.net/api/get?track_name={quote(clean_title)}"
                        elif data.get("syncedLyrics"):
                            synced_lines = parse_lrc(str(data["syncedLyrics"]))
                            plain_lyrics = str(data.get("plainLyrics") or "\n".join(x.text for x in synced_lines)).strip()
                            status = "found_synced" if synced_lines else "found_plain"
                            source = "lrclib"
                            source_url = LRCLIB_GET_URL
                        elif data.get("plainLyrics"):
                            plain_lyrics = str(data["plainLyrics"]).strip()
                            status = "found_plain"
                            source = "lrclib"
                            source_url = LRCLIB_GET_URL
            except Exception:
                pass

        # 2. Fuzzy search on LRCLIB if exact lookup missed
        if status == "not_found" and clean_title:
            try:
                search_q = f"{clean_title} {clean_artist}".strip()
                r = client.get(LRCLIB_SEARCH_URL, params={"q": search_q}, headers=headers)
                if r.status_code == 200:
                    rows = r.json()
                    if isinstance(rows, list):
                        best = None
                        best_score = 0.0
                        for row in rows[:10]:
                            if not isinstance(row, dict):
                                continue
                            t_ov = _title_overlap(clean_title, str(row.get("trackName") or row.get("name") or ""))
                            if t_ov < 0.6:
                                continue
                            a_ov = _title_overlap(clean_artist, str(row.get("artistName") or "")) if clean_artist else 0.35
                            # Strongly prefer synced lyrics over plain over instrumental
                            bonus = 0.25 if row.get("syncedLyrics") else (0.15 if row.get("plainLyrics") else 0.0)
                            if clean_artist and a_ov < 0.3:
                                continue
                            score = t_ov * 0.6 + a_ov * 0.4 + bonus
                            if score > best_score:
                                best_score = score
                                best = row
                        if best is not None:
                            if best.get("instrumental") and not best.get("plainLyrics") and not best.get("syncedLyrics"):
                                is_instrumental = True
                                status = "instrumental"
                                source = "lrclib"
                                source_url = LRCLIB_SEARCH_URL
                            elif best.get("syncedLyrics"):
                                synced_lines = parse_lrc(str(best["syncedLyrics"]))
                                plain_lyrics = str(best.get("plainLyrics") or "\n".join(x.text for x in synced_lines)).strip()
                                status = "found_synced" if synced_lines else "found_plain"
                                source = "lrclib"
                                source_url = LRCLIB_SEARCH_URL
                            elif best.get("plainLyrics"):
                                plain_lyrics = str(best["plainLyrics"]).strip()
                                status = "found_plain"
                                source = "lrclib"
                                source_url = LRCLIB_SEARCH_URL
            except Exception:
                pass

        # 3. Fallback to lyrics.ovh when artist + title are known
        if status == "not_found" and clean_title and clean_artist:
            try:
                url = LYRICS_OVH_URL.format(artist=quote(clean_artist), title=quote(clean_title))
                r = client.get(url, headers=headers)
                if r.status_code == 200:
                    data = r.json()
                    txt = str((data or {}).get("lyrics") or "").strip()
                    if txt:
                        plain_lyrics = txt
                        status = "found_plain"
                        source = "lyrics.ovh"
                        source_url = url
            except Exception:
                pass

    # Infer instrumental cue from tags/title if still not_found
    meta_blob = f"{title} {' '.join(tags or [])}".lower()
    if status == "not_found" and any(
        tok in meta_blob for tok in ("instrumental", "piano", "guitar loop", "violin", "orchestra", "sonata", "ambient", "lo-fi", "lofi", "beat")
    ):
        is_instrumental = True
        status = "instrumental"

    detected, emotion_scores, themes, key_lines = analyze_emotion_and_themes(
        plain_lyrics=plain_lyrics,
        title=title,
        tags=tags,
        query=query,
        fallback_emotion=fallback_emotion,
    )

    return LyricsResult(
        status=status,
        source=source,
        title=title,
        artist=artist,
        is_instrumental=is_instrumental,
        plain_lyrics=plain_lyrics,
        synced_lines=synced_lines,
        detected_emotion=detected,
        emotion_scores=emotion_scores,
        themes=themes,
        key_lines=key_lines,
        source_url=source_url,
    )
