from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from difflib import SequenceMatcher
from typing import Any

# Common artist abbreviations / nicknames people type casually
ARTIST_ALIASES: dict[str, str] = {
    "cas": "cigarettes after sex",
    "cig after sex": "cigarettes after sex",
    "cigarets after sex": "cigarettes after sex",
    "cigarette after sex": "cigarettes after sex",
    "cigs after sex": "cigarettes after sex",
    "wknd": "the weeknd",
    "weeknd": "the weeknd",
    "weekend": "the weeknd",
    "nbhd": "the neighbourhood",
    "neighbourhood": "the neighbourhood",
    "neighborhood": "the neighbourhood",
    "tame": "tame impala",
    "am": "arctic monkeys",
    "lana": "lana del rey",
    "ldr": "lana del rey",
    "billie": "billie eilish",
    "ts": "taylor swift",
    "tay": "taylor swift",
    "frank": "frank ocean",
    "joji": "joji",
    "mitski": "mitski",
    "tv girl": "tv girl",
    "mac demarco": "mac demarco",
    "clairo": "clairo",
    "beach house": "beach house",
    "mazzy star": "mazzy star",
    "brent": "brent faiyaz",
    "sza": "sza",
    "daniel caesar": "daniel caesar",
    "steve lacy": "steve lacy",
    "laufey": "laufey",
    "kdot": "kendrick lamar",
    "ye": "kanye west",
    "cold play": "coldplay",
    "lp": "linkin park",
    "mcr": "my chemical romance",
    "bmth": "bring me the horizon",
    "tøp": "twenty one pilots",
    "top": "twenty one pilots",
    "rh": "radiohead",
    "radio head": "radiohead",
}

_EMOTION_INTENT_MAP: dict[str, str] = {
    "sad": "sadness",
    "sadness": "sadness",
    "crying": "sadness",
    "depressing": "sadness",
    "lonely": "sadness",
    "heartbreak": "heartbreak",
    "breakup": "heartbreak",
    "broken": "heartbreak",
    "romantic": "love",
    "love": "love",
    "crush": "love",
    "nostalgic": "nostalgia",
    "nostalgia": "nostalgia",
    "memories": "nostalgia",
    "bittersweet": "bittersweet",
    "emotional": "bittersweet",
    "hopeful": "hope",
    "inspiring": "hope",
    "twist": "surprise",
    "suspense": "surprise",
    "mystery": "surprise",
    "dark": "betrayal",
    "betrayal": "betrayal",
    "revenge": "betrayal",
    "magical": "wonder",
    "fantasy": "wonder",
    "cozy": "comfort",
    "calm": "comfort",
}

_FILLER_PHRASES = (
    r"\b(?:please|can you|could you|i want|i need|i was trying to|trying to|try to)\b",
    r"\b(?:make|create|write|build|generate|find|search|fetch|get|give|play|use|put)\b",
    r"\b(?:a|an|the|me|my|this|that|for|with|using|about|based on|of|to|from)\b",
    r"\b(?:story|storyline|reel|video|anime|vector|script|clip|edit|song|track|music|famous|famous song)\b",
    r"\b(?:sad|sadness|heartbreak|breakup|romantic|love|nostalgic|nostalgia|bittersweet|emotional|hopeful|suspense|mystery|twist|dark|betrayal|fantasy|magical|cozy|calm)\b",
)

_TOKEN_RE = re.compile(r"[a-z0-9]+")


@dataclass(slots=True)
class NLPSongQuery:
    """Structured interpretation of any casual, reversed, or typo'd song search."""

    raw_input: str
    cleaned_query: str
    title_hint: str
    artist_hint: str
    detected_emotion: str | None = None
    search_terms: list[str] = field(default_factory=list)
    explicit_cover_or_remix: bool = False
    used_alias: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _norm(text: str) -> str:
    return " ".join(_TOKEN_RE.findall((text or "").lower()))


