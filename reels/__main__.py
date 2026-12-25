"""CLI. 글쓰기(훅/대본/캡션)는 Claude 가 /ig-reel·/ig-caption·/ig-human 스킬로 하고,
이 CLI 는 스킬의 도구를 돌리고 영상을 만드는 '손' 역할만 한다. 전체 순서는 .claude/skills/reel-daily/SKILL.md.

  python -m reels research          # /ig-viral: 지정 계정 읽고 outlier 순위 → instagram/swipe.md (주 1회)
  python -m reels next              # 아직 안 쓴 1위 outlier 로 작업 폴더 + 참조 전사본 준비
  python -m reels preview <폴더>     # 전체 렌더 전 승인용 핵심 프레임 + 겹침 검사 (carry 장면)
  python -m reels build <폴더>       # plan.json 검수 → 훅 채점 → 로컬 음성 → 렌더 → 리포트
  python -m reels publish <폴더>     # 인스타 공식 API 로 게시 + instagram/log.md 기록
  python -m reels check             # 도구/모델/설정 점검
"""
from __future__ import annotations

import argparse
import json
import logging
import shutil
import sys
from datetime import date, datetime
from pathlib import Path

from .config import ROOT, Config
from .state import State


def cmd_research(cfg, args):
    from .research import research
    research(cfg)


def cmd_next(cfg, args):
    from . import media, tts
    sw = ROOT / "data" / "research" / "swipe.json"
    if not sw.exists():
        raise SystemExit("먼저 `python -m reels research` 를 실행하세요.")
    st = State(cfg.state_path)
    reels = [r for r in json.loads(sw.read_text(encoding="utf-8"))["reels"]
             if r.get("url") and r["url"] not in st.used_ids and (r.get("outlier") or 0) >= args.min_outlier]
    if not reels:
        raise SystemExit("새 outlier 가 없습니다. research 를 다시 돌리거나 --min-outlier 를 낮추세요.")
    r = reels[0]
    vid = r["url"].rstrip("/").split("/")[-1][:24]
    work = cfg.output_dir / f"{datetime.now():%Y%m%d-%H%M}-{vid}"
    work.mkdir(parents=True, exist_ok=True)
    src = {k: r.get(k) for k in ("url", "account", "views", "median", "outlier", "formula_id", "formula",
                                 "hook_score", "duration")}
    src["hook_en"] = r.get("hook", "")
    clip = work / "reference.mp4"
    media.download_source(r["url"], "", clip)
    text, _ = tts.transcribe(clip)
    clip.unlink(missing_ok=True)  # 원본은 분석에만 쓰고 지운다
    (work / "reference.txt").write_text(text, encoding="utf-8")
    (work / "source.json").write_text(json.dumps(src, ensure_ascii=False, indent=2), encoding="utf-8")
    st.mark_used(r["url"])
    st.save()
    print(json.dumps({"work": str(work), "source": src, "reference_transcript": text}, ensure_ascii=False, indent=2))


def cmd_build(cfg, args):
    from .build import build, summary
    plan = build(cfg, Path(args.dir))
    print(summary(plan))
    print(f"\n영상: {Path(args.dir) / 'final.mp4'}")


def cmd_preview(cfg, args):
    from .build import preview, summary
    plan = preview(cfg, Path(args.dir))
    print(summary(plan))
    print("겹침/발 미끄러짐:", "\n".join(plan["preview"]["audit"][:20]) or "없음")
    for name, t, f in plan["preview"]["keys"]:
        print(f"  {t:6.2f}s {f}  {name}")


def cmd_publish(cfg, args):
    from .upload import from_config
    work = Path(args.dir)
    plan = json.loads((work / "plan.json").read_text(encoding="utf-8"))
    if "build" not in plan or not (work / "final.mp4").exists():
        raise SystemExit("먼저 build 하세요.")
    res = from_config(cfg).post_reel(work / "final.mp4", plan["caption_final"], share_to_feed=True, ai_label=True)
    st = State(cfg.state_path)
    st.add_post(plan.get("source", {}).get("url", ""), plan.get("source", {}).get("url", ""), res, work.name)
    st.save()
    # /ig-reel 7단계: log.md 에 날짜, 훅 공식, 첫 줄 (나중에 /ig-audit 가 읽음)
    hook = plan["beats"][0]["text"]
    formula = next((f"#{h['formula_id']} {h['formula']}" for h in plan.get("hooks", [])
                    if h.get("spoken") == hook), "-")
    log = ROOT / "instagram" / "log.md"
    if not log.exists():
        log.write_text("# Posting log\n\n", encoding="utf-8")
    with open(log, "a", encoding="utf-8") as f:
        f.write(f"- {date.today()} | reel | {formula} | \"{hook}\" | {res.get('permalink', '')}\n")
    print(json.dumps(res, ensure_ascii=False))


def cmd_check(cfg, args):
    ok = True

    def line(good, name, note=""):
        nonlocal ok
        ok &= bool(good)
        print(f"{'✔' if good else '✘'} {name:28} {note}")
    for tool in ("ffmpeg", "ffprobe", "yt-dlp"):
        line(shutil.which(tool), tool)
    for mod in ("supertonic", "faster_whisper"):
        try:
            __import__(mod)
            line(True, mod, "로컬 모델")
        except ImportError:
            line(False, mod, "pip install -r requirements.txt")
    line((ROOT / ".claude/skills/ig-reel/hookscore.py").exists(), "instagram-agent-skill", ".claude/skills/ig-*")
    line((ROOT / "config/accounts.json").exists(), "config/accounts.json", "/ig-viral 대상 계정")
    voice = (ROOT / "instagram/voice.md").exists()
    print(f"{'✔' if voice else '•'} {'instagram/voice.md':28} {'' if voice else '없음: 첫 실행 때 Claude 가 만듦'}")
    line(cfg.ig_user_id and cfg.ig_access_token, "IG_USER_ID / IG_ACCESS_TOKEN", "게시에만 필요")
    print(f"• {'PEXELS_API_KEY':28} {'있음' if cfg.pexels_api_key else '없음 (내 클립 → 생성 배경 사용)'}")
    if cfg.ig_user_id and cfg.ig_access_token:
        from .upload import from_config
        try:
            print("  인스타 게시 한도:", from_config(cfg).publishing_quota())
        except Exception as e:
            line(False, "인스타 토큰", str(e)[:200])
    sys.exit(0 if ok else 1)


def main(argv=None):
    p = argparse.ArgumentParser(prog="reels")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("research")
    n = sub.add_parser("next")
    n.add_argument("--min-outlier", type=float, default=2.0)
    pv = sub.add_parser("preview")
    pv.add_argument("dir")
    b = sub.add_parser("build")
    b.add_argument("dir")
    u = sub.add_parser("publish")
    u.add_argument("dir")
    sub.add_parser("check")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for noisy in ("faster_whisper", "httpx", "huggingface_hub"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    cfg = Config.load()
    {"research": cmd_research, "next": cmd_next, "preview": cmd_preview, "build": cmd_build,
     "publish": cmd_publish, "check": cmd_check}[args.cmd](cfg, args)


if __name__ == "__main__":
    main()
