"""'답장을 미루는 사람'의 컷: 엎어 둔 휴대폰 앞에서 멈춘 손, 들었다 내려놓기, 답장 생각, 처지는 어깨와 움직이는 달, 목도리에 얼굴 묻기.
  reply_shots.py <plan.json> <그림 폴더> <출력 폴더> [컷,컷] [조각/전체] [한 장만 볼 초,초]
그림 폴더: hook_blank.png, hold_blank.png, down_blank.png, end_blank.png (Wan 정지 컷에서 puppet.unify 로 얼굴을 지운 것),
phone_lit.png, phone_back.png (컷에서 떼어 낸 휴대폰, 투명 배경). 휴대폰은 따로 얹어서 단단한 물건처럼 움직인다.
plan["reply"]["plates"][이름] = {head: [x, y, 지름], eyes: 눈 높이, shift: 세로로 옮길 px(-는 위로), 움직일 상자들} — 좌표는 576x1024.
메시지·답장·시계는 reels/reply.py 가 얹는다.
"""
import json
import sys

import numpy as np
from PIL import Image
from scipy import ndimage as nd

from cast import H, HERE, W, Z, blink, ease, shoot, wave
from puppet import Face, _keys, load, nudge, save

PLAN, SRC, OUT = sys.argv[1:4]
PLAN = json.load(open(PLAN, encoding="utf-8"))
CFG = PLAN["reply"]
T = {b["act"]: q["start"] for b, q in zip(PLAN["beats"], PLAN["build"]["beats"])}
T["hook"], T["end"] = 0.0, PLAN["build"]["duration"]
F = Face(HERE / "face_ref.png")
_Y, _X = np.mgrid[0:H, 0:W].astype(np.float32)


def full(path):
    return np.asarray(Image.fromarray(load(path).clip(0, 255).astype(np.uint8)).resize((W, H), Image.LANCZOS)).astype(np.float32)


def slide(img, px):
    """다 그린 그림을 px 만큼 아래로(-는 위로) 옮긴다 (글자 자리를 비우려고). 빈 곳은 벽이나 바닥을 뒤집어 잇는다."""
    if px > 0:
        return np.concatenate([nd.gaussian_filter1d(img[:px][::-1], 3, axis=0), img[:-px]])
    return np.concatenate([img[-px:], nd.gaussian_filter1d(img[px:][::-1], 3, axis=0)]) if px else img


class Thing:
    """떼어 낸 물건 하나: 모양은 그대로 두고 자리·크기·기울기만 바꿔 얹는다."""

    def __init__(self, path):
        a = np.asarray(Image.open(path).convert("RGBA")).astype(np.float32)
        self.a = np.concatenate([a[..., :3] * a[..., 3:] / 255, a[..., 3:] / 255], -1)

    def put(self, img, x, y, k, deg=0.0, light=1.0):
        h, w = self.a.shape[:2]
        R = int(np.hypot(h, w) * k / 2) + 3
        y0, y1, x0, x1 = max(int(y) - R, 0), min(int(y) + R, H), max(int(x) - R, 0), min(int(x) + R, W)
        c, s = np.cos(np.radians(deg)), np.sin(np.radians(deg))
        u, v = _X[y0:y1, x0:x1] - x, _Y[y0:y1, x0:x1] - y
        at = [(-u * s + v * c) / k + (h - 1) / 2, (u * c + v * s) / k + (w - 1) / 2]
        q = np.stack([nd.map_coordinates(self.a[..., i], at, order=1, cval=0.0) for i in range(4)], -1)
        img[y0:y1, x0:x1] = img[y0:y1, x0:x1] * (1 - q[..., 3:]) + q[..., :3] * light


def look(img, x, y, D, eyes, turn=0.0, nod=0.0, mood="smile", shut=0.0, deg=0.0, blush=0.75):
    gap = 1 - min(abs(turn) * 1.6, 0.4)
    F.draw(img, x + turn * D, y + (eyes + nod) * D, D, mood, blush, (1, gap) if turn > 0 else (gap, 1), shut, deg)


def torso(P, dx, dy):
    """발(앉은 자리)은 두고 머리와 어깨만 미는 상자."""
    x, y, D = P["head"]
    return dict(x=[x - 0.95 * D, x - 0.62 * D, x + 0.62 * D, x + 0.95 * D], y=[y - 0.95 * D, y - 0.56 * D, y + 0.45 * D, P["seat"]], dx=dx, dy=dy)


