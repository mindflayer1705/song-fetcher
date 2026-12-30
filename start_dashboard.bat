@echo off
cd /d "%~dp0"
echo Starting Song Fetcher ^& Anime Story Studio Dashboard...
echo Open http://127.0.0.1:8765/ in your browser.
echo Interactive API Docs: http://127.0.0.1:8765/docs
echo.
if not exist ".venv\Scripts\song-fetcher.exe" (
    echo Virtual environment not found. Run: uv venv ^&^& uv pip install -e ".[dev]"
    pause
    exit /b 1
)
".venv\Scripts\song-fetcher.exe" serve --host 127.0.0.1 --port 8765 %*
pause
