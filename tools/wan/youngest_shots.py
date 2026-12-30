"""'막내의 역설'의 컷: 문밖에서 듣기, 혼자만 모르는 이야기, 닫히는 문, 빈 식탁, 열리는 문.
  youngest_shots.py <plan.json> <그림 폴더> <출력 폴더> [컷,컷] [조각/전체] [한 장만 볼 초,초]
그림 폴더: hook.png, door.png (문이 열린 빈 복도), fam.png (빈 거실), table.png (빈 식탁). 컷 길이는 plan 의 비트 시각을 따른다.
층 순서는 방 안 → 사람 → 벽 → 문짝 → 손 → 복도의 막내. 그래서 문과 사람이 서로 뚫지 않는다.
"""
import json
import sys

import numpy as np
from scipy import ndimage as nd

from cast import Cast, blink, ease, fit, hops, shoot, stage, wave
from door import Door, limb, spill
from puppet import save

PLAN, SRC, OUT = sys.argv[1:4]
PLAN = json.load(open(PLAN, encoding="utf-8"))
CFG = PLAN["youngest"]
T = {b["act"]: q["start"] for b, q in zip(PLAN["beats"], PLAN["build"]["beats"])}
T["hook"], T["end"] = 0.0, PLAN["build"]["duration"]
MARK = CFG["marks"]                                                         # 말에 맞춘 순간 (컷이 시작한 뒤 초)
SETS = CFG["sets"]                                                          # 문 자리: 문틀 [왼쪽, 오른쪽], 안쪽 기둥 [왼쪽, 오른쪽], 위, 바닥
WARM, COOL = (1.10, 1.0, 0.86), (0.66, 0.70, 0.86)
SAGE = (176, 192, 142)
C = Cast()
_Y, _X = np.mgrid[0:1920, 0:1080].astype(np.float32)


def nod(u, t0, d=0.44):
    return float(np.sin(np.pi * np.clip((u - t0) / d, 0, 1)))


def opening(x0, x1, y0, y1):
    """문이 뚫린 자리의 마스크 (가장자리 1px 만 부드럽게)."""
    return ((_X - x0 + 0.5).clip(0, 1) * (x1 - _X + 0.5).clip(0, 1) * (_Y - y0 + 0.5).clip(0, 1) * (y1 - _Y + 0.5).clip(0, 1))[..., None]


def unlit(plate, floor):
    """문에서 바닥으로 쏟아진 빛을 걷어 낸 복도 (문이 거의 닫혔을 때의 바닥)."""
    out, f = plate.copy(), int(floor)
    low = nd.gaussian_filter(plate[f:], (5, 9, 0))
    ref = nd.gaussian_filter1d(low[:, 10:110].mean(1, keepdims=True), 8, axis=0)       # 문 왼쪽 바닥에는 빛이 닿지 않는다
    w = ((low[..., 0] - ref[..., 0]) / 7).clip(0, 1)                        # 따뜻한 빛이 닿은 곳만 바꾼다
    w = nd.gaussian_filter(nd.maximum_filter(w, 25), 14)[..., None]
    out[f:] = plate[f:] * (1 - w) + ref * (plate[f:] / np.maximum(low, 1)).clip(0.9, 1.1) * w
    return out


def hook(plate):
    _, (x0, x1), y0, y1 = SETS["hook"]
    hole = opening(x0, x1, y0, y1)

    def f(u):
        room = plate.copy()
        ha = [abs(wave(u, p, q)) for p, q in ((0.52, 0.0), (0.60, 0.3), (0.46, 0.55))]              # 웃음이 서로 어긋나게
        a = C.put(room, "plum", x0 + 96, y1 - 34, 0.55, bend=9 + 3 * wave(u, 1.3), sy=1 - 0.016 * ha[0], look=0.07, joy=True, mouth=0.35 + 0.5 * ha[0], light=WARM)
        b = C.put(room, "sage", x0 + 254, y1 - 42, 0.62, bend=-3 + 4 * wave(u, 1.5, 0.4), sy=1 - 0.018 * ha[1], look=-0.03, joy=u % 1.9 > 0.5, mouth=0.3 + 0.6 * ha[1], light=WARM)
        d = C.put(room, "blue", x0 + 374, y1 - 16, 0.42, bend=-10 + 3 * wave(u, 1.1, 0.2), sy=1 - 0.022 * ha[2], look=-0.07, joy=True, mouth=0.35 + 0.5 * ha[2], light=WARM)
        img = room * hole + plate * (1 - hole)
        s = ease(u, 0.9, 1.7)
        h = C.put(img, "hero", 806, y1 + 54, 0.70, bend=-10 - 9 * s, sy=1 + 0.006 * wave(u, 2.6), look=-0.10, nod=0.02 + 0.03 * s, mood="flat",
                  blink=blink(u, 0.75, 2.3), light=(0.74, 0.77, 0.92))
        side(img, x1 + 80, 960, 230, 0.40)
        return img, dict(주인공=h, 엄마=a, 아빠=b, 형제=d)
    return f


