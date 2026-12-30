from __future__ import annotations

import json
import math
import struct
import wave
from pathlib import Path

import httpx

from song_fetcher.config import Settings
from song_fetcher.models import AudioVariant, TrackCandidate
from song_fetcher.service import SongFetcher


def _wav_bytes(duration_sec: float = 1.2, sample_rate: int = 44100) -> bytes:
    import io

    buf = io.BytesIO()
    n = int(duration_sec * sample_rate)
    with wave.open(buf, "w") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(n):
            v = int(10000 * math.sin(2.0 * math.pi * 523.25 * i / sample_rate))
            frames.extend(struct.pack("<hh", v, v))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


def test_fetch_transcodes_lossless_master_caches_and_writes_sidecar(tmp_path: Path, monkeypatch) -> None:
    wav_payload = _wav_bytes()
    download_calls = {"count": 0}

    def fake_search(self, query, **kwargs):
        return (
            [
                TrackCandidate(
                    provider="ccmixter",
                    track_id="99",
                    title="Sunny Day Loop",
                    artist="Test Composer",
                    duration_sec=1.2,
                    license_name="CC BY 4.0",
                    license_url="https://creativecommons.org/licenses/by/4.0/",
                    commercial_allowed=True,
                    requires_attribution=True,
                    source_url="https://ccmixter.org/files/test/99",
                    variants=[
                        AudioVariant(url="https://mock.local/low.mp3", format="mp3", bitrate_kbps=128),
                        AudioVariant(url="https://mock.local/master.wav", format="wav", is_lossless=True),
                    ],
                )
            ],
            {},
        )

    class FakeStreamResponse:
        headers = {"content-type": "audio/wav"}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def raise_for_status(self):
            return None

        def iter_bytes(self, chunk_size=65536):
            download_calls["count"] += 1
            yield wav_payload

    monkeypatch.setattr(SongFetcher, "search", fake_search)
    monkeypatch.setattr(httpx.Client, "stream", lambda self, method, url, **kwargs: FakeStreamResponse())

    out_dir = tmp_path / "video_project" / "audio"
    cache_dir = tmp_path / "cache"
    settings = Settings(
        output_dir=out_dir,
        cache_dir=cache_dir,
        target_format="mp3",
        max_lossy_bitrate_kbps=320,
        transcode_from_lossless=True,
    )
    fetcher = SongFetcher(settings)

    first = fetcher.fetch("sunny day loop")
    assert first.cached is False
    assert first.specs.format == "mp3"
    assert first.specs.is_lossless is False
    assert first.specs.transcoded_from == "wav"
    assert first.specs.bitrate_kbps is not None and first.specs.bitrate_kbps >= 300
    assert Path(first.file_path).exists()
    assert Path(first.metadata_path).exists()
    assert download_calls["count"] == 1

    # Ensure NO lossless files leaked into output or cache
    assert list(out_dir.rglob("*.wav")) == []
    assert list(out_dir.rglob("*.flac")) == []
    assert list(cache_dir.rglob("*.wav")) == []
    assert list(cache_dir.rglob("*.flac")) == []

    meta = json.loads(Path(first.metadata_path).read_text(encoding="utf-8"))
    assert meta["license_name"] == "CC BY 4.0"
    assert meta["commercial_allowed"] is True

    # Second call should hit SQLite cache and NOT re-download
    second = fetcher.fetch("Sunny  Day Loop")
    assert second.cached is True
    assert download_calls["count"] == 1
    assert second.sha256 == first.sha256
