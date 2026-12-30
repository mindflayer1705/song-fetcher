# Song Fetcher

Find, download, and deliver **legally free recordings** (Creative Commons & Public Domain) at **maximum lossy quality** — built specifically to plug into AI video automation pipelines.

- **Never delivers lossless/LDAC**: final files are strictly high-bitrate lossy (`MP3 320 kbps CBR`, `M4A/AAC 256 kbps`, `Opus 256 kbps`, or `Ogg Vorbis -q:a 9`).
- **Smart lossless-to-lossy upgrade**: if a free track offers a FLAC/WAV master and its pre-encoded lossy stream is lower bitrate, Song Fetcher downloads the master to a temp folder, performs a single-generation encode to max lossy quality, and deletes the lossless file immediately.
- **Zero API keys required out of the box** — searches across:
  - **Openverse** (Creative Commons & Public Domain index spanning Jamendo, Freesound, Wikimedia Commons)
  - **Internet Archive** (open-license collections: Jamendo, Free Music Archive, Netlabels, PD)
  - **ccMixter** (Creative Commons music & instrumentals; note: direct file downloads may return `403`, in which case `fetch` automatically skips to the next provider)
  - **Wikimedia Commons** (Public Domain & CC recordings)
  - *Optional*: set `JAMENDO_CLIENT_ID` or `FREESOUND_API_KEY` to unlock extra catalogs.
- **Attribution & license sidecar JSON**: every delivered song writes a matching `.json` file with license name, URL, `commercial_allowed`, ready-to-paste `attribution_text`, real measured bitrate/sample rate/duration, and SHA-256 hash.
- **Bundled `ffmpeg`**: powered by `imageio-ffmpeg`, so transcoding works even if system `ffmpeg` is not installed.
- **Local SQLite cache**: repeated queries return instantaneously without re-downloading.

---

## Setup

```powershell
cd "C:\Users\Dhaneshvar N\.gemini\antigravity\scratch\song_fetcher"
uv venv
uv pip install -e ".[dev]"
```

Optional: copy `.env.example` to `.env` and set `VIDEO_PROJECT_AUDIO_DIR` to your video automation project's audio folder.

---

## Usage

### 1. CLI (quickest for scripts & subprocess calls)

```powershell
# Search without downloading
song-fetcher search "cinematic piano" --commercial-only

# Download best match at max lossy quality (320k MP3) directly into your video project
song-fetcher fetch "cinematic piano" --out "C:\path\to\video_project\assets\audio" --filename bgm_scene1

# Fetch as 256 kbps AAC/M4A or Opus instead
song-fetcher fetch "upbeat electronic" --format m4a --out "C:\path\to\video_project\assets\audio"
song-fetcher fetch "ambient pad" --format opus --out "C:\path\to\video_project\assets\audio"

# Machine-readable JSON output for automation pipelines
song-fetcher fetch "lo-fi study beat" --json --out "C:\path\to\video_project\assets\audio"

# Batch download from a file (one query per line)
song-fetcher batch queries.txt --out "C:\path\to\video_project\assets\audio" --manifest manifest.json

# Inspect providers & cache
song-fetcher providers
song-fetcher cache --stats
```

### 2. Built-in Web Dashboard & Local REST API (easiest way to connect!)

```powershell
song-fetcher serve --host 127.0.0.1 --port 8765 --out "C:\path\to\video_project\assets\audio"
```

Open **`http://127.0.0.1:8765/`** in your browser for the built-in **Story Studio & Integration Hub**:
- **Story Studio**: generate `Song → Story`, `Emotion → Song → Story`, or story-only packages, preview the max-lossy audio player, inspect the visual timeline bar (`0s` → Hook → Setup → Build → Twist → final 15–20s song outro), copy visual prompts & Instagram caption, download `.story.json`, and review all 20/20 verification checks.
- **Song Fetcher**: search free catalogs, inspect license/bitrate, and download directly to your video project folder.
- **Audience & Feedback**: view learned performance bars and submit Instagram Reels metrics (`views`, `completion_rate`, `likes`, `comments`, `shares`, `saves`).
- **Connect Project**: ready-to-copy snippets for Python HTTP, Node.js, PowerShell, direct Python import, CLI subprocess, and the `.mp3`/`.json`/`.story.json` file handoff contract.

Interactive OpenAPI/Swagger docs are available at **`http://127.0.0.1:8765/docs`**.

Endpoints:
- `GET /health` — status, default format, ffmpeg availability, cache stats
- `GET /providers` — active & optional music providers
- `GET /search?q=cinematic+piano&commercial_only=true` — ranked search results
- `POST /fetch` — download & deliver to your video project folder
- `POST /batch` — fetch multiple songs in one call
- `GET /history` — recent cached songs
- `GET /files/{filename}` — stream the delivered lossy audio file over HTTP

Example request:

```powershell
curl -X POST http://127.0.0.1:8765/fetch `
  -H "Content-Type: application/json" `
  -d '{"query":"inspiring cinematic","format":"mp3","max_bitrate_kbps":320,"commercial_only":true}'
```

### 3. Direct Python Import