def side(img, x, y, r, k):
    """문 오른쪽(복도)의 벽과 막내에게 닿는 따뜻한 빛. 문틀에서는 0 에서 시작해 경계가 보이지 않는다."""
    d = _X - x
    q = np.exp(-((d.clip(0, None)) ** 2 + ((_Y - y) * 0.7) ** 2) / (2 * r * r)) * (d / 90 + 0.5).clip(0, 1)
    img *= 1 + (k * q)[..., None] * np.float32([1.0, 0.66, 0.28])


def later(bg):
    know, only = MARK["know"], MARK["only"]

    def f(u):
        img = bg.copy()
        n = [nod(u, know + d) + nod(u, know + d + 0.62) + nod(u, only + 1.0 + d) for d in (0.0, 0.16, 0.30)]
        tell = max(0.0, 1 - ease(u, only - 0.1, only + 0.2))
        a = C.put(img, "plum", 168, 1292, 0.64, bend=9 + 3 * n[0], sy=1 - 0.024 * n[0], look=0.07, nod=0.05 * n[0], joy=n[0] > 0.45, light=WARM)
        b = C.put(img, "sage", 392, 1286, 0.72, bend=-4 + 3 * n[1], sy=1 - 0.024 * n[1], look=-0.04, nod=0.05 * n[1], light=WARM, blink=blink(u, 1.9),
                  mouth=0.7 * abs(wave(u, 0.48)) * tell * (u > 0.1))
        d = C.put(img, "blue", 592, 1304, 0.49, bend=-9 - 3 * n[2], sy=1 - 0.026 * n[2], look=-0.08, nod=0.05 * n[2], joy=n[2] > 0.45, light=WARM)
        away = ease(u, only - 0.1, only + 0.3)                              # 가족을 보다가 고개를 갸웃한다
        h = C.put(img, "hero", 838, 1300, 0.60, bend=-5 + 17 * away + 2 * wave(u, 2.2), look=-0.09 + 0.07 * away, nod=0.01 - 0.03 * away, mood="flat",
                  blink=blink(u, 0.7, only + 0.12, only + 1.5), light=(0.94, 0.93, 0.95))
        return img, dict(주인공=h, 엄마=a, 아빠=b, 형제=d)
    return f


def doorway(plate, name="door"):
    """문이 있는 복도 한 장: draw(각도, 방 안 사람을 그리는 함수) → 그림."""
    (x0, x1), (j0, j1), y0, y1 = SETS[name]
    hole, dark = opening(j0, j1, y0, y1), unlit(plate, y1)
    door, front = Door(x0, x1, y0, y1, col=(118, 82, 72)), opening(x0, x1, y0, y1)

    def draw(deg, inside, grip=None):
        room = plate.copy()
        hs = inside(room)
        ex, _ = door.edge(deg, 960)
        gap = max(x1 - ex, 0) / (x1 - x0)
        beam = spill(min(ex, x1), x1, y1, ((x0, 1.5), (x1, 2.5)))[..., None]
        hall = dark + (plate - dark) * beam
        hall = hall * (1 - front) + plate * front                           # 문틀 안쪽 기둥은 언제나 방 불빛을 받는다
        img = room * hole + hall * (1 - hole)
        if grip:                                                            # 팔은 문 뒤(방 안)에서 나와 문 끝을 감싼다
            sx, sy, r, y = grip
            hx, hy = door.edge(deg, y)
            limb(img, (sx, sy), (hx + 8, hy), r * 0.95, r * 0.9, SAGE, (1.02, 0.97, 0.83), 58)
        door.draw(img, deg, light=(0.78 + 0.1 * gap, 0.78 + 0.06 * gap, 0.88))
        if grip:
            limb(img, (hx - 8, hy - 9), (hx - 11, hy + 12), r * 1.16, r * 1.10, SAGE, (0.98, 0.95, 0.83))
        return img, hs, gap
    return draw


