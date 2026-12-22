"""(선택) Pexels 무료 스톡 영상. PEXELS_API_KEY 가 있을 때만 visuals.py 가 부른다."""
from __future__ import annotations

from pathlib import Path

import requests

from .media import http_download

PEXELS_URL = "https://api.pexels.com/videos/search"


def search(api_key: str, query: str, per_page: int = 15) -> list[dict]:
    r = requests.get(PEXELS_URL, headers={"Authorization": api_key},
                     params={"query": query, "orientation": "portrait", "size": "medium", "per_page": per_page},
                     timeout=30)
    r.raise_for_status()
    return r.json().get("videos", [])


def best_file(video: dict) -> dict | None:
    files = [f for f in video.get("video_files", [])
             if f.get("file_type") == "video/mp4" and f.get("height") and f.get("width")
             and f["height"] >= f["width"] and f["height"] >= 960]
    return min(files, key=lambda f: abs(f["height"] - 1920)) if files else None


def fetch_one(api_key: str, query: str, need: float, dest: Path) -> Path:
    vids = search(api_key, query)
    vids.sort(key=lambda v: v.get("duration", 0) < need)  # 길이 충분한 것 먼저
    for v in vids:
        f = best_file(v)
        if f:
            return http_download(f["link"], dest)
    raise RuntimeError(f"Pexels 결과 없음: {query}")
