"""CLI.

  python -m reels discover              # 바이럴 후보 목록만 보기 (Apify 크레딧 사용)
  python -m reels run                   # 발굴 → 제작 → 업로드 (자동)
  python -m reels run --no-upload       # 제작만
  python -m reels run --url <영상URL>    # 특정 바이럴 영상을 참조해서 제작
  python -m reels upload <폴더>          # 만들어 둔 결과물 업로드
  python -m reels check                 # 설정/인스타 게시 한도 점검 (무료)
"""
from __future__ import annotations

import argparse
import json
import logging
import shutil
import sys
from pathlib import Path

from . import discover, pipeline
from .config import Config
from .state import State
from .upload import from_config as uploader_from_config


def cmd_discover(cfg, args):
    cands = discover.discover(cfg, State(cfg.state_path).used_ids)
    for c in cands[: args.limit]:
        print(f"{c.score:>14,.0f}  {c.views:>12,} views  {c.engagement_rate:6.2%}  {c.duration:5.1f}s  {c.url}")
    if not cands:
        print("후보 없음")


def cmd_run(cfg, args):
    work = pipeline.run(cfg, url=args.url, upload=not args.no_upload)
    print(work / "final.mp4")


def cmd_upload(cfg, args):
    work = Path(args.dir)
    plan = json.loads((work / "plan.json").read_text(encoding="utf-8"))
    res = uploader_from_config(cfg).post_reel(work / "final.mp4", plan["caption_full"],
                                              cfg.ig_share_to_feed, cfg.ig_ai_label)
    st = State(cfg.state_path)
    src = json.loads((work / "source.json").read_text(encoding="utf-8"))
    st.add_post(f"{src['platform']}:{src['id']}", src["url"], res, str(work))
    st.save()
    print(res)


def cmd_check(cfg, args):
    ok = True
    for name, paid in [("apify_token", "유료(무료 크레딧)"), ("openai_api_key", "유료"),
                       ("elevenlabs_api_key", "유료"), ("elevenlabs_voice_id", ""),
                       ("pexels_api_key", "무료"), ("ig_user_id", "무료"), ("ig_access_token", "무료")]:
        has = bool(getattr(cfg, name))
        ok &= has
        print(f"{'✔' if has else '✘'} {name.upper():22} {paid}")
    for tool in ("ffmpeg", "ffprobe", "yt-dlp"):
        has = bool(shutil.which(tool))
        ok &= has
        print(f"{'✔' if has else '✘'} {tool}")
    print(f"  sources: {cfg.sources_path} ({len(cfg.sources.get('sources', []))}개)")
    if cfg.ig_user_id and cfg.ig_access_token:
        try:
            print("  인스타 게시 한도:", uploader_from_config(cfg).publishing_quota())
        except Exception as e:
            ok = False
            print("✘ 인스타 토큰 확인 실패:", e)
    sys.exit(0 if ok else 1)


def main(argv=None):
    p = argparse.ArgumentParser(prog="reels", description="해외 바이럴 참조 → 인스타 릴스 자동 제작/업로드")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("discover")
    d.add_argument("--limit", type=int, default=20)
    r = sub.add_parser("run")
    r.add_argument("--url", help="참조할 바이럴 영상 URL (지정 시 Apify 생략)")
    r.add_argument("--no-upload", action="store_true")
    u = sub.add_parser("upload")
    u.add_argument("dir")
    sub.add_parser("check")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = Config.load()
    {"discover": cmd_discover, "run": cmd_run, "upload": cmd_upload, "check": cmd_check}[args.cmd](cfg, args)


if __name__ == "__main__":
    main()
