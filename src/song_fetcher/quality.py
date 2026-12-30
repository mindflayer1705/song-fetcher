from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from mutagen import File as MutagenFile

from .models import AudioSpecs, AudioVariant

LOSSY_FORMATS = {"mp3", "m4a", "aac", "ogg", "oga", "opus", "webm", "wma"}
LOSSLESS_FORMATS = {"flac", "wav", "wave", "aiff", "aif", "alac", "ape", "wv", "ldac", "dsd", "dsf", "dff", "pcm"}
# Reject container/codec formats that are explicitly undesired as final outputs
REJECTED_FINAL_FORMATS = LOSSLESS_FORMATS | {"mid", "midi"}

# Typical bitrate efficiency estimates when provider omits exact bitrate
DEFAULT_FORMAT_BITRATE_KBPS: dict[str, int] = {
    "mp3": 192,
    "m4a": 256,
    "aac": 256,
    "opus": 160,
    "ogg": 192,
    "oga": 192,
    "webm": 160,
    "flac": 900,
    "wav": 1411,
    "aiff": 1411,
    "alac": 900,
}

# Perceptual codec efficiency multipliers for ranking when comparing lossy variants
CODEC_EFFICIENCY_BONUS: dict[str, float] = {
    "opus": 1.30,
    "aac": 1.20,
    "m4a": 1.20,
    "ogg": 1.15,
    "oga": 1.15,
    "mp3": 1.00,
    "webm": 1.15,
}


def normalize_format(fmt_or_filename: str) -> str:
    """Normalize format strings or filenames into a canonical lowercase format key."""
    raw = (fmt_or_filename or "").strip().lower()
    if not raw:
        return ""
    if "mp32" in raw or "vbr mp3" in raw or "320kbps mp3" in raw or "256kbps mp3" in raw or "128kbps mp3" in raw:
        return "mp3"
    if "flac" in raw:
        return "flac"
    if "ogg vorbis" in raw or raw.endswith(".ogg") or raw == "ogg":
        return "ogg"
    if raw.endswith(".oga") or raw == "oga":
        return "oga"
    if "opus" in raw:
        return "opus"
    if "alac" in raw:
        return "alac"
    if "aac" in raw or raw.endswith(".m4a") or raw == "m4a":
        return "m4a"
    if "ldac" in raw:
        return "ldac"
    if "wave" in raw or raw.endswith(".wav") or raw == "wav":
        return "wav"
    if "aiff" in raw or raw.endswith(".aif"):
        return "aiff"
    if "mp3" in raw or "mpeg" in raw:
        return "mp3"
    if "." in raw:
        return raw.rsplit(".", 1)[-1].split("?", 1)[0]
    return raw


def is_lossless_format(fmt: str) -> bool:
    return normalize_format(fmt) in LOSSLESS_FORMATS


def estimate_bitrate_kbps(variant: AudioVariant, duration_sec: float | None = None) -> int:
    """Return known bitrate or estimate it from file size/duration or format default."""
    if variant.bitrate_kbps and variant.bitrate_kbps > 0:
        return int(variant.bitrate_kbps)
    if variant.size_bytes and duration_sec and duration_sec > 1.0:
        estimated = int((variant.size_bytes * 8) / duration_sec / 1000)
        if 32 <= estimated <= 4000:
            return estimated
    return DEFAULT_FORMAT_BITRATE_KBPS.get(normalize_format(variant.format), 128)


def effective_lossy_score(variant: AudioVariant, duration_sec: float | None = None, preferred_format: str = "mp3") -> float:
    """Higher is better perceptual lossy quality."""
    br = estimate_bitrate_kbps(variant, duration_sec)
    fmt = normalize_format(variant.format)
    # Cap raw bitrate contribution at 320 kbps for lossy ranking
    capped = min(br, 320)
    eff = capped * CODEC_EFFICIENCY_BONUS.get(fmt, 0.95)
    # Small nudge for already matching the target container to avoid unnecessary re-encode
    if fmt == normalize_format(preferred_format) or (preferred_format == "m4a" and fmt == "aac"):
        eff += 12.0
    # Slight penalty for very low bitrate streams
    if br < 128:
        eff -= 40.0
    return eff


def select_best_variant(
    variants: list[AudioVariant],
    *,
    preferred_format: str = "mp3",
    max_lossy_bitrate_kbps: int = 320,
    transcode_from_lossless: bool = True,
    duration_sec: float | None = None,
) -> AudioVariant | None:
    """Choose the best variant to deliver MAXIMUM LOSSY quality (never final FLAC/LDAC).

    Strategy:
    1. Separate valid lossy variants from lossless masters (skipping MIDI/LDAC/unknown junk).
    2. If `transcode_from_lossless` is enabled and a lossless master (FLAC/WAV/AIFF/ALAC)
       exists, use it as a temporary single-generation master whenever:
         - no lossy variant exists, OR
         - the best lossy variant is below `max_lossy_bitrate_kbps - 32` kbps
           (e.g. < 288 kbps when targeting 320 kbps MP3).
       The caller MUST transcode the temp lossless file and delete it immediately.
    3. Otherwise return the highest perceptual-quality lossy variant.
    """
    if not variants:
        return None

    lossy: list[AudioVariant] = []
    lossless_masters: list[AudioVariant] = []

    for v in variants:
        fmt = normalize_format(v.format)
        if fmt == "ldac" or fmt in {"mid", "midi"}:
            continue
        if v.is_lossless or fmt in LOSSLESS_FORMATS:
            if fmt in {"flac", "wav", "wave", "aiff", "aif", "alac"}:
                lossless_masters.append(v)
        elif fmt in LOSSY_FORMATS:
            lossy.append(v)

    best_lossy: AudioVariant | None = None
    best_lossy_br = 0
    if lossy:
        best_lossy = max(
            lossy,
            key=lambda v: effective_lossy_score(v, duration_sec=duration_sec, preferred_format=preferred_format),
        )
        best_lossy_br = estimate_bitrate_kbps(best_lossy, duration_sec)

    if transcode_from_lossless and lossless_masters:
        threshold = max(128, max_lossy_bitrate_kbps - 32)
        if best_lossy is None or best_lossy_br < threshold:
            # Prefer FLAC (smaller download, bit-exact) over huge WAV/AIFF
            priority = {"flac": 3, "alac": 2, "wav": 1, "wave": 1, "aiff": 1, "aif": 1}
            best_master = max(
                lossless_masters,
                key=lambda v: (priority.get(normalize_format(v.format), 0), -(v.size_bytes or 0)),
            )
            return best_master

    return best_lossy


