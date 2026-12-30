from __future__ import annotations

import math
import struct
import wave
from pathlib import Path

import pytest

from song_fetcher.models import AudioVariant
from song_fetcher.quality import (
    get_ffmpeg_binary,
    inspect_audio_file,
    normalize_format,
    select_best_variant,
    transcode_to_max_lossy,
)


def _write_test_wav(path: Path, duration_sec: float = 1.5, sample_rate: int = 44100) -> Path:
    n_samples = int(duration_sec * sample_rate)
    with wave.open(str(path), "w") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(n_samples):
            val = int(12000 * math.sin(2.0 * math.pi * 440.0 * i / sample_rate))
            frames.extend(struct.pack("<hh", val, val))
        wf.writeframes(bytes(frames))
    return path


def test_normalize_format() -> None:
    assert normalize_format("VBR MP3") == "mp3"
    assert normalize_format("mp32") == "mp3"
    assert normalize_format("Ogg Vorbis") == "ogg"
    assert normalize_format("FLAC") == "flac"
    assert normalize_format("song.m4a") == "m4a"
    assert normalize_format("LDAC") == "ldac"


def test_select_skips_ldac_and_never_picks_lossless_when_disabled() -> None:
    variants = [
        AudioVariant(url="https://x/a.ldac", format="ldac", bitrate_kbps=990, is_lossless=True),
        AudioVariant(url="https://x/a.flac", format="flac", is_lossless=True),
        AudioVariant(url="https://x/a.mp3", format="mp3", bitrate_kbps=192, is_lossless=False),
    ]
    chosen = select_best_variant(
        variants,
        preferred_format="mp3",
        max_lossy_bitrate_kbps=320,
        transcode_from_lossless=False,
    )
    assert chosen is not None
    assert chosen.url == "https://x/a.mp3"


def test_select_prefers_flac_master_when_lossy_is_low_bitrate() -> None:
    variants = [
        AudioVariant(url="https://x/a.mp3", format="mp3", bitrate_kbps=128, is_lossless=False),
        AudioVariant(url="https://x/a.flac", format="flac", size_bytes=12_000_000, is_lossless=True),
    ]
    chosen = select_best_variant(
        variants,
        preferred_format="mp3",
        max_lossy_bitrate_kbps=320,
        transcode_from_lossless=True,
    )
    assert chosen is not None
    assert chosen.format == "flac"
    assert chosen.is_lossless is True


def test_select_prefers_native_320_mp3_over_flac() -> None:
    variants = [
        AudioVariant(url="https://x/a320.mp3", format="mp3", bitrate_kbps=320, is_lossless=False),
        AudioVariant(url="https://x/a.flac", format="flac", is_lossless=True),
    ]
    chosen = select_best_variant(
        variants,
        preferred_format="mp3",
        max_lossy_bitrate_kbps=320,
        transcode_from_lossless=True,
    )
    assert chosen is not None
    assert chosen.url == "https://x/a320.mp3"


def test_transcode_wav_to_max_lossy_mp3_and_m4a(tmp_path: Path) -> None:
    if get_ffmpeg_binary() is None:
        pytest.skip("ffmpeg not available")

    src = _write_test_wav(tmp_path / "tone.wav", duration_sec=1.5)

    mp3_out = transcode_to_max_lossy(
        src,
        tmp_path / "tone.mp3",
        target_format="mp3",
        bitrate_kbps=320,
        title="Test Tone",
        artist="SongFetcher",
    )
    mp3_specs = inspect_audio_file(mp3_out, transcoded_from="wav")
    assert mp3_specs.format == "mp3"
    assert mp3_specs.is_lossless is False
    assert mp3_specs.bitrate_kbps is not None and mp3_specs.bitrate_kbps >= 300
    assert mp3_specs.transcoded_from == "wav"

    m4a_out = transcode_to_max_lossy(
        src,
        tmp_path / "tone.m4a",
        target_format="m4a",
        bitrate_kbps=320,
    )
    m4a_specs = inspect_audio_file(m4a_out, transcoded_from="wav")
    assert m4a_specs.format == "m4a"
    assert m4a_specs.is_lossless is False
    assert m4a_specs.size_bytes > 0
