from __future__ import annotations

import html
from typing import Any

# Spider-Verse / stylized comic-vector color palettes per emotion
_EMOTION_PALETTES: dict[str, tuple[str, str, str, str]] = {
    # (bg_dark, primary, secondary, highlight)
    "sadness": ("#0b1128", "#1d4ed8", "#6d28d9", "#38bdf8"),
    "heartbreak": ("#1b0c24", "#e11d48", "#6d28d9", "#fda4af"),
    "love": ("#1f0d26", "#ec4899", "#f97316", "#fde047"),
    "bittersweet": ("#12162f", "#6366f1", "#ec4899", "#fbbf24"),
    "nostalgia": ("#211520", "#f59e0b", "#db2777", "#fde68a"),
    "hope": ("#0c1d30", "#0284c7", "#f59e0b", "#fef08a"),
    "surprise": ("#120b26", "#9333ea", "#ef4444", "#22d3ee"),
    "betrayal": ("#1a080e", "#dc2626", "#4c1d95", "#fb7185"),
    "wonder": ("#06182c", "#0891b2", "#7c3aed", "#67e8f9"),
    "comfort": ("#1c1724", "#d97706", "#059669", "#fde68a"),
}

_RAIN_EMOTIONS = {"sadness", "heartbreak", "betrayal", "bittersweet", "surprise"}


def _wrap_text(text: str, max_chars: int = 30, max_lines: int = 3) -> list[str]:
    words = (text or "").split()
    if not words:
        return []
    lines: list[str] = []
    cur = ""
    for w in words:
        cand = f"{cur} {w}".strip()
        if len(cand) <= max_chars:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = w
            if len(lines) >= max_lines - 1:
                break
    if cur and len(lines) < max_lines:
        lines.append(cur)
    if len(lines) == max_lines and len(" ".join(words)) > len(" ".join(lines)):
        lines[-1] = lines[-1][: max(4, max_chars - 1)].rstrip() + "…"
    return lines


def _lit_windows_svg(highlight: str, secondary: str) -> str:
    blocks = [
        (56, 520, 32, 3), (104, 570, 26, 2), (154, 480, 40, 4),
        (214, 555, 34, 3), (266, 452, 38, 5), (322, 535, 34, 3),
        (378, 494, 42, 3), (440, 588, 36, 2), (496, 528, 30, 3),
    ]
    out: list[str] = []
    for bx, by, bw, rows in blocks:
        for r in range(rows):
            for c in range(2):
                if (r + c + bx) % 3 == 0:
                    continue
                col = highlight if (r + bx) % 2 == 0 else secondary
                out.append(
                    f'<rect x="{bx + c * 14}" y="{by + r * 20}" width="8" height="12" '
                    f'rx="1" fill="{col}" opacity="0.65"/>'
                )
    return "".join(out)


def _weather_svg(emotion: str, highlight: str, accent: str) -> str:
    parts: list[str] = []
    if emotion in _RAIN_EMOTIONS:
        for i in range(28):
            x = (i * 23 + 11) % 540
            y = (i * 67) % 680
            ln = 34 + (i % 4) * 14
            parts.append(
                f'<line x1="{x}" y1="{y}" x2="{x - 16}" y2="{y + ln}" '
                f'stroke="{highlight}" stroke-width="{1.2 if i % 3 else 2.2}" opacity="{0.22 + (i % 3) * 0.14:.2f}"/>'
            )
    else:
        for i in range(18):
            cx = (i * 37 + 19) % 520 + 10
            cy = (i * 53 + 40) % 620
            r = 4 + (i % 4) * 3.5
            col = highlight if i % 2 == 0 else accent
            parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{col}" opacity="0.45"/>')
            parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r * 2.1}" fill="{col}" opacity="0.12"/>')
    return "".join(parts)


