"""'뒤늦게 말이 떠오르는 사람'의 컷: 떠드는 친구들 옆에서 굳은 주인공, 혼자 남은 밤, 얼어붙는 순간, 이불 속, 목도리를 쥐고 고개 들기.
  late_shots.py <plan.json> <그림 폴더> <출력 폴더> [컷,컷] [조각/전체] [한 장만 볼 초,초]
그림 폴더: room.png (왼쪽 등불, 오른쪽 찬빛 빈 방), night_blank.png, bed_blank.png, hold_blank.png (Wan 정지 컷에서 puppet.unify 로 얼굴을 지운 것).
말풍선·얼음·작은 화면·빛은 reels/late.py 가 얹는다.
"""
import json
import sys

import numpy as np

from cast import W, Z, Cast, blink, ease, fit, shoot, wave
from plates import _X, _Y, add, breathe, full, look, moon, slide, torso
from puppet import nudge, save

PLAN, SRC, OUT = sys.argv[1:4]
PLAN = json.load(open(PLAN, encoding="utf-8"))
CFG = PLAN["late"]
T = {b["act"]: q["start"] for b, q in zip(PLAN["beats"], PLAN["build"]["beats"])}
T["hook"], T["end"] = 0.0, PLAN["build"]["duration"]
CUE = CFG["cue"]                                                            # 말에 맞춘 순간 (절대 초): born, chill, froze, warm
LAMP, COLD, FROST = (1.06, 0.98, 0.86), (0.86, 0.91, 1.05), (0.70, 0.84, 1.08)
C = Cast()


def _stroke(img, pts, r, rgb, power=1.0):
    """두께 r 의 짧은 획 (부드러운 테두리). 눈썹과 다문 입."""
    pts = np.float32(pts)
    x0, y0 = (pts.min(0) - r - 3).astype(int)
    x1, y1 = (pts.max(0) + r + 4).astype(int)
    X, Y = _X[y0:y1, x0:x1], _Y[y0:y1, x0:x1]
    d = np.full(X.shape, 1e9, np.float32)
    for (ax, ay), (bx, by) in zip(pts[:-1], pts[1:]):
        q = (((X - ax) * (bx - ax) + (Y - ay) * (by - ay)) / max((bx - ax) ** 2 + (by - ay) ** 2, 1e-6)).clip(0, 1)
        d = np.minimum(d, np.hypot(X - ax - q * (bx - ax), Y - ay - q * (by - ay)))
    k = ((r - d) / 1.3 + 0.5).clip(0, 1)[..., None] * power
    img[y0:y1, x0:x1] = img[y0:y1, x0:x1] * (1 - k) + np.float32(rgb) * k


def _sweat(img, x, y, r, a):
    """관자놀이의 땀 한 방울."""
    at = slice(int(y - 3 * r), int(y + 2 * r) + 2), slice(int(x - 2 * r), int(x + 2 * r) + 2)
    u, v = _X[at] - x, _Y[at] - y
    w = np.where(v < 0, 1 + 1.3 * (-v / (1.9 * r)).clip(0, 1), 1.0)
    d = np.hypot(u * w / r, v / np.where(v < 0, 1.9 * r, r * 1.1))
    k = ((1 - d) * r / 1.5 + 0.5).clip(0, 1)[..., None] * a
    hi = np.exp(-(((u + 0.3 * r) / (0.3 * r)) ** 2 + ((v - 0.1 * r) / (0.4 * r)) ** 2))[..., None]
    img[at] = img[at] * (1 - k) + (np.float32([128, 186, 246]) * (1 - hi) + 255 * hi) * k


