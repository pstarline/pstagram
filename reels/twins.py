"""AI 영상 장면 '5월과 6월의 쌍둥이': 생각 풍선 / 쏟아지는 말(훅) → 1 늘어나는 생각 백 개 → 2 풀리는 엉킨 선 → 3 별자리 아래 둘 → 목도리 하나와 큰 문장 → 댓글 질문.

plan["twins"] 가 있을 때 build.py 가 부른다. 컷 폴더 규칙과 검사는 family/youngest 와 같고, 캐릭터 컷은 tools/wan/twins_shots.py 가 그린다.
생각 풍선·말풍선·엉킨 선·별자리는 여기서 시간 t 의 함수로 그린다. 그래서 렌더하지 않고도 개수와 간격을 검사한다.
"""
from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path

import cairo
import numpy as np

from . import carry, family, film, youngest
from .carry import CX, GOLD, INK, bubble, clamp, ease, pop, ramp, rich, text, width
from .places import PALE

ASK, HOLD = family.ASK, family.HOLD
SHOTS = (("hook", "hook"), ("may", "may"), ("june", "june"), ("both", "both"), ("pair", "scarf"))
NUMBER = dict(may=1, june=2, both=3)
FINAL = ((526, 64), (622, 64))
TITLE, MANY = 106, 100                           # MANY = 대본의 "백 개쯤": 화면의 생각 풍선도 정확히 100개까지 는다
GAP = 9                                          # 풍선이 머리에서 떨어져 있어야 하는 최소 거리
WORDS = ("있잖아", "근데", "그게", "들어봐", "아니", "맞아", "그래서", "왜냐면")
# 쌍둥이자리의 실제 별 (적경 시, 적위 도, 밝기 등급)과 잇는 순서
STARS = dict(castor=(7.577, 31.89, 1.6), pollux=(7.755, 28.03, 1.1), tau=(7.186, 30.25, 4.4), theta=(6.880, 33.96, 3.6), epsilon=(6.732, 25.13, 3.0),
             mu=(6.383, 22.51, 2.9), eta=(6.248, 22.51, 3.3), nu=(6.483, 20.21, 4.1), iota=(7.429, 27.80, 3.8), upsilon=(7.599, 26.90, 4.1), kappa=(7.741, 24.40, 3.6),
             delta=(7.335, 21.98, 3.5), lam=(7.302, 16.54, 3.6), zeta=(7.068, 20.57, 3.9), gamma=(6.629, 16.40, 1.9), xi=(6.755, 12.90, 3.4))
LINES = ("castor tau", "tau theta", "tau epsilon", "epsilon mu", "mu eta", "epsilon nu",
         "pollux upsilon", "upsilon kappa", "upsilon iota", "iota tau", "upsilon delta", "delta zeta", "zeta gamma", "delta lam", "lam xi")


@lru_cache(maxsize=4)
def gemini(cx, top, height, turn=58):
    """{별: (x, y, 반지름)}. 두 사람의 머리(카스토르·폴룩스)가 위로 오게 세운다 (서쪽으로 질 때의 모습)."""
    a = math.radians(turn)
    p = {}
    for n, (ra, dec, m) in STARS.items():
        u, v = -(ra - 7.0) * 15 * math.cos(math.radians(24)), -(dec - 24)
        p[n] = u * math.cos(a) - v * math.sin(a), u * math.sin(a) + v * math.cos(a), 7.4 - 1.05 * m
    xs, ys = [q[0] for q in p.values()], [q[1] for q in p.values()]
    k = height / (max(ys) - min(ys))
    return {n: (cx + (x - (min(xs) + max(xs)) / 2) * k, top + (y - min(ys)) * k, max(r, 2.6)) for n, (x, y, r) in p.items()}


