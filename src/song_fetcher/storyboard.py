from __future__ import annotations

import html
from typing import Any

# Spider-Verse / stylized comic-vector color palettes per emotion
_EMOTION_PALETTES: dict[str, tuple[str, str, str, str]] = {
    # (bg_dark, primary, secondary, highlight)
    "sadness": ("#0c1228", "#2563eb", "#7c3aed", "#38bdf8"),
    "heartbreak": ("#1a0d24", "#e11d48", "#6d28d9", "#fda4af"),
    "love": ("#1c0f24", "#ec4899", "#f97316", "#fde047"),
    "bittersweet": ("#13172e", "#6366f1", "#ec4899", "#fbbf24"),
    "nostalgia": ("#1d1522", "#f59e0b", "#db2777", "#fde68a"),
    "hope": ("#0e1b2d", "#0ea5e9", "#f59e0b", "#fef08a"),
    "surprise": ("#110c24", "#a855f7", "#ef4444", "#22d3ee"),
    "betrayal": ("#16090e", "#dc2626", "#4c1d95", "#fb7185"),
    "wonder": ("#07182c", "#06b6d4", "#8b5cf6", "#67e8f9"),
    "comfort": ("#1a1726", "#f59e0b", "#10b981", "#fde68a"),
}


def _wrap_text(text: str, max_chars: int = 34, max_lines: int = 3) -> list[str]:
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


