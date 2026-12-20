"""다운로드와 ffmpeg/ffprobe 헬퍼."""
from __future__ import annotations

import json
import logging
import shutil
import subprocess
from pathlib import Path

import requests

log = logging.getLogger(__name__)

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


def run(cmd: list[str], cwd: Path | None = None) -> str:
    log.debug("$ %s", " ".join(map(str, cmd)))
    p = subprocess.run([str(c) for c in cmd], cwd=cwd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"명령 실패 ({cmd[0]}): {p.stderr[-1500:]}")
    return p.stdout


def probe(path: Path) -> dict:
    out = run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path])
    return json.loads(out)


def duration(path: Path) -> float:
    return float(probe(path)["format"]["duration"])


def has_audio(path: Path) -> bool:
    return any(s.get("codec_type") == "audio" for s in probe(path).get("streams", []))


def http_download(url: str, dest: Path, timeout: int = 120) -> Path:
    with requests.get(url, stream=True, timeout=timeout, headers={"User-Agent": UA}) as r:
        r.raise_for_status()
        with open(dest, "wb") as f:
            for chunk in r.iter_content(1 << 16):
                f.write(chunk)
    return dest


def download_source(page_url: str, direct_url: str, dest: Path) -> Path:
    """스크레이퍼가 준 직접 링크 → 실패하면 yt-dlp 로 페이지 URL 다운로드."""
    if direct_url:
        try:
            http_download(direct_url, dest)
            if dest.stat().st_size > 10_000:
                probe(dest)
                return dest
        except Exception as e:
            log.info("직접 다운로드 실패, yt-dlp 로 재시도: %s", e)
    if not shutil.which("yt-dlp"):
        raise RuntimeError("yt-dlp 가 설치되어 있지 않습니다 (pip install yt-dlp)")
    run(["yt-dlp", "-q", "--no-playlist", "-f", "mp4/best", "-o", dest, page_url])
    return dest


def extract_audio(video: Path, dest: Path) -> Path | None:
    if not has_audio(video):
        return None
    run(["ffmpeg", "-y", "-v", "error", "-i", video, "-vn", "-ac", "1", "-ar", "16000", "-b:a", "48k", dest])
    return dest


def keyframes(video: Path, out_dir: Path, n: int = 4) -> list[Path]:
    """영상 전체에서 고르게 n장 뽑는다 (GPT 비전 분석용, 텍스트 오버레이 위주 영상 대비)."""
    dur = duration(video)
    frames = []
    for i in range(n):
        t = dur * (i + 0.5) / n
        p = out_dir / f"frame_{i}.jpg"
        run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", video, "-frames:v", "1",
             "-vf", "scale=512:-2", "-q:v", "4", p])
        frames.append(p)
    return frames
