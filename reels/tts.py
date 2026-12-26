"""로컬 TTS (Supertonic, 외부 API 없음) + 로컬 Whisper 로 단어 타이밍/발음 검증.

Supertonic 모델은 OpenRAIL-M 라이선스: 상업 이용 가능하지만 '기계가 생성한 콘텐츠'임을
밝혀야 한다 (Attachment A (e)). 그래서 업로드 시 AI 라벨을 끌 수 없게 해 두었다.
"""
from __future__ import annotations

import difflib
import logging
import re
import json
import subprocess
import wave
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

SR_WHISPER = 16000


@dataclass
class Word:
    text: str
    start: float
    end: float


@dataclass
class Beat:
    index: int
    text: str
    start: float      # 전체 타임라인 기준
    end: float
    words: list[Word]
    heard: str        # Whisper 가 들은 문장 (발음 검증용)
    match: float      # 0~1, 대본과 들린 문장의 유사도


@lru_cache(maxsize=1)
def _tts(model: str):
    import supertonic
    return supertonic.TTS(model=model)


@lru_cache(maxsize=1)
def _whisper(size: str):
    from faster_whisper import WhisperModel
    return WhisperModel(size, device="cpu", compute_type="int8")


def load_pcm16k(path: Path) -> np.ndarray:
    pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "s16le", "-ac", "1",
                          "-ar", str(SR_WHISPER), "-"], capture_output=True, check=True).stdout
    return np.frombuffer(pcm, np.int16).astype(np.float32) / 32768


def transcribe(path: Path, lang: str | None = None, model: str = "small",
               max_seconds: float | None = None) -> tuple[str, list[Word]]:
    audio = load_pcm16k(path)
    if max_seconds:
        audio = audio[: int(max_seconds * SR_WHISPER)]
    if audio.size < SR_WHISPER // 4:
        return "", []
    segs, _ = _whisper(model).transcribe(audio, language=lang, word_timestamps=True, vad_filter=False)
    words, texts = [], []
    for s in segs:
        texts.append(s.text.strip())
        for w in s.words or []:
            words.append(Word(w.word.strip(), float(w.start), float(w.end)))
    return " ".join(texts).strip(), words


def _norm(s: str) -> str:
    return re.sub(r"[^\w]", "", s.lower())


def similarity(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, _norm(a), _norm(b)).ratio()


def align_words(text: str, heard: list[Word], dur: float) -> list[Word]:
    """대본 단어에 시간을 붙인다. Whisper 단어 수가 같으면 그 시간을, 아니면 글자 수 비례."""
    tokens = text.split()
    if heard and len(heard) == len(tokens):
        return [Word(t, h.start, h.end) for t, h in zip(tokens, heard)]
    lead = heard[0].start if heard else 0.05
    tail = heard[-1].end if heard else dur - 0.05
    span = max(tail - lead, 0.1)
    total = sum(len(t) for t in tokens) or 1
    out, pos = [], lead
    for t in tokens:
        d = span * len(t) / total
        out.append(Word(t, pos, pos + d))
        pos += d
    return out


def tighten(path: Path, max_gap: float = 0.20, edge: float = 0.04) -> None:
    """앞뒤 빈 소리를 자르고, 문장 사이 긴 침묵을 max_gap 으로 줄인다 (초반 이탈을 막는 빠른 호흡)."""
    with wave.open(str(path), "rb") as f:
        sr, ch, sw = f.getframerate(), f.getnchannels(), f.getsampwidth()
        x = np.frombuffer(f.readframes(f.getnframes()), np.int16).reshape(-1, ch)
    hop = sr // 100
    n = len(x) // hop
    rms = np.sqrt((x[:n * hop].astype(np.float64) ** 2).mean(axis=1).reshape(n, hop).mean(axis=1))
    loud = np.flatnonzero(rms > rms.max() * 0.02)
    if sw != 2 or not len(loud):
        return
    keep = np.zeros(n, bool)
    e, half = max(1, round(edge * 100)), max(1, round(max_gap * 50))
    keep[max(0, loud[0] - e):loud[-1] + 1 + 2 * e] = True
    for a, b in zip(loud, loud[1:]):
        if b - a > 2 * half:
            keep[a + 1 + half:b - half] = False
    out = x[:n * hop].reshape(n, hop, ch)[keep].reshape(-1, ch)
    with wave.open(str(path), "wb") as f:
        f.setnchannels(ch), f.setsampwidth(sw), f.setframerate(sr)
        f.writeframes(out.tobytes())