def render_scene_svg(
    *,
    scene: dict[str, Any],
    story_title: str,
    emotion: str,
    visual_style: str = "spider_vector",
) -> str:
    """Render a stylized 9:16 (540x960) comic-vector storyboard preview frame as valid SVG."""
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

    # Phase-specific dramatic backdrop accents
    phase_label = "SONG FULL OUTRO" if is_outro else phase.upper()
    accent_bar = "#10b981" if is_outro else ("#facc15" if phase == "twist" else ("#ec4899" if phase == "hook" else primary))

    # Kinetic comic speed lines for hook/twist, calm diagonal light shafts for outro/setup
    lines_svg: list[str] = []
    if phase in {"hook", "twist"}:
        for i in range(18):
            angle_x = (i * 42) - 80
            lines_svg.append(
                f'<polygon points="270,410 {angle_x},0 {angle_x + 16},0" fill="{highlight}" opacity="0.11"/>'
            )
            lines_svg.append(
                f'<polygon points="270,410 {angle_x},960 {angle_x + 18},960" fill="{primary}" opacity="0.10"/>'
            )
    else:
        for i in range(6):
            x = -60 + i * 130
            lines_svg.append(
                f'<polygon points="{x},0 {x + 56},0 {x - 120},960 {x - 180},960" fill="{highlight}" opacity="0.06"/>'
            )

    # Geometric Spider-Verse style skyline silhouette
    skyline = (
        '<path d="M0,700 L0,560 L48,560 L48,505 L96,505 L96,600 L142,600 L142,465 '
        'L204,465 L204,540 L256,540 L256,435 L312,435 L312,520 L368,520 L368,478 '
        'L430,478 L430,575 L488,575 L488,515 L540,515 L540,700 Z" '
        f'fill="#070a14" stroke="{highlight}" stroke-width="2" stroke-opacity="0.35"/>'
    )

    # Stylized vector character silhouette(s) — evolves per phase
    if phase == "setup":
        chars_svg = (
            f'<g stroke="{highlight}" stroke-width="3">'
            f'<circle cx="195" cy="510" r="34" fill="#0d111f"/>'
            f'<path d="M135,690 Q195,555 255,690 Z" fill="#13192f"/>'
            f'<circle cx="348" cy="520" r="31" fill="#0d111f"/>'
            f'<path d="M294,690 Q348,565 402,690 Z" fill="#1c1430"/>'
            f'</g>'
        )
    elif phase == "twist":
        chars_svg = (
            f'<g transform="rotate(-5 270 500)">'
            f'<rect x="65" y="290" width="410" height="310" fill="none" stroke="{highlight}" stroke-width="5"/>'
            f'<line x1="270" y1="290" x2="225" y2="600" stroke="{accent_bar}" stroke-width="6"/>'
            f'<circle cx="168" cy="430" r="46" fill="#090c18" stroke="{highlight}" stroke-width="4"/>'
            f'<circle cx="372" cy="430" r="46" fill="#090c18" stroke="{primary}" stroke-width="4"/>'
            f'<polygon points="150,425 186,422 178,434 152,434" fill="{highlight}"/>'
            f'<polygon points="354,422 390,425 388,434 362,434" fill="{accent_bar}"/>'
            f'</g>'
        )
    elif is_outro:
        chars_svg = (
            f'<g>'
            f'<circle cx="270" cy="390" r="145" fill="url(#glow)"/>'
            f'<circle cx="270" cy="390" r="108" fill="none" stroke="{highlight}" stroke-width="3" stroke-dasharray="14 10"/>'
            f'<circle cx="270" cy="505" r="38" fill="#070a14" stroke="{highlight}" stroke-width="3.5"/>'
            f'<path d="M196,700 Q270,548 344,700 Z" fill="#0a0f1f" stroke="{accent_bar}" stroke-width="3.5"/>'
            f'</g>'
        )
    else:
        chars_svg = (
            f'<g>'
            f'<circle cx="274" cy="492" r="44" fill="#090c18" stroke="{primary}" stroke-width="4" transform="translate(-4,2)"/>'
            f'<circle cx="270" cy="490" r="44" fill="#090c18" stroke="{highlight}" stroke-width="3.5"/>'
            f'<path d="M188,690 Q270,536 352,690 Z" fill="#0e1428" stroke="{highlight}" stroke-width="3"/>'
            f'</g>'
        )

    ost_lines = _wrap_text(ost, max_chars=30, max_lines=3)
    ost_svg = "".join(
        f'<text x="270" y="{758 + i * 32}" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" '
        f'font-size="25" font-weight="800" fill="#05070e" transform="translate(2,2)">{html.escape(ln)}</text>'
        f'<text x="270" y="{758 + i * 32}" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" '
        f'font-size="25" font-weight="800" fill="#ffffff">{html.escape(ln)}</text>'
        for i, ln in enumerate(ost_lines)
    )

    lyric_svg = ""
    if lyric_cue:
        l_short = html.escape(lyric_cue[:52] + ("…" if len(lyric_cue) > 52 else ""))
        lyric_svg = (
            f'<rect x="38" y="852" width="464" height="36" rx="18" fill="rgba(5,8,18,0.82)" '
            f'stroke="{highlight}" stroke-width="1.5"/>'
            f'<text x="270" y="875" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" '
            f'font-size="15" font-weight="600" fill="{highlight}">♪ {l_short}</text>'
        )

    style_tag = "SPIDER-VERSE VECTOR" if visual_style == "spider_vector" else visual_style.replace("_", " ").upper()

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 540 960" width="540" height="960">'
        f'<defs>'
        f'<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0%" stop-color="{bg}"/>'
        f'<stop offset="55%" stop-color="{primary}" stop-opacity="0.72"/>'
        f'<stop offset="100%" stop-color="{secondary}" stop-opacity="0.88"/>'
        f'</linearGradient>'
        f'<radialGradient id="glow" cx="50%" cy="50%" r="50%">'
        f'<stop offset="0%" stop-color="{highlight}" stop-opacity="0.65"/>'
        f'<stop offset="100%" stop-color="{primary}" stop-opacity="0"/>'
        f'</radialGradient>'
        f'<pattern id="halftone" width="12" height="12" patternUnits="userSpaceOnUse">'
        f'<circle cx="4" cy="4" r="1.8" fill="#ffffff" opacity="0.10"/>'
        f'</pattern>'
        f'</defs>'
        f'<rect width="540" height="960" fill="url(#bg)"/>'
        f'<rect width="540" height="960" fill="url(#halftone)"/>'
        f'{"".join(lines_svg)}'
        f'{skyline}'
        f'{chars_svg}'
        # Chromatic comic border frame
        f'<rect x="14" y="14" width="512" height="932" rx="26" fill="none" stroke="{highlight}" stroke-width="2.5" stroke-opacity="0.45"/>'
        f'<rect x="18" y="18" width="504" height="924" rx="24" fill="none" stroke="{secondary}" stroke-width="1.5" stroke-opacity="0.45"/>'
        # Top phase pill + timecode
        f'<rect x="34" y="38" width="210" height="38" rx="19" fill="{accent_bar}"/>'
        f'<text x="139" y="62" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" '
        f'font-size="14" font-weight="900" fill="#090c16">SCENE {idx} · {html.escape(phase_label)}</text>'
        f'<rect x="376" y="38" width="130" height="38" rx="19" fill="rgba(5,8,18,0.75)" stroke="{highlight}" stroke-width="1.5"/>'
        f'<text x="441" y="62" text-anchor="middle" font-family="Consolas, monospace" font-size="14" font-weight="700" fill="#ffffff">{start_s:.1f}–{end_s:.1f}s</text>'
        # Title & style badge
        f'<text x="38" y="116" font-family="Segoe UI, Arial, sans-serif" font-size="22" font-weight="900" fill="#05070e" transform="translate(2,2)">{html.escape(story_title[:34])}</text>'
        f'<text x="38" y="116" font-family="Segoe UI, Arial, sans-serif" font-size="22" font-weight="900" fill="#ffffff">{html.escape(story_title[:34])}</text>'
        f'<text x="38" y="140" font-family="Consolas, monospace" font-size="12" font-weight="700" fill="{highlight}">{html.escape(style_tag)} · {html.escape(cam[:34])}</text>'
        # Bottom caption panel
        f'<rect x="28" y="708" width="484" height="196" rx="22" fill="rgba(7,10,20,0.80)" stroke="{accent_bar}" stroke-width="2.5"/>'
        f'{ost_svg}'
        f'{lyric_svg}'
        # Bottom audio mix bar (VO vs SONG)
        f'<text x="40" y="925" font-family="Consolas, monospace" font-size="13" font-weight="700" fill="#e2e8f0">VO {vo_vol}%</text>'
        f'<rect x="108" y="914" width="140" height="12" rx="6" fill="#1e293b"/>'
        f'<rect x="108" y="914" width="{int(1.4 * vo_vol)}" height="12" rx="6" fill="#f472b6"/>'
        f'<text x="278" y="925" font-family="Consolas, monospace" font-size="13" font-weight="700" fill="#e2e8f0">SONG {song_vol}%</text>'
        f'<rect x="362" y="914" width="140" height="12" rx="6" fill="#1e293b"/>'
        f'<rect x="362" y="914" width="{int(1.4 * song_vol)}" height="12" rx="6" fill="#34d399"/>'
        f'</svg>'
    )
