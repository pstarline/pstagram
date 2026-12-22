"""모션그래픽 렌더러 (pycairo, 로컬). 미니멀 3D 캐릭터 비교 장면 포맷:

- 고정 카메라, 어두운 타일 벽 + 바닥 (움직이는 배경 없음)
- 상단 고정: 제목(훅) + 큰 진행 카운터 ("N일째")
- 왼쪽: 비트마다 계단이 한 칸 솟아오르고 캐릭터가 올라선다 (매일 하는 사람)
- 오른쪽: '언젠가' 벤치에 앉아 기다리는 캐릭터. 마지막 비트에서 일어선다 (payoff)
- 캐릭터 위 라벨: 노란 숫자 + 흰 설명. 자막은 바닥 아래 한 줄 고정 위치.

plan["scene"] 예:
{"type": "climb_vs_wait", "title": "하루 10분이 만든 차이", "counter": "{n}일째",
 "left":  {"label": "매일 10분", "value": "{n}계단"},
 "right": {"label": "언젠가", "value": "0계단", "end_label": "오늘부터", "end_value": "1계단"},
 "days": [1, 2, 3, 7, 14, 21, 30, 30]}      # 선택: 비트별 카운터 숫자
"""
from __future__ import annotations

import math
import subprocess
from dataclasses import dataclass
from pathlib import Path

import cairo

from .captions import chunk_words
from .tts import Beat, Word

W, H, FPS = 1080, 1920, 30
FONT = "Noto Sans CJK KR"
FLOOR = 1300
GOLD = (0.96, 0.75, 0.25)
SAFE_RIGHT = 230

# 계단
X0, STEP_W, STEP_H, MAX_STEPS = 110, 56, 34, 8
# 캐릭터 크기 (발~머리 꼭대기 약 1.0u)
U = 320.0
LIMB = 0.085 * U
HEAD_R = 0.125 * U


# ── easing ─────────────────────────────────────
def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def ease_out_cubic(x):
    x = clamp(x)
    return 1 - (1 - x) ** 3


def ease_in_out(x):
    x = clamp(x)
    return 3 * x * x - 2 * x * x * x


def ease_out_back(x, s=1.6):
    x = clamp(x) - 1
    return 1 + (s + 1) * x ** 3 + s * x ** 2


# ── 포즈 (골반 기준 상대좌표, u 단위, y 아래가 +) ──
JOINTS = ["neck", "head", "le", "lh", "re", "rh", "lk", "lf", "rk", "rf"]
STAND = dict(neck=(0, -0.40), head=(0, -0.56), le=(-0.13, -0.24), lh=(-0.16, -0.07), re=(0.13, -0.24),
             rh=(0.16, -0.07), lk=(-0.07, 0.20), lf=(-0.08, 0.40), rk=(0.07, 0.20), rf=(0.08, 0.40))
STEP = dict(neck=(0.03, -0.40), head=(0.05, -0.56), le=(-0.06, -0.24), lh=(0.06, -0.12), re=(0.16, -0.27),
            rh=(0.10, -0.42), lk=(0.10, 0.08), lf=(0.06, 0.26), rk=(-0.04, 0.21), rf=(-0.10, 0.40))
CHEER = dict(neck=(0, -0.40), head=(0, -0.56), le=(-0.19, -0.46), lh=(-0.26, -0.62), re=(0.19, -0.46),
             rh=(0.26, -0.62), lk=(-0.07, 0.20), lf=(-0.08, 0.40), rk=(0.07, 0.20), rf=(0.08, 0.40))
SIT = dict(neck=(-0.01, -0.37), head=(0.01, -0.50), le=(-0.15, -0.14), lh=(-0.12, 0.04), re=(0.15, -0.14),
           rh=(0.12, 0.04), lk=(-0.17, 0.05), lf=(-0.19, 0.34), rk=(0.17, 0.05), rf=(0.19, 0.34))
SLUMP = dict(SIT, neck=(0.0, -0.35), head=(0.04, -0.46))


def blend(a: dict, b: dict, k: float) -> dict:
    return {j: (a[j][0] + (b[j][0] - a[j][0]) * k, a[j][1] + (b[j][1] - a[j][1]) * k) for j in JOINTS}