def worry(img, x, y, D, turn=0.0, nod=0.0, k=1.0, sweat=None, tremble=0.0):
    """굳고 당황한 표정을 얹는다: 안쪽이 들린 눈썹, 꾹 다문 채 삐뚤빼뚤한 입, 땀 한 방울. (x, y) = 머리 가운데, 얼굴은 mood="none" 으로 입 없이 그려 둔다."""
    ex, ey = x + turn * D, y + (0.03 + nod) * D
    gap = 1 - min(abs(turn) * 1.6, 0.4)
    for s in (-1, 1):
        q = gap if s * turn > 0 else 1.0
        v = np.linspace(0, 1, 12)                                           # 안쪽(0)이 높고 바깥쪽으로 둥글게 처진다
        _stroke(img, np.stack([ex + s * (0.100 + 0.092 * v) * D * q, ey + (-0.150 + 0.008 * v + 0.036 * v ** 2) * D], 1), 0.0095 * D, (66, 60, 78), 0.85 * k)
    u = np.linspace(-1, 1, 33)
    _stroke(img, np.stack([ex + 0.058 * D * u * gap, ey + 0.180 * D + 0.0095 * D * np.sin(u * 4.9 + tremble)], 1), 0.0084 * D, (70, 46, 56), 0.95)
    if sweat is not None and k > 0:
        side = 1 if turn <= 0 else -1                                       # 돌아보는 쪽의 반대편 관자놀이
        _sweat(img, x + side * 0.345 * D, y + (-0.16 + 0.10 * sweat) * D, 0.036 * D, min(1.0, 3 * sweat) * k)


def chat(u, on=1.0):
    return on * (0.30 + 0.55 * abs(wave(u, 0.46)) * (0.65 + 0.35 * wave(u, 1.7)))


def speaking(shot, who, t):
    """cfg.say 에 적힌 그 친구의 말풍선이 막 떠오른 동안의 글 (입을 움직인다), 아니면 빈 글."""
    for sh, name, s, act, word, late, gone, *_ in CFG["say"]:
        t0 = T[act] + late
        if sh == shot and name == who and not word and t0 <= t < t0 + min(gone or 9, 1.5):
            return s
    return ""


def friend(img, shot, who, tint, t, u, spot, look=0.0, ph=0.0):
    """웃고 떠드는 친구: 말할 때는 몸을 흔들고, 들을 때는 웃는 눈으로 끄덕인다."""
    x, y, k = spot
    on = speaking(shot, who, t)
    laugh = on.startswith("ㅋ") or (shot == "hook" and u < 1.1)               # 웃음소리를 낼 때, 그리고 훅의 첫 1초는 활짝 웃는다
    n = abs(wave(u, 0.92 if on else 1.5, ph))
    return C.put(img, tint, x, y, k, bend=(7 if on else 3) * wave(u, 1.6, ph), sy=1 - (0.022 if on else 0.010) * n, look=look, nod=0.015 * n,
                 mouth=max(chat(u + ph) if on else 0.0, 0.95 * laugh), joy=laugh or not on or shot == "hook", light=LAMP, blink=blink(u, 0.8 + ph, 2.9 + ph))


def hook(bg, P):
    """왼쪽 둘은 마주 보며 떠들고, 오른쪽 주인공만 입을 다문 채 굳어 있다."""
    a, b, me = CFG["spots"]["hook"]

    def f(u):
        img = bg.copy()
        h1 = friend(img, "hook", "친구1", "blue", u, u, a, 0.07)
        h2 = friend(img, "hook", "친구2", "pink", u, u, b, -0.07, 0.4)
        turn = -0.07 + 0.03 * ease(u, 1.5, 1.9) - 0.03 * ease(u, 2.9, 3.2)
        h = C.put(img, "hero", *me, bend=-1.0 + 0.5 * wave(u, 3.1), sy=1 + 0.003 * wave(u, 2.4), look=turn, nod=0.01, mood="none", light=COLD, dye=0.85, blush=0.45, blink=blink(u, 1.15, 2.6))
        worry(img, h[0], h[1], 2 * h[2], turn, 0.01, sweat=0.35 + 0.65 * ease(u, 0.0, 2.2), tremble=5 * u)
        return img, {"친구1": h1, "친구2": h2, "주인공": h}
    return f


