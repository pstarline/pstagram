"""전체 파이프라인: 발굴 → 다운로드 → 분석/대본 → 음성 → B-roll → 렌더 → 업로드."""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from pathlib import Path

from . import analyze, broll, captions, discover, media, render, voice
from .discover import Candidate
from .state import State
from .upload import from_config as uploader_from_config

log = logging.getLogger(__name__)


def candidate_from_url(url: str) -> Candidate:
    """Apify 없이 특정 바이럴 영상 URL 하나로 만들 때 (yt-dlp 메타데이터 사용)."""
    info = json.loads(media.run(["yt-dlp", "-j", "--no-playlist", url]))
    return Candidate(
        id=str(info.get("id") or url), platform=(info.get("extractor_key") or "other").lower(), url=url,
        video_url="", caption=info.get("description") or info.get("title") or "",
        views=int(info.get("view_count") or 0), likes=int(info.get("like_count") or 0),
        comments=int(info.get("comment_count") or 0), shares=int(info.get("repost_count") or 0),
        duration=float(info.get("duration") or 0), created_at="",
    )


def _slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "", s)[:24] or "reel"


def make_reel(cfg, cand: Candidate, work: Path) -> dict:
    """영상 1개를 만들어 work/final.mp4 와 work/plan.json 을 남긴다."""
    cfg.require("openai_api_key", "elevenlabs_api_key", "elevenlabs_voice_id", "pexels_api_key")
    work.mkdir(parents=True, exist_ok=True)
    (work / "source.json").write_text(json.dumps(cand.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

    # 1) 원본 다운로드 (분석용으로만 사용, 결과물에 원본 영상/음성은 들어가지 않음)
    src = media.download_source(cand.url, cand.video_url, work / "source.mp4")

    # 2) 전사 + 키프레임 → GPT 분석 & 새 대본
    audio = media.extract_audio(src, work / "source_audio.mp3")
    transcript = analyze.transcribe(cfg, audio) if audio else ""
    (work / "transcript.txt").write_text(transcript, encoding="utf-8")
    frames = media.keyframes(src, work)
    plan = analyze.plan_remake(cfg, cand.to_dict(), transcript, frames, cfg.sources.get("niche", ""))
    log.info("훅: %s | 주제: %s", plan["hook_text"], plan["analysis"]["topic"])

    # 3) 내레이션 (ElevenLabs, 글자 단위 타임스탬프)
    text, offsets = voice.join_segments(plan["segments"])
    voice_path = work / "voice.mp3"
    alignment = voice.synthesize(cfg, text, voice_path)
    total = media.duration(voice_path)
    times = voice.char_times(text, alignment, total)
    words = voice.words_from_times(text, times)
    bounds = voice.segment_bounds(offsets, times, total)

    # 4) 자막
    ass = captions.build_ass(words, cfg.font_name, plan["hook_text"])
    (work / "subs.ass").write_text(ass, encoding="utf-8")

    # 5) B-roll
    clips = broll.fetch_clips(cfg, plan["segments"], [e - s for s, e in bounds], work)

    # 6) 렌더
    music = render.pick_music(cfg.music_dir)
    final = render.render(work, clips, bounds, voice_path, "subs.ass", cfg.font_dir, music, cfg.music_volume)

    plan["caption_full"] = analyze.full_caption(plan)
    plan["duration"] = round(bounds[-1][1], 2)
    plan["music"] = music.name if music else None
    (work / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    log.info("완성: %s (%.1fs)", final, plan["duration"])
    return plan


def run(cfg, url: str | None = None, upload: bool = True, max_tries: int = 3) -> Path:
    state = State(cfg.state_path)
    if url:
        cands = [candidate_from_url(url)]
    else:
        cands = discover.discover(cfg, state.used_ids)
        if not cands:
            raise SystemExit("조건에 맞는 새 바이럴 영상이 없습니다. config/sources.json 필터를 완화해 보세요.")
        log.info("후보 %d개, 1위: %s (조회수 %s)", len(cands), cands[0].url, f"{cands[0].views:,}")

    if upload:  # 비용을 쓰기 전에 인스타 설정부터 확인
        uploader = uploader_from_config(cfg)

    last_err: Exception | None = None
    for cand in cands[:max_tries]:
        key = f"{cand.platform}:{cand.id}"
        work = cfg.output_dir / f"{datetime.now():%Y%m%d-%H%M%S}-{_slug(cand.id)}"
        try:
            plan = make_reel(cfg, cand, work)
        except Exception as e:
            log.warning("제작 실패, 다음 후보로: %s → %s", cand.url, e)
            state.mark_used(key)
            state.save()
            last_err = e
            continue
        state.mark_used(key)
        state.save()
        if upload:
            result = uploader.post_reel(work / "final.mp4", plan["caption_full"],
                                        cfg.ig_share_to_feed, cfg.ig_ai_label)
            state.add_post(key, cand.url, result, str(work))
            state.save()
            log.info("게시 완료: %s", result.get("permalink") or result["media_id"])
        return work
    raise RuntimeError(f"모든 후보 제작 실패: {last_err}")
