"""소리: 직접 작곡한 밤 분위기 BGM + 고정 볼륨 믹스 (전부 로컬, 저작권 문제 없음).

- night_bgm: 전자피아노 코드 + 오르골 멜로디 + 부드러운 베이스·브러시를 numpy 로 합성한다. 같은 길이면 항상 같은 곡.
- mixdown: 목소리와 BGM 을 각각 재서 고정 배율로만 섞는다. 목소리가 나올 때 BGM 을 줄이지 않는다(덕킹 금지).
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.ndimage import gaussian_filter1d, minimum_filter1d
from scipy.signal import butter, fftconvolve, sosfilt

SR = 44100
VOICE_LUFS = -15.0
BGM_UNDER = 7.0        # BGM 이 목소리보다 몇 LU 작은지. 보통 15~20, 여기선 '확실히 들리게' 7
SELF_MADE = "자체 제작 음원 (노란목도리)"


def _hz(midi):
    return 440.0 * 2 ** ((midi - 69) / 12)


def _add(buf, t0, sig, gain=1.0, pan=0.0):
    i = int(t0 * SR)
    if i >= buf.shape[0]:
        return
    sig = sig[: buf.shape[0] - i] * gain
    buf[i:i + len(sig), 0] += sig * np.sqrt((1 - pan) / 2)
    buf[i:i + len(sig), 1] += sig * np.sqrt((1 + pan) / 2)


def _keys(midi, dur, vel=1.0):
    """전자피아노 한 음 (FM)."""
    t = np.arange(int((dur + 0.5) * SR)) / SR
    f = _hz(midi)
    env = np.exp(-t * (1.1 + midi / 90)) * np.minimum(1, t / 0.006)
    rel = np.clip((dur + 0.5 - t) / 0.5, 0, 1)
    body = np.sin(2 * np.pi * f * t + 1.1 * vel * np.exp(-t * 3) * np.sin(2 * np.pi * f * t))
    bell = 0.10 * np.exp(-t * 9) * np.sin(2 * np.pi * f * 7 * t)
    return (body + bell) * env * rel * vel


def _box(midi, vel=1.0):
    """오르골 한 음."""
    t = np.arange(int(2.2 * SR)) / SR
    f = _hz(midi)
    s = sum(a * np.exp(-t * d) * np.sin(2 * np.pi * f * k * t) for k, a, d in ((1, 1, 2.6), (2.76, .22, 6), (5.4, .08, 12)))
    return s * np.minimum(1, t / 0.002) * vel


def night_bgm(total: float, bpm: float = 78, seed: int = 7) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(total * SR)
    beat, bar = 60 / bpm, 240 / bpm
    keys, box, low, drum = (np.zeros((n, 2)) for _ in range(4))
    chords = [  # (베이스, 코드) Fmaj9 - Em7 - Dm9 - Cmaj9 - Fmaj9 - G6 - Am9 - Am9
        (41, (57, 60, 64, 67)), (40, (55, 59, 62, 67)), (38, (57, 60, 64, 65)), (36, (55, 59, 62, 64)),
        (41, (57, 60, 64, 67)), (43, (55, 59, 62, 64)), (45, (55, 60, 64, 71)), (45, (55, 60, 64, 67))]
    tune = [  # 마디마다 (박, 음)
        [(0, 76), (1.5, 79), (2.5, 84)], [(0.5, 83), (2, 79)], [(0, 81), (1.5, 77), (3, 76)], [(0.5, 74), (2, 79)],
        [(0, 84), (1, 83), (2.5, 79)], [(0.5, 81), (2, 74), (3, 76)], [(0, 72), (1.5, 76), (2.5, 83)], [(1, 81), (2.5, 79)]]
    for b in range(int(np.ceil(total / bar))):
        t0 = b * bar
        root, ch = chords[b % 8]
        for hit, vel, ln in ((0, 0.9, 1.6), (1.66, 0.55, 0.9), (2.5, 0.7, 1.4)):
            for i, m in enumerate(ch):
                _add(keys, t0 + hit * beat + i * 0.012 + rng.uniform(0, 0.006), _keys(m, ln * beat, vel), 0.17,
                     (i - 1.5) * 0.22)
        for hit, ln in ((0, 1.4), (2.5, 1.2)):
            t = np.arange(int(ln * beat * SR)) / SR
            s = np.tanh(1.5 * np.sin(2 * np.pi * _hz(root) * t)) * np.minimum(1, t / 0.012) * np.clip((t[-1] - t) / 0.12, 0, 1)
            _add(low, t0 + hit * beat, s * np.exp(-t * 0.9), 0.30)
        for hit, m in tune[b % 8]:
            _add(box, t0 + hit * beat, _box(m, rng.uniform(0.8, 1.0)), 0.13, 0.25)
        for hit in (0, 2.66):                                         # 부드러운 킥
            t = np.arange(int(0.28 * SR)) / SR
            _add(drum, t0 + hit * beat, np.sin(2 * np.pi * (48 * t + 5.5 * (1 - np.exp(-t * 26)))) * np.exp(-t * 13), 0.42)
        for hit in (1, 3):                                            # 브러시 스네어
            t = np.arange(int(0.20 * SR)) / SR
            _add(drum, t0 + hit * beat, rng.normal(size=len(t)) * np.exp(-t * 24), 0.055, -0.1)
        for k in range(8):                                            # 하이햇 (살짝 스윙)
            t = np.arange(int(0.05 * SR)) / SR
            _add(drum, t0 + (k * 0.5 + (0.08 if k % 2 else 0)) * beat, rng.normal(size=len(t)) * np.exp(-t * 90),
                 0.030 if k % 2 else 0.018, 0.3)
    trem = 1 + 0.10 * np.sin(2 * np.pi * 4.2 * np.arange(n) / SR)
    keys *= np.stack([trem, 2 - trem], 1)
    drum = sosfilt(butter(2, 6500, "low", fs=SR, output="sos"), drum, axis=0)
    dry = keys + box + low + drum
    ir_t = np.arange(int(1.5 * SR)) / SR                              # 방 울림
    wet = np.stack([fftconvolve((keys + 1.4 * box)[:, c], rng.normal(size=len(ir_t)) * np.exp(-ir_t * 4.2))[:n]
                    for c in (0, 1)], 1)
    wet = sosfilt(butter(2, [250, 4500], "band", fs=SR, output="sos"), wet, axis=0)
    out = dry + wet * 0.30 * np.std(keys) / max(np.std(wet), 1e-9)
    return out / np.max(np.abs(out)) * 0.8


def lufs(path: Path) -> float:
    log = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(path), "-af", "ebur128", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    return float(re.findall(r"I:\s+(-?[\d.]+) LUFS", log)[-1])


def _load(path: Path) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2).astype(np.float64)


def _save(path: Path, x: np.ndarray) -> Path:
    wavfile.write(path, SR, (np.clip(x, -1, 1) * 32767).astype(np.int16))
    return path


def _limit(x: np.ndarray, ceiling) -> np.ndarray:
    """목소리에만 쓰는 피크 리미터 (BGM 크기에는 영향 없음). ceiling 은 숫자 하나 또는 샘플마다의 상한."""
    ceiling = np.broadcast_to(np.asarray(ceiling, float), len(x))
    need = np.minimum(1, ceiling / np.maximum(np.max(np.abs(x), axis=1), 1e-9))
    g = gaussian_filter1d(minimum_filter1d(need, int(0.012 * SR)), 0.003 * SR)
    return np.clip(x * g[:, None], -ceiling[:, None], ceiling[:, None])


def mixdown(work: Path, voice: Path, music: Path | None, total: float, under: float = BGM_UNDER) -> dict:
    """work/mix.wav 를 만든다. BGM 은 처음부터 끝까지 같은 배율이고 마지막 0.5초만 페이드아웃."""
    n = int(total * SR)
    bgm_path = music or _save(work / "bgm.wav", night_bgm(total))
    v, m = _load(voice), _load(bgm_path)
    v = np.pad(v, ((0, max(0, n - len(v))), (0, 0)))[:n]
    m = np.tile(m, (int(np.ceil(n / len(m))), 1))[:n]
    gain = 10 ** ((VOICE_LUFS - under - lufs(bgm_path)) / 20)
    fade = np.clip((n - np.arange(n)) / (0.5 * SR), 0, 1)[:, None]
    m = m * gain * fade
    room = np.clip(0.89 - np.max(np.abs(m), axis=1), 0.2, 0.70)       # BGM 과 겹쳐 넘칠 순간에는 목소리 끝만 다듬는다 (전체가 작아지지 않게)
    out = _limit(v * 10 ** ((VOICE_LUFS - lufs(voice)) / 20), room) + m
    peak = float(np.max(np.abs(out)))
    if peak > 0.89:                                                   # 전체를 같은 비율로만 낮춘다
        out *= 0.89 / peak
    path = _save(work / "mix.wav", out)
    return {"path": path, "lufs": lufs(path), "peak": round(min(peak, 0.89), 2), "bgm_gain": gain,
            "credit": None if music else SELF_MADE}