def _character_svg(cx: float, cy: float, scale: float, rim: str, secondary: str, scarf_dir: int = 1, eyes: bool = True) -> str:
    s = scale
    scarf_x = cx + 68 * s * scarf_dir
    eye_svg = ""
    if eyes:
        eye_svg = (
            f'<polygon points="{cx - 16*s},{cy - 44*s} {cx - 4*s},{cy - 46*s} {cx - 6*s},{cy - 40*s} {cx - 15*s},{cy - 40*s}" fill="#ffffff"/>'
            f'<polygon points="{cx + 4*s},{cy - 46*s} {cx + 16*s},{cy - 44*s} {cx + 15*s},{cy - 40*s} {cx + 6*s},{cy - 40*s}" fill="#ffffff"/>'
        )
    return (
        f'<g>'
        # Chromatic offset shadow silhouette
        f'<circle cx="{cx - 5*s}" cy="{cy - 40*s}" r="{36*s}" fill="{secondary}" opacity="0.5"/>'
        # Flowing wind scarf ribbon
        f'<path d="M{cx - 8*s},{cy - 8*s} Q{cx + 28*s*scarf_dir},{cy - 20*s} {scarf_x},{cy - 2*s} '
        f'L{scarf_x - 8*s*scarf_dir},{cy + 14*s} Q{cx + 24*s*scarf_dir},{cy + 2*s} {cx - 4*s},{cy + 10*s} Z" '
        f'fill="{secondary}" stroke="{rim}" stroke-width="2"/>'
        # Main stylized bust + head
        f'<circle cx="{cx}" cy="{cy - 42*s}" r="{35*s}" fill="#080c18" stroke="{rim}" stroke-width="3.5"/>'
        f'<path d="M{cx - 32*s},{cy - 62*s} Q{cx},{cy - 92*s} {cx + 34*s},{cy - 56*s} L{cx + 22*s},{cy - 50*s} Q{cx},{cy - 66*s} {cx - 24*s},{cy - 48*s} Z" fill="#0d1428" stroke="{rim}" stroke-width="2"/>'
        f'<path d="M{cx - 64*s},{cy + 128*s} Q{cx},{cy - 18*s} {cx + 64*s},{cy + 128*s} Z" fill="#0c1224" stroke="{rim}" stroke-width="3.5"/>'
        f'{eye_svg}'
        f'</g>'
    )


