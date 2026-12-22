"""비트별 화면 소스. 외부 API 없이 동작하는 순서:

1. assets/broll/ 의 내 촬영 클립 (파일명 단어로 매칭, 예: coffee-morning-desk.mp4)
2. (선택) PEXELS_API_KEY 가 있을 때만 Pexels 무료 스톡
3. 로컬 생성 배경: 움직이는 그라디언트 + 필름 그레인 (텍스트 중심 'faceless' 릴스 포맷)
"""
from __future__ import annotations

import hashlib
import logging
import re
from pathlib import Path

from .config import ROOT
from .media import run

log = logging.getLogger(__name__)

LIB = ROOT / "assets" / "broll"
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".webm"}

# 채도 있는 중간 톤 3색 (흰 자막 + 외곽선이 읽히는 밝기). (c0, c1, c2)
PALETTES = [
    ("0x1d4ed8", "0x7c3aed", "0x0f172a"), ("0xea580c", "0xbe123c", "0x1c1917"),
    ("0x0d9488", "0x1d4ed8", "0x0f172a"), ("0x9333ea", "0xdb2777", "0x1e1b4b"),
    ("0x16a34a", "0x0e7490", "0x052e16"), ("0xd97706", "0xdc2626", "0x27272a"),
    ("0x2563eb", "0x0891b2", "0x172554"), ("0xc026d3", "0x4f46e5", "0x1e1b4b"),
]


def _tokens(s: str) -> set[str]:
    return {t for t in re.split(r"[^a-z0-9가-힣]+", s.lower()) if len(t) > 1}


def library() -> list[Path]:
    if not LIB.exists():
        return []
    return sorted(p for p in LIB.rglob("*") if p.suffix.lower() in VIDEO_EXT)


def match_library(query: str, used: set[Path], lib: list[Path]) -> Path | None:
    q = _tokens(query)
    best, best_score = None, 0
    for p in lib:
        if p in used:
            continue
        score = len(q & _tokens(p.stem))
        if score > best_score:
            best, best_score = p, score
    return best


def generated(seed: str, index: int, dur: float, dest: Path) -> Path:
    h = int(hashlib.sha1(seed.encode()).hexdigest(), 16)
    c0, c1, c2 = PALETTES[(h + index) % len(PALETTES)]
    speed = 0.02 + (index % 3) * 0.008
    src = (f"gradients=s=1080x1920:c0={c0}:c1={c1}:c2={c2}:nb_colors=3:"
           f"speed={speed}:rate=30:seed={(h + index) % 100000}")
    run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", src, "-t", f"{dur + 0.5:.2f}",
         "-vf", "noise=alls=8:allf=t,vignette=PI/5,format=yuv420p",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", dest])
    return dest


def pick(cfg, beats: list[dict], durations: list[float], work: Path, seed: str) -> list[Path]:
    lib = library()
    used: set[Path] = set()
    out = []
    for i, (b, dur) in enumerate(zip(beats, durations)):
        q = b.get("visual", "")
        p = match_library(q, used, lib) if q else None
        if p:
            used.add(p)
            b["visual_source"] = f"library:{p.name}"
        elif cfg.pexels_api_key and q:
            try:
                from . import broll
                p = broll.fetch_one(cfg.pexels_api_key, q, dur, work / f"vis_{i}.mp4")
                b["visual_source"] = "pexels"
            except Exception as e:
                log.info("Pexels 실패 → 생성 배경: %s", e)
                p = None
        if not p:
            p = generated(seed, i, dur, work / f"vis_{i}.mp4")
            b["visual_source"] = "generated"
        out.append(p)
    return out