def breathe(n, a=1.4, step=1.5):
    return [(0, 0)] + [(step * j + 0.8, a * (j % 2 == 0)) for j in range(n)]


def add(*tracks):
    """여러 움직임(열쇠 [(초, 값)])을 한 줄로 더한다."""
    ts = sorted({t for tr in tracks for t, _ in tr})
    return [(t, sum(_keys(t, tr) for tr in tracks)) for t in ts]


def hook(bg, P):
    """왼쪽 휴대폰은 울리고, 오른쪽은 엎어 둔 휴대폰 위로 손이 다가가다 멈춘다."""
    rings, lit, (px, foot, pk) = CFG["rings"], Thing(f"{SRC}/phone_lit.png"), P["lit"]
    bx, by, (gx, gy) = P["hand"]                                            # 다가가다(0.8초) 멈칫, 다시 조금 물러난다
    moves = [torso(P, [(0, 0), (1.6, -1.5), (3.6, 0.5)], breathe(3)),
             dict(x=bx, y=by, dx=[(0.10, 0), (0.85, gx), (2.2, gx), (2.9, gx * 0.35)], dy=[(0.10, 0), (0.85, gy), (2.2, gy), (2.9, gy * 0.35)])]

    def f(u):
        img, push = nudge(bg, moves, u, Z)
        img = img.copy()
        buzz = max([0.0] + [1 - (u - b) / 0.55 for b in rings if 0 <= u - b < 0.55])
        tall = lit.a.shape[0] * pk
        lit.put(img, px + 3.0 * buzz * np.sin(2 * np.pi * 13 * u), foot - tall / 2, pk, 0.7 * buzz * np.sin(2 * np.pi * 13 * u + 1), 1 + 0.10 * buzz)
        x, y, D = (v * Z for v in P["head"])
        dx, dy = push(x, y)
        x, y = x + float(dx), y + float(dy)
        side = ease(u, 0.9, 1.3) * (1 - ease(u, 2.2, 2.6))                  # 울리는 쪽을 힐끗 본다
        look(img, x, y, D, P["eyes"], -0.03 - 0.07 * side, 0.05 - 0.03 * side, "flat", blink(u, 0.95, 2.5))
        return img, {"주인공": (x, y, D / 2)}
    return f


def grip(bg, P):
    """두 손과 휴대폰을 같은 만큼 옮긴 그림과, 자리가 얼마나 밀렸는지 알려 주는 함수."""
    (bx, by), (cx, cy) = P["hands"], P["phone"]
    back = Thing(f"{SRC}/phone_back.png")
    l, r, t = (v * Z for v in P["sides"])                                   # 몸 양옆의 책상 선은 손을 따라 휘지 않는다
    still = (np.maximum((l - _X) / 4, (_X - r) / 4).clip(0, 1) * ((_Y - t) / 20).clip(0, 1))[..., None]

    def g(u, body, lift):
        img, push = nudge(bg, body + [dict(x=bx, y=by, dx=[(0, 0)], dy=[(0, lift)])], u, Z)
        img = img * (1 - still) + bg * still
        ddx, ddy = push(cx * Z, (by[1] + by[2]) / 2 * Z)
        back.put(img, cx * Z + float(ddx), cy * Z + float(ddy), Z)
        return img, push
    return g


def hold(bg, P):
    """휴대폰을 들어 올렸다가, 손이 멈추고, 다시 내려놓는다."""
    down, up = P["lift"]
    end = T["explain"] - T["hold"]
    lift, g = [(0.10, down), (0.80, up), (end - 1.30, up), (end - 0.55, down)], grip(bg, P)

    def f(u):
        h = _keys(u, lift) + 0.5 * wave(u, 1.9) * (0.8 < u < end - 1.3)
        img, push = g(u, [torso(P, [(0, 0), (1.5, 1.2), (3.0, -0.6)], breathe(3, 1.2))], h)
        x, y, D = (v * Z for v in P["head"])
        dx, dy = push(x, y)
        x, y, k = x + float(dx), y + float(dy), (down - h) / (down - up)
        look(img, x, y, D, P["eyes"], P.get("turn", 0.0), 0.05 - 0.05 * k, "flat", blink(u, 1.25, end - 0.9))
        return img, {"주인공": (x, y, D / 2)}
    return f


