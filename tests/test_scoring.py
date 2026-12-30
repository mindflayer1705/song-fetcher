from __future__ import annotations

from song_fetcher.models import AudioVariant, TrackCandidate
from song_fetcher.scoring import parse_license, rank_candidates


def test_parse_license() -> None:
    assert parse_license("https://creativecommons.org/publicdomain/zero/1.0/") == ("CC0 1.0", True, False)
    assert parse_license("https://creativecommons.org/licenses/by/4.0/") == ("CC BY", True, True)
    assert parse_license("https://creativecommons.org/licenses/by-nc-nd/3.0/") == ("CC BY-NC-ND", False, True)
    assert parse_license("Public Domain Mark 1.0") == ("Public Domain", True, False)


def test_rank_filters_commercial_only_and_prefers_high_quality() -> None:
    c_nc = TrackCandidate(
        provider="openverse",
        track_id="1",
        title="Epic Cinematic Drums",
        artist="Artist A",
        duration_sec=120,
        license_name="CC BY-NC",
        commercial_allowed=False,
        requires_attribution=True,
        variants=[AudioVariant(url="https://x/1.mp3", format="mp3", bitrate_kbps=320)],
    )
    c_low = TrackCandidate(
        provider="openverse",
        track_id="2",
        title="Epic Cinematic Drums",
        artist="Artist B",
        duration_sec=120,
        license_name="CC BY",
        commercial_allowed=True,
        requires_attribution=True,
        variants=[AudioVariant(url="https://x/2.mp3", format="mp3", bitrate_kbps=128)],
    )
    c_high = TrackCandidate(
        provider="ccmixter",
        track_id="3",
        title="Epic Cinematic Drums",
        artist="Artist C",
        duration_sec=120,
        license_name="CC0 1.0",
        commercial_allowed=True,
        requires_attribution=False,
        variants=[
            AudioVariant(url="https://x/3.mp3", format="mp3", bitrate_kbps=192),
            AudioVariant(url="https://x/3.flac", format="flac", is_lossless=True),
        ],
    )

    ranked_comm = rank_candidates([c_nc, c_low, c_high], "epic cinematic", commercial_only=True)
    assert [c.track_id for c in ranked_comm] == ["3", "2"]

    ranked_all = rank_candidates([c_nc, c_low, c_high], "epic cinematic", commercial_only=False)
    assert ranked_all[0].track_id == "3"
