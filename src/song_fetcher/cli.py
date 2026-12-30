from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import SUPPORTED_TARGET_FORMATS, Settings
from .quality import get_ffmpeg_binary, select_best_variant
from .service import SongFetcher, SongFetchError
from .story_agent import StoryAgent


def _print_json(data: object) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))


def _cmd_search(args: argparse.Namespace, fetcher: SongFetcher) -> int:
    prov = [p.strip() for p in args.providers.split(",") if p.strip()] if args.providers else None
    candidates, errors = fetcher.search(
        args.query,
        limit=args.limit,
        providers=prov,
        target_format=args.format,
        max_lossy_bitrate_kbps=args.bitrate,
        commercial_only=args.commercial_only,
        min_duration_sec=args.min_duration,
        max_duration_sec=args.max_duration,
    )
    if args.json:
        _print_json(
            {
                "query": args.query,
                "results": [c.to_dict() for c in candidates],
                "provider_errors": errors,
            }
        )
        return 0

    if not candidates:
        print(f"No free recordings found for '{args.query}'.")
        if errors:
            print(f"Provider errors: {errors}", file=sys.stderr)
        return 1

    print(f"Top {len(candidates)} free recording(s) for '{args.query}':\n")
    for idx, c in enumerate(candidates, start=1):
        best = select_best_variant(
            c.variants,
            preferred_format=args.format or fetcher.settings.target_format,
            max_lossy_bitrate_kbps=args.bitrate or fetcher.settings.max_lossy_bitrate_kbps,
            transcode_from_lossless=fetcher.settings.transcode_from_lossless,
            duration_sec=c.duration_sec,
        )
        dur_str = f"{int(c.duration_sec // 60)}:{int(c.duration_sec % 60):02d}" if c.duration_sec else "?:??"
        best_str = (
            f"{best.format.upper()}" + (" (lossless->max lossy)" if best.is_lossless else f" ~{best.bitrate_kbps or '?'}k")
            if best
            else "n/a"
        )
        comm_tag = "COMMERCIAL-OK" if c.commercial_allowed else "NON-COMMERCIAL"
        print(
            f"  {idx:>2}. [{c.score:5.1f}] {c.title} — {c.artist}\n"
            f"      Source: {c.provider} | Dur: {dur_str} | Best: {best_str} | {c.license_name} ({comm_tag})\n"
            f"      URL: {c.source_url}"
        )
    if errors:
        print(f"\nNote: Some providers reported errors: {errors}", file=sys.stderr)
    return 0


def _cmd_fetch(args: argparse.Namespace, fetcher: SongFetcher) -> int:
    prov = [p.strip() for p in args.providers.split(",") if p.strip()] if args.providers else None
    try:
        res = fetcher.fetch(
            args.query,
            output_dir=args.out,
            filename=args.filename,
            target_format=args.format,
            max_lossy_bitrate_kbps=args.bitrate,
            commercial_only=args.commercial_only,
            transcode_from_lossless=not args.no_lossless_transcode,
            keep_lossy_format=args.keep_lossy_format,
            min_duration_sec=args.min_duration,
            max_duration_sec=args.max_duration,
            target_duration_sec=args.target_duration,
            providers=prov,
            use_cache=not args.no_cache,
        )
    except SongFetchError as exc:
        if args.json:
            _print_json({"error": str(exc)})
        else:
            print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if args.json:
        _print_json(res.to_dict())
        return 0

    status = "CACHED" if res.cached else "DOWNLOADED"
    trans_note = f" (transcoded from {res.specs.transcoded_from.upper()})" if res.specs.transcoded_from else ""
    print(f"[{status}] {res.title} — {res.artist}")
    print(f"  File:        {res.file_path}")
    print(f"  Metadata:    {res.metadata_path}")
    print(
        f"  Quality:     {res.specs.format.upper()} | {res.specs.bitrate_kbps or '?'} kbps | "
        f"{res.specs.sample_rate or '?'} Hz | {res.specs.channels or '?'} ch | "
        f"{res.specs.duration_sec or '?'} s | {round(res.specs.size_bytes / (1024 * 1024), 2)} MB{trans_note}"
    )
    print(f"  License:     {res.license_name} ({'commercial OK' if res.commercial_allowed else 'non-commercial'})")
    print(f"  Attribution: {res.attribution_text}")
    return 0


