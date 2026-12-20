"""Pexels(무료) 세로 스톡 영상으로 B-roll 을 채운다."""
from __future__ import annotations

import logging
from pathlib import Path

import requests

from .media import http_download

log = logging.getLogger(__name__)

PEXELS_URL = "https://api.pexels.com/videos/search"
FALLBACK_QUERIES = ["abstract background", "city timelapse", "nature aerial"]


def search(api_key: str, query: str, per_page: int = 15) -> list[dict]:
    r = requests.get(
        PEXELS_URL,
        headers={"Authorization": api_key},
        params={"query": query, "orientation": "portrait", "size": "medium", "per_page": per_page},
        timeout=30,
    )
    if r.status_code >= 400:
        raise RuntimeError(f"Pexels 실패 {r.status_code}: {r.text[:200]}")
    return r.json().get("videos", [])


def best_file(video: dict) -> dict | None:
    """세로형이면서 1080x1920 에 가장 가까운 mp4 파일을 고른다."""
    files = [f for f in video.get("video_files", [])
             if f.get("file_type") == "video/mp4" and f.get("height") and f.get("width")
             and f["height"] >= f["width"] and f["height"] >= 960]
    if not files:
        return None
    return min(files, key=lambda f: abs(f["height"] - 1920))


def pick(videos: list[dict], need: float, used: set[int]) -> tuple[dict, dict] | None:
    # 1순위: 아직 안 쓴 + 길이 충분, 2순위: 안 쓴 것
    for strict in (True, False):
        for v in videos:
            if v.get("id") in used:
                continue
            if strict and v.get("duration", 0) < need:
                continue
            f = best_file(v)
            if f:
                return v, f
    return None


def fetch_clips(cfg, segments: list[dict], durations: list[float], out_dir: Path) -> list[Path]:
    cfg.require("pexels_api_key")
    used: set[int] = set()
    paths = []
    for i, (seg, need) in enumerate(zip(segments, durations)):
        choice = None
        for q in [seg["broll_query"], " ".join(seg["broll_query"].split()[:2]), *FALLBACK_QUERIES]:
            choice = pick(search(cfg.pexels_api_key, q), need, used)
            if choice:
                break
        if not choice:
            raise RuntimeError(f"세그먼트 {i} B-roll 을 찾지 못했습니다: {seg['broll_query']}")
        v, f = choice
        used.add(v["id"])
        p = out_dir / f"broll_{i}.mp4"
        http_download(f["link"], p)
        seg["broll_source"] = v.get("url", "")
        log.info("B-roll %d: %s (%ss)", i, seg["broll_query"], v.get("duration"))
        paths.append(p)
    return paths
