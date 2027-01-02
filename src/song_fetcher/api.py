from __future__ import annotations

from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from pydantic import BaseModel, Field

from .afterglow_connector import AfterglowConnector
from .config import Settings
from .famous_songs import search_famous_songs
from .quality import get_ffmpeg_binary
from .service import SongFetcher, SongFetchError
from .story_agent import StoryAgent


class FetchRequest(BaseModel):
    query: str = Field(..., min_length=1, description="Song title, mood, genre, or keywords")
    output_dir: str | None = Field(default=None, description="Optional override path in your video project")
    filename: str | None = Field(default=None, description="Optional output filename stem (without/with ext)")
    format: Literal["mp3", "m4a", "opus", "ogg"] | None = Field(default=None)
    max_bitrate_kbps: int | None = Field(default=None, ge=96, le=320)
    commercial_only: bool | None = Field(default=None)
    transcode_from_lossless: bool | None = Field(default=None)
    keep_lossy_format: bool | None = Field(default=None)
    min_duration_sec: float | None = Field(default=None, ge=0)
    max_duration_sec: float | None = Field(default=None, gt=0)
    target_duration_sec: float | None = Field(default=None, gt=0)
    providers: list[str] | None = Field(default=None)
    use_cache: bool = Field(default=True)


class BatchRequest(BaseModel):
    items: list[FetchRequest] = Field(..., min_length=1, max_length=50)
    output_dir: str | None = Field(default=None)


class LyricsRequest(BaseModel):
    title: str = Field(..., min_length=1)
    artist: str = Field(default="")
    duration_sec: float | None = Field(default=None, gt=0)
    tags: list[str] = Field(default_factory=list)
    query: str = Field(default="")
    fallback_emotion: str = Field(default="bittersweet")


class StoryOnlyRequest(BaseModel):
    song_title: str = Field(..., min_length=1)
    song_artist: str = Field(default="")
    song_duration_sec: float | None = Field(default=None, gt=0)
    song_tags: list[str] = Field(default_factory=list)
    duration_sec: float = Field(default=60.0, ge=10.0, le=300.0)
    outro_sec: float | None = Field(default=None, ge=5.0, le=25.0)
    emotion: str | None = Field(default=None)
    world_setting: str | None = Field(default=None)
    hook_style: str | None = Field(default=None)
    twist_type: str | None = Field(default=None)
    visual_style: str = Field(default="spider_vector")
    custom_theme: str = Field(default="")


class FamousSongRequest(BaseModel):
    song: str = Field(..., min_length=1, description="e.g. 'K. by Cigarettes After Sex'")
    artist: str = Field(default="", description="Optional explicit artist name")
    duration_sec: float = Field(default=60.0, ge=10.0, le=300.0)
    outro_sec: float | None = Field(default=None, ge=5.0, le=25.0)
    emotion: str | None = Field(default=None)
    world_setting: str | None = Field(default=None)
    hook_style: str | None = Field(default=None)
    twist_type: str | None = Field(default=None)
    visual_style: str = Field(default="spider_vector")
    custom_theme: str = Field(default="")


class ResolveSongRequest(BaseModel):
    song: str = Field(..., min_length=1)
    artist: str = Field(default="")


class AfterglowConfigRequest(BaseModel):
    url: str | None = Field(default=None)
    api_key: str | None = Field(default=None)
    auth_mode: Literal["bearer", "x-api-key", "both"] | None = Field(default=None)


class AfterglowSendRequest(BaseModel):
    story_id: str | None = Field(default=None, description="Existing story_id to send; omit to generate one from `song`")
    song: str | None = Field(default=None, description="Optional song to generate & send immediately")
    duration_sec: float = Field(default=60.0, ge=10.0, le=300.0)
    outro_sec: float | None = Field(default=None, ge=5.0, le=25.0)
    visual_style: str = Field(default="spider_vector")


class AfterglowBridgeRequest(BaseModel):
    action: Literal["start", "stop"]
    interval_sec: float = Field(default=10.0, ge=2.0, le=120.0)