def freeze(bg, P):
    """그때로 돌아간다: 친구가 묻고, 대답이 입 앞까지 나왔다가 몸째 얼어붙는다."""
    a, me = CFG["spots"]["freeze"]
    t0 = T["freeze"]
    chill, froze, reach = CUE["chill"] - t0, CUE["froze"] - t0, CFG.get("reach", 1.0)

    def f(u):
        img, cold = bg.copy(), ease(u, chill, froze + 0.3)
        live = 1 - ease(u, chill, froze)                                    # 얼수록 모든 움직임이 멎는다
        img *= 1 - np.float32([0.16, 0.07, 0.0]) * cold
        h1 = friend(img, "freeze", "친구1", "blue", t0 + u, u, a, 0.07)
        turn = -0.07 + 0.02 * ease(u, chill, froze)
        light = tuple(p + (q - p) * cold for p, q in zip((0.97, 0.97, 1.0), FROST))
        shiver = 1.1 * np.sin(44 * u) * ease(u, reach + 0.8, chill) * live
        say = 0.5 * ease(u, reach, reach + 0.15) * (1 - ease(u, reach + 0.45, reach + 0.6))
        h = C.put(img, "hero", *me, bend=2.5 * wave(u, 2.6) * live + shiver, sy=1 + 0.006 * wave(u, 1.9) * live, look=turn, nod=0.01, mood="none" if say < 0.2 else "flat",
                  mouth=say if say > 0.2 else 0.0, light=light, dye=0.85, blush=0.5 * (1 - cold) + 0.1, blink=blink(u, 0.7, 2.0) * (u < chill))
        if say < 0.2:
            worry(img, h[0], h[1], 2 * h[2], turn, 0.01, 0.35 + 0.65 * ease(u, reach, reach + 0.5), ease(u, reach + 0.5, chill) if u > reach + 0.5 else None, 5 * min(u, chill))
        return img, {"친구1": h1, "주인공": h}
    return f


def alone(bg, P):
    """혼자 남은 밤: 멍하니 앉아 있다가, 말이 떠오를 때마다 눈이 위로 따라간다."""
    a, b = CUE["born"][0] - T["alone"], T["freeze"] - T["alone"]

    def f(u):
        img, push = nudge(bg, [torso(P, [(0, 0), (1.6, 1.6), (3.2, -0.8), (4.8, 1.0), (6.4, 0)], breathe(5, 1.3))], u, Z)
        img = img.copy()
        x, y, D = (v * Z for v in P["head"])
        dx, dy = push(x, y)
        x, y, up = x + float(dx), y + float(dy), ease(u, a, a + 0.4)
        turn = P.get("turn", 0.0) + 0.045 * up * wave(max(u - a, 0), 2.4)
        nod = 0.065 - 0.085 * up
        look(img, x, y, D, P["eyes"], turn, nod, "none", max(blink(u, 1.0, a + 0.1, a + 1.8), 0.22 * (1 - up)), blush=0.55)
        worry(img, x, y + (P["eyes"] - 0.03) * D, D, turn, nod, 0.55 + 0.45 * up)
        return img, {"주인공": (x, y, D / 2)}
    return f


def replay(bg, P):
    """이불 속에서 머리 위의 작은 화면을 올려다본다. 창밖의 달은 천천히 간다."""
    end = T["rest"] - T["replay"]

    def f(u):
        img, push = nudge(bg, [torso(P, [(0, 0), (1.7, -1.0), (3.4, 0.6)], breathe(4, 1.0))], u, Z)
        img = img.copy()
        moon(img, P["window"], u / end)
        x, y, D = (v * Z for v in P["head"])
        dx, dy = push(x, y)
        x, y = x + float(dx), y + float(dy)
        up = ease(u, 0.25, 0.6)
        turn, nod = P.get("turn", 0.0) + 0.02 * wave(u, 2.1), 0.04 - 0.075 * up
        look(img, x, y, D, P["eyes"], turn, nod, "none", blink(u, 0.3, 1.9, 3.1), blush=0.55)
        worry(img, x, y + (P["eyes"] - 0.03) * D, D, turn, nod, 0.9)
        return img, {"주인공": (x, y, D / 2)}
    return f