def _tokens(text: str) -> list[str]:
    return _TOKEN_RE.findall((text or "").lower())


def _token_sim(a: str, b: str) -> float:
    """Fuzzy token similarity that treats exact 1-2 char matches (like 'k' == 'k') as 1.0."""
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if len(a) <= 2 or len(b) <= 2:
        # Don't fuzzy-match tiny single letters like 'k' to 'a' or 's'!
        return 0.0
    if a.startswith(b) or b.startswith(a):
        return max(0.86, min(len(a), len(b)) / max(len(a), len(b)))
    return SequenceMatcher(None, a, b).ratio()


def expand_aliases(text: str) -> tuple[str, bool]:
    """Expand common artist abbreviations/typos cleanly while preserving original casing."""
    out = (text or "").strip()
    used = False
    for alias, full in sorted(ARTIST_ALIASES.items(), key=lambda kv: -len(kv[0])):
        pattern = re.compile(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", re.IGNORECASE)
        if pattern.search(out) and full.lower() not in out.lower():
            if alias in {"top", "am", "ts", "ye", "lp", "rh"} and len(out.split()) < 2:
                continue
            out = pattern.sub(full, out)
            used = True
    return out, used


def analyze_song_query(raw_text: str, artist_override: str = "") -> NLPSongQuery:
    """Parse natural-language, reversed, or typo'd song inputs into rich search intents.

    Examples:
      - "K. by Cigarettes After Sex" -> title="K.", artist="Cigarettes After Sex"
      - "Cigarettes After Sex K." -> cleaned="cigarettes after sex k" (cross-scored!)
      - "make a sad story with k by cas" -> title="k", artist="cigarettes after sex", emotion="sadness"
      - "cigarets after sex k" -> expanded="cigarettes after sex k"
    """
    raw = " ".join((raw_text or "").strip().split())
    art_ov = " ".join((artist_override or "").strip().split())
    low_raw = raw.lower()

    # Detect explicit emotion words in conversational sentences (only when >= 4 words so song titles stay safe)
    detected_emotion: str | None = None
    words_raw = _tokens(low_raw)
    if len(words_raw) >= 4 and not art_ov:
        for w in words_raw:
            if w in _EMOTION_INTENT_MAP and any(
                verb in low_raw for verb in ("story", "video", "reel", "make", "create", "write", "want", "need")
            ):
                detected_emotion = _EMOTION_INTENT_MAP[w]
                break

    explicit_variant = any(k in low_raw for k in ("karaoke", "cover", "remix", "instrumental", "live", "slowed", "sped up", "reverb"))

    # If user explicitly supplied artist separately
    if art_ov:
        art_exp, used = expand_aliases(art_ov)
        t_clean = raw.strip('"\' ')
        terms = [f"{t_clean} {art_exp}".strip()]
        if t_clean.rstrip(".") != t_clean:
            terms.append(f"{t_clean.rstrip('.')} {art_exp}".strip())
        return NLPSongQuery(
            raw_input=raw,
            cleaned_query=f"{t_clean} {art_exp}".strip(),
            title_hint=t_clean,
            artist_hint=art_exp,
            detected_emotion=detected_emotion,
            search_terms=list(dict.fromkeys(terms)),
            explicit_cover_or_remix=explicit_variant,
            used_alias=used,
        )

    # Expand typos / aliases early
    expanded, used_alias = expand_aliases(raw)

    # Try explicit "Title by Artist" first (before stripping filler words)
    by_match = re.search(r"([\"']?[^\"']+?[\"']?)\s+\bby\b\s+(.+)$", expanded, re.IGNORECASE)
    title_hint = ""
    artist_hint = ""
    if by_match:
        left = by_match.group(1)
        right = by_match.group(2).strip('"\' ,')
        # Clean lead-in fluff from the left side ONLY when it looks like a natural-language sentence
        left_clean = left
        if any(cue in left.lower() for cue in ("make ", "create ", "write ", "story ", "reel ", "video ", "song ", "trying to ", "want ", "need ", "find ", "play ")):
            for pat in _FILLER_PHRASES:
                left_clean = re.sub(pat, " ", left_clean, flags=re.IGNORECASE)
        left_clean = " ".join(left_clean.split()).strip('"\' ,')
        title_hint = left_clean or left.strip('"\' ,')
        artist_hint = right
    else:
        # Check "X - Y" or "X — Y"
        dash_parts = re.split(r"\s+[-–—]\s+", expanded, maxsplit=1)
        if len(dash_parts) == 2 and dash_parts[0].strip() and dash_parts[1].strip():
            title_hint = dash_parts[0].strip('"\' ,')
            artist_hint = dash_parts[1].strip('"\' ,')

    # Build a clean query string with conversational fluff removed
    cleaned = expanded
    if len(words_raw) >= 4 and any(
        cue in low_raw for cue in ("make ", "create ", "write ", "story ", "reel ", "video ", "trying to ", "i want ", "i need ", "find ", "play ")
    ):
        for pat in _FILLER_PHRASES:
            cleaned = re.sub(pat, " ", cleaned, flags=re.IGNORECASE)
    cleaned = " ".join(cleaned.split()).strip('"\' ,')
    if not cleaned:
        cleaned = expanded.strip('"\' ,')

    # Build multiple high-recall search terms (order matters: most specific first!)
    terms: list[str] = []
    if title_hint and artist_hint:
        terms.append(f"{title_hint} {artist_hint}")
        terms.append(f"{artist_hint} {title_hint}")
        if title_hint.rstrip(".") != title_hint:
            terms.append(f"{title_hint.rstrip('.')} {artist_hint}")
    terms.append(cleaned)
    # Handle trailing/leading single-letter titles like "Cigarettes After Sex K." -> also query "K. Cigarettes After Sex"
    ctoks = cleaned.split()
    if len(ctoks) >= 2 and len(ctoks[-1].rstrip(".")) <= 2:
        terms.append(f"{ctoks[-1]} {' '.join(ctoks[:-1])}")
    if len(ctoks) >= 2 and len(ctoks[0].rstrip(".")) <= 2:
        terms.append(f"{' '.join(ctoks[1:])} {ctoks[0]}")
    # Include artist-only fallback term ONLY if query has >= 3 tokens (so we can still inspect artist catalog and find 'K.'!)
    if len(ctoks) >= 3:
        if len(ctoks[-1].rstrip(".")) <= 2:
            terms.append(" ".join(ctoks[:-1]))
        elif len(ctoks[0].rstrip(".")) <= 2:
            terms.append(" ".join(ctoks[1:]))
    if raw and raw.lower() not in {t.lower() for t in terms}:
        terms.append(raw)

    # Deduplicate preserving order
    dedup_terms: list[str] = []
    seen: set[str] = set()
    for t in terms:
        k = " ".join(t.lower().split())
        if k and k not in seen:
            seen.add(k)
            dedup_terms.append(t.strip())

    return NLPSongQuery(
        raw_input=raw,
        cleaned_query=cleaned,
        title_hint=title_hint,
        artist_hint=artist_hint,
        detected_emotion=detected_emotion,
        search_terms=dedup_terms[:5],
        explicit_cover_or_remix=explicit_variant,
        used_alias=used_alias,
    )


def score_itunes_candidate(item: dict[str, Any], nlp: NLPSongQuery) -> tuple[float, str]:
    """NLP cross-assignment scorer: explains EVERY query token across title + artist.

    Crucial win: for "Cigarettes After Sex K.", the tokens partition perfectly into:
      artist="Cigarettes After Sex" (3/3 matched) + title="K." (1/1 matched) = 100% coverage!
    Whereas a random song titled "Cigarettes After Sex" by someone else leaves "K." unexplained
    and scores far lower!
    """
    title = str(item.get("trackName") or "")
    artist = str(item.get("artistName") or "")
    album = str(item.get("collectionName") or "")

    t_toks = _tokens(title)
    a_toks = _tokens(artist)
    t_norm = _norm(title)
    a_norm = _norm(artist)

    # Build query token set (prefer title_hint + artist_hint if explicitly parsed)
    if nlp.title_hint and nlp.artist_hint:
        q_toks = _tokens(f"{nlp.title_hint} {nlp.artist_hint}")
    else:
        q_toks = _tokens(nlp.cleaned_query)

    if not q_toks:
        return 0.0, "empty query"

    # Explicit hint bonus (very strong when user wrote "X by Y")
    score = 0.0
    reasons: list[str] = []
    if nlp.title_hint:
        th_norm = _norm(nlp.title_hint)
        if th_norm and th_norm == t_norm:
            score += 55.0
            reasons.append("exact title")
        elif th_norm and (th_norm in t_norm or t_norm in th_norm):
            score += 24.0
    if nlp.artist_hint:
        ah_norm = _norm(nlp.artist_hint)
        if ah_norm and ah_norm == a_norm:
            score += 50.0
            reasons.append("exact artist")
        elif ah_norm and (ah_norm in a_norm or a_norm in ah_norm):
            score += 32.0
        elif ah_norm:
            # Fuzzy artist check (handles "cigarets after sex")
            sim = SequenceMatcher(None, ah_norm, a_norm).ratio()
            if sim >= 0.72:
                score += sim * 42.0
                reasons.append("fuzzy artist")

    # Token partition coverage: every query token assigned to its best match in title OR artist
    used_title = False
    used_artist = False
    title_hits = 0
    artist_hits = 0
    total_token_sim = 0.0
    for qt in q_toks:
        best_t = max((_token_sim(qt, tt) for tt in t_toks), default=0.0)
        best_a = max((_token_sim(qt, at) for at in a_toks), default=0.0)
        if best_t >= best_a and best_t >= 0.72:
            total_token_sim += best_t
            title_hits += 1
            used_title = True
        elif best_a >= 0.72:
            total_token_sim += best_a
            artist_hits += 1
            used_artist = True
        else:
            # Unexplained query token (e.g., 'k' missing from a song named 'Cigarettes After Sex'!)
            total_token_sim -= 0.45

    coverage = total_token_sim / len(q_toks)
    score += coverage * 65.0

    # Extra precision bonus when ALL artist tokens AND ALL title tokens are matched cleanly!
    title_full = bool(t_toks) and all(
        max((_token_sim(tt, qt) for qt in q_toks), default=0.0) >= 0.78 for tt in t_toks
    )
    artist_full = bool(a_toks) and all(
        max((_token_sim(at, qt) for qt in q_toks), default=0.0) >= 0.78 for at in a_toks
    )
    if title_full and artist_full:
        score += 55.0
        reasons.append("full title+artist partition")
    elif title_full and used_artist:
        score += 28.0
        reasons.append("exact title + artist match")
    elif used_title and used_artist:
        score += 14.0
        reasons.append("title & artist tokens matched")

    # Penalize extra unasked words in track title (prefer "K." over "K. (Live at...)" or "K. Remix")
    extra_title = max(0, len(t_toks) - title_hits)
    if extra_title > 0 and not title_full:
        score -= extra_title * 3.0

    # Strong penalty for karaoke / tribute / covers / lofi remakes unless explicitly requested
    combo = f"{title} {artist} {album}".lower()
    junk_markers = ("karaoke", "tribute", "cover version", "made famous", "lullaby", "8-bit", "piano version", "acoustic cover", "instrumental version")
    if not nlp.explicit_cover_or_remix and any(m in combo for m in junk_markers):
        score -= 45.0
        reasons.append("penalized cover/karaoke")

    # Small nudge for exact studio-album self-titled match
    if title_full and artist_full and not reasons:
        reasons.append("matched")

    return round(score, 2), ", ".join(reasons) or f"coverage={coverage:.2f}"
