"""'맏딸의 역설'의 여러 명 컷: 기대기, 달래기, 먼저 알아채기, 어린 시절, 물러나기.
  family_shots.py <plan.json> <그림 폴더> <출력 폴더> [컷,컷] [조각/전체] [한 장만 볼 초,초]
그림 폴더: fam.png, kid.png (빈 방), moon_blank.png (얼굴 지운 창가 컷). 컷 길이는 plan 의 비트 시각을 따른다.
"""
import json
import sys

import numpy as np

from cast import Cast, shoot, stage
from puppet import save

PLAN, SRC, OUT = sys.argv[1:4]
PLAN = json.load(open(PLAN, encoding="utf-8"))
T = {b["act"]: q["start"] for b, q in zip(PLAN["beats"], PLAN["build"]["beats"])}
T["hook"], T["end"] = 0.0, PLAN["build"]["duration"]
MARK = PLAN["family"]["marks"]                                              # 말에 맞춘 순간 (컷이 시작한 뒤 초)
MOON = PLAN["family"]["moon_head"]                                          # 화면에 놓인 moon_blank 머리 (x, y, 지름)
C = Cast()


def ease(u, a, b):
    k = np.clip((u - a) / (b - a), 0, 1)
    return float(k * k * (3 - 2 * k))


def wave(u, period, ph=0.0):
    return float(np.sin(2 * np.pi * (u / period + ph)))


def blink(u, *at):
    return max([0.0] + [1 - abs(u - q) / 0.1 for q in at])


def hops(u, start, x, step, n, high=46, beat=0.30):
    """제자리에서 n 번 폴짝폴짝 옮겨 간다 → (x, 뜬 높이, 키 비율). 바닥에 닿아 있는 동안은 움직이지 않는다."""
    q = (u - start) / beat
    if q <= 0:
        return x, 0.0, 1 - 0.05 * ease(u, start - 0.14, start)
    i = min(int(q), n)
    p = q - i if i < n else 0.0
    fly = float(np.clip((p - 0.12) / 0.76, 0, 1))
    return x + step * (i + fly), high * 4 * fly * (1 - fly), 1 + 0.05 * np.sin(np.pi * fly) - 0.05 * (fly in (0, 1))


def hook(bg):
    def f(u):
        img = bg.copy()
        h = C.put(img, "hero", 462, 1290, 0.93, bend=2 * wave(u, 3.2), sy=1 + 0.006 * wave(u, 2.4), blink=blink(u, 1.35))
        a = C.put(img, "blue", 192, 1302, 0.57, bend=46 + 4 * wave(u, 1.6), sy=1 + 0.01 * wave(u, 1.6, 0.2), look=0.05, blink=blink(u, 0.8))
        b = C.put(img, "pink", 722, 1302, 0.51, bend=-46 - 4 * wave(u, 1.9, 0.3), sy=1 + 0.01 * wave(u, 1.9), look=-0.05, blink=blink(u, 1.9))
        return img, dict(주인공=h, 파랑=a, 분홍=b)
    return f


def soothe(bg):
    calm = MARK["calm"]

    def f(u):
        img, k = bg.copy(), ease(u, calm, calm + 0.3)
        sob = (1 - k) * abs(wave(u, 0.44))
        h = C.put(img, "hero", 335, 1290, 0.93, bend=6 + 20 * ease(u, 0.15, 0.65) + 3 * wave(u, 1.0) * ease(u, 0.6, 0.9), look=0.09, nod=0.03,
                  mouth=0.7 * abs(wave(u, 0.5)) * (MARK["soothe"] < u < calm + 0.2), blink=blink(u, 0.45))
        b = C.put(img, "blue", 700, 1302, 0.60, bend=-30 * k, sy=1 - 0.035 * sob, look=-0.05, nod=0.02 * (1 - k), mood="smile" if k > 0.5 else "sad",
                  mouth=0 if k > 0.3 else 0.45 + 0.5 * sob, tear=u / 0.7 if k < 0.6 else None, blink=blink(u, calm + 0.12))
        return img, dict(주인공=h, 동생=b)
    return f