def explain(bg, P):
    """답장은 이미 아는데, 뒤에 붙을 설명이 머리 위에 쌓이자 고개가 조금 내려간다."""
    a, b, g = CFG["cue"]["sent"] - T["explain"], T["later"] - T["explain"], grip(bg, P)

    def f(u):
        k = ease(u, a + 0.5, b - 0.5)                                       # 설명이 쌓일수록 눌린다
        img, push = g(u, [torso(P, [(0, 0), (1.8, 1.4), (3.4, -1.0), (5.2, 0.4)], add(breathe(5, 1.2), [(a + 0.5, 0), (b - 0.5, 4.0)]))], P["lift"][0])
        x, y, D = (v * Z for v in P["head"])
        dx, dy = push(x, y)
        x, y = x + float(dx), y + float(dy)
        up = ease(u, 0.2, 0.6) * (1 - ease(u, a, a + 0.4))                  # 답장 풍선을 올려다본다
        look(img, x, y, D, P["eyes"], P.get("turn", 0.0) + 0.05 * wave(max(u - a, 0), 2.2) * k, 0.02 - 0.05 * up + 0.05 * k, "smile" if up > 0.5 else "flat",
             max(blink(u, 1.6, a + 0.2, a + 1.7), 0.12 * k))
        return img, {"주인공": (x, y, D / 2)}
    return f


def moon(img, box, k):
    """창문 안에서 왼쪽 아래 → 오른쪽 위로 천천히 가는 초승달. box = 창유리 [x0, y0, x1, y1] (576x1024)."""
    x0, y0, x1, y1 = (v * Z for v in box)
    x, y, r = x0 + (0.30 + 0.38 * k) * (x1 - x0), y0 + (0.62 - 0.28 * k) * (y1 - y0), 0.17 * (x1 - x0)
    at = slice(int(y0), int(y1) + 1), slice(int(x0), int(x1) + 1)
    X, Y = _X[at], _Y[at]
    inside = ((X - x0) / 3).clip(0, 1) * ((x1 - X) / 3).clip(0, 1) * ((Y - y0) / 3).clip(0, 1) * ((y1 - Y) / 3).clip(0, 1)
    d = np.hypot(X - x, Y - y)
    disc = (r - d + 0.5).clip(0, 1) * (np.hypot(X - x + 0.48 * r, Y - y + 0.20 * r) - 0.86 * r + 0.5).clip(0, 1)
    glow = 0.30 * np.exp(-(d / (1.9 * r)) ** 2)
    g = (glow * (1 - disc) * inside)[..., None]
    img[at] = img[at] * (1 - g) + np.float32([255, 214, 120]) * g
    m = (disc * inside)[..., None]
    img[at] = img[at] * (1 - m) + np.float32([255, 222, 118]) * m


def later(bg, P):
    """시간이 흐른다: 달이 움직이고 어깨가 천천히 처진다."""
    end = T["rest"] - T["later"]
    x0, _, _, y1 = (v * Z for v in P["window"])
    still = (((_X - x0 + 14) / 6).clip(0, 1) * ((y1 + 70 - _Y) / 12).clip(0, 1))[..., None]             # 창틀은 몸을 따라 휘지 않는다

    def f(u):
        img, push = nudge(bg, [torso(P, [(0, 0), (2.0, -1.0), (end, 0)], add(breathe(4, 1.0), [(0.5, 0), (end - 0.5, 9.0)]))], u, Z)
        img = img * (1 - still) + bg * still
        moon(img, P["window"], u / end)
        x, y, D = (v * Z for v in P["head"])
        dx, dy = push(x, y)
        x, y, k = x + float(dx), y + float(dy), ease(u, 0.5, end - 0.5)
        look(img, x, y, D, P["eyes"], P.get("turn", 0.0), 0.03 + 0.06 * k, "flat", max(blink(u, 0.8, 2.3, 3.6), 0.28 * k), 2.0 * k)
        return img, {"주인공": (x, y, D / 2)}
    return f