def kid(plate):
    (_, x1), _, y0, y1 = SETS["door"]
    draw, shut = doorway(plate), MARK["shut"]

    def f(u):
        deg = 64 - 46 * ease(u, shut, shut + 1.5)                           # 말이 끝난 뒤 살짝 닫는다 (조금 남긴다)
        ax = x1 - 118

        def inside(room):
            return C.put(room, "sage", ax, y1 - 18, 0.76, bend=8, look=0.09, nod=0.05, light=WARM, blink=blink(u, 0.5),
                         mouth=0.7 * abs(wave(u, 0.46)) * (MARK["dont"] < u < MARK["dont"] + 0.95))
        img, a, gap = draw(deg, inside, (ax - 34, 985, 34, 985))
        n = nod(u, MARK["dont"] + 1.0, 0.5)
        h = C.put(img, "hero", 770, y1 + 62, 0.47, bend=-9 + 4 * n, sy=1 - 0.03 * n, look=-0.09, nod=-0.04 + 0.08 * n + 0.02 * ease(u, shut + 1.2, shut + 1.8),
                  mood="smile" if u < shut + 1.35 else "flat", blink=blink(u, 0.35, shut + 1.3, shut + 2.6), light=(0.80, 0.81, 0.93))
        side(img, x1 + 20, 1000, 260, 0.10 + 0.55 * gap)
        return img, {"주인공": h, "어른": a} if gap > 0.3 else {"주인공": h}
    return f


def table(bg):
    x, y, k = CFG["seat"]
    cx, cy, rx, ry = CFG["tabletop"]                                        # 식탁 상판은 막내보다 앞에 있다
    top = ((1 - np.hypot((_X - cx) / rx, (_Y - cy) / ry)) * ry + 0.5).clip(0, 1)[..., None]

    def f(u):
        img = bg.copy()
        s = ease(u, 0.5, 1.2)                                               # 빈 의자를 보다가 고개를 떨군다
        sink = ease(u, MARK["lonely"], MARK["lonely"] + 0.7)
        h = C.put(img, "hero", x, y, k, bend=4 + 5 * s + 5 * sink, sy=1 - 0.02 * sink + 0.006 * wave(u, 2.8), look=0.02 + 0.08 * s, nod=0.01 + 0.06 * sink, mood="flat",
                  blink=blink(u, 0.42, MARK["lonely"] + 0.15, 3.3), light=(0.82, 0.84, 0.98), shadow=0.35)
        return img * (1 - top) + bg * top, dict(주인공=h)
    return f


def tell(plate):
    (_, x1), _, y0, y1 = SETS["door"]
    draw, go = doorway(plate), MARK["open"]

    def f(u):
        deg = 18 + 54 * ease(u, go, go + 0.85)
        out = ease(u, go + 0.5, go + 1.1)
        ax = x1 - 184

        def inside(room):
            C.put(room, "blue", x1 - 46, y1 - 60, 0.40, bend=-3 + 3 * wave(u, 1.4), look=0.04, joy=u > go + 1.5, mouth=0.3 * (u > go + 1.5), light=WARM)
            return C.put(room, "sage", ax, y1 - 18, 0.76, bend=4 + 14 * out, look=0.09, nod=0.03, light=WARM, blink=blink(u, go + 1.6, 4.4),
                         mouth=0.7 * abs(wave(u, 0.46)) * (MARK["say"] < u < MARK["say"] + 1.0))
        img, a, gap = draw(deg, inside, (ax - 26, 985, 34, 985))
        glad = u > go + 1.1
        px, up, sy = hops(u, MARK["step"], 800, -46, 2, high=30)            # 문 쪽으로 두 걸음 폴짝
        h = C.put(img, "hero", px, y1 + 62, 0.64, bend=-6 - 8 * out, up=up, sy=sy + 0.005 * wave(u, 2.6), look=-0.09, nod=0.05 - 0.07 * ease(u, go + 0.2, go + 0.7),
                  mood="smile" if glad else "flat", blink=blink(u, go + 1.0, 3.4), light=(0.80, 0.81, 0.93))
        side(img, x1 + 20, 1000, 300, 0.10 + 0.62 * gap)
        return img, {"주인공": h, "어른": a} if gap > 0.3 else {"주인공": h}
    return f


SHOTS = dict(hook=(hook, "hook", "later", lambda: fit(f"{SRC}/hook.png", 1398, 1250, 0.862)),
             later=(later, "later", "kid", lambda: stage(f"{SRC}/fam.png", 1.3, at=(0, 1330), light=(1.16, 1.0, 0.84), up=80)),    # 스탠드는 화면 밖: 물음표 자리
             kid=(kid, "kid", "table", lambda: fit(f"{SRC}/door.png", 1360, 1248, 0.86)),
             table=(table, "table", "grown", lambda: fit(f"{SRC}/table.png", 1460, 1290, 0.87)),
             tell=(tell, "tell", "end", lambda: fit(f"{SRC}/door.png", 1360, 1248, 0.86)))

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