def parents(bg):
    see = MARK["see"]

    def f(u):
        img = bg.copy()
        sigh = ease(u, 0.1, 0.5) - 0.6 * ease(u, 1.2, 1.9)
        a = C.put(img, "plum", 902, 1284, 0.88, sy=1 - 0.018 * sigh, bend=-5 * sigh, look=-0.02, nod=0.04 * sigh, mood="flat", blink=blink(u, 1.7))
        b = C.put(img, "sage", 560, 1290, 0.98, sy=1 - 0.024 * sigh, bend=-6 * sigh, look=-0.03, nod=0.05 * sigh, mood="sad", blink=blink(u, 0.7))
        p = float(np.clip((u - see) / 0.34, 0, 1))
        h = C.put(img, "hero", 190, 1304, 0.68, up=26 * 4 * p * (1 - p), bend=4 + 12 * ease(u, see + 0.3, see + 0.7), look=0.02 + 0.08 * ease(u, see - 0.25, see),
                  nod=-0.03 * ease(u, see - 0.25, see), blink=blink(u, see - 0.3), mouth=0.6 * abs(wave(u, 0.5)) * (see + 0.35 < u < see + 1.2))
        return img, dict(주인공=h, 부모1=b, 부모2=a)
    return f


def kid(bg):
    say = MARK["mature"]

    def f(u):
        img = bg.copy()
        n = sum(np.sin(np.pi * np.clip((u - say - d) / 0.42, 0, 1)) for d in (0.65, 1.15))       # 고개를 두 번 끄덕
        a = C.put(img, "sage", 700, 1284, 1.04, bend=-10 - 8 * ease(u, 0.2, 0.7), look=-0.08, nod=0.03, blink=blink(u, 1.5, 3.4),
                  mouth=0.7 * abs(wave(u, 0.46)) * (say < u < say + 0.8), light=(1.04, 1.0, 0.94))
        h = C.put(img, "hero", 272, 1306, 0.56, sy=1 - 0.035 * n, bend=5 * n, look=0.06 - 0.03 * ease(u, say + 1.7, say + 2.1), nod=-0.03 + 0.07 * n,
                  blink=blink(u, 0.5, say + 2.2), light=(1.04, 1.0, 0.94))
        return img, {"주인공": h, "어른": a}
    return f


def moon(bg):
    go = MARK["leave"]

    def f(u):
        img = bg.copy()
        x, y, D = MOON
        k = ease(u, go + 0.7, go + 1.2)
        C.face.draw(img, x + (0.03 - 0.02 * k) * D, y + (0.03 + 0.025 * k) * D, D, "flat" if u > go + 0.6 else "smile", 0.75, (1, 1),
                    blink(u, 0.4, go + 0.75, 3.0), 0)
        hs = dict(주인공=(x, y, D / 2))
        for who, x0, step, n, size, lean, late, nm in (("blue", 292, -128, 5, 0.50, 40, 0.0, "파랑"), ("pink", 778, 128, 5, 0.46, -40, 0.18, "분홍")):
            away = ease(u, go + late - 0.35, go + late - 0.1)
            px, up, sy = hops(u, go + late, x0, step, n)
            if -160 < px < 1240:
                hs[nm] = C.put(img, who, px, 1404, size, bend=lean * (1 - away) + 3 * wave(u, 1.7) * (1 - away), sy=sy, up=up,
                               look=0.05 * np.sign(lean) * (1 - 2 * away), blink=blink(u, go + late - 0.25), light=(0.86, 0.90, 1.04))
        return img, {n: h for n, h in hs.items() if h[2]}
    return f


SHOTS = dict(hook=(hook, "hook", "soothe", lambda: stage(f"{SRC}/fam.png", up=80)),
             soothe=(soothe, "soothe", "parents", lambda: stage(f"{SRC}/fam.png", 1.12, shift=(-60, 0), up=80)),
             parents=(parents, "parents", "fine", lambda: stage(f"{SRC}/fam.png", 1.12, shift=(60, 0), up=80)),
             kid=(kid, "kid", "turn", lambda: stage(f"{SRC}/kid.png", light=(1.06, 1.0, 0.92), up=170)),
             moon=(moon, "turn", "daughter", lambda: stage(f"{SRC}/moon_blank.png", up=110)))

if __name__ == "__main__":
    names = sys.argv[4].split(",") if len(sys.argv) > 4 else list(SHOTS)
    part = tuple(int(v) for v in sys.argv[5].split("/")) if len(sys.argv) > 5 else (0, 1)
    for name in names:
        make, a, b, bg = SHOTS[name]
        frame, n = make(bg()), int(np.ceil((T[b] - T[a]) * 30)) + 4
        if len(sys.argv) > 6:                                               # 몇 장만 보기
            for u in sys.argv[6].split(","):
                save(frame(float(u))[0], f"{OUT}/{name}_{u}.png")
        else:
            shoot(f"{OUT}/{name}", frame, n, part)