FOOT_Y = 0.40 * U + LIMB / 2   # 골반에서 발바닥까지


@dataclass
class Figure:
    x: float
    y: float        # 골반 위치
    pose: dict
    scale: float = 1.0

    def pt(self, j):
        if j == "pelvis":
            return self.x, self.y
        dx, dy = self.pose[j]
        return self.x + dx * U * self.scale, self.y + dy * U * self.scale

    def head_top(self):
        tops = [self.pt("head")[1] - HEAD_R * self.scale] + [self.pt(j)[1] - LIMB for j in ("lh", "rh")]
        return min(tops)


# ── 그리기 ──────────────────────────────────────
def draw_limb_path(c, pts, width):
    c.set_line_width(width)
    c.set_line_cap(cairo.LINE_CAP_ROUND)
    c.set_line_join(cairo.LINE_JOIN_ROUND)
    c.move_to(*pts[0])
    for p in pts[1:]:
        c.line_to(*p)
    c.stroke()


def limbs(f: Figure):
    P = f.pt
    return [  # 뒤에서 앞으로
        [P("neck"), P("le"), P("lh")], [P("pelvis"), P("lk"), P("lf")],
        [P("neck"), P("pelvis")],
        [P("pelvis"), P("rk"), P("rf")], [P("neck"), P("re"), P("rh")],
    ]


def draw_shadow(c, f: Figure, dx=16, dy=10):
    """벽에 떨어지는 부드러운 그림자: 두께를 늘린 실루엣을 옅게 여러 번."""
    for k, a in ((2.2, 0.05), (1.6, 0.07), (1.15, 0.10)):
        c.set_source_rgba(0, 0, 0, a)
        for seg in limbs(f):
            draw_limb_path(c, [(x + dx, y + dy) for x, y in seg], LIMB * f.scale * k)
        hx, hy = f.pt("head")
        c.arc(hx + dx, hy + dy, HEAD_R * f.scale * (0.85 + k * 0.15), 0, 2 * math.pi)
        c.fill()


def contact_shadow(c, x, y, w):
    for k, a in ((1.0, 0.10), (0.7, 0.14), (0.45, 0.18)):
        c.save()
        c.translate(x, y)
        c.scale(w * k, w * k * 0.16)
        c.arc(0, 0, 1, 0, 2 * math.pi)
        c.restore()
        c.set_source_rgba(0, 0, 0, a)
        c.fill()


def draw_figure(c, f: Figure):
    w = LIMB * f.scale
    # 클레이 질감: 회색 베이스 → 흰 하이라이트(왼쪽 위 광원)
    c.set_source_rgb(0.72, 0.74, 0.78)
    for seg in limbs(f):
        draw_limb_path(c, seg, w)
    c.set_source_rgb(0.97, 0.97, 0.98)
    for seg in limbs(f):
        draw_limb_path(c, [(x - w * 0.10, y - w * 0.12) for x, y in seg], w * 0.62)
    hx, hy = f.pt("head")
    r = HEAD_R * f.scale
    g = cairo.RadialGradient(hx - r * 0.35, hy - r * 0.4, r * 0.1, hx, hy, r * 1.05)
    g.add_color_stop_rgb(0, 1, 1, 1)
    g.add_color_stop_rgb(0.7, 0.90, 0.91, 0.93)
    g.add_color_stop_rgb(1, 0.68, 0.70, 0.74)
    c.set_source(g)
    c.arc(hx, hy, r, 0, 2 * math.pi)
    c.fill()