```python
from song_fetcher import SongFetcher, Settings

fetcher = SongFetcher(
    Settings(
        output_dir=r"C:\path\to\video_project\assets\audio",
        cache_dir=r".cache",
        target_format="mp3",
        max_lossy_bitrate_kbps=320,
        commercial_only=True,
    )
)

result = fetcher.fetch("upbeat cinematic piano", filename="intro_bgm")
print(result.file_path)         # Delivered 320 kbps MP3 path
print(result.attribution_text)  # Ready-to-paste video description credit
print(result.specs.to_dict())   # Measured bitrate, sample rate, channels, duration
```

---

## Output Sidecar Example (`intro_bgm.json`)

```json
{
  "title": "Inspiring Cinematic Piano",
  "artist": "Example Artist",
  "provider": "ccmixter",
  "license_name": "CC BY 4.0",
  "commercial_allowed": true,
  "requires_attribution": true,
  "attribution_text": "\"Inspiring Cinematic Piano\" by Example Artist (CC BY 4.0) — https://...",
  "specs": {
    "format": "mp3",
    "codec": "mpeg",
    "bitrate_kbps": 320,
    "sample_rate": 44100,
    "channels": 2,
    "duration_sec": 148.2,
    "size_bytes": 5928000,
    "is_lossless": false,
    "transcoded_from": "flac"
  }
}
```

## Notes on Copyright & "Any Song"

This tool intentionally searches **legally free, Creative Commons, and Public Domain** recording catalogs (no piracy, DRM bypass, or scraping copyrighted commercial tracks), so your AI video automation stays safe from copyright strikes. For commercial/monetized videos (YouTube, TikTok, ads), use `--commercial-only` or `SONG_FETCHER_COMMERCIAL_ONLY=true` and include the generated `attribution_text` in your video description whenever `requires_attribution` is `true`.

## Lyrics & Autonomous Instagram Anime Story Agent

Song Fetcher also includes an autonomous storytelling agent that pairs every song with:
- **Synced & plain lyrics** (via **LRCLIB** primary + **lyrics.ovh** fallback; cleanly flags `instrumental` / `not_found` instead of inventing fake lyrics).
- **Emotional Instagram Reels anime storylines** with:
  - A sharp **0–3s hook** + visual hook
  - Grounded everyday, slice-of-life, fantasy, magical-realism, or cyberpunk world details
  - Character visual consistency profiles for image/video generation
  - A **plot twist / reveal** placed right before the song swell
  - **Final 15–20 seconds** (`outro_song`) dedicated to the song playing at `100%` volume with lyric-synced cues & replay-loop framing
  - Full **Instagram packaging** (caption, pinned comment, hashtags, cover frame prompt)
- **Two modes**:
  - **Song → Story**: pass `query` (e.g. `"sad piano"`) and it fetches the song + lyrics, then writes a story tailored to it.
  - **Emotion/Story → Song → Story**: omit `query` and pass `emotion`/`world`/`theme`; it plans ideal song queries, fetches the best matching free track + lyrics, and outputs the final timed package.
- **20-point self-verification**: every generated story passes automated checks (`timeline_contiguous`, `hook_present_within_3s`, `outro_window_exact`, `twist_present`, `audio_lossy_verified`, `lyrics_structure_valid`, etc.).
- **Continuous audience learning**: send real Reels metrics (`views`, `completion_rate`, `shares`, `saves`, `comments`, `likes`) to `POST /feedback` and the agent weights future emotion/world/hook/twist choices via SQLite memory (`GET /insights`).
- **Optional LLM upgrade**: set `GEMINI_API_KEY`, `OPENAI_API_KEY`, or `STORY_LLM_BASE_URL` (e.g. Ollama). With no key set, the built-in autonomous Story Engine runs cleanly offline.

### Story CLI Examples

```powershell
# Fetch lyrics for any song
song-fetcher lyrics "Yellow" --artist "Coldplay"

# Song -> Lyrics -> 60s Instagram Anime Story (with 18s song outro at 100% vol)
song-fetcher story -q "calm piano" -d 60 --commercial-only --out "C:\path\to\video_project\assets\audio"

# Emotion/World -> Auto-choose Song -> Lyrics -> Verified Story
song-fetcher story -e sadness -w everyday -d 60 --commercial-only --out "C:\path\to\video_project\assets\audio"

# Story-only dry run (no audio download)
song-fetcher story -q "Rainy Window" --artist "Test" -e heartbreak -w fantasy -d 45 --no-download --json

# Check learned audience insights & send Reels performance feedback
song-fetcher insights
song-fetcher feedback --story-id story_xxx --views 10000 --completion-rate 0.81 --shares 850 --saves 1100
```

### Story REST API Endpoints

- `POST /lyrics` — fetch & analyze synced/plain lyrics
- `POST /story` — generate a verified story for a song without downloading audio
- `POST /story-package` — full autonomous pipeline (song download + lyrics + timed story + 15–20s outro + `.story.json` sidecar + 20-point verification)
- `GET /stories` — list generated stories
- `POST /feedback` — record Instagram Reels viewer metrics for continuous learning
- `GET /insights` — view top-performing emotions, worlds, hooks, and twists

## Running Tests

```powershell
.venv\Scripts\pytest -v
```
