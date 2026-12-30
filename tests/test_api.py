from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from song_fetcher.api import create_app
from song_fetcher.config import Settings


def test_api_health_providers_and_path_traversal(tmp_path: Path) -> None:
    cfg = Settings(output_dir=tmp_path / "out", cache_dir=tmp_path / "cache")
    (cfg.output_dir).mkdir(parents=True, exist_ok=True)
    app = create_app(cfg)
    client = TestClient(app)

    r_health = client.get("/health")
    assert r_health.status_code == 200
    data = r_health.json()
    assert data["status"] == "ok"
    assert data["default_format"] == "mp3"
    assert data["max_lossy_bitrate_kbps"] == 320

    r_prov = client.get("/providers")
    assert r_prov.status_code == 200
    names = {p["name"] for p in r_prov.json()["providers"]}
    assert {"openverse", "archive", "ccmixter", "wikimedia"}.issubset(names)

    # Path traversal blocked
    r_bad = client.get("/files/..%2F..%2Fsecret.txt")
    assert r_bad.status_code in (403, 404)
