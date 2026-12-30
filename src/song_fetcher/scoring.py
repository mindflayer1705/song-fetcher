from __future__ import annotations

import re

from .models import TrackCandidate
from .quality import estimate_bitrate_kbps, normalize_format, select_best_variant

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokenize(text: str) -> set[str]:
    return set(_TOKEN_RE.findall((text or "").lower()))


def parse_license(license_code_or_url: str) -> tuple[str, bool, bool]:
    """Normalize a license string/URL into (license_name, commercial_allowed, requires_attribution)."""
    raw = (license_code_or_url or "").strip().lower()
    if not raw:
        return ("Unknown", False, True)

    if any(k in raw for k in ("cc0", "publicdomain/zero", "public domain zero", "zero/")):
        return ("CC0 1.0", True, False)
    if any(k in raw for k in ("publicdomain/mark", "pdm", "public domain")):
        return ("Public Domain", True, False)
    if "by-nc-nd" in raw or ("nc" in raw.split("/") and "nd" in raw.split("/")):
        return ("CC BY-NC-ND", False, True)
    if "by-nc-sa" in raw or ("nc" in raw.split("/") and "sa" in raw.split("/")):
        return ("CC BY-NC-SA", False, True)
    if "by-nc" in raw or "noncommercial" in raw:
        return ("CC BY-NC", False, True)
    if "by-nd" in raw:
        return ("CC BY-ND", True, True)
    if "by-sa" in raw or "sharealike" in raw:
        return ("CC BY-SA", True, True)
    if "by" in raw.split("/") or "by" in raw.split("-") or "attribution" in raw or raw == "by":
        return ("CC BY", True, True)
    if "creativecommons.org" in raw:
        return (raw.replace("https://", "").replace("http://", ""), "nc" not in raw, True)

    return (license_code_or_url.strip(), False, True)


def score_candidate(
    candidate: TrackCandidate,
    query: str,
    *,
    preferred_format: str = "mp3",
    max_lossy_bitrate_kbps: int = 320,
    transcode_from_lossless: bool = True,
    min_duration_sec: float | None = None,
    max_duration_sec: float | None = None,
    target_duration_sec: float | None = None,
    commercial_only: bool = False,
) -> float:
    """Compute a 0..100+ composite score balancing relevance, duration, quality, and license."""
    if commercial_only and not candidate.commercial_allowed:
        candidate.score = -1.0
        candidate.score_breakdown = {"rejected_license": -1.0}
        return -1.0

    best_variant = select_best_variant(
        candidate.variants,
        preferred_format=preferred_format,
        max_lossy_bitrate_kbps=max_lossy_bitrate_kbps,
        transcode_from_lossless=transcode_from_lossless,
        duration_sec=candidate.duration_sec,
    )
    if best_variant is None:
        candidate.score = -1.0
        candidate.score_breakdown = {"rejected_no_variant": -1.0}
        return -1.0

    # 1. Text relevance (0..45)
    q_tokens = _tokenize(query)
    title_tokens = _tokenize(candidate.title)
    meta_tokens = _tokenize(f"{candidate.artist} {' '.join(candidate.tags)}")
    all_tokens = title_tokens | meta_tokens

    if q_tokens:
        title_hit = len(q_tokens & title_tokens) / len(q_tokens)
        any_hit = len(q_tokens & all_tokens) / len(q_tokens)
        phrase_bonus = 8.0 if query.strip().lower() in candidate.title.lower() else 0.0
        relevance = (title_hit * 25.0) + (any_hit * 12.0) + phrase_bonus
    else:
        relevance = 20.0

    # 2. Duration fit (0..20)
    dur = candidate.duration_sec
    duration_score = 10.0
    if dur is not None:
        if min_duration_sec is not None and dur < min_duration_sec:
            gap = min_duration_sec - dur
            duration_score = max(-15.0, 5.0 - gap * 0.3)
        elif max_duration_sec is not None and dur > max_duration_sec:
            gap = dur - max_duration_sec
            duration_score = max(-15.0, 5.0 - gap * 0.1)
        elif target_duration_sec is not None and target_duration_sec > 0:
            ratio = min(dur, target_duration_sec) / max(dur, target_duration_sec)
            duration_score = 20.0 * ratio
        elif 20.0 <= dur <= 420.0:
            # Sweet spot for background/video songs
            duration_score = 18.0
        elif dur < 8.0:
            # Likely a tiny sound effect rather than a song
            duration_score = -10.0
        else:
            duration_score = 12.0

    # 3. Audio quality (0..30) — rewards max lossy bitrate or lossless master for 320k transcode
    fmt = normalize_format(best_variant.format)
    if best_variant.is_lossless and transcode_from_lossless:
        quality_score = 30.0  # Single-gen transcode from lossless -> true max lossy quality!
    else:
        br = estimate_bitrate_kbps(best_variant, dur)
        quality_score = min(28.0, (br / 320.0) * 28.0)
        if fmt == normalize_format(preferred_format):
            quality_score += 2.0

    # 4. License friendliness (0..10)
    if candidate.commercial_allowed and not candidate.requires_attribution:
        license_score = 10.0
    elif candidate.commercial_allowed:
        license_score = 7.0
    elif candidate.license_name and candidate.license_name != "Unknown":
        license_score = 3.0
    else:
        license_score = 0.0

    total = round(relevance + duration_score + quality_score + license_score, 2)
    candidate.score = total
    candidate.score_breakdown = {
        "relevance": round(relevance, 2),
        "duration": round(duration_score, 2),
        "quality": round(quality_score, 2),
        "license": round(license_score, 2),
    }
    return total


def rank_candidates(candidates: list[TrackCandidate], query: str, **kwargs) -> list[TrackCandidate]:
    """Score, filter out rejected entries, and sort candidates best-first."""
    scored: list[TrackCandidate] = []
    for c in candidates:
        if score_candidate(c, query, **kwargs) >= 0:
            scored.append(c)
    scored.sort(key=lambda c: c.score, reverse=True)
    return scored
