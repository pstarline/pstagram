"""Whisper 로 원본을 전사하고 GPT 로 '왜 바이럴인지' 분석 → 새 한국어 대본을 만든다.

원본을 그대로 번역/재업로드하지 않는다. 훅 패턴·전개 구조·주제만 빌려
새로운 대본을 쓰게 한다 (저작권 및 인스타 '비오리지널 콘텐츠' 제재 회피).
"""
from __future__ import annotations

import base64
import json
import logging
from pathlib import Path

import requests

log = logging.getLogger(__name__)

OPENAI_BASE = "https://api.openai.com/v1"

LANG_NAMES = {"ko": "Korean (한국어)", "en": "English", "ja": "Japanese"}

PLAN_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["analysis", "hook_text", "segments", "caption", "hashtags"],
    "properties": {
        "analysis": {
            "type": "object",
            "additionalProperties": False,
            "required": ["topic", "hook_type", "structure", "why_viral"],
            "properties": {
                "topic": {"type": "string"},
                "hook_type": {"type": "string"},
                "structure": {"type": "array", "items": {"type": "string"}},
                "why_viral": {"type": "string"},
            },
        },
        "hook_text": {"type": "string", "description": "화면 상단 훅 문구, 16자 이내"},
        "segments": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["text", "broll_query"],
                "properties": {
                    "text": {"type": "string"},
                    "broll_query": {"type": "string"},
                },
            },
        },
        "caption": {"type": "string"},
        "hashtags": {"type": "array", "items": {"type": "string"}},
    },
}

SYSTEM = """You are a top short-form video strategist who remakes viral foreign Reels/TikToks
for a new audience. You study WHY a video went viral (hook, pacing, structure, payoff,
emotional trigger) and write a brand-new ORIGINAL script that reuses the same proven
pattern. Rules:
- Never translate or copy the original's sentences. Same pattern, new words, new examples.
- Hook must land in the first 1.5 seconds (question, bold claim, curiosity gap, "stop doing X").
- Do not invent statistics, studies, quotes, prices or medical/financial claims. If unsure, keep it general.
- Spoken, casual, punchy. Short sentences. No emojis in narration.
- Total narration length: {length} (about 30-45 seconds of speech).
- 5-8 segments. Each segment = 1-2 sentences shown over ONE stock b-roll clip.
- broll_query: 2-4 English words for Pexels stock video search, concrete and visual
  (e.g. "woman drinking coffee", "city night traffic"). No brand names, no text.
- End with a payoff or a reason to save/follow (no "link in bio").
- caption: 1-3 short lines in the target language + a soft CTA. hashtags: 5-8, no '#'.
- Write narration, hook_text and caption in {language}."""


def transcribe(cfg, audio: Path) -> str:
    with open(audio, "rb") as f:
        r = requests.post(
            f"{OPENAI_BASE}/audio/transcriptions",
            headers={"Authorization": f"Bearer {cfg.openai_api_key}"},
            data={"model": cfg.transcribe_model, "response_format": "text"},
            files={"file": (audio.name, f, "audio/mpeg")},
            timeout=300,
        )
    if r.status_code >= 400:
        raise RuntimeError(f"Whisper 실패 {r.status_code}: {r.text[:300]}")
    return r.text.strip()


def _img_part(p: Path) -> dict:
    b64 = base64.b64encode(p.read_bytes()).decode()
    return {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}", "detail": "low"}}


def build_messages(cfg, source: dict, transcript: str, frames: list[Path], niche: str) -> list[dict]:
    lang = LANG_NAMES.get(cfg.language, cfg.language)
    length = "180-280 characters" if cfg.language in ("ko", "ja") else "90-130 words"
    sys = SYSTEM.format(length=length, language=lang)
    stats = {k: source.get(k) for k in ("platform", "views", "likes", "comments", "shares", "duration")}
    text = (
        f"Channel niche: {niche or 'general'}\n"
        f"Original stats: {json.dumps(stats)}\n"
        f"Original caption:\n{source.get('caption', '')[:1500]}\n\n"
        f"Original transcript:\n{transcript[:4000] or '(no speech — music/text-overlay video; use the frames)'}\n\n"
        "The images are evenly spaced frames from the original. Analyze it, then write the remake plan."
    )
    content = [{"type": "text", "text": text}] + [_img_part(p) for p in frames]
    return [{"role": "system", "content": sys}, {"role": "user", "content": content}]


def plan_remake(cfg, source: dict, transcript: str, frames: list[Path], niche: str = "") -> dict:
    body = {
        "model": cfg.openai_model,
        "messages": build_messages(cfg, source, transcript, frames, niche),
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "reel_plan", "strict": True, "schema": PLAN_SCHEMA},
        },
    }
    r = requests.post(
        f"{OPENAI_BASE}/chat/completions",
        headers={"Authorization": f"Bearer {cfg.openai_api_key}"},
        json=body,
        timeout=300,
    )
    if r.status_code >= 400:
        raise RuntimeError(f"OpenAI 실패 {r.status_code}: {r.text[:500]}")
    plan = json.loads(r.json()["choices"][0]["message"]["content"])
    return clean_plan(plan)


def clean_plan(plan: dict) -> dict:
    segs = [
        {"text": " ".join(s["text"].split()), "broll_query": s["broll_query"].strip() or "abstract background"}
        for s in plan.get("segments", [])
        if s.get("text", "").strip()
    ]
    if not segs:
        raise ValueError("대본 세그먼트가 비어 있습니다")
    plan["segments"] = segs
    plan["hashtags"] = [h.lstrip("#").replace(" ", "") for h in plan.get("hashtags", []) if h.strip()][:8]
    return plan


def full_caption(plan: dict) -> str:
    tags = " ".join(f"#{h}" for h in plan.get("hashtags", []))
    return f"{plan.get('caption', '').strip()}\n\n{tags}".strip()[:2200]