def background() -> cairo.ImageSurface:
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
    c = cairo.Context(s)
    g = cairo.LinearGradient(0, 0, 0, FLOOR)
    g.add_color_stop_rgb(0, 0.10, 0.10, 0.11)
    g.add_color_stop_rgb(1, 0.19, 0.19, 0.20)
    c.set_source(g)
    c.rectangle(0, 0, W, FLOOR)
    c.fill()
    # 큰 타일 + 줄눈 (엇갈림)
    tw, th = 300, 230
    for r_, y in enumerate(range(-40, FLOOR, th)):
        off = (r_ % 2) * tw / 2
        for x in range(int(-tw + off), W + tw, tw):
            shade = 0.015 * math.sin(x * 0.013 + y * 0.021)
            c.set_source_rgba(1, 1, 1, 0.02 + shade)
            c.rectangle(x + 3, y + 3, tw - 6, th - 6)
            c.fill()
            c.set_source_rgba(0, 0, 0, 0.35)
            c.set_line_width(4)
            c.rectangle(x, y, tw, th)
            c.stroke()
    # 위쪽 조명
    lg = cairo.RadialGradient(W * 0.45, 700, 50, W * 0.45, 700, 900)
    lg.add_color_stop_rgba(0, 1, 1, 1, 0.07)
    lg.add_color_stop_rgba(1, 1, 1, 1, 0)
    c.set_source(lg)
    c.paint()
    # 바닥 (광택)
    fg = cairo.LinearGradient(0, FLOOR, 0, H)
    fg.add_color_stop_rgb(0, 0.15, 0.15, 0.16)
    fg.add_color_stop_rgb(0.25, 0.08, 0.08, 0.09)
    fg.add_color_stop_rgb(1, 0.03, 0.03, 0.03)
    c.set_source(fg)
    c.rectangle(0, FLOOR, W, H - FLOOR)
    c.fill()
    c.set_source_rgba(1, 1, 1, 0.10)
    c.set_line_width(3)
    c.move_to(0, FLOOR)
    c.line_to(W, FLOOR)
    c.stroke()
    for k in range(-6, 12):  # 바닥 원근 줄
        c.set_source_rgba(0, 0, 0, 0.35)
        c.set_line_width(3)
        c.move_to(W / 2 + k * 160, FLOOR)
        c.line_to(W / 2 + k * 420, H)
        c.stroke()
    # 비네트
    vg = cairo.RadialGradient(W / 2, H * 0.45, 300, W / 2, H * 0.45, 1250)
    vg.add_color_stop_rgba(0, 0, 0, 0, 0)
    vg.add_color_stop_rgba(1, 0, 0, 0, 0.55)
    c.set_source(vg)
    c.paint()
    return s


def draw_step(c, i, k):
    """i번째 계단 기둥. k(0~1+)는 솟아오르는 정도."""
    if k <= 0:
        return
    x = X0 + i * STEP_W
    full = (i + 1) * STEP_H
    hgt = full * k
    top = FLOOR - hgt
    c.set_source_rgb(0.30, 0.31, 0.33)
    c.rectangle(x, top, STEP_W, hgt)
    c.fill()
    c.set_source_rgb(0.52, 0.53, 0.56)          # 윗면
    c.rectangle(x, top, STEP_W, 9)
    c.fill()
    c.set_source_rgba(0, 0, 0, 0.30)            # 오른쪽 그늘
    c.rectangle(x + STEP_W - 8, top + 9, 8, hgt - 9)
    c.fill()
    c.set_source_rgba(0, 0, 0, 0.5)
    c.set_line_width(2)
    c.rectangle(x, top, STEP_W, hgt)
    c.stroke()


def draw_bench(c, x0=630, x1=900, seat=FLOOR - 120):
    c.set_source_rgb(0.36, 0.30, 0.24)
    c.rectangle(x0, seat, x1 - x0, 20)
    c.fill()
    c.set_source_rgb(0.50, 0.42, 0.33)
    c.rectangle(x0, seat, x1 - x0, 6)
    c.fill()
    c.set_source_rgb(0.22, 0.22, 0.24)
    for lx in (x0 + 20, x1 - 34):
        c.rectangle(lx, seat + 20, 14, FLOOR - seat - 20)
        c.fill()
    return seat


def text(c, s, x, y, size, rgb=(1, 1, 1), anchor="center", alpha=1.0, shadow=True, weight=cairo.FONT_WEIGHT_BOLD):
    c.select_font_face(FONT, cairo.FONT_SLANT_NORMAL, weight)
    c.set_font_size(size)
    ext = c.text_extents(s)
    tx = x - ext.x_advance / 2 if anchor == "center" else x
    if shadow:
        for d, a in ((6, 0.25), (3, 0.35)):
            c.set_source_rgba(0, 0, 0, a * alpha)
            c.move_to(tx + d * 0.4, y + d)
            c.show_text(s)
    c.set_source_rgba(*rgb, alpha)
    c.move_to(tx, y)
    c.show_text(s)
    return ext.x_advance