def get_ffmpeg_binary() -> str | None:
    """Locate ffmpeg on PATH, or fall back to the bundled imageio-ffmpeg binary."""
    system_ffmpeg = shutil.which("ffmpeg")
    if system_ffmpeg:
        return system_ffmpeg
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def transcode_to_max_lossy(
    src_path: Path,
    dst_path: Path,
    *,
    target_format: str = "mp3",
    bitrate_kbps: int = 320,
    title: str | None = None,
    artist: str | None = None,
    comment: str | None = None,
) -> Path:
    """Transcode any audio file into maximum lossy quality in `target_format`.

    Supported targets:
    - mp3:  libmp3lame CBR (default 320k)
    - m4a:  AAC-LC (capped safely at 256k-320k) with faststart
    - opus: libopus VBR (default up to 256k, compression level 10)
    - ogg:  libvorbis high quality (-q:a 9 ~ 320k VBR)
    """
    ffmpeg = get_ffmpeg_binary()
    if not ffmpeg:
        raise RuntimeError(
            "ffmpeg is not available. Install imageio-ffmpeg or add ffmpeg to PATH."
        )

    fmt = normalize_format(target_format)
    br = max(96, min(320, int(bitrate_kbps)))
    dst_path.parent.mkdir(parents=True, exist_ok=True)

    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(src_path), "-vn"]

    if fmt == "mp3":
        cmd += ["-c:a", "libmp3lame", "-b:a", f"{br}k", "-ar", "44100", "-ac", "2", "-id3v2_version", "3"]
    elif fmt == "m4a":
        aac_br = min(br, 256)
        cmd += ["-c:a", "aac", "-b:a", f"{aac_br}k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart"]
    elif fmt == "opus":
        opus_br = min(br, 256)
        cmd += ["-c:a", "libopus", "-b:a", f"{opus_br}k", "-vbr", "on", "-compression_level", "10", "-ar", "48000", "-ac", "2"]
    elif fmt == "ogg":
        if br >= 256:
            cmd += ["-c:a", "libvorbis", "-q:a", "9", "-ar", "44100", "-ac", "2"]
        elif br >= 192:
            cmd += ["-c:a", "libvorbis", "-q:a", "7", "-ar", "44100", "-ac", "2"]
        else:
            cmd += ["-c:a", "libvorbis", "-b:a", f"{br}k", "-ar", "44100", "-ac", "2"]
    else:
        raise ValueError(f"Unsupported lossy target format: {fmt}")

    if title:
        cmd += ["-metadata", f"title={title}"]
    if artist:
        cmd += ["-metadata", f"artist={artist}"]
    if comment:
        cmd += ["-metadata", f"comment={comment}"]

    cmd.append(str(dst_path))

    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"ffmpeg transcode failed ({proc.returncode}): {err}")
    if not dst_path.exists() or dst_path.stat().st_size == 0:
        raise RuntimeError("ffmpeg produced an empty output file.")
    return dst_path


def inspect_audio_file(path: Path, transcoded_from: str | None = None) -> AudioSpecs:
    """Measure real audio properties of a downloaded/transcoded file using mutagen."""
    size_bytes = path.stat().st_size
    ext = normalize_format(path.suffix.lstrip("."))
    bitrate_kbps: int | None = None
    sample_rate: int | None = None
    channels: int | None = None
    duration_sec: float | None = None
    codec = ext

    try:
        audio = MutagenFile(str(path))
        if audio is not None and getattr(audio, "info", None) is not None:
            info = audio.info
            if getattr(info, "bitrate", None):
                bitrate_kbps = int(round(info.bitrate / 1000))
            if getattr(info, "sample_rate", None):
                sample_rate = int(info.sample_rate)
            if getattr(info, "channels", None):
                channels = int(info.channels)
            if getattr(info, "length", None):
                duration_sec = round(float(info.length), 2)
            codec_name = type(info).__name__.replace("Info", "").lower()
            if codec_name:
                codec = codec_name
    except Exception:
        pass

    if bitrate_kbps is None and duration_sec and duration_sec > 0:
        bitrate_kbps = int(round((size_bytes * 8) / duration_sec / 1000))

    return AudioSpecs(
        format=ext,
        codec=codec,
        bitrate_kbps=bitrate_kbps,
        sample_rate=sample_rate,
        channels=channels,
        duration_sec=duration_sec,
        size_bytes=size_bytes,
        is_lossless=ext in LOSSLESS_FORMATS,
        transcoded_from=transcoded_from,
    )
