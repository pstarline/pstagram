"""ElevenLabs 로 내레이션을 만들고, 글자 단위 타임스탬프로 단어/세그먼트 타이밍을 계산한다."""
from __future__ import annotations

import base64
import logging
from dataclasses import dataclass
from pathlib import Path

import requests

log = logging.getLogger(__name__)

ELEVEN_BASE = "https://api.elevenlabs.io/v1"


@dataclass
class Word:
    text: str
    start: float
    end: float
    char_start: int  # 전체 내레이션 문자열에서의 시작 인덱스


def join_segments(segments: list[dict]) -> tuple[str, list[int]]:
    """세그먼트 문장을 공백 하나로 이어 붙이고, 각 세그먼트의 시작 문자 인덱스를 돌려준다."""
    parts, offsets, pos = [], [], 0
    for s in segments:
        offsets.append(pos)
        parts.append(s["text"])
        pos += len(s["text"]) + 1
    return " ".join(parts), offsets


def synthesize(cfg, text: str, dest: Path) -> dict:
    r = requests.post(
        f"{ELEVEN_BASE}/text-to-speech/{cfg.elevenlabs_voice_id}/with-timestamps",
        params={"output_format": "mp3_44100_128"},
        headers={"xi-api-key": cfg.elevenlabs_api_key, "Content-Type": "application/json"},
        json={
            "text": text,
            "model_id": cfg.elevenlabs_model,
            "voice_settings": {"stability": 0.45, "similarity_boost": 0.8, "style": 0.3,
                               "use_speaker_boost": True, "speed": 1.08},
        },
        timeout=300,
    )
    if r.status_code >= 400:
        raise RuntimeError(f"ElevenLabs 실패 {r.status_code}: {r.text[:500]}")
    data = r.json()
    dest.write_bytes(base64.b64decode(data["audio_base64"]))
    return data.get("alignment") or data.get("normalized_alignment") or {}


def char_times(text: str, alignment: dict, total: float) -> list[tuple[float, float]]:
    """입력 문자열의 각 글자에 (start, end) 시간을 매핑한다.

    정렬 결과 글자 수가 입력과 다르면(정규화 등) 글자 수 비례로 근사한다.
    """
    chars = alignment.get("characters") or []
    starts = alignment.get("character_start_times_seconds") or []
    ends = alignment.get("character_end_times_seconds") or []
    if "".join(chars) == text and len(starts) == len(text) == len(ends):
        return list(zip(map(float, starts), map(float, ends)))
    log.warning("정렬 글자 수 불일치 (%d vs %d) → 비례 근사", len(chars), len(text))
    n = max(len(text), 1)
    return [(total * i / n, total * (i + 1) / n) for i in range(len(text))]


def words_from_times(text: str, times: list[tuple[float, float]]) -> list[Word]:
    words: list[Word] = []
    i = 0
    while i < len(text):
        if text[i].isspace():
            i += 1
            continue
        j = i
        while j < len(text) and not text[j].isspace():
            j += 1
        words.append(Word(text[i:j], times[i][0], times[j - 1][1], i))
        i = j
    return words


def segment_bounds(offsets: list[int], times: list[tuple[float, float]], total: float,
                   tail: float = 0.35) -> list[tuple[float, float]]:
    """세그먼트 i 는 첫 글자 시작 ~ 다음 세그먼트 첫 글자 시작. 첫 구간은 0 부터, 마지막은 끝 + 여유."""
    starts = [0.0] + [times[o][0] for o in offsets[1:]]
    end_all = total + tail
    bounds = []
    for k, s in enumerate(starts):
        e = starts[k + 1] if k + 1 < len(starts) else end_all
        bounds.append((s, max(e, s + 0.5)))
    return bounds
