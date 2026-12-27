"""AI 영상 장면: Wan2.2 가 만든 컷 위에 제목·자막·알림·달력을 정확한 글자로 얹는다.

plan["film"] 이 있을 때 build.py 가 부른다. 이야기와 타이밍은 vanish 와 같고, 방과 캐릭터만 Wan 컷으로 바뀐다.
컷은 film.dir 아래 <id>.png (정지, 프리뷰용) 또는 <id>/0001.jpg... (30fps, tools/wan 이 만든다).
"""
from __future__ import annotations

import math
import random
from functools import lru_cache
from pathlib import Path

import cairo
import numpy as np
from PIL import Image

from . import vanish
from .carry import CX, FPS, H, W, clamp, ease, ramp

# (컷 id, 시작 act) 순서대로. sit→empty 는 훅에서 사라지는 순간(gone)에 넘어간다.
SHOTS = [("sit", "hook"), ("empty", None), ("phone", "late"), ("blanket", "notmean"), ("lump", "delay"),
         ("off", "quiet"), ("moon", "notcold"), ("close", "charge")]
FADE = 0.22
PUSH = 0.02                           # 컷마다 아주 느린 밀기
CARDS_UP, CALENDAR_UP = 230, 160      # vanish 의 알림·달력 자리를 휴대폰 위로 올리는 높이
NIGHT = (0.025, 0.03, 0.075)


@lru_cache(maxsize=6)
def _surface(path: str):
    im = Image.open(path).convert("RGB")
    if im.size != (W, H):
        im = im.resize((W, H), Image.LANCZOS)
    a = np.asarray(im)
    px = np.empty((H, W, 4), np.uint8)
    px[..., :3], px[..., 3] = a[..., ::-1], 255
    return cairo.ImageSurface.create_for_data(px, cairo.FORMAT_RGB24, W, H), px


def plated_sub(c, sc, t):
    """흰 캐릭터·노란 목도리 위에서도 읽히게 자막 뒤에 어두운 판을 깐다."""
    ch = next((ch for ch in sc.chunks if ch[0].start - 0.04 <= t < ch[-1].end + 0.22), None)
    if ch:
        w = min(vanish.width(" ".join(x.text.rstrip(".,") for x in ch), 62), vanish.SAFE_R - 80) + 64
        vanish.rrect(c, CX - w / 2, 1330, w, 92, 30)
        c.set_source_rgba(*NIGHT, 0.66)
        c.fill()
    vanish.draw_sub(c, sc, t)