def rest(bg, P):
    """목도리에 얼굴을 묻고 눈을 감았다가, 질문이 나오면 고개를 들고 앞을 본다."""
    x, y, D = (v * Z for v in P["head"])
    yarn = nd.gaussian_filter(bg[..., 0] - bg[..., 2], 1.5) > 62            # 목도리는 붉은 성분이 파란 성분보다 훨씬 크다
    lab, _ = nd.label(nd.binary_closing(yarn & (_Y > y + 0.25 * D) & (_Y < y + 1.3 * D) & (abs(_X - x) < 0.7 * D), iterations=4))
    m = nd.binary_fill_holes(lab == np.bincount(lab[lab > 0]).argmax())
    cols = np.flatnonzero(m.any(0))
    rim = np.interp(np.arange(W), cols, nd.gaussian_filter1d(m.argmax(0)[cols].astype(float), 6))
    rim = np.maximum(rim, np.median(rim[cols]) - 0.02 * D)                  # 목 옆으로 치솟은 끝은 눌러서 고르게
    m &= _Y >= rim[None]
    m = nd.gaussian_filter(m.astype(np.float32), 1.2)
    under = (_Y > rim[None] + 3) & (_X > cols[0] + 4) & (_X < cols[-1] - 4)                            # 목도리 윗선 아래(목도리, 몸)는 움직이지 않는다
    keep = np.maximum(m, nd.gaussian_filter(under.astype(np.float32), 1.2))
    side = ((_X - (x - 1.05 * D)) / (0.45 * D)).clip(0, 1) * (((x + 1.05 * D) - _X) / (0.45 * D)).clip(0, 1)
    top = ((_Y - (y - 1.15 * D)) / (0.6 * D)).clip(0, 1)                    # 머리 위 벽은 자연스럽게 늘어난다
    low = 1 - ((_Y - (y + 0.34 * D)) / (0.34 * D)).clip(0, 1)
    soft = lambda k: k * k * (3 - 2 * k)
    w = soft(side) * soft(top) * soft(low)
    a, b = int(y - 1.2 * D), int(y + 0.75 * D)
    coef = [nd.spline_filter(bg[..., c]) for c in range(3)]
    shade = nd.gaussian_filter(m, 0.05 * D) * (np.hypot(_X - x, _Y - y - 0.2 * D) < 0.62 * D)          # 목도리가 얼굴에 드리우는 그늘
    ask, deep = T["ask"] - T["rest"], P.get("deep", 0.24)

    def f(u):
        k = ease(u, 0.35, 1.55) * (1 - ease(u, ask - 0.25, ask + 0.6))
        d = deep * D * k + 2.6 * wave(u, 3.2) * (0.4 + 0.6 * k)
        img = bg.copy()
        for c in range(3):
            img[a:b, :, c] = nd.map_coordinates(coef[c], [(_Y - d * w)[a:b], _X[a:b]], order=3, prefilter=False, mode="nearest")
        shut = max(ease(u, 0.9, 1.35) * (1 - ease(u, ask, ask + 0.35)), blink(u, 0.5, ask + 1.5, ask + 3.2))
        look(img, x, y + d, D, P["eyes"], P.get("turn", 0.0) * (1 - k), 0.02 * k, "smile", shut)
        img *= (1 - 0.30 * k * shade)[..., None]
        out = img * (1 - keep[..., None]) + bg * keep[..., None]
        return out.clip(0, 255), {"주인공": (x, y + d, D / 2)}
    return f


SHOTS = dict(hook=(hook, "hook", "hold", "hook"), hold=(hold, "hold", "explain", "hold"), explain=(explain, "explain", "later", "hold"),
             later=(later, "later", "rest", "down"), rest=(rest, "rest", "end", "end"))

if __name__ == "__main__":
    names = sys.argv[4].split(",") if len(sys.argv) > 4 else list(SHOTS)
    part = tuple(int(v) for v in sys.argv[5].split("/")) if len(sys.argv) > 5 else (0, 1)
    for name in names:
        make, a, b, plate = SHOTS[name]
        P = CFG["plates"].get(name) or CFG["plates"][plate]
        draw, px, n = make(full(f"{SRC}/{plate}_blank.png"), P), P.get("shift", 0), int(np.ceil((T[b] - T[a]) * 30)) + 4

        def frame(u):
            img, hs = draw(u)
            return slide(img, px), {k: (x, y + px, q) for k, (x, y, q) in hs.items()}
        if len(sys.argv) > 6:                                               # 몇 장만 보기
            for u in sys.argv[6].split(","):
                save(frame(float(u))[0], f"{OUT}/{name}_{u}.png")
        else:
            shoot(f"{OUT}/{name}", frame, n, part)