@lru_cache(maxsize=8)
def halo(cx, cy, r0, size, n, region, avoid=()):
    """머리를 둘러싼 고리 위의 생각 풍선 n 개: (x, y). 안쪽 고리부터 차고, 서로 닿지 않고, region 밖과 avoid 안에는 놓지 않는다."""
    x0, y0, x1, y1 = region
    out, r = [], r0
    while len(out) < n and r < r0 + 900:
        m = max(int(2 * math.pi * r / (2.16 * size)), 1)
        ring = []
        for i in range(m):
            a = -math.pi / 2 + (i + 0.5 * (int((r - r0) / size) % 2)) * 2 * math.pi / m
            x, y = cx + r * math.cos(a), cy + r * math.sin(a)
            if x0 + size <= x <= x1 - size and y0 + size <= y <= y1 - size and not any(
                    p - size < x < s + size and q - size < y < w + size for p, q, s, w in avoid):
                ring.append((abs(math.atan2(math.cos(a), -math.sin(a))), x, y))                   # 머리 위에서 양옆으로 번진다
        out += [(x, y) for _, x, y in sorted(ring)]
        r += 2.12 * size
    return tuple(out[:n])


def cloud(c, x, y, r, kind=0, alpha=1.0, rgb=PALE):
    """작은 생각 풍선. r = 풍선이 들어가는 원의 반지름, kind = 안에 든 것(점 셋, 물음표, 느낌표)."""
    lobes = ((-0.50, 0.10, 0.46), (-0.12, -0.32, 0.56), (0.40, -0.12, 0.50), (0.14, 0.32, 0.50))
    c.push_group()
    for grow, col in ((0.0, rgb), (-0.095, INK)):
        for u, v, q in lobes:
            c.new_path()
            c.arc(x + u * r, y + v * r, (q + grow) * r, 0, 7)
            c.set_source_rgb(*col)
            c.fill()
    if kind == 0:
        for u in (-0.34, 0, 0.34):
            c.new_path()
            c.arc(x + u * r, y, 0.095 * r, 0, 7)
            c.set_source_rgb(*rgb)
            c.fill()
    else:
        text(c, "?!"[kind - 1], x, y + 0.30 * r, 0.86 * r, rgb)
    c.pop_group_to_source()
    c.paint_with_alpha(alpha)


def scribble(s, t, k):
    """엉킨 선(k=0) → 하트(k=1) 위의 점 (-1~1)."""
    a = 2 * math.pi * s
    x = 0.60 * math.sin(5 * a + 0.3 + 0.35 * t) + 0.36 * math.sin(11 * a + 1.1 - 0.5 * t)
    y = 0.60 * math.sin(7 * a + 1.7 - 0.3 * t) + 0.36 * math.cos(3 * a + 0.6 * t)
    h = 16 * math.sin(a) ** 3 / 17, -(13 * math.cos(a) - 5 * math.cos(2 * a) - 2 * math.cos(3 * a) - math.cos(4 * a)) / 17
    return x * (1 - k) + h[0] * k, y * (1 - k) + h[1] * k