class Scene(vanish.Scene):
    KEY = "film"
    CARD_FADE = (636, 12)              # 올려 둔 알림이 제목에 닿기 전에 사라지게

    def setup(self):
        super().setup()
        self.dir = Path(self.cfg["dir"])
        starts = [self.gone if act is None else self.T[act] for _, act in SHOTS]
        ends = [*starts[1:], self.total]
        self.shots = [(sid, a, b) for (sid, _), a, b in zip(SHOTS, starts, ends)]
        self.count = {sid: len(list((self.dir / sid).glob("*.jpg"))) for sid, _ in SHOTS}

    # ── 컷 ──────────────────────────────────────
    def shot(self, t):
        return next((s for s in reversed(self.shots) if t >= s[1]), self.shots[0])

    def need(self, sid):
        """이 컷에 필요한 길이(초). 다음 컷으로 넘어가는 겹침 포함."""
        a, b = next((a, b) for s, a, b in self.shots if s == sid)
        return b - a + (0.45 if b < self.total else 0)

    def source(self, sid, u):
        if n := self.count[sid]:
            return str(self.dir / sid / f"{min(int(u * FPS), n - 1) + 1:04d}.jpg")
        return str(self.dir / f"{sid}.png")

    def paint_shot(self, c, shot, t, alpha=1.0):
        sid, a, b = shot
        z = 1.0 + PUSH * clamp((t - a) / max(b - a, 0.1))                 # 아주 느린 밀기
        c.save()
        c.translate(CX, 900)
        c.scale(z, z)
        c.translate(-CX, -900)
        c.set_source_surface(_surface(self.source(sid, max(t - a, 0)))[0], 0, 0)
        c.get_source().set_filter(cairo.FILTER_BILINEAR)
        c.paint_with_alpha(alpha)
        c.restore()

    def draw_room(self, c, t):
        cur = self.shot(t)
        i = self.shots.index(cur)
        k = ramp(t, cur[1], cur[1] + (0.45 if cur[0] == "empty" else FADE)) if i else 1.0
        if k == 1 or cur[0] == "empty":                                    # 사라지는 컷만 겹쳐서 스르르 바꾼다
            if k < 1:
                self.paint_shot(c, self.shots[i - 1], t)
            self.paint_shot(c, cur, t, k)
        else:                                                              # 나머지는 어두워졌다 밝아진다: 겹치면 캐릭터끼리 뚫고 지나간다
            self.paint_shot(c, self.shots[i - 1] if k < 0.4 else cur, t)
            c.set_source_rgba(*NIGHT, 0.92 * (k / 0.4 if k < 0.4 else (1 - k) / 0.6))
            c.paint()
        if cur[0] == "empty":
            self.sparkle(c, t - self.gone)
        for y0, y1, a in ((0, 640, 0.66), (H, 1210, 0.80)):                # 제목·자막이 또렷하게 위아래를 어둡게
            g = cairo.LinearGradient(0, y0, 0, y1)
            for o, m in ((0, 1.0), (0.55, 0.72), (1, 0)):
                g.add_color_stop_rgba(o, *NIGHT, a * m)
            c.set_source(g)
            c.rectangle(0, min(y0, y1), W, abs(y1 - y0))
            c.fill()

    def sparkle(self, c, u):
        """캐릭터가 사라진 자리에서 위로 흩어지는 빛."""
        x0, y0, r = self.cfg["heads"]["sit"]
        rnd = random.Random(5)
        for _ in range(46):
            d, a, q, size = rnd.uniform(0, 0.3), rnd.uniform(0, 6.28), rnd.uniform(0.1, 1.15), rnd.uniform(3, 8)
            v = (u - d) / 0.95
            if 0 < v < 1:
                x = x0 + r * q * math.cos(a) + 26 * math.sin(v * 4 + a)
                y = y0 + 90 + r * 1.7 * q * math.sin(a) - 170 * ease(v)
                s = size * (1 - 0.6 * v) * 3
                g = cairo.RadialGradient(x, y, 0, x, y, s)
                g.add_color_stop_rgba(0, 1, 0.92, 0.62, 0.95 * (1 - v))
                g.add_color_stop_rgba(0.3, 1, 0.85, 0.45, 0.45 * (1 - v))
                g.add_color_stop_rgba(1, 1, 0.8, 0.3, 0)
                c.set_source(g)
                c.arc(x, y, s, 0, 7)
                c.fill()

    # ── 얹는 것의 자리 ───────────────────────────
    def hero(self, t):
        """말풍선 꼬리가 향할 머리 위치. 컷마다 plan 에 적어 둔다: heads[id] = [x, y, 반지름].
        머리가 멀면 tips[id] 로 꼬리 끝만 가까이 당긴다."""
        sid = self.shot(t)[0]
        x, y, r = self.cfg.get("tips", {}).get(sid) or self.cfg["heads"][sid]
        return dict(head=(x, y + vanish.HEAD_R - r), cocoon=0.0)

    def draw_cards(self, c, t):
        c.save()
        c.translate(0, -CARDS_UP)
        super().draw_cards(c, t)
        c.restore()

    def calendar(self, t):
        """컷이 바뀌면 그 자리에 휴대폰이 온다: vanish 처럼 떨어뜨리지 않고, 화면이 어두워지기 전에 사라지게 한다."""
        cal, end = super().calendar(t), self.T["quiet"] + 0.4 * FADE
        if cal is None or t >= end:
            return None
        out = clamp((t - (end - 0.28)) / 0.28)
        return 40 * out * out, cal[1], 1 - out

    def draw_calendar(self, c, t):
        c.save()
        c.translate(0, -CALENDAR_UP)
        super().draw_calendar(c, t)
        c.restore()

    def draw_overlay(self, c, t):
        super().draw_overlay(c, t)
        q, n = self.T["quiet"], self.T["notcold"]
        a = ramp(t, q + 0.45, q + 0.7) * (1 - ramp(t, n - 0.1, n + 0.1))
        if a > 0:                                                          # 화면이 꺼진 휴대폰 위의 표시
            x, y = self.cfg["phone_off"]
            vanish.crescent(c, x, y - 30, 40, a)
            vanish.text(c, self.cfg["muted"], x, y + 62, 40, (0.85, 0.88, 1.0), alpha=a)

    def draw_subtitle(self, c, t):
        plated_sub(c, self, t)

    # ── 검사 ─────────────────────────────────────
    def layout(self, t):
        r = self.overlay_rects(t)
        for n, up in (("알림", CARDS_UP), ("달력", CALENDAR_UP)):
            if n in r:
                x0, y0, x1, y1 = r[n]
                r[n] = (x0, y0 - up, x1, y1 - up)
        return r

    def head_hits(self, t):
        """둥근 머리와 겹치는 얹는 것들. 느린 확대까지 넣어 원과 사각형의 거리를 잰다."""
        sid, a, b = self.shot(t)
        if sid in ("empty", "off"):
            return []
        z = 1.0 + PUSH * clamp((t - a) / max(b - a, 0.1))
        x, y, q = self.cfg["heads"][sid]
        x, y, q = CX + (x - CX) * z, 900 + (y - 900) * z, q * z
        gap = lambda r: math.hypot(max(r[0] - x, x - r[2], 0), max(r[1] - y, y - r[3], 0))
        return [(n, q - gap(r)) for n, r in self.layout(t).items() if gap(r) < q - 1]

    def points(self, t):
        return {}

    def audit(self, fps=60):
        bad = super().audit(fps)
        for i in range(int(self.total * fps)):
            bad += [f"{i / fps:.2f}s {n}-머리 겹침 {d:.0f}px" for n, d in self.head_hits(i / fps)]
        for sid, _, _ in self.shots:
            n = self.count[sid]
            if not n and not (self.dir / f"{sid}.png").exists():
                bad.append(f"컷 없음: {sid}")
            elif n and n < int(self.need(sid) * FPS) - 1:
                bad.append(f"컷이 짧음: {sid} {n}장, 필요 {self.need(sid):.2f}초")
        return bad
