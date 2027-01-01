"""plan.json (Claude 가 /ig-reel 절차로 작성) → 검수 → 로컬 음성 → 화면 → 렌더 → report.

plan.json 형식:
{
  "source": {"url": "...", "account": "@x", "outlier": 6.1, "formula_id": 3, "formula": "Nobody Tells You",
             "hook_en": "first 3s of the original"},
  "hooks": [{"formula_id": 3, "formula": "Nobody Tells You", "spoken": "한국어 훅",
             "onscreen": "6단어 이하", "gloss_en": "English gloss for hookscore"}, ... 3개],
  "beats": [{"role": "HOOK|STAKE|BODY|PAYOFF|LOOP", "text": "말하는 문장", "onscreen": "카드 문구 또는 ''",
             "visual": "english keywords for b-roll"}],
  "caption": "캡션 본문 (해시태그 제외)",
  "hashtags": ["태그", ...최대 5],
  "voice": "F1", "speed": 1.05          # 비트에 "speed" 를 넣으면 그 비트만 다른 속도 (예: 훅 1.25)
}
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from . import captions, render, skilltools, tts, visuals
from .config import Config

log = logging.getLogger(__name__)

HOOK_WINDOW, MAX_BEAT, TAIL = 3.0, 4.0, 0.4
AI_NOTE = "🔊 AI 음성으로 제작한 영상입니다."


def scene_class(plan: dict):
    """plan 에 들어 있는 2D 플랫 장면 (carry | vanish) 또는 Wan 컷 장면 (film | places | family | youngest | twins | reply | late)."""
    from . import carry, family, film, late, places, reply, twins, vanish, youngest
    return next((cls for cls in (carry.Scene, vanish.Scene, film.Scene, places.Scene, family.Scene, youngest.Scene, twins.Scene, reply.Scene, late.Scene) if plan.get(cls.KEY)), None)


def load_plan(work: Path) -> dict:
    return json.loads((work / "plan.json").read_text(encoding="utf-8"))


def save_plan(work: Path, plan: dict) -> None:
    (work / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")


def validate(plan: dict) -> list[str]:
    errs = []
    beats = plan.get("beats") or []
    if len(beats) < 3:
        errs.append("beats 가 3개 미만")
    for i, b in enumerate(beats):
        if not b.get("text", "").strip():
            errs.append(f"beat {i} text 비어 있음")
        if re.search(r"\d", b.get("text", "")):
            errs.append(f"beat {i}: 말하는 문장에 숫자 기호가 있음 → 한글로 ('3개'→'세 개'). 화면 카드는 숫자 OK")
        if len((b.get("onscreen") or "").split()) > 6:
            errs.append(f"beat {i}: 화면 카드가 6단어 초과")
        if "{{" in b.get("text", ""):
            errs.append(f"beat {i}: 채워지지 않은 {{{{placeholder}}}} → 사실 확인 필요")
    if not beats or not (beats[0].get("onscreen") or "").strip():
        errs.append("첫 비트(훅)에 화면 카드가 없음: 훅 카드는 첫 프레임부터")
    if len(plan.get("hashtags") or []) > skilltools.HASHTAG_CAP:
        errs.append(f"해시태그 {len(plan['hashtags'])}개 > {skilltools.HASHTAG_CAP}")
    if len(plan.get("hooks") or []) < 3:
        errs.append("훅 후보 3개가 필요 (/ig-reel 1단계)")
    if cls := scene_class(plan):
        acts = [b.get("act") for b in beats]
        if acts != cls.ACTS:
            errs.append(f"{cls.KEY} 장면은 비트의 act 순서가 {cls.ACTS} 여야 함 (현재 {acts})")
    return errs


def score_hooks(plan: dict) -> list[dict]:
    """/ig-reel 2단계: 세 훅을 hookscore.py 로 채점 (영어 직역 기준)."""
    hooks = plan.get("hooks") or []
    res = skilltools.hookscore([h.get("gloss_en", "") for h in hooks])
    for h, r in zip(hooks, res):
        h["score"], h["verdict"] = r.get("score"), r.get("verdict")
        h["weakest"], h["flags"] = r.get("weakest"), r.get("flags", [])
    if plan.get("source", {}).get("hook_en"):
        plan["source"]["hook_score"] = skilltools.hookscore([plan["source"]["hook_en"]])[0].get("score")
    return hooks


def shots_for(beats: list[tts.Beat], total: float) -> list[tuple[int, float, float]]:
    """(beat_index, start, end). 4초 넘는 비트는 화면을 한 번 더 바꾼다 (/ig-reel: 비트마다 프레임 변경)."""
    shots = []
    for k, b in enumerate(beats):
        s = 0.0 if k == 0 else b.start
        e = beats[k + 1].start if k + 1 < len(beats) else total
        if e - s > MAX_BEAT:
            mid = (s + e) / 2
            shots += [(k, s, mid), (k, mid, e)]
        else:
            shots.append((k, s, e))
    return shots


def checks(plan: dict, beats: list[tts.Beat], total: float) -> list[str]:
    notes = []
    if beats[0].end > HOOK_WINDOW:
        notes.append(f"WARN 훅이 {beats[0].end:.1f}s (3초 초과): 훅 문장을 줄이세요")
    for b in beats:
        if b.end - b.start > MAX_BEAT:
            notes.append(f"INFO beat {b.index} {b.end - b.start:.1f}s: 화면을 중간에 한 번 더 바꿈")
        if b.match < 0.8:
            notes.append(f"WARN beat {b.index} 발음 의심 {b.match:.2f}: '{b.text}' → '{b.heard}'")
    hook_words = {w for w in re.findall(r"[가-힣A-Za-z0-9]{2,}", beats[0].text)}
    last_words = {w for w in re.findall(r"[가-힣A-Za-z0-9]{2,}", beats[-1].text)}
    # 한국어는 조사·어미가 붙으므로 앞 두 글자가 같으면 같은 단어로 본다 ('이유'/'이유만', '사라져요'/'사라진')
    if not any(a[:2] == b[:2] for a in hook_words for b in last_words):
        notes.append("WARN 루프 없음: 마지막 문장이 훅의 단어를 다시 말하지 않음")
    if not 15 <= total <= 45:
        notes.append(f"WARN 길이 {total:.1f}s (권장 15~45s)")
    return notes


def _prepare(work: Path):
    """검수 → 훅 채점 → 로컬 음성."""
    plan = load_plan(work)
    errs = validate(plan)
    if errs:
        raise SystemExit("plan.json 수정 필요:\n- " + "\n- ".join(errs))
    score_hooks(plan)
    texts = [b["text"] for b in plan["beats"]]
    base = float(plan.get("speed", 1.05))
    speeds = [float(b.get("speed", base)) for b in plan["beats"]]  # 비트별 속도 (훅만 빠르게 등)
    voice_path, beats = tts.synth_beats(texts, work, voice=plan.get("voice", "F1"), speed=speeds,
                                         tight=bool(plan.get("tight")), gap=float(plan.get("gap", 0.12)))
    return plan, voice_path, beats, beats[-1].end + float(plan.get("tail", TAIL))


def preview(cfg: Config, work: Path) -> dict:
    """전체 렌더 전 승인용: 실제 음성 타이밍의 핵심 프레임 + 겹침·발 미끄러짐 검사 (영상은 만들지 않는다)."""
    from . import carry, sound
    plan, voice_path, beats, total = _prepare(work)
    cls = scene_class(plan)
    if not cls:
        raise SystemExit("preview 는 2D 합성 장면(carry, vanish, film, places, family, youngest, twins, reply, late)만 지원합니다.")
    sc = cls(plan, beats, [w for b in beats for w in b.words], total)
    bad = sc.audit()
    keys = carry.stills(sc, work / "preview")
    music = render.pick_music(cfg.music_dir)
    if music or plan.get("bgm"):
        sound.mixdown(work, voice_path, music, total)
    plan = _finish(work, plan, beats, total, music)
    plan["preview"] = {"audit": bad, "keys": [(n, round(t, 2), p.name) for n, t, p in keys]}
    return plan


def build(cfg: Config, work: Path) -> dict:
    # 1) 음성 (로컬)
    plan, voice_path, beats, total = _prepare(work)
    words = [w for b in beats for w in b.words]
    music = render.pick_music(cfg.music_dir)
    if cls := scene_class(plan):
        # 2D 플랫 장면 (reels/carry.py, reels/vanish.py)
        from . import carry
        carry.render(work, plan, beats, words, voice_path, total, music, cfg.music_volume, cls=cls)
    elif plan.get("scene3d"):
        # Blender 3D 장면 + 2D 오버레이 (reels/scene3d.py, reels/motion3d.py)
        from . import motion3d
        motion3d.render(work, plan, beats, words, voice_path, total, music, cfg.music_volume)
    elif plan.get("scene"):
        # 모션그래픽 장면 (고정 카메라 캐릭터 비교 포맷): 화면·텍스트·자막을 한 번에 그린다
        from . import motion
        motion.render(work, plan, beats, words, voice_path, total, music, cfg.music_volume)
    else:
        _render_broll(cfg, work, plan, beats, words, voice_path, total, music)
    return _finish(work, plan, beats, total, music)


def _render_broll(cfg, work, plan, beats, words, voice_path, total, music):
    # 2) 자막 + 화면 카드
    cards = []
    for k, (b, pb) in enumerate(zip(beats, plan["beats"])):
        s = 0.0 if k == 0 else b.start
        e = beats[k + 1].start if k + 1 < len(beats) else total
        cards.append((s, e, pb.get("onscreen", "")))
    (work / "subs.ass").write_text(captions.build_ass(words, cfg.font_name, cards), encoding="utf-8")

    # 3) 화면
    shots = shots_for(beats, total)
    shot_beats = [dict(plan["beats"][k]) for k, _, _ in shots]
    clips = visuals.pick(cfg, shot_beats, [e - s for _, s, e in shots], work, seed=str(work.name))
    for (k, _, _), sb in zip(shots, shot_beats):
        plan["beats"][k].setdefault("visual_sources", []).append(sb.get("visual_source"))

    # 4) 렌더
    render.render(work, clips, [(s, e) for _, s, e in shots], voice_path, "subs.ass",
                  cfg.font_dir, music, cfg.music_volume)


def _finish(work, plan, beats, total, music):
    # 5) 캡션: 스킬 humanizer 로 정리 + 한국어 린트 + AI 표기 (Supertonic 라이선스 의무)
    clean, report = skilltools.humanize(plan.get("caption", ""))
    tags = [h.lstrip("#").replace(" ", "") for h in plan.get("hashtags", [])][: skilltools.HASHTAG_CAP]
    credit = None                                                       # 음악 출처
    if music:
        credit = plan.get("music_credit") or music.stem
    elif plan.get("bgm"):
        from .sound import SELF_MADE
        credit = SELF_MADE
    notes = AI_NOTE + (f"\n🎵 음악: {credit}" if credit else "")
    final_caption = f"{clean.strip()}\n\n{notes}\n\n" + " ".join(f"#{t}" for t in tags)
    lint = skilltools.caption_lint_ko(clean, tags)

    plan["build"] = {
        "duration": round(total, 2),
        "beats": [{"i": b.index, "start": round(b.start, 2), "end": round(b.end, 2), "match": b.match,
                   "heard": b.heard} for b in beats],
        "checks": checks(plan, beats, total),
        "caption_lint": lint,
        "humanizer": report,
        "music": credit,
    }
    plan["caption_final"] = final_caption.strip()
    save_plan(work, plan)
    (work / "caption.txt").write_text(plan["caption_final"] + "\n", encoding="utf-8")
    return plan


def summary(plan: dict) -> str:
    b = plan["build"]
    lines = ["REEL READY", "HOOKS (hookscore, 영어 직역 기준)"]
    for h in plan.get("hooks", []):
        lines.append(f"  {h.get('score', 0):>5.1f} {h.get('verdict', ''):<6} #{h.get('formula_id')} "
                     f"{h.get('formula', '')}: {h.get('spoken', '')}")
    if plan.get("source", {}).get("hook_score") is not None:
        lines.append(f"  (참조 원본 훅 점수 {plan['source']['hook_score']})")
    lines.append(f"length: {b['duration']}s / {len(b['beats'])} beats / music: {b['music']}")
    lines += [f"  {n}" for n in b["checks"]] or ["  checks: 모두 통과"]
    lines.append("caption lint:")
    lines += [f"  {s:<4} {k:<16} {d}" for s, k, d in b["caption_lint"]]
    lines.append(skilltools.feed_preview(plan["caption_final"]))
    return "\n".join(lines)
