"""'5월과 6월의 쌍둥이'의 컷: 좌우 대비, 차분한 5월, 말하는 6월, 벤치의 둘, 목도리 하나를 나눠 두른 둘.
  twins_shots.py <plan.json> <그림 폴더> <출력 폴더> [컷,컷] [조각/전체] [한 장만 볼 초,초]
그림 폴더: room.png (왼쪽 달빛, 오른쪽 등불), cool.png, warm.png, sky.png (빈 벤치), pair_blank.png (puppet.unify 로 얼굴을 지운 둘).
쌍둥이는 같은 몸을 좌우로 뒤집어 쓴다. 풍선·선·글자는 reels/twins.py 가 얹는다.
"""
import json
import sys

import numpy as np
from PIL import Image

from cast import H, HERE, W, Z, Cast, blink, ease, fit, shoot, wave
from puppet import Face, load, nudge, save

PLAN, SRC, OUT = sys.argv[1:4]
PLAN = json.load(open(PLAN, encoding="utf-8"))
CFG = PLAN["twins"]
T = {b["act"]: q["start"] for b, q in zip(PLAN["beats"], PLAN["build"]["beats"])}
T["hook"], T["end"] = 0.0, PLAN["build"]["duration"]
MARK, SPOT = CFG["marks"], CFG["spots"]                                     # 말에 맞춘 순간(초), 서 있는 자리 [x, 발 y, 크기]
MAY, JUNE = (0.84, 0.89, 1.06), (1.06, 0.98, 0.86)                          # 5월은 달빛, 6월은 등불
C = Cast()


def twin(img, x, y, k, bend=0.0, look=0.0, **kw):
    """좌우로 뒤집은 쌍둥이 (목도리 끝이 반대쪽에 온다)."""
    hx, hy, r = C.put(img[:, ::-1], "hero", W - 1 - x, y, k, bend=-bend, look=-look, **kw)
    return W - 1 - hx, hy, r


def chat(u, on=1.0):
    """말하는 입: 규칙적이지 않게 벌어진다."""
    return on * (0.30 + 0.55 * abs(wave(u, 0.46)) * (0.65 + 0.35 * wave(u, 1.7)))


def calm(img, u, x, y, k, **kw):
    """겉은 차분한 5월: 숨만 쉬고 가끔 깜빡인다."""
    return twin(img, x, y, k, **dict(bend=1.5 * wave(u, 4.0), sy=1 + 0.005 * wave(u, 3.0), light=MAY, blink=blink(u, 1.3, 3.4, 5.2)) | kw)


def talky(img, u, x, y, k, **kw):
    n = abs(wave(u, 1.06))
    return C.put(img, "hero", x, y, k, **dict(bend=6 * wave(u, 1.9), sy=1 - 0.014 * n, look=0.03 * wave(u, 2.7), nod=0.02 * n, mouth=chat(u), joy=u % 2.3 > 1.45, light=JUNE, blink=blink(u, 0.9)) | kw)


def hook(bg):
    def f(u):
        img = bg.copy()
        return img, {"5월": calm(img, u, *SPOT["hook"][0], look=0.0), "6월": talky(img, u, *SPOT["hook"][1])}
    return f


def may(bg):
    def f(u):
        img = bg.copy()
        return img, {"5월": calm(img, u, *SPOT["may"])}
    return f


def june(bg):
    a, b = MARK["clear"] + 0.1, MARK["clear"] + 0.9

    def f(u):
        img, k = bg.copy(), ease(u, a, b)
        talk = 1 - ease(u, a, a + 0.4)
        lift = 1.0 if k == 1 else 0.0
        h = talky(img, u, *SPOT["june"], bend=(7 * talk + 2) * wave(u, 1.9 + 0.8 * lift * 0), look=0.05 * (1 - k), nod=0.05 - 0.09 * k,
                  mouth=chat(u, talk) if talk > 0.02 else 0.0, mood="flat" if u < a else "smile", joy=k > 0.75, blink=blink(u, 0.7, a + 0.3))
        return img, {"6월": h}
    return f