def render_scene_svg(
    *,
    scene: dict[str, Any],
    story_title: str,
    emotion: str,
    visual_style: str = "spider_vector",
) -> str:
    """Render a rich 9:16 (540x960) Spider-Verse comic-vector storyboard preview frame."""
    bg, primary, secondary, highlight = _EMOTION_PALETTES.get(emotion, _EMOTION_PALETTES["bittersweet"])
    idx = int(scene.get("scene_index", 1))
    phase = str(scene.get("phase", "build"))
    start_s = float(scene.get("start_sec", 0.0))
    end_s = float(scene.get("end_sec", 0.0))
    song_vol = int(scene.get("song_volume_pct", 30))
    vo_vol = int(scene.get("voiceover_volume_pct", 0 if scene.get("is_song_outro") else 100))
    is_outro = bool(scene.get("is_song_outro", False))
    ost = str(scene.get("on_screen_text") or "")
    lyric_cue = str(scene.get("lyric_cue") or "")
    cam = str(scene.get("camera_motion") or "")

    phase_label = "SONG FULL OUTRO" if is_outro else phase.upper()
    accent_bar = "#10b981" if is_outro else ("#facc15" if phase == "twist" else ("#ec4899" if phase == "hook" else primary))

    lines_svg: list[str] = []
    if phase in {"hook", "twist"}:
        for i in range(20):
            angle_x = (i * 40) - 90
            lines_svg.append(
                f'<polygon points="270,410 {angle_x},0 {angle_x + 15},0" fill="{highlight}" opacity="0.14"/>'
                f'<polygon points="270,410 {angle_x},960 {angle_x + 17},960" fill="{accent_bar}" opacity="0.11"/>'
            )
    else:
        for i in range(7):
            x = -80 + i * 115
            lines_svg.append(
                f'<polygon points="{x},0 {x + 52},0 {x - 130},960 {x - 190},960" fill="{highlight}" opacity="0.07"/>'
            )

    # Multi-layer skyline + lit window grid
    far_skyline = (
        '<path d="M0,700 L0,520 L60,520 L60,440 L120,440 L120,560 L185,560 L185,390 '
        'L248,390 L248,480 L320,480 L320,375 L385,375 L385,500 L452,500 L452,430 L540,430 L540,700 Z" '
        f'fill="#0b1024" opacity="0.58"/>'
    )
    skyline = (
        '<path d="M0,700 L0,560 L48,560 L48,505 L96,505 L96,600 L142,600 L142,465 '
        'L204,465 L204,540 L256,540 L256,435 L312,435 L312,520 L368,520 L368,478 '
        'L430,478 L430,575 L488,575 L488,515 L540,515 L540,700 Z" '
        f'fill="#060913" stroke="{highlight}" stroke-width="2" stroke-opacity="0.45"/>'
    )
    windows = _lit_windows_svg(highlight, secondary)
    weather = _weather_svg(emotion, highlight, accent_bar)

    # Equalizer/soundwave ring visual for outro or hook
    wave_svg = ""
    if is_outro:
        wave_svg = (
            f'<circle cx="270" cy="390" r="175" fill="url(#glow)"/>'
            f'<circle cx="270" cy="390" r="138" fill="none" stroke="{highlight}" stroke-width="3" stroke-dasharray="16 10"/>'
            f'<circle cx="270" cy="390" r="108" fill="none" stroke="{accent_bar}" stroke-width="4" opacity="0.8"/>'
        )
        for i in range(18):
            bx = 78 + i * 22
            bh = 18 + ((i * 29) % 44)
            wave_svg += f'<rect x="{bx}" y="{692 - bh}" width="12" height="{bh}" rx="4" fill="{accent_bar}" opacity="0.72"/>'

    if phase == "setup":
        chars_svg = (
            _character_svg(178, 566, 0.92, highlight, secondary, scarf_dir=-1)
            + _character_svg(366, 574, 0.88, accent_bar, primary, scarf_dir=1)
        )
    elif phase == "twist":
        chars_svg = (
            f'<g transform="rotate(-4 270 490)">'
            f'<rect x="52" y="258" width="436" height="340" rx="8" fill="rgba(4,7,16,0.45)" stroke="{highlight}" stroke-width="5"/>'
            f'<line x1="286" y1="258" x2="246" y2="598" stroke="{accent_bar}" stroke-width="7"/>'
            + _character_svg(172, 470, 0.92, highlight, "#ff2a85", scarf_dir=-1)
            + _character_svg(370, 476, 0.92, accent_bar, "#22d3ee", scarf_dir=1)
            + f'</g>'
        )
    else:
        chars_svg = _character_svg(270, 564, 1.08, highlight if not is_outro else "#34d399", secondary, scarf_dir=1)

    ost_lines = _wrap_text(ost, max_chars=28, max_lines=3)
    ost_svg = "".join(
        f'<text x="270" y="{758 + i * 32}" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" '
        f'font-size="25" font-weight="900" fill="#05070e" transform="translate(2,2)">{html.escape(ln)}</text>'
        f'<text x="270" y="{758 + i * 32}" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" '
        f'font-size="25" font-weight="900" fill="#ffffff">{html.escape(ln)}</text>'
        for i, ln in enumerate(ost_lines)
    )

    lyric_svg = ""
    if lyric_cue:
        l_short = html.escape(lyric_cue[:50] + ("…" if len(lyric_cue) > 50 else ""))
        lyric_svg = (
            f'<rect x="38" y="852" width="464" height="36" rx="18" fill="rgba(5,8,18,0.86)" '
            f'stroke="{highlight}" stroke-width="1.5"/>'
            f'<text x="270" y="875" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" '
            f'font-size="14" font-weight="700" fill="{highlight}">♪ {l_short}</text>'
        )

    style_tag = "SPIDER-VERSE VECTOR" if visual_style == "spider_vector" else visual_style.replace("_", " ").upper()

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 540 960" width="540" height="960">'
        f'<defs>'
        f'<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0%" stop-color="{bg}"/>'
        f'<stop offset="52%" stop-color="{primary}" stop-opacity="0.78"/>'
        f'<stop offset="100%" stop-color="{secondary}" stop-opacity="0.92"/>'
        f'</linearGradient>'
        f'<radialGradient id="glow" cx="50%" cy="50%" r="50%">'
        f'<stop offset="0%" stop-color="{highlight}" stop-opacity="0.72"/>'
        f'<stop offset="100%" stop-color="{primary}" stop-opacity="0"/>'
        f'</radialGradient>'
        f'<pattern id="halftone" width="12" height="12" patternUnits="userSpaceOnUse">'
        f'<circle cx="4" cy="4" r="1.9" fill="#ffffff" opacity="0.11"/>'
        f'</pattern>'
        f'</defs>'
        f'<rect width="540" height="960" fill="url(#bg)"/>'
        f'<rect width="540" height="960" fill="url(#halftone)"/>'
        f'{"".join(lines_svg)}'
        f'{far_skyline}'
        f'{skyline}'
        f'{windows}'
        f'{wave_svg}'
        f'{chars_svg}'
        f'{weather}'
        f'<rect x="14" y="14" width="512" height="932" rx="26" fill="none" stroke="{highlight}" stroke-width="3" stroke-opacity="0.5"/>'
        f'<rect x="19" y="19" width="502" height="922" rx="24" fill="none" stroke="{accent_bar}" stroke-width="2" stroke-opacity="0.6"/>'
        f'<rect x="34" y="38" width="218" height="38" rx="19" fill="{accent_bar}"/>'
        f'<text x="143" y="62" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" '
        f'font-size="14" font-weight="900" fill="#090c16">SCENE {idx} · {html.escape(phase_label)}</text>'
        f'<rect x="376" y="38" width="130" height="38" rx="19" fill="rgba(5,8,18,0.8)" stroke="{highlight}" stroke-width="1.5"/>'
        f'<text x="441" y="62" text-anchor="middle" font-family="Consolas, monospace" font-size="14" font-weight="700" fill="#ffffff">{start_s:.1f}–{end_s:.1f}s</text>'
        f'<text x="38" y="116" font-family="Segoe UI, Arial, sans-serif" font-size="22" font-weight="900" fill="#05070e" transform="translate(2,2)">{html.escape(story_title[:34])}</text>'
        f'<text x="38" y="116" font-family="Segoe UI, Arial, sans-serif" font-size="22" font-weight="900" fill="#ffffff">{html.escape(story_title[:34])}</text>'
        f'<text x="38" y="140" font-family="Consolas, monospace" font-size="11" font-weight="700" fill="{highlight}">{html.escape(style_tag)} · {html.escape(cam[:38])}</text>'
        f'<rect x="28" y="708" width="484" height="196" rx="22" fill="rgba(7,10,20,0.84)" stroke="{accent_bar}" stroke-width="2.5"/>'
        f'{ost_svg}'
        f'{lyric_svg}'
        f'<text x="40" y="925" font-family="Consolas, monospace" font-size="13" font-weight="700" fill="#e2e8f0">VO {vo_vol}%</text>'
        f'<rect x="108" y="914" width="140" height="12" rx="6" fill="#1e293b"/>'
        f'<rect x="108" y="914" width="{int(1.4 * vo_vol)}" height="12" rx="6" fill="#f472b6"/>'
        f'<text x="278" y="925" font-family="Consolas, monospace" font-size="13" font-weight="700" fill="#e2e8f0">SONG {song_vol}%</text>'
        f'<rect x="362" y="914" width="140" height="12" rx="6" fill="#1e293b"/>'
        f'<rect x="362" y="914" width="{int(1.4 * song_vol)}" height="12" rx="6" fill="#34d399"/>'
        f'</svg>'
    )