def fit_size(c, s, size, max_w):
    c.select_font_face(FONT, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
    while size > 20:
        c.set_font_size(size)
        if c.text_extents(s).x_advance <= max_w:
            return size
        size -= 2
    return size


# ── 타임라인 ────────────────────────────────────
def step_count(beat_i: int) -> int:
    return min(beat_i + 1, MAX_STEPS)


def col_center(i):  # i = -1 은 바닥(계단 왼쪽)
    return X0 + (i + 0.5) * STEP_W


def col_top(i):
    return FLOOR if i < 0 else FLOOR - (i + 1) * STEP_H


def scene_state(t: float, beats: list[Beat]):
    """시각 t 의 계단 수, 새 계단 진행도, 점프 진행도."""
    cur = 0
    for k, b in enumerate(beats):
        if t >= (0.0 if k == 0 else b.start):
            cur = k
    n = step_count(cur)
    prev = step_count(cur - 1) if cur > 0 else 0
    t0 = 0.0 if cur == 0 else beats[cur].start
    dt = t - t0
    if n == prev or cur == 0:  # 계단 증가 없음 / 첫 프레임(커버)은 정지 상태
        return cur, n, 1.0, 1.0, n - 1, n - 1
    rise = ease_out_back(dt / 0.35)
    hop = clamp((dt - 0.20) / 0.55)
    return cur, n, rise, hop, prev - 1, n - 1


def left_figure(t, beats):
    cur, n, rise, hop, frm, to = scene_state(t, beats)
    breathe = math.sin(t * 2 * math.pi / 2.6) * 2.5
    if hop < 1.0:
        p = ease_in_out(hop)
        x = col_center(frm) + (col_center(to) - col_center(frm)) * p
        y = col_top(frm) + (col_top(to) - col_top(frm)) * p - math.sin(math.pi * hop) * 0.20 * U
        pose = blend(STAND, STEP, math.sin(math.pi * hop))
    else:
        x, y = col_center(to), col_top(to)
        pose = STAND
        if cur == len(beats) - 1:
            pose = blend(STAND, CHEER, ease_out_cubic((t - beats[cur].start - 0.4) / 0.5))
    return Figure(x, y - FOOT_Y + breathe * (1 if hop >= 1 else 0), pose), (n, rise, cur)


def right_figure(t, beats, seat):
    last = beats[-1].start
    k = ease_in_out((t - last - 0.3) / 0.8) if len(beats) > 1 else 0.0
    breathe = math.sin(t * 2 * math.pi / 3.4) * 2
    sit_y = seat - 0.02 * U
    stand_y = FLOOR - FOOT_Y
    pose = blend(blend(SLUMP, SIT, 0.5 + 0.5 * math.sin(t * 0.7)) if k == 0 else SIT, STAND, k)
    x = 765 + (-20) * k
    y = sit_y + (stand_y - sit_y) * k + breathe * (1 - k)
    return Figure(x, y, pose), k


def draw_label(c, x, y_bottom, value, label, alpha=1.0, pop=1.0):
    y = max(y_bottom, 575)
    x = min(max(x, 140), W - SAFE_RIGHT - 60)
    text(c, label, x, y, 46, alpha=alpha)
    c.save()
    c.translate(x, y - 64)
    c.scale(pop, pop)
    text(c, value, 0, 0, 70, rgb=GOLD, alpha=alpha)
    c.restore()


def draw_subtitle(c, t, chunks):
    for ch in chunks:
        if ch[0].start - 0.05 <= t < ch[-1].end + 0.25:
            cx = (W - SAFE_RIGHT + 70) / 2  # 오른쪽 액션 버튼 영역을 피한 중앙
            parts = [w.text.rstrip(".,") for w in ch]
            c.select_font_face(FONT, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            size = fit_size(c, " ".join(parts), 60, W - SAFE_RIGHT - 120)
            c.set_font_size(size)
            total = c.text_extents(" ".join(parts)).x_advance
            x = cx - total / 2
            y = 1425
            # 반투명 바
            c.set_source_rgba(0, 0, 0, 0.45)
            pad = 22
            c.rectangle(x - pad, y - size - 8, total + pad * 2, size + 30)
            c.fill()
            for w, p in zip(ch, parts):
                active = w.start <= t < (w.end + 0.05)
                x += text(c, p + " ", x, y, size, rgb=GOLD if active else (1, 1, 1), anchor="left", shadow=False)
            return


def render(work: Path, plan: dict, beats: list[Beat], words: list[Word], voice: Path, total: float,
           music: Path | None = None, music_volume: float = 0.12, out_name: str = "final.mp4") -> Path:
    sc = plan.get("scene") or {}
    title = sc.get("title") or (plan.get("beats") or [{}])[0].get("onscreen", "")
    counter_fmt = sc.get("counter", "{n}일째")
    days = sc.get("days") or [step_count(i) for i in range(len(beats))]
    L = {"label": "매일 10분", "value": "{n}계단", **(sc.get("left") or {})}
    R = {"label": "언젠가", "value": "0계단", "end_label": "오늘부터", "end_value": "1계단", **(sc.get("right") or {})}

    bg = background()
    chunks = chunk_words(words, max_words=3, max_chars=14)
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
    c = cairo.Context(surf)
    tmp_c = cairo.Context(cairo.ImageSurface(cairo.FORMAT_ARGB32, 10, 10))
    title_size = fit_size(tmp_c, title, 62, W - SAFE_RIGHT - 100)

    frames = int(math.ceil(total * FPS))
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-", "-i", voice.name]
    if music:
        cmd += ["-stream_loop", "-1", "-i", str(music.resolve())]
        af = (f"[1:a]aresample=44100,apad[v];[2:a]aresample=44100,volume={music_volume}[m];"
              f"[v][m]amix=inputs=2:duration=first:dropout_transition=0[a]")
    else:
        af = "[1:a]aresample=44100,apad[a]"
    cmd += ["-filter_complex", af, "-map", "0:v", "-map", "[a]", "-t", f"{total:.3f}",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
            "-profile:v", "high", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out_name]
    proc = subprocess.Popen(cmd, cwd=work, stdin=subprocess.PIPE)
    seat = FLOOR - 120
    last_cur = -1
    pop_t = 0.0
    for fi in range(frames):
        t = fi / FPS
        c.set_source_surface(bg)
        c.paint()
        lf, (n, rise, cur) = left_figure(t, beats)
        rf, stand_k = right_figure(t, beats, seat)
        if cur != last_cur:
            last_cur, pop_t = cur, t

        # 계단 + 벤치
        for i in range(n):
            draw_step(c, i, rise if i == n - 1 else 1.0)
        draw_bench(c, seat=seat)
        # 그림자 → 캐릭터
        contact_shadow(c, lf.x, col_top(int(round((lf.x - X0) / STEP_W - 0.5))) if lf.x > X0 else FLOOR, 46)
        contact_shadow(c, rf.x, FLOOR, 70)
        draw_shadow(c, lf)
        draw_shadow(c, rf)
        draw_figure(c, rf)
        draw_figure(c, lf)

        # 상단 고정 텍스트
        text(c, title, (W - SAFE_RIGHT + 70) / 2 + 40, 300, title_size)
        day = days[min(cur, len(days) - 1)]
        pop = 1 + 0.18 * (1 - ease_out_cubic((t - pop_t) / 0.35)) if cur > 0 else 1.0
        c.save()
        c.translate((W - SAFE_RIGHT + 70) / 2 + 40, 430)
        c.scale(pop, pop)
        text(c, counter_fmt.format(n=day), 0, 0, 118)
        c.restore()

        # 캐릭터 라벨
        draw_label(c, lf.x + 10, lf.head_top() - 26, L["value"].format(n=n), L["label"], pop=pop)
        if stand_k > 0.5:
            draw_label(c, rf.x, rf.head_top() - 26, R["end_value"], R["end_label"],
                       pop=1 + 0.2 * (1 - ease_out_cubic((stand_k - 0.5) * 2)))
        else:
            draw_label(c, rf.x, rf.head_top() - 26, R["value"], R["label"], alpha=1 - stand_k * 2)

        draw_subtitle(c, t, chunks)
        surf.flush()
        proc.stdin.write(surf.get_data())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg 인코딩 실패")
    return work / out_name
