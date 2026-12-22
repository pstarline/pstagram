"""/ig-viral 방식 리서치를 자동으로: 지정한 계정만, 사람 속도로, 적은 양을 읽는다.

- 조회수 그 자체가 아니라 '그 계정 최근 중앙값 대비 배수(outlier multiple)'로 순위.
- 훅은 /ig-viral 정의 그대로: 첫 3초 동안 실제로 말한 문장 (로컬 Whisper).
- 결과는 스킬의 swipe.py 로 넘겨 instagram/swipe.md 를 만든다 (/ig-reel, /ig-plan 이 읽는 파일).
- 인스타는 로그인 없이 조회수를 볼 수 없으므로, 스킬 문서가 권하는 대로 TikTok/YouTube Shorts 공개 데이터만 쓴다.
  크롤러가 아니다: 계정 수/영상 수 상한, 요청 사이 대기, 주 1회 실행 권장.
"""
from __future__ import annotations

import json
import logging
import random
import statistics
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from . import tts
from .config import ROOT
from .media import run

log = logging.getLogger(__name__)

SKILLS = ROOT / ".claude" / "skills"
MAX_ACCOUNTS = 12
MAX_PER_ACCOUNT = 40


@dataclass
class Reel:
    account: str
    platform: str
    url: str
    views: int
    median: int
    outlier: float
    duration: float
    title: str
    hook: str = ""
    followers: int | None = None


def account_url(platform: str, handle: str) -> str:
    h = handle.lstrip("@")
    if platform == "tiktok":
        return f"https://www.tiktok.com/@{h}"
    if platform == "youtube":
        return f"https://www.youtube.com/@{h}/shorts"
    raise ValueError(f"지원하지 않는 플랫폼: {platform} (tiktok, youtube)")


def list_account(platform: str, handle: str, n: int) -> tuple[list[dict], int | None]:
    out = run(["yt-dlp", "--flat-playlist", "--playlist-end", str(min(n, MAX_PER_ACCOUNT)), "-J",
               account_url(platform, handle)])
    data = json.loads(out)
    followers = data.get("channel_follower_count")
    return [e for e in data.get("entries") or [] if e.get("view_count")], followers


def outliers(entries: list[dict], account: str, platform: str, followers: int | None,
             min_dur: float = 8, max_dur: float = 90) -> list[Reel]:
    views = [int(e["view_count"]) for e in entries]
    if len(views) < 5:
        return []
    med = int(statistics.median(views))
    reels = []
    for e in entries:
        d = float(e.get("duration") or 0)
        if d and not (min_dur <= d <= max_dur):
            continue
        v = int(e["view_count"])
        reels.append(Reel(account=f"@{account.lstrip('@')}", platform=platform,
                          url=e.get("url") or e.get("webpage_url"), views=v, median=med,
                          outlier=round(v / med, 2) if med else 0.0, duration=d,
                          title=(e.get("title") or e.get("description") or "").strip(),
                          followers=followers))
    return reels


def first_three_seconds(url: str, work: Path) -> str:
    """원본은 분석용으로만 잠깐 받고, 첫 3초에 말한 문장을 돌려준다."""
    dest = work / "clip.mp4"
    dest.unlink(missing_ok=True)
    run(["yt-dlp", "-q", "--no-playlist", "-f", "mp4/best", "-o", dest, url])
    _, words = tts.transcribe(dest, lang=None, max_seconds=6)
    hook = " ".join(w.text for w in words if w.start < 3.0).strip()
    dest.unlink(missing_ok=True)
    return hook


def write_tsv(reels: list[Reel], path: Path) -> None:
    cols = ["account", "followers", "median", "views", "hook", "url", "outlier", "duration"]
    lines = ["\t".join(cols)]
    for r in reels:
        d = asdict(r)
        lines.append("\t".join(str(d.get(c) if d.get(c) is not None else "").replace("\t", " ")
                               .replace("\n", " ") for c in cols))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def research(cfg) -> Path:
    conf = json.loads((ROOT / "config" / "accounts.json").read_text(encoding="utf-8"))
    accounts = conf["accounts"][:MAX_ACCOUNTS]
    per = int(conf.get("per_account", 30))
    min_out = float(conf.get("min_outlier", 3.0))
    top_k = int(conf.get("transcribe_top", 10))
    out_dir = ROOT / "data" / "research"
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp = cfg.output_dir / "_research"
    tmp.mkdir(parents=True, exist_ok=True)

    pool: list[Reel] = []
    for a in accounts:
        try:
            entries, followers = list_account(a["platform"], a["handle"], per)
            got = outliers(entries, a["handle"], a["platform"], followers)
            pool += got
            log.info("%s @%s: %d개, 중앙값 %s", a["platform"], a["handle"], len(got),
                     f"{got[0].median:,}" if got else "-")
        except Exception as e:
            log.warning("@%s 건너뜀: %s", a["handle"], str(e)[:200])
        time.sleep(random.uniform(3, 7))  # 사람 속도

    pool.sort(key=lambda r: r.outlier, reverse=True)
    # 훅 전사는 비용이 들어서 상위 outlier 만 + 비교용 하위 몇 개 (swipe.py 가 상/하위 1/3 을 비교한다)
    chosen = [r for r in pool if r.outlier >= min_out][:top_k]
    chosen += [r for r in pool[::-1] if r not in chosen][: max(3, top_k // 3)]
    for r in chosen:
        try:
            r.hook = first_three_seconds(r.url, tmp) or r.title.split("\n")[0][:120]
        except Exception as e:
            log.warning("훅 전사 실패 %s: %s", r.url, str(e)[:150])
            r.hook = r.title.split("\n")[0][:120]
        time.sleep(random.uniform(2, 5))

    tsv = out_dir / "captured.tsv"
    write_tsv([r for r in chosen if r.hook], tsv)
    (out_dir / "pool.json").write_text(json.dumps([asdict(r) for r in pool], ensure_ascii=False, indent=1),
                                       encoding="utf-8")
    swipe = SKILLS / "ig-viral" / "swipe.py"
    md = ROOT / "instagram" / "swipe.md"
    res = subprocess.run([sys.executable, str(swipe), str(tsv), "--out", str(md)],
                         capture_output=True, text=True)
    print(res.stdout)
    js = subprocess.run([sys.executable, str(swipe), str(tsv), "--json"], capture_output=True, text=True)
    if js.returncode == 0:
        (out_dir / "swipe.json").write_text(js.stdout, encoding="utf-8")
    log.info("swipe 파일: %s", md)
    return md