def rest(bg, P):
    """목도리를 감싸 쥐고 고개를 숙였다가, 말이 빛으로 바뀌면 고개를 든다. 질문이 나오면 앞을 본다."""
    warm, ask = CUE["warm"] - T["rest"], T["ask"] - T["rest"]
    dip = [(0, 5.0), (warm - 0.25, 5.0), (warm + 0.65, -1.5), (ask + 0.3, 0.0)]
    x, y, D = (v * Z for v in P["head"])
    glow = np.exp(-((_X - x) ** 2 + (_Y - y - 0.5 * D) ** 2) / (1.5 * D) ** 2)[..., None] * np.float32([0.13, 0.08, 0.01])

    def f(u):
        k = ease(u, warm - 0.15, warm + 0.6)
        img, push = nudge(bg, [torso(P, [(0, 0), (1.8, 1.0), (3.6, -0.8), (5.4, 0.8), (7.2, 0)], add(breathe(7, 1.2), dip))], u, Z)
        img = img * (1 + glow * k)
        dx, dy = push(x, y)
        X, Y = x + float(dx), y + float(dy)
        front = ease(u, ask - 0.1, ask + 0.3)
        nod = 0.085 - 0.115 * k + 0.03 * front
        shut = max(1 - ease(u, warm - 0.1, warm + 0.25), blink(u, 0.9, warm + 0.1, ask + 0.1, ask + 2.2, ask + 4.0))
        look(img, X, Y, D, P["eyes"], P.get("turn", 0.0) * (1 - front), nod, "flat" if k < 0.5 else "smile", shut, blush=0.6 + 0.2 * k)
        return img, {"주인공": (X, Y, D / 2)}
    return f


def room(name):
    """배경을 plan 대로 맞춘다: fit = 세로를 줄여 바닥 높이를 맞춤, box = 그 안의 한 부분만 키움."""
    from PIL import Image
    how = CFG["plates"][name]
    img = fit(f"{SRC}/room.png", **how["fit"])
    if "box" in how:
        x0, y0, w = how["box"]
        img = np.asarray(Image.fromarray(img.clip(0, 255).astype(np.uint8)).resize((W, len(img)), Image.BICUBIC, (x0, y0, x0 + w, y0 + w * len(img) / W))).astype(np.float32)
    return img * np.float32(how.get("light", 1.0))


SHOTS = dict(hook=(hook, "hook", "alone", None), alone=(alone, "alone", "freeze", "night"), freeze=(freeze, "freeze", "replay", None),
             replay=(replay, "replay", "rest", "bed"), rest=(rest, "rest", "end", "hold"))

if __name__ == "__main__":
    names = sys.argv[4].split(",") if len(sys.argv) > 4 else list(SHOTS)
    part = tuple(int(v) for v in sys.argv[5].split("/")) if len(sys.argv) > 5 else (0, 1)
    for name in names:
        make, a, b, plate = SHOTS[name]
        P = CFG["plates"][plate or name]
        draw, px, n = make(full(f"{SRC}/{plate}_blank.png") if plate else room(name), P), P.get("shift", 0), int(np.ceil((T[b] - T[a]) * 30)) + 4

        def frame(u):
            img, hs = draw(u)
            return slide(img, px), {k: (x, y + px, q) for k, (x, y, q) in hs.items()}
        if len(sys.argv) > 6:                                               # 몇 장만 보기
            for u in sys.argv[6].split(","):
                save(frame(float(u))[0], f"{OUT}/{name}_{u}.png")
        else:
            shoot(f"{OUT}/{name}", frame, n, part)
