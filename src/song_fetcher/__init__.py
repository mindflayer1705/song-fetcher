"""Song Fetcher: Free recordings (max lossy quality), lyrics, and emotional Instagram anime story agent."""

from .afterglow_connector import AfterglowConnector, format_story_for_afterglow, write_story_for_afterglow
from .config import Settings
from .famous_songs import FamousSongInfo, parse_song_input, resolve_famous_song, search_famous_songs
from .lyrics import LyricsLine, LyricsResult, fetch_lyrics
from .models import AudioSpecs, AudioVariant, SongResult, TrackCandidate
from .nlp_search import NLPSongQuery, analyze_song_query
from .service import SongFetcher, SongFetchError
from .story_agent import StoryAgent
from .storyboard import render_scene_svg
from .story_engine import StoryPlan, StoryScene
from .verifier import VerificationReport, verify_story_package


def fetch_song(query: str, **kwargs) -> SongResult:
    """Convenience helper to fetch and deliver a single song using env/default settings."""
    return SongFetcher().fetch(query, **kwargs)


def search_songs(query: str, **kwargs) -> tuple[list[TrackCandidate], dict[str, str]]:
    """Convenience helper to search free music providers using env/default settings."""
    return SongFetcher().search(query, **kwargs)


__all__ = [
    "AfterglowConnector",
    "AudioSpecs",
    "AudioVariant",
    "FamousSongInfo",
    "LyricsLine",
    "LyricsResult",
    "NLPSongQuery",
    "Settings",
    "SongFetchError",
    "SongFetcher",
    "SongResult",
    "StoryAgent",
    "StoryPlan",
    "StoryScene",
    "TrackCandidate",
    "VerificationReport",
    "analyze_song_query",
    "fetch_lyrics",
    "fetch_song",
    "format_story_for_afterglow",
    "parse_song_input",
    "render_scene_svg",
    "resolve_famous_song",
    "search_famous_songs",
    "search_songs",
    "verify_story_package",
    "write_story_for_afterglow",
]