def _cmd_batch(args: argparse.Namespace, fetcher: SongFetcher) -> int:
    queries_file = Path(args.file)
    if not queries_file.exists():
        print(f"ERROR: File not found: {queries_file}", file=sys.stderr)
        return 1

    lines = [
        line.strip()
        for line in queries_file.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    results = []
    errors = []
    for line in lines:
        try:
            res = fetcher.fetch(
                line,
                output_dir=args.out,
                target_format=args.format,
                max_lossy_bitrate_kbps=args.bitrate,
                commercial_only=args.commercial_only,
                min_duration_sec=args.min_duration,
                max_duration_sec=args.max_duration,
            )
            results.append(res.to_dict())
            if not args.json:
                print(f"[OK] {line} -> {res.file_path} ({res.specs.format.upper()} {res.specs.bitrate_kbps or '?'}k)")
        except Exception as exc:
            errors.append({"query": line, "error": str(exc)})
            if not args.json:
                print(f"[FAIL] {line}: {exc}", file=sys.stderr)

    manifest = {"fetched": len(results), "failed": len(errors), "results": results, "errors": errors}
    if args.manifest:
        mpath = Path(args.manifest)
        mpath.parent.mkdir(parents=True, exist_ok=True)
        mpath.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    if args.json:
        _print_json(manifest)
    return 0 if not errors else 2


def _cmd_serve(args: argparse.Namespace, settings: Settings) -> int:
    import uvicorn

    from .api import create_app

    if args.out:
        settings.output_dir = Path(args.out).expanduser().resolve()
    app = create_app(settings)
    host = args.host or settings.host
    port = args.port or settings.port
    print(f"Starting Song Fetcher & Story Studio at http://{host}:{port}")
    print(f"  Dashboard UI:     http://{host}:{port}/")
    print(f"  API Swagger Docs: http://{host}:{port}/docs")
    print(f"  Output folder:    {settings.output_dir}")
    print(f"  Max lossy output: {settings.target_format.upper()} up to {settings.max_lossy_bitrate_kbps} kbps")
    uvicorn.run(app, host=host, port=port)
    return 0


def _cmd_providers(fetcher: SongFetcher, as_json: bool) -> int:
    info = fetcher.providers_status()
    if as_json:
        _print_json({"providers": info, "ffmpeg_available": get_ffmpeg_binary() is not None})
        return 0
    print(f"ffmpeg available: {'yes' if get_ffmpeg_binary() else 'no'}\n")
    for p in info:
        state = "READY" if p["available"] else "DISABLED (needs API key)"
        print(f"  - {p['name']:<10} [{state}] {p['description']}")
    return 0


def _cmd_cache(args: argparse.Namespace, fetcher: SongFetcher) -> int:
    if args.clear:
        removed = fetcher.cache.clear()
        print(f"Cleared {removed} cached entries.")
        return 0
    stats = fetcher.cache.stats()
    _print_json(stats)
    return 0


def _cmd_lyrics(args: argparse.Namespace, agent: StoryAgent) -> int:
    res = agent.get_lyrics(
        args.title,
        args.artist or "",
        duration_sec=args.duration,
        fallback_emotion=args.emotion or "bittersweet",
    )
    if args.json:
        _print_json(res.to_dict())
        return 0
    print(f"Title:    {res.title} — {res.artist or 'Unknown'}")
    print(f"Status:   {res.status} (source: {res.source}, instrumental: {res.is_instrumental})")
    print(f"Emotion:  {res.detected_emotion} | Themes: {', '.join(res.themes)}")
    if res.synced_lines:
        print(f"Synced:   {len(res.synced_lines)} timestamped lines")
    if res.plain_lyrics:
        print("\n--- Lyrics ---\n" + res.plain_lyrics[:1200])
    return 0


def _cmd_story(args: argparse.Namespace, agent: StoryAgent) -> int:
    prov = [p.strip() for p in args.providers.split(",") if p.strip()] if args.providers else None
    try:
        if args.no_download:
            story, lyr, report = agent.create_story_for_song(
                song_title=args.query or args.emotion or "Untitled Song",
                song_artist=args.artist or "",
                video_duration_sec=args.duration,
                outro_sec=args.outro,
                emotion=args.emotion,
                world_setting=args.world,
                hook_style=args.hook_style,
                twist_type=args.twist_type,
                custom_theme=args.theme or "",
            )
            pkg = {"mode": "story_only", "story": story.to_dict(), "lyrics": lyr.to_dict(), "verification": report.to_dict()}
        else:
            pkg = agent.create_story_package(
                query=args.query,
                video_duration_sec=args.duration,
                outro_sec=args.outro,
                emotion=args.emotion,
                world_setting=args.world,
                hook_style=args.hook_style,
                twist_type=args.twist_type,
                custom_theme=args.theme or "",
                output_dir=args.out,
                filename=args.filename,
                target_format=args.format,
                max_lossy_bitrate_kbps=args.bitrate,
                commercial_only=args.commercial_only,
                providers=prov,
                use_cache=not args.no_cache,
            )
    except SongFetchError as exc:
        if args.json:
            _print_json({"error": str(exc)})
        else:
            print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if args.json:
        _print_json(pkg)
        return 0

    st = pkg["story"]
    ver = pkg["verification"]
    sync = st["song_sync_plan"]
    print(f"[{pkg['mode'].upper()}] {st['title']}  ({st['emotion']} | {st['world_setting']} | {st['duration_sec']}s)")
    if "song" in pkg:
        sg = pkg["song"]
        print(f"  Song:         {sg['title']} — {sg['artist']} ({sg['specs']['format'].upper()} {sg['specs']['bitrate_kbps']}k)")
        print(f"  Audio file:   {sg['file_path']}")
        print(f"  Story JSON:   {pkg['story_file_path']}")
    print(f"  Lyrics:       {pkg['lyrics']['status']} ({pkg['lyrics']['source']})")
    print(f"  Hook (0-3s):  {st['hook_line']}")
    print(f"  Plot twist:   {st['plot_twist']}")
    print(f"  Song outro:   {sync['outro_start_sec']}s -> {sync['outro_end_sec']}s ({sync['outro_duration_sec']}s at 100% vol)")
    print(f"  Verification: {ver['passed_count']}/{ver['total_checks']} passed ({ver['score_pct']}%)")
    return 0


def _cmd_famous(args: argparse.Namespace, agent: StoryAgent) -> int:
    pkg = agent.create_famous_song_story(
        args.song,
        artist=args.artist or "",
        video_duration_sec=args.duration,
        outro_sec=args.outro,
        emotion=args.emotion,
        world_setting=args.world,
        hook_style=args.hook_style,
        twist_type=args.twist_type,
        visual_style=args.style,
        custom_theme=args.theme or "",
    )
    if args.json:
        _print_json(pkg)
        return 0
    fs = pkg["famous_song"]
    st = pkg["story"]
    ver = pkg["verification"]
    sync = st["song_sync_plan"]
    print(f"[FAMOUS SONG -> {st['visual_style'].upper()}] {st['title']}")
    print(f"  Resolved:     {fs['title']} — {fs['artist']} ({fs.get('genre') or 'n/a'}, {fs.get('release_year') or 'n/a'}, {fs.get('duration_sec') or '?'}s)")
    if fs.get("preview_url"):
        print(f"  30s Preview:  {fs['preview_url']}")
    if fs.get("official_url"):
        print(f"  Official URL: {fs['official_url']}")
    print(f"  Lyrics:       {pkg['lyrics']['status']} ({pkg['lyrics']['source']}, {len(pkg['lyrics']['synced_lines'])} synced lines)")
    print(f"  Hook (0-3s):  {st['hook_line']}")
    print(f"  Plot twist:   {st['plot_twist']}")
    print(f"  Song outro:   {sync['outro_start_sec']}s -> {sync['outro_end_sec']}s ({sync['outro_duration_sec']}s at 100% vol, VO 0%)")
    print(f"  Verification: {ver['passed_count']}/{ver['total_checks']} passed ({ver['score_pct']}%)")
    print(f"  Sound-alikes: {', '.join(pkg['legal_soundalike_queries'])}")
    return 0


def _cmd_insights(args: argparse.Namespace, agent: StoryAgent) -> int:
    _print_json(agent.get_insights())
    return 0


def _cmd_feedback(args: argparse.Namespace, agent: StoryAgent) -> int:
    try:
        res = agent.record_feedback(
            story_id=args.story_id,
            views=args.views,
            avg_watch_sec=args.avg_watch_sec,
            completion_rate=args.completion_rate,
            likes=args.likes,
            comments=args.comments,
            shares=args.shares,
            saves=args.saves,
            notes=args.notes or "",
        )
    except KeyError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    _print_json(res)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="song-fetcher",
        description="Find and download legally free recordings at maximum lossy quality for AI video automation.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # search
    p_search = sub.add_parser("search", help="Search free music providers without downloading")
    p_search.add_argument("query", help="Song title, mood, genre, or keywords")
    p_search.add_argument("-n", "--limit", type=int, default=10)
    p_search.add_argument("-f", "--format", choices=SUPPORTED_TARGET_FORMATS, default=None)
    p_search.add_argument("-b", "--bitrate", type=int, default=None, help="Target max lossy bitrate (96..320)")
    p_search.add_argument("--commercial-only", action="store_true", default=None)
    p_search.add_argument("--min-duration", type=float, default=None)
    p_search.add_argument("--max-duration", type=float, default=None)
    p_search.add_argument("--providers", default=None, help="Comma-separated provider names")
    p_search.add_argument("--json", action="store_true")

    # fetch
    p_fetch = sub.add_parser("fetch", help="Find, download, and deliver the best free song at max lossy quality")
    p_fetch.add_argument("query", help="Song title, mood, genre, or keywords")
    p_fetch.add_argument("-o", "--out", default=None, help="Output folder in your video automation project")
    p_fetch.add_argument("--filename", default=None, help="Preferred output filename (e.g. intro_music)")
    p_fetch.add_argument("-f", "--format", choices=SUPPORTED_TARGET_FORMATS, default=None)
    p_fetch.add_argument("-b", "--bitrate", type=int, default=None, help="Target max lossy bitrate (96..320)")
    p_fetch.add_argument("--commercial-only", action="store_true", default=None)
    p_fetch.add_argument("--no-lossless-transcode", action="store_true")
    p_fetch.add_argument("--keep-lossy-format", action="store_true", help="Avoid lossy-to-lossy re-encoding")
    p_fetch.add_argument("--min-duration", type=float, default=None)
    p_fetch.add_argument("--max-duration", type=float, default=None)
    p_fetch.add_argument("--target-duration", type=float, default=None)
    p_fetch.add_argument("--providers", default=None)
    p_fetch.add_argument("--no-cache", action="store_true")
    p_fetch.add_argument("--json", action="store_true")

    # batch
    p_batch = sub.add_parser("batch", help="Download a list of songs from a text file (one query per line)")
    p_batch.add_argument("file", help="Path to text file with one query per line")
    p_batch.add_argument("-o", "--out", default=None)
    p_batch.add_argument("--manifest", default=None, help="Write JSON manifest summarizing all fetched songs")
    p_batch.add_argument("-f", "--format", choices=SUPPORTED_TARGET_FORMATS, default=None)
    p_batch.add_argument("-b", "--bitrate", type=int, default=None)
    p_batch.add_argument("--commercial-only", action="store_true", default=None)
    p_batch.add_argument("--min-duration", type=float, default=None)
    p_batch.add_argument("--max-duration", type=float, default=None)
    p_batch.add_argument("--json", action="store_true")

    # serve
    p_serve = sub.add_parser("serve", help="Run the local REST API server for your video automation project")
    p_serve.add_argument("--host", default=None)
    p_serve.add_argument("--port", type=int, default=None)
    p_serve.add_argument("-o", "--out", default=None, help="Default delivery folder for downloaded songs")

    # providers
    p_prov = sub.add_parser("providers", help="Show available free music providers")
    p_prov.add_argument("--json", action="store_true")

    # cache
    p_cache = sub.add_parser("cache", help="Inspect or clear local download cache")
    p_cache.add_argument("--stats", action="store_true")
    p_cache.add_argument("--clear", action="store_true")

    # lyrics
    p_lyr = sub.add_parser("lyrics", help="Fetch & analyze lyrics for a song (LRCLIB + lyrics.ovh)")
    p_lyr.add_argument("title", help="Song title")
    p_lyr.add_argument("--artist", default="")
    p_lyr.add_argument("--duration", type=float, default=None)
    p_lyr.add_argument("--emotion", default="bittersweet")
    p_lyr.add_argument("--json", action="store_true")

    # story
    p_story = sub.add_parser("story", help="Generate a verified Instagram anime story (+ song & lyrics)")
    p_story.add_argument("-q", "--query", default=None, help="Song search query (omit for Emotion->Song mode)")
    p_story.add_argument("--artist", default="", help="Optional artist name for --no-download story-only mode")
    p_story.add_argument("-d", "--duration", type=float, default=60.0, help="Target video duration in seconds")
    p_story.add_argument("--outro", type=float, default=None, help="Song outro window in seconds (15-20s for >=45s videos)")
    p_story.add_argument("-e", "--emotion", default=None, help="sadness, love, heartbreak, surprise, hope, nostalgia, betrayal, wonder, comfort, bittersweet")
    p_story.add_argument("-w", "--world", default=None, help="everyday, slice_of_life, fantasy, magical_realism, cyberpunk")
    p_story.add_argument("--hook-style", default=None)
    p_story.add_argument("--twist-type", default=None)
    p_story.add_argument("--theme", default="")
    p_story.add_argument("-o", "--out", default=None)
    p_story.add_argument("--filename", default=None)
    p_story.add_argument("-f", "--format", choices=SUPPORTED_TARGET_FORMATS, default=None)
    p_story.add_argument("-b", "--bitrate", type=int, default=None)
    p_story.add_argument("--commercial-only", action="store_true", default=None)
    p_story.add_argument("--providers", default=None)
    p_story.add_argument("--no-cache", action="store_true")
    p_story.add_argument("--no-download", action="store_true", help="Generate story + lyrics only without downloading audio")
    p_story.add_argument("--json", action="store_true")

    # famous
    p_fam = sub.add_parser("famous", help="Resolve ANY famous song (e.g. 'K. by Cigarettes After Sex') + build vector story + voiceover")
    p_fam.add_argument("song", help="e.g. 'K. by Cigarettes After Sex'")
    p_fam.add_argument("--artist", default="")
    p_fam.add_argument("-d", "--duration", type=float, default=60.0)
    p_fam.add_argument("--outro", type=float, default=None)
    p_fam.add_argument("-e", "--emotion", default=None)
    p_fam.add_argument("-w", "--world", default=None)
    p_fam.add_argument("--style", default="spider_vector", help="spider_vector, anime_cinema, slice_of_life_anime, comic_noir")
    p_fam.add_argument("--hook-style", default=None)
    p_fam.add_argument("--twist-type", default=None)
    p_fam.add_argument("--theme", default="")
    p_fam.add_argument("--json", action="store_true")

    # insights
    sub.add_parser("insights", help="Show learned audience insights from feedback memory")

    # feedback
    p_fb = sub.add_parser("feedback", help="Record Instagram Reels metrics so the agent learns what performs best")
    p_fb.add_argument("--story-id", required=True)
    p_fb.add_argument("--views", type=int, default=0)
    p_fb.add_argument("--avg-watch-sec", type=float, default=0.0)
    p_fb.add_argument("--completion-rate", type=float, default=0.0)
    p_fb.add_argument("--likes", type=int, default=0)
    p_fb.add_argument("--comments", type=int, default=0)
    p_fb.add_argument("--shares", type=int, default=0)
    p_fb.add_argument("--saves", type=int, default=0)
    p_fb.add_argument("--notes", default="")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    settings = Settings.from_env()
    fetcher = SongFetcher(settings)
    agent = StoryAgent(settings, fetcher=fetcher)

    if args.command == "search":
        return _cmd_search(args, fetcher)
    if args.command == "fetch":
        return _cmd_fetch(args, fetcher)
    if args.command == "batch":
        return _cmd_batch(args, fetcher)
    if args.command == "serve":
        return _cmd_serve(args, settings)
    if args.command == "providers":
        return _cmd_providers(fetcher, as_json=args.json)
    if args.command == "cache":
        return _cmd_cache(args, fetcher)
    if args.command == "lyrics":
        return _cmd_lyrics(args, agent)
    if args.command == "story":
        return _cmd_story(args, agent)
    if args.command == "famous":
        return _cmd_famous(args, agent)
    if args.command == "insights":
        return _cmd_insights(args, agent)
    if args.command == "feedback":
        return _cmd_feedback(args, agent)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