def synth_beats(texts: list[str], work: Path, voice: str = "F1", speed: float | list[float] = 1.05,
                model: str = "supertonic-3", lang: str = "ko", gap: float = 0.12,
                whisper_model: str = "small", min_match: float = 0.8, tight: bool = False) -> tuple[Path, list[Beat]]:
    """비트(문장)마다 따로 합성 → 정확한 비트 경계. 발음이 틀리면 속도를 바꿔 한 번 재합성."""
    tts = _tts(model)
    style = tts.get_voice_style(voice)
    beats: list[Beat] = []
    parts: list[Path] = []
    t = 0.0
    speeds = speed if isinstance(speed, list) else [speed] * len(texts)
    for i, text in enumerate(texts):
        p = work / f"beat_{i}.wav"
        meta = work / f"beat_{i}.json"
        key = {"text": text, "speed": speeds[i], "voice": voice, "model": model}
        if tight:
            key["tight"] = True
        cached = json.loads(meta.read_text(encoding="utf-8")) if meta.exists() and p.exists() else None
        if cached and cached.get("key") == key:
            # 같은 문장은 다시 합성하지 않는다: 합성 결과가 매번 조금씩 달라서 3D 렌더 캐시가 깨지기 때문
            best = (cached["match"], cached["heard_text"], [Word(*w) for w in cached["heard"]], p.read_bytes())
        else:
            best = None
        for sp in (() if best else (speeds[i], speeds[i] * 0.95)):
            wav, _ = tts.synthesize(text, style, lang=lang, speed=sp, total_steps=8, silence_duration=0.0)
            tts.save_audio(wav, str(p))
            if tight:
                tighten(p)
            heard_text, heard = transcribe(p, lang, whisper_model)
            m = similarity(text, heard_text)
            if best is None or m > best[0]:
                best = (m, heard_text, heard, p.read_bytes())
            if m >= min_match:
                break
        m, heard_text, heard, data = best
        p.write_bytes(data)
        meta.write_text(json.dumps({"key": key, "match": m, "heard_text": heard_text,
                                    "heard": [[w.text, w.start, w.end] for w in heard]}, ensure_ascii=False),
                        encoding="utf-8")
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                    "-of", "csv=p=0", str(p)], capture_output=True, text=True).stdout)
        words = [Word(w.text, w.start + t, w.end + t) for w in align_words(text, heard, dur)]
        beats.append(Beat(i, text, t, t + dur, words, heard_text, round(m, 3)))
        if m < min_match:
            log.warning("비트 %d 발음 의심 (%.2f): '%s' → '%s'", i, m, text, heard_text)
        parts.append(p)
        t += dur + gap

    # 비트 사이 짧은 숨 + 하나의 voice.wav
    concat = work / "voice_concat.txt"
    silence = work / "gap.wav"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                    "anullsrc=r=44100:cl=mono", "-t", f"{gap}", str(silence)], check=True)
    lines = []
    for k, p in enumerate(parts):
        lines.append(f"file '{p.name}'\n")
        if k < len(parts) - 1:
            lines.append(f"file '{silence.name}'\n")
    concat.write_text("".join(lines))
    out = work / "voice.wav"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", concat.name,
                    "-ar", "44100", "-ac", "1", out.name], cwd=work, check=True)
    return out, beats