class StoryPackageRequest(BaseModel):
    query: str | None = Field(default=None, description="Song query (Song->Story mode). Omit for Emotion->Song->Story mode.")
    duration_sec: float = Field(default=60.0, ge=10.0, le=300.0)
    outro_sec: float | None = Field(default=None, ge=5.0, le=25.0)
    emotion: str | None = Field(default=None)
    world_setting: str | None = Field(default=None)
    hook_style: str | None = Field(default=None)
    twist_type: str | None = Field(default=None)
    custom_theme: str = Field(default="")
    output_dir: str | None = Field(default=None)
    filename: str | None = Field(default=None)
    format: Literal["mp3", "m4a", "opus", "ogg"] | None = Field(default=None)
    max_bitrate_kbps: int | None = Field(default=None, ge=96, le=320)
    commercial_only: bool | None = Field(default=None)
    providers: list[str] | None = Field(default=None)
    use_cache: bool = Field(default=True)


class FeedbackRequest(BaseModel):
    story_id: str = Field(..., min_length=1)
    views: int = Field(default=0, ge=0)
    avg_watch_sec: float = Field(default=0.0, ge=0)
    completion_rate: float = Field(default=0.0, ge=0.0, le=1.0)
    likes: int = Field(default=0, ge=0)
    comments: int = Field(default=0, ge=0)
    shares: int = Field(default=0, ge=0)
    saves: int = Field(default=0, ge=0)
    notes: str = Field(default="")


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or Settings.from_env()
    fetcher = SongFetcher(cfg)
    story_agent = StoryAgent(cfg, fetcher=fetcher)
    afterglow = AfterglowConnector(cfg, story_agent=story_agent)

    app = FastAPI(
        title="Song Fetcher & Instagram Story Agent API",
        version="0.2.0",
        description=(
            "Autonomous agent that finds legally free recordings (max lossy quality, never FLAC/LDAC), "
            "fetches lyrics, writes emotional Instagram anime storylines with a 15-20s song outro, "
            "runs 20-point self-verification, and learns from viewer engagement feedback."
        ),
    )
    app.state.fetcher = fetcher
    app.state.story_agent = story_agent
    app.state.afterglow = afterglow
    app.state.settings = cfg

    dashboard_path = Path(__file__).parent / "dashboard.html"

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def dashboard() -> HTMLResponse:
        if dashboard_path.exists():
            return HTMLResponse(content=dashboard_path.read_text(encoding="utf-8"))
        return HTMLResponse(content="<h1>Song Fetcher API</h1><p>Visit <a href='/docs'>/docs</a>.</p>")

    @app.get("/health")
    def health() -> dict:
        return {
            "status": "ok",
            "output_dir": str(cfg.output_dir),
            "default_format": cfg.target_format,
            "max_lossy_bitrate_kbps": cfg.max_lossy_bitrate_kbps,
            "ffmpeg_available": get_ffmpeg_binary() is not None,
            "cache": fetcher.cache.stats(),
        }

    @app.get("/providers")
    def providers() -> dict:
        return {"providers": fetcher.providers_status()}

    @app.get("/search")
    def search(
        q: str = Query(..., min_length=1, description="Search query"),
        limit: int = Query(default=10, ge=1, le=30),
        format: Literal["mp3", "m4a", "opus", "ogg"] | None = Query(default=None),
        commercial_only: bool | None = Query(default=None),
        min_duration_sec: float | None = Query(default=None, ge=0),
        max_duration_sec: float | None = Query(default=None, gt=0),
        providers: str | None = Query(default=None, description="Comma-separated provider names"),
    ) -> dict:
        prov_list = [p.strip() for p in providers.split(",") if p.strip()] if providers else None
        try:
            candidates, errors = fetcher.search(
                q,
                limit=limit,
                providers=prov_list,
                target_format=format,
                commercial_only=commercial_only,
                min_duration_sec=min_duration_sec,
                max_duration_sec=max_duration_sec,
            )
        except SongFetchError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            "query": q,
            "count": len(candidates),
            "results": [c.to_dict() for c in candidates],
            "provider_errors": errors,
        }

    @app.post("/fetch")
    def fetch(req: FetchRequest) -> dict:
        try:
            res = fetcher.fetch(
                req.query,
                output_dir=req.output_dir,
                filename=req.filename,
                target_format=req.format,
                max_lossy_bitrate_kbps=req.max_bitrate_kbps,
                commercial_only=req.commercial_only,
                transcode_from_lossless=req.transcode_from_lossless,
                keep_lossy_format=req.keep_lossy_format,
                min_duration_sec=req.min_duration_sec,
                max_duration_sec=req.max_duration_sec,
                target_duration_sec=req.target_duration_sec,
                providers=req.providers,
                use_cache=req.use_cache,
            )
        except SongFetchError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        data = res.to_dict()
        # Only expose HTTP download URL when saved inside the configured output_dir
        file_p = Path(res.file_path).resolve()
        try:
            rel = file_p.relative_to(cfg.output_dir.resolve())
            data["download_endpoint"] = f"/files/{rel.as_posix()}"
        except ValueError:
            data["download_endpoint"] = None
        return data

    @app.post("/batch")
    def batch(req: BatchRequest) -> dict:
        results: list[dict] = []
        errors: list[dict] = []
        for idx, item in enumerate(req.items):
            target_dir = item.output_dir or req.output_dir
            try:
                res = fetcher.fetch(
                    item.query,
                    output_dir=target_dir,
                    filename=item.filename,
                    target_format=item.format,
                    max_lossy_bitrate_kbps=item.max_bitrate_kbps,
                    commercial_only=item.commercial_only,
                    transcode_from_lossless=item.transcode_from_lossless,
                    keep_lossy_format=item.keep_lossy_format,
                    min_duration_sec=item.min_duration_sec,
                    max_duration_sec=item.max_duration_sec,
                    target_duration_sec=item.target_duration_sec,
                    providers=item.providers,
                    use_cache=item.use_cache,
                )
                results.append(res.to_dict())
            except Exception as exc:
                errors.append({"index": idx, "query": item.query, "error": str(exc)})
        return {"fetched": len(results), "failed": len(errors), "results": results, "errors": errors}

    @app.get("/history")
    def history(limit: int = Query(default=25, ge=1, le=200)) -> dict:
        return {"entries": fetcher.cache.list_recent(limit=limit), "cache": fetcher.cache.stats()}

    @app.post("/lyrics")
    def lyrics_endpoint(req: LyricsRequest) -> dict:
        res = story_agent.get_lyrics(
            req.title,
            req.artist,
            duration_sec=req.duration_sec,
            tags=req.tags,
            query=req.query,
            fallback_emotion=req.fallback_emotion,
        )
        return res.to_dict()

    @app.post("/story")
    def story_only(req: StoryOnlyRequest) -> dict:
        story, lyr, report = story_agent.create_story_for_song(
            song_title=req.song_title,
            song_artist=req.song_artist,
            song_duration_sec=req.song_duration_sec,
            song_tags=req.song_tags,
            video_duration_sec=req.duration_sec,
            outro_sec=req.outro_sec,
            emotion=req.emotion,
            world_setting=req.world_setting,
            hook_style=req.hook_style,
            twist_type=req.twist_type,
            visual_style=req.visual_style,
            custom_theme=req.custom_theme,
        )
        return {
            "story": story.to_dict(),
            "lyrics": lyr.to_dict(),
            "verification": report.to_dict(),
            "storyboard_frames": [sc.storyboard_url for sc in story.scenes],
        }

    @app.post("/resolve-song")
    def resolve_song_endpoint(req: ResolveSongRequest) -> dict:
        matches, nlp = search_famous_songs(
            req.song,
            artist=req.artist,
            limit=5,
            timeout_sec=min(12.0, cfg.request_timeout_sec),
            user_agent=cfg.user_agent,
        )
        if not matches:
            raise HTTPException(status_code=404, detail=f"Could not resolve '{req.song}'")
        info, sc, reason = matches[0]
        lyrics = story_agent.get_lyrics(info.title, info.artist, duration_sec=info.duration_sec, tags=[info.genre])
        return {
            "famous_song": info.to_dict(),
            "match_score": sc,
            "match_reason": reason,
            "nlp": nlp.to_dict(),
            "candidates": [
                {**m[0].to_dict(), "match_score": m[1], "match_reason": m[2]}
                for m in matches
            ],
            "lyrics": lyrics.to_dict(),
        }

    @app.post("/famous-story")
    def famous_story(req: FamousSongRequest) -> dict:
        return story_agent.create_famous_song_story(
            req.song,
            artist=req.artist,
            video_duration_sec=req.duration_sec,
            outro_sec=req.outro_sec,
            emotion=req.emotion,
            world_setting=req.world_setting,
            hook_style=req.hook_style,
            twist_type=req.twist_type,
            visual_style=req.visual_style,
            custom_theme=req.custom_theme,
        )

    @app.get("/storyboard/{story_id}/{scene_index}.svg")
    def storyboard_svg(story_id: str, scene_index: int) -> Response:
        try:
            svg = story_agent.render_storyboard_svg(story_id, scene_index)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return Response(content=svg, media_type="image/svg+xml")

    @app.post("/upload-audio")
    async def upload_audio(
        request: Request,
        filename: str = Query(..., min_length=1, description="Original filename (e.g. my_licensed_song.mp3)"),
        format: Literal["mp3", "m4a", "opus", "ogg"] | None = Query(default=None),
        max_bitrate_kbps: int | None = Query(default=None, ge=96, le=320),
        story_id: str | None = Query(default=None),
    ) -> dict:
        raw = await request.body()
        try:
            return story_agent.process_uploaded_audio(
                raw,
                filename,
                target_format=format,
                max_bitrate_kbps=max_bitrate_kbps,
                story_id=story_id,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/story-package")
    def story_package(req: StoryPackageRequest) -> dict:
        try:
            pkg = story_agent.create_story_package(
                query=req.query,
                video_duration_sec=req.duration_sec,
                outro_sec=req.outro_sec,
                emotion=req.emotion,
                world_setting=req.world_setting,
                hook_style=req.hook_style,
                twist_type=req.twist_type,
                custom_theme=req.custom_theme,
                output_dir=req.output_dir,
                filename=req.filename,
                target_format=req.format,
                max_lossy_bitrate_kbps=req.max_bitrate_kbps,
                commercial_only=req.commercial_only,
                providers=req.providers,
                use_cache=req.use_cache,
            )
        except SongFetchError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        file_p = Path(pkg["song"]["file_path"]).resolve()
        try:
            rel = file_p.relative_to(cfg.output_dir.resolve())
            pkg["song"]["download_endpoint"] = f"/files/{rel.as_posix()}"
        except ValueError:
            pkg["song"]["download_endpoint"] = None
        return pkg

    @app.get("/stories")
    def list_stories(limit: int = Query(default=25, ge=1, le=200)) -> dict:
        return {"stories": story_agent.list_stories(limit=limit)}

    @app.post("/feedback")
    def feedback(req: FeedbackRequest) -> dict:
        try:
            return story_agent.record_feedback(
                story_id=req.story_id,
                views=req.views,
                avg_watch_sec=req.avg_watch_sec,
                completion_rate=req.completion_rate,
                likes=req.likes,
                comments=req.comments,
                shares=req.shares,
                saves=req.saves,
                notes=req.notes,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/insights")
    def insights() -> dict:
        return story_agent.get_insights()

    @app.get("/afterglow/status")
    def afterglow_status() -> dict:
        return afterglow.status()

    @app.post("/afterglow/config")
    def afterglow_config(req: AfterglowConfigRequest) -> dict:
        try:
            return afterglow.configure(url=req.url, api_key=req.api_key, auth_mode=req.auth_mode)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/afterglow/checkin")
    def afterglow_checkin() -> dict:
        return afterglow.checkin()

    @app.post("/afterglow/send-story")
    def afterglow_send_story(req: AfterglowSendRequest) -> dict:
        package = None
        if req.story_id:
            package = story_agent.memory.get_story_payload(req.story_id)
            if package is None:
                raise HTTPException(status_code=404, detail=f"Unknown story_id: {req.story_id}")
        elif req.song:
            package = story_agent.create_famous_song_story(
                req.song,
                video_duration_sec=req.duration_sec,
                outro_sec=req.outro_sec,
                visual_style=req.visual_style,
            )
        else:
            recent = story_agent.list_stories(limit=1)
            if not recent:
                raise HTTPException(status_code=400, detail="Provide story_id or song (no generated stories yet).")
            package = story_agent.memory.get_story_payload(recent[0]["story_id"])
            if package is None:
                raise HTTPException(status_code=404, detail="Latest story payload not found.")
        try:
            return afterglow.send_story(package)
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Failed to send story to Afterglow: {exc}") from exc

    @app.post("/afterglow/bridge")
    def afterglow_bridge(req: AfterglowBridgeRequest) -> dict:
        if req.action == "start":
            return afterglow.start_bridge(interval_sec=req.interval_sec)
        return afterglow.stop_bridge()

    @app.post("/afterglow/disconnect")
    def afterglow_disconnect() -> dict:
        return afterglow.disconnect()

    @app.get("/files/{file_path:path}")
    def get_file(file_path: str) -> FileResponse:
        root = cfg.output_dir.resolve()
        candidate = (root / file_path).resolve()
        if candidate != root and root not in candidate.parents:
            raise HTTPException(status_code=403, detail="Invalid file path")
        if not candidate.exists() or not candidate.is_file():
            raise HTTPException(status_code=404, detail="File not found")
        return FileResponse(path=str(candidate), filename=candidate.name)

    return app
