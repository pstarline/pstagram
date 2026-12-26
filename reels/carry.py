"""2D 플랫 장면 '떠안기': 막대 캐릭터의 팔 위에 부탁이 하나씩 쌓이고, 말풍선이 길어지다 한 문장만 남는다.

build.py 가 plan["carry"] 가 있을 때 부른다. 비트마다 "act" 가 있고 실제 음성 타이밍으로 움직인다:
  hook → task → backlog → plans → refuse → explain → counter → deal → sentence → silence → same → ask

모든 움직임은 시간 t 의 함수(Scene.geometry)다. 그래서 렌더하지 않고도 겹침·발 미끄러짐을 검사할 수 있다
(audit). 물건은 '손 위치'에서 계산되고, 발은 디딘 동안 좌표가 고정된다.
"""
from __future__ import annotations

import math
import multiprocessing as mp
import random
import subprocess
from functools import lru_cache
from pathlib import Path

import cairo
from PIL import Image, ImageFilter

from .captions import SENT_END, chunk_words
from .tts import Beat, Word

W, H = 1080, 1920
FPS = 30
GROUND = 1290
CX = 462                       # 오른쪽 230px(액션 버튼)을 뺀 화면의 중앙
SAFE_R = 850
WHITE, GOLD, INK = (1, 1, 1), (0.96, 0.75, 0.25), (0.05, 0.065, 0.14)
ACTS = ["hook", "task", "backlog", "plans", "refuse", "explain", "counter", "deal", "sentence", "silence",
        "same", "ask"]

SKIN = {  # (가까운 팔다리·몸, 먼 팔다리)
    "hero": ((1.0, 1.0, 1.0), (0.78, 0.81, 0.93)),
    "coworker": ((0.47, 0.59, 0.87), (0.34, 0.44, 0.70)),
    "friend": ((0.90, 0.66, 0.79), (0.70, 0.48, 0.63)),
}
HERO_X, GUEST_X = 330, 985
LIMB, HEAD_R, LEG, TORSO, ARM_U, ARM_F = 19, 88, 142, 190, 125, 150   # LIMB, HEAD_R 은 반지름
STANCE = 32
ITEMS = {"box1": (210, 108), "box2": (180, 92), "cal": (100, 104), "clock": (80, 92)}
# 쌓인 자리: (가로 오프셋, 아래에 깔린 높이, 층)
SLOT = {"box1": (0, 0, 0), "box2": (0, 108, 1), "cal": (-42, 200, 2), "clock": (56, 200, 2)}
HELD = {"box2": (0, 0), "box1": (0, 92), "cal": (-48, 0), "clock": (52, 0)}  # 건네는 사람이 들고 있는 자리


# ── 보간 ────────────────────────────────────────
def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def lerp(a, b, k):
    return a + (b - a) * k


def ease(x):
    x = clamp(x)
    return x * x * (3 - 2 * x)


def ramp(t, t0, t1):
    return ease((t - t0) / max(t1 - t0, 1e-6))


def pop(t, t0, d=0.32, s=1.7):
    """0 → 살짝 넘쳤다가 1."""
    x = clamp((t - t0) / d)
    return 0.0 if x <= 0 else 1 + (s + 1) * (x - 1) ** 3 + s * (x - 1) ** 2


def bump(t, t0, freq=9.0, decay=5.5):
    """착지 충격: t0 에 0 에서 시작해 눌렸다 돌아오는 감쇠 진동."""
    d = t - t0
    return math.sin(freq * d) * math.exp(-decay * d) if d > 0 else 0.0