class Scene(youngest.Scene):
    ACTS = ["hook", "may", "june", "both", "scarf", "you"]
    KEY = "twins"

    def setup(self):
        T = self.T
        self.dir = Path(self.cfg["dir"])
        n = len(self.beats["hook"].words)                                  # 훅 자막은 첫 프레임부터 문장 전체가, 컷이 끝날 때까지
        line, rest = [w for ch in self.chunks for w in ch][:n], [ch for ch in self.chunks if ch[0].start >= T["may"] - 0.01]
        line[0] = carry.Word(line[0].text, 0.0, line[0].end)
        line[-1] = carry.Word(line[-1].text, line[-1].start, max(line[-1].end, T["may"] - 0.3))
        self.chunks = [line] + [ch for ch in rest if ch[0].start < T["scarf"] - 0.01]                  # 큰 문장과 질문은 큰 글자가 대신한다
        for a, b in zip(self.chunks, self.chunks[1:]):                     # "백 / 개쯤" 으로 끊기지 않게 수와 단위를 붙인다
            if a[-1].text == "백" and len(a) > 1:
                b.insert(0, a.pop())
        for ch in self.chunks:                                             # 소리는 오월·유월, 자막은 5월·6월
            ch[:] = [carry.Word(w.text.replace("오월", "5월").replace("유월", "6월"), w.start, w.end) for w in ch]
        ends = [T[a] for _, a in SHOTS[1:]] + [self.total]
        self.shots = [(s, T[a], e) for (s, a), e in zip(SHOTS, ends)]
        self.count = {s: len(list((self.dir / s).glob("*.jpg"))) for s, _ in SHOTS}
        self.spots = {s: {int(k): v for f in (self.dir / s).glob("heads-*.json")
                          for k, v in json.loads(f.read_text(encoding="utf-8")).items()} for s, _ in SHOTS}
        self.full = self.beats["may"].end + 0.1                            # 생각이 백 개가 되는 순간
        self.clear = self.word("june", "자기", T["june"] + 2.2)          # 엉킨 선이 풀리는 순간
        self.sky = self.word("both", "별자리인데", T["both"] + 0.3) - 0.2
        self.second = self.word("scarf", "시끄럽다고", T["scarf"] + 2.0)
        self.ask = T["you"] - 0.1

    # ── 생각 풍선 ────────────────────────────────
    def thoughts(self, t):
        """[(x, y, 반지름, 종류, 진하기)]"""
        sid, a, b = self.shot(t)
        q = self.cfg["thoughts"].get(sid)
        if not q:
            return []
        out = []
        if sid == "both":                                                  # 바깥의 생각이 머리 안으로 모인다
            big = self.cfg["talks"]["both_in"].get("big", 1.0)
            for _, x, y, d, k, i in self.fan("both", "in", t):
                out.append((x, y, 0.15 * big * d, i % 3, k))
            return out
        spots = halo(*q["head"], q["r0"], q["size"], q["n"], tuple(q["region"]), tuple(map(tuple, q.get("avoid", []))))
        for i, (x, y) in enumerate(spots):
            born = -1.0 if sid == "hook" else a + 0.05 + (self.full - 0.3 - a) * (i / max(len(spots) - 1, 1)) ** 0.62
            k = pop(t, born, 0.26, 1.1)
            if k > 0:
                w = 0.6 + 0.4 * math.sin(1.7 * t + 2.4 * i)                # 제자리에서 아주 조금 숨 쉰다
                out.append((x, y + 2.0 * math.sin(1.3 * t + 1.9 * i), q["size"] * 0.93 * k, (i * 7) % 3 if i % 2 else 0, min(k, 1) * (0.80 + 0.20 * w)))
        return out

    # ── 말풍선 ───────────────────────────────────
    def fan(self, sid, way, t):
        """입에서 부챗살로 퍼지는(out) 또는 머리로 모이는(in) 풍선: [(글, x, y, 거리, 진하기, 번호)]. 멀수록 커져서 서로 닿지 않는다."""
        q = self.cfg["talks"][sid + ("_in" if way == "in" else "")]
        (cx, cy, r), (x0, y0, x1, y1) = q["head"], q["region"]
        out = []
        for j, deg in enumerate(q["rays"]):
            u, v = math.cos(math.radians(deg)), -math.sin(math.radians(deg))
            big = q.get("big", 1.0)
            half = (0.15 * big, 0.15 * big) if way == "in" else (0.215 * big, 0.098 * big)                 # 거리 1 마다의 반너비·반높이 (가장 긴 말 기준)
            near = max((1.03 * r + GAP + 10) / (1 - math.hypot(half[0] * u, half[1] * v) * 1.12), r + 26)
            far = min((x1 - cx) / (u + half[0]) if u + half[0] > 0 else 1e9, (x0 - cx) / (u - half[0]) if u - half[0] < 0 else 1e9,
                      (y1 - cy) / (v + half[1]) if v + half[1] > 0 else 1e9, (y0 - cy) / (v - half[1]) if v - half[1] < 0 else 1e9)
            grow = 1 + (0.36 if way == "in" else 0.26 + 0.40 * abs(u)) * (1.18 * big - 0.18)
            p = t / q.get("step", 0.8) + 0.37 * j
            if way == "in":
                p = -p
            for k in range(8):
                d = near * grow ** (k + p % 1)
                if d < far:
                    a = ramp(d, near, near * 1.10) * (1 - ramp(d, far * 0.88, far))
                    i = j * 3 + k - math.floor(p)
                    out.append((WORDS[i % len(WORDS)], cx + u * d, cy + v * d, d, a, i))
        return out

    def talks(self, t):
        """[(글, 사각형, 글자 크기, 진하기)]"""
        sid, a, b = self.shot(t)
        if sid not in self.cfg["talks"]:
            return []
        stop = 1 - ramp(t, self.clear + 0.1, self.clear + 0.55) if sid == "june" else 1.0           # 마음을 알고 나면 말이 멎는다
        out = []
        for s, x, y, d, k, _ in self.fan(sid, "out", t):
            size = 0.112 * self.cfg["talks"][sid].get("big", 1.0) * d
            w, h = width(s, 40) * size / 40 + size * 1.1, size * 1.66
            if k * stop > 0.01:
                out.append((s, (x - w / 2, y - h / 2, x + w / 2, y + h / 2), size, k * stop))
        return out

    def draw_talk(self, c, s, box, size, a):
        k = size / 40
        c.push_group()
        c.save()
        c.translate((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
        c.scale(k, k)
        w, h = (box[2] - box[0]) / k, (box[3] - box[1]) / k
        carry.rrect(c, -w / 2, -h / 2, w, h, 26)
        c.set_source_rgb(*INK)
        c.fill_preserve()
        c.set_source_rgb(*GOLD)
        c.set_line_width(3.6)
        c.stroke()
        text(c, s, 0, 14, 40)
        c.restore()
        c.pop_group_to_source()
        c.paint_with_alpha(a)

    # ── 엉킨 선, 별자리 ──────────────────────────
    def knot(self, t):
        """(가운데 x, y, 반지름, 풀린 정도 0~1)"""
        x, y, r = self.cfg["knot"]
        a = self.T["june"]
        k = 0.30 * ease((t - a) / max(self.clear - a, 0.1)) + 0.70 * ramp(t, self.clear - 0.05, self.clear + 0.85)
        return x, y, r, k

    def draw_knot(self, c, t, alpha):
        x, y, r, k = self.knot(t)
        beat = 1 + 0.05 * math.sin(3.6 * (t - self.clear)) * ramp(t, self.clear + 0.9, self.clear + 1.3)
        col = [p + (g - p) * ramp(k, 0.3, 0.95) for p, g in zip(PALE, GOLD)]
        c.push_group()
        c.new_path()
        for i in range(361):
            u, v = scribble(i / 360, t, k)
            c.line_to(x + u * r * beat, y + v * r * beat)
        c.close_path()
        c.set_line_join(cairo.LINE_JOIN_ROUND)
        if k > 0.9:
            c.set_source_rgba(*GOLD, 0.22 * ramp(k, 0.9, 1))
            c.fill_preserve()
        for w, a in ((22, 0.10 * k), (13, 0.16 * k), (4.5 + 3.5 * k, 1.0)):
            c.set_source_rgba(*col, a)
            c.set_line_width(w)
            c.stroke_preserve()
        c.new_path()
        c.pop_group_to_source()
        c.paint_with_alpha(alpha)

    def draw_stars(self, c, t, alpha, t0, cfg):
        s = gemini(*cfg)
        done = (t - t0) / 1.5 * len(LINES)
        c.set_line_cap(cairo.LINE_CAP_ROUND)
        for i, line in enumerate(LINES):
            if (k := ease(done - i * 0.86)) > 0:
                (ax, ay, _), (bx, by, _) = (s[n] for n in line.split())
                c.move_to(ax, ay)
                c.line_to(ax + (bx - ax) * k, ay + (by - ay) * k)
                c.set_source_rgba(*GOLD, 0.62 * alpha)
                c.set_line_width(3.2)
                c.stroke()
        on = ramp(t, t0 - 0.5, t0)
        for i, (x, y, r) in enumerate(s.values()):
            tw = 0.85 + 0.15 * math.sin(2.1 * t + i * 1.7)
            for q, a in ((3.6, 0.10), (2.0, 0.22), (1.0, 1.0)):
                c.new_path()
                c.arc(x, y, r * q, 0, 7)
                c.set_source_rgba(1, 0.95, 0.80, a * tw * alpha * on)
                c.fill()

    def tags(self, t):
        """이름표 [(글, x, 밑선 y, 크기, 색, 진하기)]"""
        sid = self.shot(t)[0]
        if sid == "pair" and t < self.ask:
            return []
        k = ramp(t, self.ask, self.ask + 0.25) if sid == "pair" else 1.0
        return [(s, *self.cfg["tags"][sid][i], col, k) for i, (s, col) in enumerate((("5월", PALE), ("6월", GOLD)))
                if self.cfg["tags"].get(sid) and self.cfg["tags"][sid][i]]

    def cta(self):
        w = width(self.cfg["cta"].replace("*", ""), 58) + 84
        return CX - w / 2, 1444, CX + w / 2, 1570

    # ── 그리기 ───────────────────────────────────
    def draw(self, c, t):
        cur = self.shot(t)
        sid = cur[0]
        self.paint(c, cur, t)
        dim = self.dark(t)
        if dim > 0:
            c.set_source_rgba(*film.NIGHT, 0.94 * dim)
            c.paint()
        lit = 1 - dim
        if sid == "both":
            self.draw_stars(c, t, lit, self.sky, tuple(self.cfg["stars"]["both"]))
        if sid == "pair" and t >= self.ask:
            self.draw_stars(c, t, lit * ramp(t, self.ask, self.ask + 0.4), self.ask - 1.2, tuple(self.cfg["stars"]["pair"]))
        for x, y, r, kind, a in self.thoughts(t):
            cloud(c, x, y, r, kind, a * lit)
        for q in self.talks(t):
            self.draw_talk(c, *q[:3], q[3] * lit)
        if sid == "june":
            self.draw_knot(c, t, lit)
        if sid in NUMBER:
            k = max(pop(t, cur[1], 0.3), 0.01)
            c.save()
            c.translate(112, 505)
            c.scale(k, k)
            text(c, str(NUMBER[sid]), 0, 56, 150, GOLD, lit=True)
            c.restore()
        for s, x, y, size, col, a in self.tags(t):
            text(c, s, x, y, size, col, alpha=a * lit)
        if sid == "pair" and t < self.ask + 0.1:
            out = 1 - ramp(t, self.ask - 0.2, self.ask)
            for line, (y, size), t0 in zip(self.cfg["final"], FINAL, (self.T["scarf"], self.second)):
                if (a := ramp(t, t0 - 0.05, t0 + 0.2) * out) > 0:
                    rich(c, line, CX, y + 14 * (1 - ramp(t, t0 - 0.05, t0 + 0.25)), size, a)
        rich(c, self.cfg["title"], CX, 362, TITLE)                         # 고정 제목
        if sid != "pair":
            film.plated_sub(c, self, t)
        if t >= self.ask:
            x0, y0, x1, y1 = self.cta()
            c.push_group()
            bubble(c, x0, y0, x1, y1, None, None)
            rich(c, self.cfg["cta"], CX, y0 + 83, 58)
            c.restore()
            c.pop_group_to_source()
            c.paint_with_alpha(ramp(t, self.ask, self.ask + 0.2))

    # ── 검사 ─────────────────────────────────────
    def key_times(self):
        T = self.T
        return [("첫 프레임", 0.0), ("훅 끝", T["may"] - 0.25), ("[1] 앞", T["may"] + 0.9), ("[1] 백 개", T["june"] - 0.2), ("[2] 엉킴", T["june"] + 0.8), ("[2] 풀리는 중", self.clear + 0.4),
                ("[2] 하트", T["both"] - 0.25), ("[3] 앞", T["both"] + 0.8), ("[3] 끝", T["scarf"] - 0.25), ("큰 문장 앞", self.second - 0.2), ("큰 문장", self.ask - 0.4), ("질문", self.ask + 1.0), ("끝", self.total - 0.05)]

    def layout(self, t):
        sid, r = self.shot(t)[0], {}
        w = width(self.cfg["title"].replace("*", ""), TITLE) / 2
        r["제목"] = (CX - w, 266, CX + w, 386)
        if sid in NUMBER:
            r["숫자"] = (70, 446, 156, 566)
        for s, x, y, size, _, a in self.tags(t):
            r[f"이름표 {s}"] = (x - width(s, size) / 2, y - 0.8 * size, x + width(s, size) / 2, y + 0.12 * size)
        if sid == "june":
            x, y, q, _ = self.knot(t)
            r["엉킨 선"] = (x - q, y - q, x + q, y + q)
        if sid == "both" or t >= self.ask:
            s = gemini(*self.cfg["stars"][sid]).values()
            r["별자리"] = (min(p[0] for p in s) - 8, min(p[1] for p in s) - 8, max(p[0] for p in s) + 8, max(p[1] for p in s) + 8)
        if sid == "pair" and t < self.ask:
            w = max(width(s.replace("*", ""), z) for s, (_, z) in zip(self.cfg["final"], FINAL)) / 2
            r["큰 문장"] = (CX - w, 466, CX + w, 642)
        elif any(ch[0].start - 0.04 <= t < ch[-1].end + 0.22 for ch in self.chunks):
            r["자막"] = (CX - 385, 1330, CX + 385, 1422)
        if t >= self.ask:
            r["질문"] = self.cta()
        return r

    def crowd(self, t):
        """풍선끼리, 풍선과 머리·글자가 닿는 곳 (작은 풍선이 많아서 따로 센다)."""
        bad = []
        ts, sp = self.thoughts(t), self.talks(t)
        box = [(f"생각{i + 1}", x - r * 0.96, y - r * 0.88, x + r * 0.90, y + r * 0.82) for i, (x, y, r, _, _) in enumerate(ts)] + [(f"말{i + 1} {s}", *b) for i, (s, b, _, _) in enumerate(sp)]
        if not box:
            return bad
        B = np.array([b[1:] for b in box])
        for n, (x, y, r) in self.heads(t).items():
            d = r + GAP - np.hypot(np.maximum(np.maximum(B[:, 0] - x, x - B[:, 2]), 0), np.maximum(np.maximum(B[:, 1] - y, y - B[:, 3]), 0))
            bad += [f"{t:.2f}s {box[i][0]}-{n} 머리에 너무 가까움 {d[i]:.0f}px" for i in np.flatnonzero(d > 0)]
        A = np.concatenate([B, np.array(list(self.layout(t).values()))])
        names = [b[0] for b in box] + list(self.layout(t))
        ov = np.minimum(np.minimum(A[:, None, 2], A[None, :, 2]) - np.maximum(A[:, None, 0], A[None, :, 0]), np.minimum(A[:, None, 3], A[None, :, 3]) - np.maximum(A[:, None, 1], A[None, :, 1]))
        for i, j in zip(*np.nonzero(np.triu(ov > 1.5, 1))):
            if i < len(box):
                r = ts[i][2] + ts[j][2] if j < len(ts) else 0              # 생각 풍선끼리는 동그라미로 잰다
                if j >= len(ts) or r * 0.92 > math.hypot(ts[i][0] - ts[j][0], ts[i][1] - ts[j][1]):
                    bad.append(f"{t:.2f}s {names[i]}-{names[j]} 겹침 {ov[i, j]:.0f}px")
        return bad

    def audit(self, fps=60):
        skip = ("마지막 문장이", "댓글 질문이", "큰 문장이")
        bad = [b for b in family.Scene.audit(self, fps) if not b.startswith(skip)]
        for i in range(int(self.total * 12)):
            bad += self.crowd(i / 12)
        many = len(self.thoughts(self.T["june"] - 0.15))
        if many != self.cfg.get("many", MANY):
            bad.append(f"생각 풍선이 {many}개: 대본의 '백 개쯤'과 다름")
        if self.T["june"] - self.full < 0.4:
            bad.append("백 개가 다 찬 화면이 0.4초보다 짧음")
        if self.ask - 0.2 - self.second < HOLD:
            bad.append("큰 문장이 2초보다 짧게 떠 있음: gap 을 늘리세요")
        if self.total - self.ask < ASK:
            bad.append("댓글 질문이 3초보다 짧음: tail 을 늘리세요")
        return [b.replace("family_shots", "twins_shots") for b in bad]