def both(bg):
    def f(u):
        img, k = bg.copy(), ease(u, 0.35, 0.95)                             # 앞을 보다가 서로를 본다
        a = calm(img, u, *SPOT["both"][0], look=0.11 * k, bend=5 * k + 1.5 * wave(u, 4.0), nod=0.02, shadow=0.3)
        b = talky(img, u, *SPOT["both"][1], look=-0.11 * k, bend=-5 * k + 3 * wave(u, 1.9), nod=0.02, joy=u % 2.6 > 1.7, shadow=0.3)
        return img, {"5월": a, "6월": b}
    return f


def pair(blank):
    """목도리 하나를 나눠 두른 둘: 서로를 보며 살짝 기대었다가, 질문이 나오면 앞을 본다. 벤치와 발은 움직이지 않는다."""
    face, heads, ask = Face(HERE / "face_ref.png"), CFG["pair"], T["you"] - T["scarf"]
    moves = []
    for i, (x, y, D) in enumerate(heads):
        s = 1 if i == 0 else -1
        moves.append(dict(x=[x - 0.86 * D, x - 0.60 * D, x + 0.42 * D, x + 0.62 * D] if i == 0 else [x - 0.62 * D, x - 0.42 * D, x + 0.60 * D, x + 0.86 * D],
                          y=[y - 0.95 * D, y - 0.58 * D, y + 0.35 * D, y + 1.45 * D],
                          dx=[(0.5, 0), (1.5, 5.5 * s), (ask - 0.1, 5.5 * s), (ask + 0.6, 1.5 * s)],
                          dy=[(0, 0)] + [(1.5 * j + 0.75 * i + 1.0, 1.6 * (j % 2)) for j in range(9)]))

    def f(u):
        img, push = nudge(blank, moves, u, Z)
        img = img.copy()
        turn = ease(u, 0.35, 0.95) * (1 - ease(u, ask - 0.05, ask + 0.45))
        out = {}
        for i, (x, y, D) in enumerate(heads):
            s = 1 if i == 0 else -1
            x, y, D = x * Z, y * Z, D * Z
            dx, dy = push(x, y)
            look, gap = 0.115 * s * turn, 1 - 0.18 * turn
            shut = blink(u, 0.5 + 0.1 * i, 2.7 + 0.5 * i, ask + 0.1, ask + 2.3 + 0.35 * i)
            face.draw(img, x + float(dx) + look * D, y + float(dy) + (CFG["eyes"][i] - 0.015 * turn) * D, D, "smile", 0.75, (1, gap) if s > 0 else (gap, 1), shut, 2.0 * s * turn)
            out["5월" if i == 0 else "6월"] = (x + float(dx), y + float(dy), D / 2)
        return img, out
    return f


def full(path):
    return np.asarray(Image.fromarray(load(path).clip(0, 255).astype(np.uint8)).resize((W, H), Image.LANCZOS)).astype(np.float32)


def plate(name):
    """배경을 불러와 plan 대로 맞춘다: fit = 세로를 줄여 바닥 높이를 맞춤, x = [왼쪽, 오른쪽] 만 잘라 화면 너비로 키움."""
    how = CFG["plates"].get(name, {})
    img = fit(f"{SRC}/{name}.png", **how["fit"]) if "fit" in how else full(f"{SRC}/{name}.png")
    if "x" in how:
        a, b = how["x"]
        img = np.asarray(Image.fromarray(img.clip(0, 255).astype(np.uint8)).resize((W, H), Image.LANCZOS, (a, 0, b, H))).astype(np.float32)
    return img


SHOTS = dict(hook=(hook, "hook", "may", lambda: plate("room")), may=(may, "may", "june", lambda: plate("cool")), june=(june, "june", "both", lambda: plate("warm")),
             both=(both, "both", "scarf", lambda: plate("sky")), pair=(pair, "scarf", "end", lambda: full(f"{SRC}/pair_blank.png")))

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