# ── 걷기: 디딘 발은 절대 움직이지 않는다 ──────────────
class Walk:
    def __init__(self, x: float, moves: list[tuple[float, float, float]] = ()):
        """moves: (시작, 끝, 도착 x)."""
        self.x0 = x
        self.swings = {0: [], 1: []}      # 발마다 (t0, t1, from, to)
        pos = [x - STANCE, x + STANCE]
        for t0, t1, x1 in moves:
            start, dx = (pos[0] + pos[1]) / 2, x1 - (pos[0] + pos[1]) / 2
            n = max(3, math.ceil(abs(dx) / 85))
            d = (t1 - t0) / n
            first = 1 if dx > 0 else 0
            for j in range(n):
                f = (first + j) % 2
                last = j >= n - 2
                to = x1 + (STANCE if f else -STANCE) if last else start + dx * (j + 1.5) / n
                self.swings[f].append((t0 + j * d, t0 + (j + 1) * d, pos[f], to))
                pos[f] = to

    def foot(self, f: int, t: float) -> tuple[float, float]:
        x = self.x0 + (STANCE if f else -STANCE)
        for t0, t1, a, b in self.swings[f]:
            if t >= t1:
                x = b
            elif t > t0:
                u = (t - t0) / (t1 - t0)
                return lerp(a, b, ease(u)), 26 * math.sin(math.pi * u)
        return x, 0.0

    def body(self, t: float) -> float:
        n = 9
        ts = [t + (i - n // 2) * 0.035 for i in range(n)]
        return sum(self.foot(0, s)[0] + self.foot(1, s)[0] for s in ts) / (2 * n)


# ── 캐릭터 골격 ───────────────────────────────────
def skeleton(walk: Walk, t: float, face: float, lean=0.0, dip=0.0, near=(8, 10), far=(-6, 2), nod=0.0,
             look=None) -> dict:
    """face: -1(왼쪽)~1(오른쪽). 팔 각도: 0=아래로, 90=보는 방향으로 수평."""
    bx = walk.body(t)
    feet = [walk.foot(0, t), walk.foot(1, t)]
    ankles = [(fx, GROUND - LIMB - lift) for fx, lift in feet]
    hx = bx + face * dip * 0.35
    hy = GROUND - LIMB - 2 * LEG + 6 + dip
    for (ax, ay), (_, lift) in zip(ankles, feet):     # 디딘 발에 다리가 닿게 골반을 낮춘다
        if lift < 1:
            hy = max(hy, ay - math.sqrt(max((2 * LEG - 1) ** 2 - (ax - hx) ** 2, 1)))
    hip = (hx, hy)
    a = math.radians(lean)
    neck = (hx - face * TORSO * math.sin(a), hy - TORSO * math.cos(a))
    b = math.radians(lean * 0.6 - nod)
    head = (neck[0] - face * (HEAD_R + 4) * math.sin(b), neck[1] - (HEAD_R + 4) * math.cos(b))
    sh = mix(neck, hip, 0.12)                          # 몸통 축 위라서 어깨에 턱이 안 생긴다

    def arm(ang):
        u, f = math.radians(ang[0]), math.radians(ang[1])
        el = (sh[0] + face * ARM_U * math.sin(u), sh[1] + ARM_U * math.cos(u))
        return [sh, el, (el[0] + face * ARM_F * math.sin(f), el[1] + ARM_F * math.cos(f))]

    def leg(ank):
        dx, dy = ank[0] - hx, ank[1] - hy
        d = clamp(math.hypot(dx, dy), 1, 2 * LEG - 0.01)
        h = math.sqrt(LEG ** 2 - (d / 2) ** 2) * face
        return [hip, (hx + dx / 2 + dy / d * h, hy + dy / 2 - dx / d * h), ank]
    legs = [leg(p) for p in ankles]
    nf = 0 if face >= 0 else 1                       # 화면에서 뒤쪽(먼) 다리
    return dict(face=face, look=face if look is None else look, hip=hip, neck=neck, head=head, near=arm(near), far=arm(far),
                leg_far=legs[1 - nf], leg_near=legs[nf], feet=feet, x=bx)


def subtitle_chunks(words):
    """한 줄 자막 묶음. '돼요'처럼 한 단어만 남는 줄은 앞줄에서 한 단어를 데려온다."""
    out = chunk_words(words, max_words=5, max_chars=12)
    for a, b in zip(out, out[1:]):
        if len(b) == 1 and len(a) >= 3 and not a[-1].text.endswith(SENT_END):
            b.insert(0, a.pop())
    return out


def mix(a, b, k):
    return tuple(lerp(p, q, k) for p, q in zip(a, b))


class Scene:
    ACTS = ACTS
    KEY = "carry"

    def __init__(self, plan: dict, beats: list[Beat], words: list[Word], total: float):
        self.cfg, self.total = plan[self.KEY], total
        self.T = {}
        for k, (b, pb) in enumerate(zip(beats, plan["beats"])):
            if pb.get("act"):
                self.T[pb["act"]] = 0.0 if k == 0 else b.start
        miss = [a for a in self.ACTS if a not in self.T]
        if miss:
            raise ValueError(f"{self.KEY} 장면에 필요한 act 가 없음: {miss}")
        self.beats = {pb["act"]: b for b, pb in zip(beats, plan["beats"]) if pb.get("act")}
        self.chunks = subtitle_chunks(words)
        self.setup()

    def setup(self):
        T = self.T
        # 물건이 건너오는 시각 (출발, 도착)
        self.yes = self.word("task", "네", T["task"] + 2.4)
        h1 = self.yes - 0.25
        self.hop = {"box1": (h1, h1 + 0.6), "box2": (T["backlog"] + 0.25, T["backlog"] + 0.85),
                    "cal": (T["plans"] + 1.55, T["plans"] + 2.15), "clock": (T["plans"] + 2.35, T["plans"] + 2.95)}
        self.down = T["same"] + 0.15                                   # 내려놓기 시작
        self.no = self.word("sentence", "오늘은", T["sentence"] + 1.8)  # "오늘은 어려워요."
        self.no_end = self.beats["sentence"].end
        self.walks = {
            "hero": Walk(HERO_X),
            "coworker": Walk(1400, [(T["task"] - 0.55, T["task"] + 0.65, GUEST_X),
                                    (T["backlog"] + 1.25, T["backlog"] + 2.35, 1300),
                                    (T["counter"] - 0.35, T["counter"] + 0.75, GUEST_X),
                                    (T["silence"] + 1.35, T["silence"] + 2.5, 1300)]),
            "friend": Walk(1400, [(T["plans"] - 0.3, T["plans"] + 1.05, GUEST_X),
                                  (T["refuse"] + 0.25, T["refuse"] + 1.45, 1300)]),
        }

    def word(self, act, prefix, default):
        return next((w.start for w in self.beats[act].words if w.text.startswith(prefix)), default)

    # ── 상태 ─────────────────────────────────────
    def weight(self, t):
        """팔 위 무게 0~1."""
        T = self.T
        if t < T["task"] + 0.5:
            return 1 - ramp(t, T["task"] - 0.15, T["task"] + 0.35)
        w = sum(k * ramp(t, self.hop[i][1], self.hop[i][1] + 0.35)
                for i, k in (("box1", .25), ("box2", .3), ("cal", .2), ("clock", .25)))
        return w * (1 - ramp(t, self.down + 0.15, self.down + 0.7))

    def hero(self, t):
        T, w = self.T, self.weight(t)
        jolt = sum(bump(t, self.hop[i][1]) for i in self.hop)
        breath = math.sin(t * 2 * math.pi / 3.2)
        rest_n, rest_f = (7 + breath, 12), (-8 - breath, 0)
        carry_n, carry_f = (35 - 9 * w - 5 * jolt, 90), (31 - 9 * w - 5 * jolt, 90)
        k = max(1 - ramp(t, T["task"] - 0.02, T["task"] + 0.4),          # 훅의 짐을 내려놓고 → 다시 받는다
                ramp(t, self.hop["box1"][0] - 0.45, self.hop["box1"][0] + 0.1)
                * (1 - ramp(t, self.down + 0.5, self.down + 1.2)))
        near, far = mix(rest_n, carry_n, k), mix(rest_f, carry_f, k)
        # 마지막: 손 흔들기 (말풍선이 뜰 때)
        up = ramp(t, self.cta - 0.1, self.cta + 0.6)
        wave = 14 * math.sin((t - self.cta) * 2 * math.pi * 1.5) * up
        near = mix(near, (104, 160 + wave), up)
        look = lerp(1.0, 0.35, ramp(t, T["same"] + 1.0, T["same"] + 1.4))      # 마지막엔 보는 사람 쪽으로
        return skeleton(self.walks["hero"], t, 1.0, look=look, lean=1.5 + 6.5 * w + 2 * jolt,
                        dip=24 * w + 16 * jolt + 1.5 * breath, near=near, far=far)

    @property
    def cta(self):
        return self.T["same"] + 1.35

    def guest(self, who, t):
        T = self.T
        items = ("box1", "box2") if who == "coworker" else ("cal", "clock")
        last = max(self.hop[i][0] for i in items)
        if who == "coworker" and t > T["counter"] - 0.5:          # 두 번째 등장: 빈손으로 이유를 풀어준다
            turn = T["silence"] + 1.1
            talk = ramp(t, T["counter"] + 0.45, T["counter"] + 0.95) * (1 - ramp(t, T["deal"] + 0.8, T["deal"] + 1.3))
            nod = 9 * math.sin(math.pi * clamp((t - T["silence"] - 0.35) / 0.55))
            near = mix((8, 12), (42, 118 + 8 * math.sin(t * 7)), talk)
            far, busy = (-8, 0), talk
        else:
            turn = (T["backlog"] + 1.0) if who == "coworker" else T["refuse"] + 0.0
            nod = 0
            busy = k = 1 - ramp(t, last + 0.2, last + 0.65)
            near, far = mix((8, 12), (35, 90), k), mix((-8, 0), (31, 90), k)
        face = lerp(-1, 1, ramp(t, turn, turn + 0.24))
        walk = self.walks[who]
        # 걸을 때 빈 팔을 다리와 반대로 흔든다. 서 있으면 정확히 0 이라 켜지고 꺼지는 순간이 없다
        sw = (walk.foot(0, t)[0] - walk.foot(1, t)[0] + 2 * STANCE) * 0.13 * (1 - busy)
        near, far = (near[0] + sw, near[1] + sw), (far[0] - sw, far[1] - sw)
        return skeleton(walk, t, face, lean=1, near=near, far=far, nod=nod)

    def slot(self, item, hero, t):
        """주인공 팔 위 자리: (중심 x, 바닥 y)."""
        ox, base, level = SLOT[item]
        sway = 5.0 * self.weight(t) * math.sin(t * 2 * math.pi * 0.55)
        hand = hero["near"][2]
        return hand[0] - 10 + ox + sway * level, hand[1] - LIMB - base

    def items(self, t, hero, guests):
        """[(이름, 중심x, 바닥y, 크기배율)]."""
        T, out = self.T, []
        hand = hero["near"][2]
        for i, name in enumerate(ITEMS):
            t0, t1 = self.hop[name]
            if t < T["task"] + 0.5:                                  # 훅: 다 떠안은 모습 → 위에서부터 사라짐
                s = 1 - ramp(t, T["task"] - 0.12 - 0.05 * i, T["task"] + 0.06 - 0.05 * i)
                if s > 0.01:
                    out.append((name, *self.slot(name, hero, t), s))
                    continue
            if t < t1:
                who = "coworker" if name.startswith("box") else "friend"
                g = guests[who]
                gx, gy = g["near"][2]
                ox, base = HELD[name]
                src = (gx + 10 + ox, gy - LIMB - base)
                if t < t0:
                    out.append((name, *src, 1.0))
                    continue
                sk = self.guest(who, t0)["near"][2]                   # 떠난 순간의 자리에서 출발
                src = (sk[0] + 10 + ox, sk[1] - LIMB - base)
                dst = self.slot(name, hero, t)
                u = (t - t0) / (t1 - t0)
                apex = min(src[1], dst[1]) - 62
                x = lerp(src[0], dst[0], ease((u - 0.16) / 0.56))
                y = lerp(src[1], apex, ease(u / 0.34)) if u < 0.62 else lerp(apex, dst[1], ((u - 0.62) / 0.38) ** 2)
                out.append((name, x, y, 1.0))
            elif t < self.down:
                out.append((name, *self.slot(name, hero, t), 1.0))
            else:                                                     # 한 덩어리로 바닥에 내려놓는다
                ox, base, level = SLOT[name]
                d = 1.0
                u = clamp((t - self.down) / d)
                x0, y0 = self.slot(name, self.hero(self.down), self.down)
                x = lerp(x0, 722 + ox, ease((u - 0.02) / 0.5))
                top, lag = y0 - 46 - 5 * level, 0.045 * level          # 위층이 조금 더 뜨고 늦게 내려앉는다 (겹치지 않게)
                v = u - lag
                y = lerp(y0, top, ease(u / 0.3)) if v < 0.5 else lerp(
                    top, GROUND - base, clamp((v - 0.5) / 0.4) ** 2)
                out.append((name, x, y, 1.0))
        return out

    def todo(self, t):
        """내 일(금색 체크리스트): 부탁을 받을 때마다 뒤로 밀리고, 내려놓으면 돌아온다. (x, 밝기, 체크 수)"""
        T = self.T
        stops = [206, 150, 104, 74, 48]
        if t < T["task"] + 0.5:
            x = lerp(stops[4], stops[0], ramp(t, T["task"] - 0.1, T["task"] + 0.4))
        else:
            x = stops[0]
            for i, n in enumerate(self.hop):
                x += (stops[i + 1] - stops[i]) * ramp(t, self.hop[n][1], self.hop[n][1] + 0.3)
            x = lerp(x, stops[0] - 6, ramp(t, self.down + 0.85, self.down + 1.25))
        ticks = sum(t > self.cta + 0.35 + 0.35 * i for i in range(3))
        return x, lerp(0.4, 1.0, (x - stops[4]) / (stops[0] - stops[4])), ticks

    def audit(self, fps=60):
        return audit(self, fps)

    def draw(self, c, t):
        draw(c, self, t)

    def geometry(self, t):
        hero = self.hero(t)
        guests = {g: self.guest(g, t) for g in ("coworker", "friend")}
        return dict(hero=hero, guests=guests, items=self.items(t, hero, guests), todo=self.todo(t))

    # ── 표정 ─────────────────────────────────────
    def mood(self, who, t):
        T = self.T
        if who == "hero":
            seq = [(0, "tired"), (T["task"] - 0.05, "smile"), (self.yes, "happy"), (self.hop["box1"][1] + 0.1, "smile"),
                   (self.hop["box2"][1], "flat"), (T["plans"] + 0.6, "worry"), (self.hop["clock"][1], "tired"),
                   (T["sentence"] + 0.2, "flat"), (self.no - 0.05, "talk"), (self.no_end, "flat"),
                   (T["silence"] + 1.5, "smile"), (self.down + 0.7, "happy")]
        elif who == "coworker":
            seq = [(0, "talk"), (self.hop["box1"][0], "happy"), (T["counter"] - 0.5, "smile"),
                   (T["counter"] + 0.5, "talk"), (T["deal"] + 0.8, "smile"), (T["silence"] + 0.3, "happy")]
        else:
            seq = [(0, "smile"), (T["plans"] + 0.5, "talk"), (self.hop["cal"][0], "happy")]
        return [m for s, m in seq if s <= t][-1]

    def key_times(self):
        """승인용 핵심 프레임: (설명, 시각)."""
        T = self.T
        return [("훅", 0.9), ("1 부탁", self.hop["box1"][0] - 0.75), ("1 또 받음", self.hop["box1"][0] + 0.36),
                ("1 내 일이 밀림", self.hop["box2"][1] + 0.3), ("2 약속", self.hop["cal"][0] - 0.3),
                ("2 다 떠안음", self.hop["clock"][1] + 0.25), ("3 거절할 때", T["refuse"] + 2.4),
                ("3 이유가 길어짐", T["counter"] - 0.15), ("3 하나씩 풀림", T["deal"] - 0.1),
                ("3 협상", T["deal"] + 1.1), ("한 문장", self.no + 0.7), ("침묵", T["silence"] + 0.7),
                ("내려놓기", self.down + 0.42), ("마무리 CTA", self.total - 0.6)]


# ── 검사: 렌더 전에 숫자로 확인 ──────────────────────
def _seg_rect(p, q, x0, y0, x1, y1):
    """선분과 사각형 사이 거리 (표본)."""
    best = 1e9
    for i in range(25):
        k = i / 24
        x, y = lerp(p[0], q[0], k), lerp(p[1], q[1], k)
        best = min(best, math.hypot(max(x0 - x, 0, x - x1), max(y0 - y, 0, y - y1)))
    return best


def audit(sc: Scene, fps: int = 60) -> list[str]:
    """겹침(물건-물건, 물건-머리·몸통·팔), 디딘 발 미끄러짐, 순간이동을 전 구간에서 찾는다."""
    bad, prev, before = [], None, {}
    tol = 1.5
    for k in range(int(sc.total * fps)):
        t = k / fps
        g = sc.geometry(t)
        rects = {n: (x - ITEMS[n][0] / 2, y - ITEMS[n][1], x + ITEMS[n][0] / 2, y)
                 for n, x, y, s in g["items"] if s > 0.99 and x - ITEMS[n][0] / 2 < W}   # 화면 안만
        names = list(rects)
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                A, B = rects[a], rects[b]
                ov = min(min(A[2], B[2]) - max(A[0], B[0]), min(A[3], B[3]) - max(A[1], B[1]))
                if ov > tol:
                    bad.append(f"{t:.2f}s {a}-{b} 겹침 {ov:.0f}px")
        people = {"hero": g["hero"], **g["guests"]}
        for who, p in people.items():
            for n, r in rects.items():
                d = _seg_rect(p["head"], p["head"], *r) - HEAD_R
                if d < -tol:
                    bad.append(f"{t:.2f}s {n}-{who} 머리 겹침 {-d:.0f}px")
                for part, pts in (("몸통", [p["hip"], p["neck"]]), ("팔", p["near"]), ("다리", p["leg_near"]),
                                  ("다리", p["leg_far"])):
                    d = min(_seg_rect(u, v, *r) for u, v in zip(pts, pts[1:])) - LIMB
                    if d < -tol:
                        bad.append(f"{t:.2f}s {n}-{who} {part} 겹침 {-d:.0f}px")
            for f in (0, 1):
                if prev and p["feet"][f][1] == 0 and prev[who]["feet"][f][1] == 0:
                    slip = abs(p["feet"][f][0] - prev[who]["feet"][f][0])
                    if slip > 0.01:
                        bad.append(f"{t:.2f}s {who} 발 미끄러짐 {slip:.1f}px")
            for leg in (p["leg_near"], p["leg_far"]):
                gap = math.dist(leg[1], leg[2]) - LEG
                if abs(gap) > 3:
                    bad.append(f"{t:.2f}s {who} 다리 길이 {gap:+.0f}px")
        now = {n: (r[2], r[3]) for n, r in rects.items()}
        for who, p in people.items():
            now |= {f"{who} 머리": p["head"], f"{who} 손": p["near"][2], f"{who} 무릎": p["leg_near"][1]}
        for n, q in now.items():
            if q[0] > W + 40:                                         # 화면 밖에서 대기 중
                continue
            limit = 75 if n in ITEMS else 60                          # 30fps 한 프레임 이동량 (물건은 낙하라 더 빠름)
            if n in before and (step := math.dist(q, before[n]) * fps / 30) > limit:
                bad.append(f"{t:.2f}s {n} 튐 {step:.0f}px")
        prev, before = people, now
    return bad


# ── 그리기 ──────────────────────────────────────
@lru_cache(maxsize=1)
def font() -> tuple[str, int]:
    out = subprocess.run(["fc-list", ":family=NanumSquareRound"], capture_output=True, text=True).stdout
    if "ExtraBold" in out:
        return "NanumSquareRound ExtraBold", cairo.FONT_WEIGHT_NORMAL
    return "Noto Sans CJK KR", cairo.FONT_WEIGHT_BOLD


def use_font(c, size):
    fam, w = font()
    c.select_font_face(fam, cairo.FONT_SLANT_NORMAL, w)
    c.set_font_size(size)


_probe = cairo.Context(cairo.ImageSurface(cairo.FORMAT_A8, 8, 8))


@lru_cache(maxsize=512)
def width(s, size):
    use_font(_probe, size)
    return _probe.text_extents(s).x_advance


@lru_cache(maxsize=256)
def glow(s, size, rgb, blur):
    pad = blur * 3
    w, h = int(width(s, size) + pad * 2), int(size * 1.5 + pad * 2)
    a = cairo.ImageSurface(cairo.FORMAT_A8, w, h)
    c = cairo.Context(a)
    use_font(c, size)
    c.move_to(pad, pad + size)
    c.show_text(s)
    a.flush()
    im = Image.frombuffer("L", (w, h), bytes(a.get_data()), "raw", "L", a.get_stride(), 1)
    im = im.filter(ImageFilter.GaussianBlur(blur))
    m = cairo.ImageSurface(cairo.FORMAT_A8, w, h)
    st, data = m.get_stride(), m.get_data()
    raw = im.tobytes()
    for y in range(h):
        data[y * st:y * st + w] = raw[y * w:(y + 1) * w]
    m.mark_dirty()
    return m, pad


def text(c, s, x, y, size, rgb=WHITE, anchor="center", alpha=1.0, lit=False):
    """lit=True 면 금색 글로우 (스타일 기준 이미지의 강조 단어)."""
    adv = width(s, size)
    tx = x - adv / 2 if anchor == "center" else x - adv if anchor == "right" else x
    if lit:
        m, pad = glow(s, size, rgb, max(6, int(size * 0.17)))
        c.set_source_rgba(*rgb, 0.75 * alpha)
        c.mask_surface(m, tx - pad, y - pad - size)
    use_font(c, size)
    c.set_source_rgba(*rgb, alpha)
    c.move_to(tx, y)
    c.show_text(s)
    return adv


def rich(c, s, x, y, size, alpha=1.0):
    """'*제일 먼저* 지치는 이유' → 별표 안은 금색 글로우."""
    parts = s.split("*")
    tx = x - sum(width(p, size) for p in parts) / 2
    for i, p in enumerate(parts):
        if p:
            tx += text(c, p, tx, y, size, GOLD if i % 2 else WHITE, "left", alpha, lit=bool(i % 2))


def rrect(c, x, y, w, h, r):
    r = min(r, w / 2, h / 2)
    c.new_sub_path()
    for cx, cy, a in ((x + w - r, y + r, -90), (x + w - r, y + h - r, 0), (x + r, y + h - r, 90), (x + r, y + r, 180)):
        c.arc(cx, cy, r, math.radians(a), math.radians(a + 90))
    c.close_path()


def fill(c, rgb, a=1.0):
    c.set_source_rgba(*rgb, a)
    c.fill()


def tube(c, pts, rgb, half=LIMB, soft=46):
    """관절이 꺾이지 않고 휘는 팔다리: 꺾이는 점을 곡선으로 깎은 한 획."""
    c.move_to(*pts[0])
    for p, q, r in zip(pts, pts[1:], pts[2:]):
        a, b = max(math.dist(p, q), 1), max(math.dist(q, r), 1)
        k = min(soft, a * 0.48, b * 0.48)
        m, n = mix(q, p, k / a), mix(q, r, k / b)
        c.line_to(*m)
        c.curve_to(*mix(m, q, .66), *mix(n, q, .66), *n)
    c.line_to(*pts[-1])
    c.set_line_width(half * 2)
    c.set_line_cap(cairo.LINE_CAP_ROUND)
    c.set_line_join(cairo.LINE_JOIN_ROUND)
    c.set_source_rgb(*rgb)
    c.stroke()


def blob_shadow(c, x, w, a=0.45):
    c.save()
    c.translate(x, GROUND + 6)
    c.scale(1, 0.13)
    g = cairo.RadialGradient(0, 0, 0, 0, 0, w)
    g.add_color_stop_rgba(0, 0, 0, 0, a)
    g.add_color_stop_rgba(1, 0, 0, 0, 0)
    c.set_source(g)
    c.arc(0, 0, w, 0, 7)
    c.fill()
    c.restore()


def draw_face(c, p, mood, t, seed):
    hx, hy = p["head"]
    ox = p["look"] * 30
    dark = (0.06, 0.07, 0.13)
    blink = (t + seed) % 3.1 < 0.12
    c.save()
    c.arc(hx, hy, HEAD_R, 0, 7)
    c.clip()
    hy += p.get("look_y", 0)                                           # 위아래 시선
    for s in (-1, 1):                                                  # 볼 (머리 밖으로 번지지 않게)
        g = cairo.RadialGradient(hx + ox + s * 47, hy + 25, 0, hx + ox + s * 47, hy + 25, 17)
        g.add_color_stop_rgba(0, 1, 0.45, 0.60, 0.55)
        g.add_color_stop_rgba(1, 1, 0.45, 0.60, 0)
        c.set_source(g)
        c.arc(hx + ox + s * 47, hy + 25, 17, 0, 7)
        c.fill()
    c.restore()
    c.set_line_cap(cairo.LINE_CAP_ROUND)
    c.set_source_rgb(*dark)
    for s in (-1, 1):
        ex, ey = hx + ox + s * 27, hy - 2
        c.set_source_rgb(*dark)
        c.set_line_width(7)
        if mood == "happy" or blink:
            if mood == "happy":
                c.arc(ex, ey + 7, 12, math.radians(200), math.radians(340))
            else:
                c.move_to(ex - 11, ey + 2)
                c.line_to(ex + 11, ey + 2)
            c.stroke()
        else:
            c.save()
            c.translate(ex, ey)
            if mood == "tired":                                        # 반쯤 감긴 눈
                c.rectangle(-20, -3, 40, 40)
                c.clip()
            c.scale(1, 1.6)
            c.arc(0, 0, 10.5, 0, 7)
            c.fill()
            c.set_source_rgb(1, 1, 1)
            c.arc(3.5 * p["look"], -4 if mood != "tired" else 2, 3.6, 0, 7)
            c.fill()
            c.restore()
            if mood == "tired":
                c.set_source_rgb(*dark)
                c.move_to(ex - 13, ey - 4)
                c.line_to(ex + 13, ey - 4)
                c.stroke()
        if mood in ("tired", "worry"):                                 # 처진 눈썹
            c.set_source_rgb(*dark)
            c.set_line_width(6)
            c.move_to(ex - s * 11, ey - 34)
            c.line_to(ex + s * 11, ey - 26)
            c.stroke()
    mx, my = hx + ox, hy + 36
    c.set_source_rgb(*dark)
    c.set_line_width(7)
    if mood == "smile":
        c.arc(mx, my - 8, 16, math.radians(25), math.radians(155))
        c.stroke()
    elif mood == "happy":
        c.arc(mx, my - 5, 17, 0, math.pi)
        c.close_path()
        c.fill()
    elif mood == "talk":
        c.save()
        c.translate(mx, my)
        c.scale(1, 0.35 + 0.65 * abs(math.sin(t * 11)))
        c.arc(0, 0, 13, 0, 7)
        c.restore()
        c.fill()
    elif mood == "tired":
        c.move_to(mx - 17, my + 3)
        c.curve_to(mx - 8, my - 9, mx - 2, my + 11, mx + 17, my - 1)
        c.stroke()
    else:
        c.move_to(mx - 14, my)
        c.line_to(mx + 14, my + (0 if mood == "flat" else 3))
        c.stroke()
    if mood == "tired":                                                # 땀 한 방울
        u = (t * 0.7) % 1
        x, y = hx - p["face"] * 58, hy - 48 + 34 * u
        c.set_source_rgba(0.55, 0.78, 1.0, 0.95 * (1 - u ** 3))
        c.move_to(x, y - 17)
        c.curve_to(x + 15, y + 3, x + 9, y + 14, x, y + 14)
        c.curve_to(x - 9, y + 14, x - 15, y + 3, x, y - 17)
        c.fill()


def draw_body(c, p, who):
    near, far = SKIN[who]
    toe = 24 * p["face"]
    for leg, col in ((p["leg_far"], far), (p["leg_near"], near)):
        if col is near:                                       # 순서: 먼 다리 → 먼 팔 → 몸통 → 가까운 다리
            tube(c, p["far"], far)
            leg = [p["neck"], *leg]                                    # 몸통+다리를 한 획으로: 골반 이음새가 없다
        tube(c, leg, col)
        c.move_to(*leg[-1])
        c.line_to(leg[-1][0] + toe, leg[-1][1])
        c.set_line_width(LIMB * 2)
        c.stroke()


def draw_head(c, p, who, mood, t):
    near, far = SKIN[who]
    hx, hy = p["head"]
    g = cairo.RadialGradient(hx - 20, hy - 34, 10, hx, hy, HEAD_R)
    g.add_color_stop_rgb(0, *near)
    g.add_color_stop_rgb(0.7, *near)
    g.add_color_stop_rgb(1, *mix(near, far, 0.55))
    c.set_source(g)
    c.arc(hx, hy, HEAD_R, 0, 7)
    c.fill()
    draw_face(c, p, mood, t, {"hero": 0.7, "coworker": 1.9, "friend": 2.6}[who])


def draw_item(c, name, x, y, s, t):
    w, h = ITEMS[name]
    c.save()
    c.translate(x, y)
    c.scale(max(s, 0.01), max(s, 0.01))
    c.translate(-w / 2, -h)
    if name.startswith("box"):
        base = (0.80, 0.58, 0.36) if name == "box1" else (0.90, 0.69, 0.46)
        rrect(c, 0, 0, w, h, 10)
        fill(c, base)
        c.rectangle(0, h * 0.62, w, h * 0.38 - 10)
        fill(c, mix(base, (0.35, 0.2, 0.12), 0.18))
        rrect(c, 0, h * 0.7, w, h * 0.3, 10)
        fill(c, mix(base, (0.35, 0.2, 0.12), 0.18))
        c.rectangle(w * 0.42, 0, w * 0.16, h * 0.42)                   # 테이프
        fill(c, (0.98, 0.88, 0.68))
        for i in range(2):                                             # 송장
            c.rectangle(w * 0.70, h * (0.66 + 0.12 * i), w * (0.2 - 0.06 * i), 5)
            fill(c, (0.45, 0.28, 0.18))
    elif name == "cal":
        rrect(c, 0, 8, w, h - 8, 10)
        fill(c, (0.97, 0.97, 1.0))
        rrect(c, 0, 8, w, 30, 10)
        c.rectangle(0, 24, w, 14)
        fill(c, (0.93, 0.42, 0.42))
        for i in range(2):
            rrect(c, w * (0.24 + 0.42 * i), 0, 9, 20, 4)
            fill(c, (0.80, 0.83, 0.92))
        for r in range(3):
            for k in range(4):
                rrect(c, 11 + k * 21, 46 + r * 18, 14, 11, 3)
                fill(c, (0.93, 0.42, 0.42) if (r, k) in ((0, 2), (1, 0), (1, 3), (2, 1)) else (0.74, 0.77, 0.88))
    elif name == "clock":
        cx, cy, r = w / 2, 52, 35
        c.set_line_width(9)
        c.set_line_cap(cairo.LINE_CAP_ROUND)
        c.set_source_rgb(0.72, 0.52, 0.16)
        for s_ in (-1, 1):
            c.move_to(cx + s_ * 18, cy + 28)
            c.line_to(cx + s_ * 25, h - 5)
            c.stroke()
        for s_ in (-1, 1):
            c.arc(cx + s_ * 21, 16, 12, 0, 7)
            fill(c, (0.72, 0.52, 0.16))
        c.arc(cx, cy, r, 0, 7)
        fill(c, GOLD)
        c.arc(cx, cy, r - 8, 0, 7)
        fill(c, (1, 1, 1))
        c.set_source_rgb(*INK)
        c.set_line_width(5)
        for ang, ln in ((-90 + t * 24, 19), (150 + t * 2, 13)):
            c.move_to(cx, cy)
            c.line_to(cx + ln * math.cos(math.radians(ang)), cy + ln * math.sin(math.radians(ang)))
            c.stroke()
    c.restore()


def draw_todo(c, x, light, ticks, t, t_tick):
    w, h = 98, 126
    c.save()
    c.translate(x - w / 2, GROUND - h)
    d = lambda rgb: mix((0.09, 0.11, 0.22), rgb, light)
    rrect(c, 0, 0, w, h, 12)
    fill(c, d(GOLD))
    rrect(c, 9, 14, w - 18, h - 23, 6)
    fill(c, d((0.98, 0.98, 1.0)))
    rrect(c, w / 2 - 19, -7, 38, 20, 7)
    fill(c, d((0.72, 0.52, 0.16)))
    for i in range(3):
        y = 36 + i * 27
        rrect(c, 19, y - 8, 16, 16, 4)
        c.set_line_width(4)
        c.set_source_rgb(*d((0.45, 0.50, 0.70)))
        c.stroke()
        rrect(c, 44, y - 4, 34, 8, 4)
        fill(c, d((0.70, 0.74, 0.86)))
        if i < ticks:
            k = clamp(pop(t, t_tick + 0.35 * i, 0.25), 0.05, 1.3)
            c.save()
            c.translate(27, y)
            c.scale(k, k)
            c.move_to(-9, 0)
            c.line_to(-2, 8)
            c.line_to(13, -12)
            c.set_line_width(7)
            c.set_line_cap(cairo.LINE_CAP_ROUND)
            c.set_line_join(cairo.LINE_JOIN_ROUND)
            c.set_source_rgb(0.20, 0.72, 0.48)
            c.stroke()
            c.restore()
    c.restore()


def bubble(c, x0, y0, x1, y1, tip=None, base=None, scale=1.0, alpha=1.0):
    """남색 바탕 + 금색 테두리 말풍선. tip=꼬리 끝, base=꼬리가 붙는 x. tip 을 기준으로 커진다."""
    c.save()
    if tip:
        c.translate(*tip)
        c.scale(max(scale, 0.01), max(scale, 0.01))
        c.translate(-tip[0], -tip[1])
    r = 34
    c.new_path()
    c.move_to(x0 + r, y0)
    c.arc(x1 - r, y0 + r, r, -math.pi / 2, 0)
    c.arc(x1 - r, y1 - r, r, 0, math.pi / 2)
    if tip:
        c.line_to(base + 20, y1)
        c.line_to(*tip)
        c.line_to(base - 20, y1)
    c.arc(x0 + r, y1 - r, r, math.pi / 2, math.pi)
    c.arc(x0 + r, y0 + r, r, math.pi, math.pi * 1.5)
    c.close_path()
    c.set_source_rgba(*INK, alpha)
    c.fill_preserve()
    c.set_line_join(cairo.LINE_JOIN_ROUND)
    c.set_source_rgba(*GOLD, 0.22 * alpha)
    c.set_line_width(14)
    c.stroke_preserve()
    c.set_source_rgba(*GOLD, alpha)
    c.set_line_width(5)
    c.stroke()


def say(c, t, t0, t1, lines, x0, tip, base, size=46, x1=None, bottom=590):
    """[t0, t1] 동안 떠 있는 말풍선 하나."""
    if not t0 <= t < t1:
        return
    k = pop(t, t0) * (1 - ramp(t, t1 - 0.16, t1))
    w = max(width(s, size) for s in lines) + 72
    if x1 is not None:
        x0 = x1 - w
    h = len(lines) * size * 1.3 + 36
    bubble(c, x0, bottom - h, x0 + w, bottom, tip, base, k)
    for i, s in enumerate(lines):
        rich(c, s, x0 + w / 2, bottom - h + 18 + size * (1.0 + 1.3 * i), size)
    c.restore()


@lru_cache(maxsize=1)
def background() -> cairo.ImageSurface:
    s = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H)
    c = cairo.Context(s)
    g = cairo.LinearGradient(0, 0, 0, GROUND)
    g.add_color_stop_rgb(0, 0.035, 0.043, 0.095)
    g.add_color_stop_rgb(1, 0.075, 0.092, 0.20)
    c.set_source(g)
    c.paint()
    rnd = random.Random(11)
    x = -30                                                            # 야근하는 사무실 건물들
    while x < W + 40:
        bw, bh = rnd.choice([150, 180, 210]), rnd.randint(250, 520)
        shade = rnd.uniform(0.0, 0.018)
        c.rectangle(x, GROUND - bh, bw - 12, bh)
        fill(c, (0.078 + shade, 0.094 + shade, 0.20 + shade * 1.6))
        c.rectangle(x, GROUND - bh, bw - 12, 5)
        fill(c, (0.12, 0.14, 0.27))
        cols = (bw - 40) // 42
        for r in range((bh - 60) // 62):
            for k in range(cols):
                rrect(c, x + 20 + k * 42, GROUND - bh + 34 + r * 62, 25, 34, 4)
                fill(c, (0.56, 0.43, 0.17) if rnd.random() < 0.16 else (0.115, 0.137, 0.27))
        x += bw
    g = cairo.RadialGradient(CX - 60, 120, 40, CX - 60, 520, 760)        # 위에서 내려오는 따뜻한 조명
    g.add_color_stop_rgba(0, 0.95, 0.72, 0.36, 0.20)
    g.add_color_stop_rgba(0.55, 0.85, 0.66, 0.40, 0.09)
    g.add_color_stop_rgba(1, 0.8, 0.6, 0.4, 0)
    c.set_source(g)
    c.rectangle(0, 0, W, GROUND)
    c.fill()
    for yy in range(300, GROUND - 40, 62):                               # 옅은 점 격자
        for xx in range(40, W, 62):
            c.arc(xx, yy, 1.6, 0, 7)
            fill(c, (0.7, 0.75, 0.95), 0.13)
    for _ in range(38):
        c.arc(rnd.uniform(0, W), rnd.uniform(0, 1000), rnd.uniform(1.2, 3.4), 0, 7)
        fill(c, (0.85, 0.88, 1), rnd.uniform(0.15, 0.5))
    g = cairo.LinearGradient(0, GROUND, 0, H)
    g.add_color_stop_rgb(0, 0.10, 0.12, 0.23)
    g.add_color_stop_rgb(0.16, 0.055, 0.067, 0.14)
    g.add_color_stop_rgb(1, 0.03, 0.037, 0.08)
    c.set_source(g)
    c.rectangle(0, GROUND, W, H - GROUND)
    c.fill()
    c.rectangle(0, GROUND - 2, W, 4)
    fill(c, (0.33, 0.38, 0.60))
    return s


def draw(c, sc: Scene, t: float):
    T, cfg = sc.T, sc.cfg
    g = sc.geometry(t)
    c.set_source_surface(background(), 0, 0)
    c.paint()

    hero = g["hero"]
    blob_shadow(c, hero["x"], 125)
    todo_x, light, ticks = g["todo"]
    blob_shadow(c, todo_x, 75, 0.35)
    for n, x, y, s in g["items"]:
        near = clamp(1 - (GROUND - y) / 320)
        if near > 0 and SLOT[n][2] == 0:
            blob_shadow(c, x, 150, 0.45 * near)
    draw_todo(c, todo_x, light, ticks, t, sc.cta + 0.35)

    people = [("hero", hero)] + [(w, p) for w, p in g["guests"].items() if p["x"] < W + 330]
    for who, p in people:
        if who != "hero":
            blob_shadow(c, p["x"], 115)
        draw_body(c, p, who)
        draw_head(c, p, who, sc.mood(who, t), t)
    for n, x, y, s in g["items"]:
        draw_item(c, n, x, y, s, t)
    for who, p in people:                                               # 가까운 팔은 물건 아래를 받친다
        tube(c, p["near"], SKIN[who][0])

    # 말풍선
    head = hero["head"]
    tip, base = (head[0] + 26, head[1] - HEAD_R - 4), head[0] + 40
    gtip = (GUEST_X - 62, 640)
    say(c, t, T["task"] + 0.3, sc.hop["box1"][0] - 0.12, [cfg["ask1"]], 0, gtip, 800, 44, x1=SAFE_R)
    say(c, t, sc.yes, T["backlog"] - 0.05, [cfg["yes"]], 262, tip, base, 50)
    say(c, t, T["plans"] + 0.45, sc.hop["cal"][0] + 0.1, [cfg["ask2"]], 0, gtip, 800, 44, x1=SAFE_R)
    draw_explain(c, sc, t, tip, base)
    say(c, t, sc.cta, sc.total + 9, cfg["cta"], 170, tip, base, 44)

    # 1·2·3 (노란 숫자 라벨): 말풍선보다 위
    for n, (a, b) in enumerate((("task", "plans"), ("plans", "refuse"), ("refuse", "same")), 1):
        if T[a] <= t < T[b]:
            k = pop(t, T[a], 0.38) * (1 - ramp(t, T[b] - 0.12, T[b]))
            c.save()
            c.translate(112, 505)
            c.scale(max(k, 0.01), max(k, 0.01))
            text(c, str(n), 0, 56, 150, GOLD, lit=True)
            c.restore()

    # 고정 제목
    k = max(pop(t, -0.12, 0.35), 0.01) if t < 0.25 else 1.0
    c.save()
    c.translate(CX, 330)
    c.scale(k, k)
    for s, y, size in zip(cfg["title"], (-34, 60), (62, 80)):
        rich(c, s, 0, y, size)
    c.restore()

    draw_sub(c, sc, t)


def draw_explain(c, sc, t, tip, base):
    """거절 말풍선: 점점점 → 이유가 붙을수록 커져서 캐릭터를 덮음 → 하나씩 풀림 → 한 문장만 남음."""
    T, cfg = sc.T, sc.cfg
    t0, t_grow, t_cut = T["refuse"] + 0.7, T["explain"] - 0.05, T["sentence"]
    t_off = T["silence"] + 2.2
    if not t0 <= t < t_off:
        return
    one = cfg["one"]
    small = (262, 488, 262 + 150, 588)
    line = (200, 470, 200 + width(one, 56) + 76, 588)
    n = len(cfg["reasons"])
    step = (T["counter"] - 0.35 - t_grow) / (n + 1)
    grown = sum(ramp(t, t_grow + step * i, t_grow + step * i + 0.34) for i in range(n + 1)) / (n + 1)
    full = (56, 592, SAFE_R, 1306)
    first = (56, 592, SAFE_R, 592 + 118)                                # 첫 줄짜리 크기
    if t < t_grow:
        r = small
    elif t < t_cut:
        a = ramp(t, t_grow, t_grow + 0.3)
        want = mix(first, full, clamp((grown * (n + 1) - 1) / n))
        r = mix(small, want, a)
    else:
        r = mix(full, line, ramp(t, t_cut + 0.02, t_cut + 0.42))
    tail = t < t_grow + 0.05 or t > t_cut + 0.38
    k = pop(t, t0) * (1 - ramp(t, t_off - 0.2, t_off))
    if tail:
        bubble(c, *r, tip, base, k)
    else:
        bubble(c, *r)
    if t < t_grow:
        for i in range(3):
            c.arc(r[0] + 45 + i * 30, 538 - 8 * max(0, math.sin(t * 6 - i * 0.8)), 8, 0, 7)
            fill(c, WHITE, 0.9)
    elif t < t_cut + 0.12:
        fade = 1 - ramp(t, t_cut - 0.02, t_cut + 0.12)
        rrect(c, r[0], r[1], r[2] - r[0], r[3] - r[1], 34)
        c.clip()
        text(c, cfg["soft"], 100, 668, 46, anchor="left", alpha=fade * ramp(t, t_grow + 0.28, t_grow + 0.45))
        span = (T["deal"] - T["counter"] - 0.75) / n
        for i, (why, but) in enumerate(cfg["reasons"]):
            y = 772 + i * 142
            a = ramp(t, t_grow + step * (i + 1) + 0.1, t_grow + step * (i + 1) + 0.3)
            tb = T["counter"] + 0.35 + span * i
            cut = ramp(t, tb, tb + 0.25)
            text(c, why, 100, y, 46, anchor="left", alpha=fade * a * lerp(1, 0.38, cut))
            if cut > 0:
                c.set_source_rgba(0.95, 0.45, 0.45, fade)
                c.set_line_width(6)
                c.set_line_cap(cairo.LINE_CAP_ROUND)
                c.move_to(94, y - 16)
                c.line_to(94 + (width(why, 46) + 12) * cut, y - 16)
                c.stroke()
            p = pop(t, tb + 0.15, 0.3)
            if p > 0:
                w = width(but, 40) + 52
                c.save()
                c.translate(806 - w / 2, y + 44)
                c.scale(p, p)
                rrect(c, -w / 2, -33, w, 66, 26)
                fill(c, SKIN["coworker"][0], fade)
                text(c, but, 0, 14, 40, alpha=fade)
                c.restore()
        p = pop(t, T["deal"] + 0.55, 0.35)
        if p > 0:
            c.save()
            c.translate((56 + SAFE_R) / 2, 1240)
            c.scale(p, p)
            text(c, cfg["give_in"], 0, 0, 58, GOLD, alpha=fade, lit=True)
            c.restore()
        c.reset_clip()
    else:
        text(c, one, (r[0] + r[2]) / 2, (r[1] + r[3]) / 2 + 20, 56,
             GOLD if t >= sc.no - 0.05 else WHITE, alpha=ramp(t, t_cut + 0.3, t_cut + 0.5), lit=t >= sc.no - 0.05)
    if tail:
        c.restore()
    else:
        c.restore()


def draw_sub(c, sc, t):
    for ch in sc.chunks:
        if ch[0].start - 0.04 <= t < ch[-1].end + 0.22:
            parts = [w.text.rstrip(".,") for w in ch]
            size = 62
            while width(" ".join(parts), size) > SAFE_R - 80 and size > 30:
                size -= 2
            x = CX - width(" ".join(parts), size) / 2
            for w, p in zip(ch, parts):
                on = w.start - 0.02 <= t < w.end + 0.04
                text(c, p, x, 1396, size, GOLD if on else WHITE, "left", lit=on)
                x += width(p + " ", size)
            return


# ── 출력 ────────────────────────────────────────
def frame(sc: Scene, t: float) -> cairo.ImageSurface:
    s = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H)
    sc.draw(cairo.Context(s), t)
    s.flush()
    return s


def stills(sc: Scene, out: Path) -> list[tuple[str, float, Path]]:
    """전체 렌더 없이 핵심 프레임만."""
    out.mkdir(parents=True, exist_ok=True)
    res = []
    for i, (name, t) in enumerate(sc.key_times(), 1):
        p = out / f"key_{i:02d}.png"
        frame(sc, t).write_to_png(str(p))
        res.append((name, t, p))
    return res


_SC: Scene | None = None


def _init(cls, args):
    global _SC
    _SC = cls(*args)


def _bytes(i):
    return bytes(frame(_SC, i / FPS).get_data())


def render(work: Path, plan: dict, beats: list[Beat], words: list[Word], voice: Path, total: float,
           music: Path | None = None, music_volume: float = 0.12, out_name: str = "final.mp4", cls=Scene) -> Path:
    sc = cls(plan, beats, words, total)
    bad = sc.audit()
    if bad:
        raise RuntimeError("겹침/발 미끄러짐 발견:\n" + "\n".join(bad[:20]))
    if music or plan.get("bgm"):
        from . import sound
        audio = sound.mixdown(work, voice, music, total)["path"]          # 고정 볼륨 BGM (덕킹 없음)
        af = "[1:a]aresample=44100[a]"
    else:
        audio = voice
        af = "[1:a]aresample=44100,apad,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100[a]"
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr0", "-s", f"{W}x{H}", "-r", str(FPS),
           "-i", "-", "-i", audio.name]
    cmd += ["-filter_complex", af, "-map", "0:v", "-map", "[a]", "-t", f"{total:.3f}", "-c:v", "libx264",
            "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-profile:v", "high", "-c:a", "aac",
            "-b:a", "192k", "-movflags", "+faststart", out_name]
    proc = subprocess.Popen(cmd, cwd=work, stdin=subprocess.PIPE)
    with mp.get_context("spawn").Pool(max(1, (mp.cpu_count() or 2) - 1), _init, (cls, (plan, beats, words, total))) as pool:
        for buf in pool.imap(_bytes, range(math.ceil(total * FPS)), chunksize=4):
            proc.stdin.write(buf)
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg 인코딩 실패")
    return work / out_name
