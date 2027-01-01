"""여러 캐릭터를 배경 위에 세우고 직접 움직이는 도구 (Wan 은 여러 명이 닿는 장면에서 서로 붙이거나 얼굴을 바꾼다).

troupe.py 처럼 friends_blank.png 에서 오려 낸 몸을 쓰되, 배경·자리·크기·동작을 장면마다 정할 수 있다.
좌표는 1080x1920. 캐릭터는 발 가운데(x, y)에 서고 몸은 발을 축으로 휘거나 눌린다. 자리를 옮길 때는 떠서 옮긴다(발 미끄러짐 없음).
"""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage as nd

from puppet import Face, load

HERE = Path(__file__).resolve().parents[2] / "assets" / "yellowscarf"
Z, W, H = 1080 / 576, 1080, 1920
FOOT = dict(hero=(307, 776), pal=(115, 764))
HEAD = dict(hero=(308.8, 472.9, 189.7), pal=(112, 500.9, 171.4))
TINT = dict(blue=None, pink=(1.17, 0.93, 0.98), sage=(0.92, 1.04, 0.90), plum=(1.04, 0.94, 1.12), sand=(1.12, 1.0, 0.86))
_OY, _OX = np.mgrid[0:H, 0:W].astype(np.float32)


def sprites(still=HERE / "stills" / "friends_blank.png", ref=HERE / "face_ref.png"):
    """{이름: (색 3장, 투명도)}. 윤곽선은 troupe.py 것을 그대로 쓴다."""
    argv, sys.argv = sys.argv, ["troupe.py", str(still), str(ref), ""]
    try:
        import troupe
    finally:
        sys.argv = argv
    out = {}
    for name, img, m in (("hero", troupe.src, troupe.hero_m), ("pal", troupe.blue, troupe.blue_m)):
        core = nd.binary_erosion(m > 0.97, iterations=2)
        idx = nd.distance_transform_edt(~core, return_distances=False, return_indices=True)
        ext = np.where(core[..., None], img, img[idx[0], idx[1]])           # 배경색이 가장자리에 묻지 않게 안쪽 색을 번지게
        ext = np.where(core[..., None], ext, nd.gaussian_filter(ext, (1.6, 1.6, 0)))
        out[name] = ext.astype(np.float32), nd.gaussian_filter(m, 0.6)
    ext, m = out.pop("pal")
    g = ext.mean(-1, keepdims=True)
    for name, k in TINT.items():
        out[name] = (ext if k is None else (g * np.float32(k) + (ext - g) * -0.12).clip(0, 255)), m
    return out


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


class Cast:
    def __init__(self, ref=HERE / "face_ref.png"):
        self.body, self.cache = sprites(), {}
        self.face, self.open, self.glad = Face(ref), Face(ref), Face(ref)
        for face, names in ((self.open, ("mouth",)), (self.glad, ("mouth", "eye_l", "eye_r"))):
            for n in names:                                                 # 입을 벌리거나 웃는 눈일 때는 원래 입·눈을 지운다
                p, px, py = face.part[n]
                face.part[n] = (np.ones_like(p), px, py)

    def scaled(self, who, s):
        """크기마다 한 번만 줄여 둔다 (줄일 때 뜨개 무늬가 자글거리지 않게 먼저 흐린다)."""
        key = who, round(s, 3)
        if key not in self.cache:
            col, al = self.body[who]
            b = 0.42 / s if s < 1 else 0
            self.cache[key] = [nd.spline_filter(nd.gaussian_filter(q, b) if b else q)
                               for q in (*np.moveaxis(col, -1, 0), al)]
        return self.cache[key]

    def put(self, img, who, x, y, k=1.0, bend=0.0, sy=1.0, up=0.0, look=0.0, nod=0.0, mood="smile", blink=0.0, mouth=0.0,
            joy=False, tear=None, light=1.0, blush=0.75, shadow=0.6, dye=0.0):
        """캐릭터 하나를 그리고 머리 (x, y, 반지름)을 돌려준다.
        bend = 머리가 옆으로 간 거리(원본 px), sy = 키 비율, up = 발이 뜬 높이, look/nod = 얼굴의 좌우/상하 자리, tear = 눈물이 흐른 정도 0~1, joy = 웃는 눈(^ ^), dye = 찬 조명에서도 목도리의 노란색을 지키는 정도 0~1."""
        kind = "hero" if who == "hero" else "pal"
        (fx, fy), (hx, hy, D) = FOOT[kind], HEAD[kind]
        s, sx, HT = k * Z, 1 / np.sqrt(sy), 300
        x0, x1, y0, y1 = (int(v) for v in (max(x - 190 * s, 0), min(x + 190 * s, W), max(y - up - 430 * s, 0), min(y + 40 * s, H)))
        if x1 <= x0:                                                        # 화면 밖
            return x, y - 300 * s, 0.0
        X, Y = _OX[y0:y1, x0:x1], _OY[y0:y1, x0:x1]
        d = np.hypot((X - x) / (92 * s), (Y - y) / (14 * s))                # 발밑 그림자: 뜨면 옅어진다
        img[y0:y1, x0:x1] *= (1 - shadow / (1 + up / (30 * s)) * np.exp(-(d / 0.8) ** 4))[..., None]
        v = (Y - y + up) / s / sy
        h = (-v / HT).clip(0, None)
        u = ((X - x) / s - bend * h ** 1.6) / sx
        *col, al = self.scaled(who, s)
        at = [v + fy, u + fx]
        a = nd.map_coordinates(al, at, order=3, prefilter=False).clip(0, 1)[..., None]
        q = np.stack([nd.map_coordinates(c, at, order=3, prefilter=False) for c in col], -1).clip(0, 255)
        tone = np.broadcast_to(np.float32(light), 3)
        if dye:
            yarn = (((q[..., 0] - q[..., 2]) / (q[..., 0] + 1) - 0.25) / 0.2).clip(0, 1)[..., None] * dye
            tone = tone * (1 - yarn) + tone.mean() * yarn
        q = q * tone
        img[y0:y1, x0:x1] = img[y0:y1, x0:x1] * (1 - a) + q * a
        hh = (fy - hy) / HT
        cx, cy, D = x + s * (sx * (hx - fx) + bend * hh ** 1.6), y - up + s * sy * (hy - fy), D * s
        deg = np.degrees(np.arctan(1.6 * bend * hh ** 0.6 / HT))
        ex, ey = cx + look * D, cy + (0.03 + nod) * D
        gap = 1 - min(abs(look) * 1.6, 0.4)
        (self.glad if joy else self.open if mouth > 0.2 else self.face).draw(img, ex, ey, D, mood, blush, (1, gap) if look > 0 else (gap, 1), blink, deg)
        if joy:
            r = np.radians(deg)
            for side in (-1, 1):
                ox, oy = side * 0.148 * D * (gap if side * look > 0 else 1), 0.022 * D
                _arch(img, ex + ox * np.cos(r) - oy * np.sin(r), ey + ox * np.sin(r) + oy * np.cos(r), 0.050 * D, 0.0135 * D, deg)
        if mouth > 0.2 or joy:
            mouth = max(mouth, 0.25)
            r = np.radians(deg)
            _mouth(img, ex - np.sin(r) * 0.172 * D, ey + np.cos(r) * 0.172 * D, 0.046 * D, (0.012 + 0.032 * mouth) * D, mood == "sad")
        if tear is not None:
            for side in (-1, 1):
                p = (tear + 0.5 * (side > 0)) % 1
                tx, ty = ex + side * 0.155 * D * (gap if side * look > 0 else 1), ey + (0.075 + 0.17 * p) * D
                _drop(img, tx, ty, 0.024 * D, np.sin(np.pi * p) ** 0.6)
        return cx, cy, D / 2


def _spot(img, x, y, r):
    y0, x0 = max(int(y - r), 0), max(int(x - r), 0)
    y1, x1 = max(min(int(y + r), H), y0), max(min(int(x + r), W), x0)
    return (slice(y0, y1), slice(x0, x1)), _OX[y0:y1, x0:x1] - x, _OY[y0:y1, x0:x1] - y


def _arch(img, x, y, a, w, deg):
    """웃느라 감은 눈: 위로 볼록한 활 모양. a = 반너비, w = 굵기의 반."""
    at, u, v = _spot(img, x, y, a * 2 + 6)
    c, s = np.cos(np.radians(deg)), np.sin(np.radians(deg))
    u, v = u * c + v * s, -u * s + v * c
    q = np.arctan2(u, -v).clip(-1.15, 1.15)                                 # 원호 위에서 가장 가까운 점까지의 거리
    d = np.hypot(u - a * 1.08 * np.sin(q), v + a * 1.08 * np.cos(q))
    k = ((w - d) / 1.4 + 0.5).clip(0, 1)[..., None]
    img[at] = img[at] * (1 - k) + np.float32([26, 24, 32]) * k


def _mouth(img, x, y, a, b, sad=False):
    at, u, v = _spot(img, x, y, a + b + 6)
    flat = np.where((v > 0) if sad else (v < 0), 0.45, 1.0)                 # 웃는 입은 위가, 우는 입은 아래가 납작하다
    k = ((1 - np.hypot(u / a, v / (b * flat))) * min(a, b) / 1.6 + 0.5).clip(0, 1)[..., None]
    img[at] = img[at] * (1 - k) + np.float32([88, 44, 52]) * k


def _drop(img, x, y, r, a):
    at, u, v = _spot(img, x, y, r * 3 + 4)
    w = np.where(v < 0, 1 + 1.3 * (-v / (1.9 * r)).clip(0, 1), 1.0)         # 위가 뾰족한 물방울
    d = np.hypot(u * w / r, v / np.where(v < 0, 1.9 * r, r * 1.1))
    k = ((1 - d) * r / 1.5 + 0.5).clip(0, 1)[..., None] * a * 0.9
    hi = np.exp(-(((u + 0.3 * r) / (0.3 * r)) ** 2 + ((v - 0.1 * r) / (0.4 * r)) ** 2))[..., None]
    img[at] = img[at] * (1 - k) + (np.float32([120, 180, 245]) * (1 - hi) + 255 * hi) * k


def lift(img, px):
    """그림을 px 만큼 위로 올리고 빈 아래쪽은 바닥을 뒤집어 잇는다 (자막 자리를 비우려고 발을 올릴 때)."""
    return np.concatenate([img[px:], nd.gaussian_filter1d(img[-px:][::-1], 3, axis=0)]) if px else img


def stage(path, zoom=1.0, at=(540, 1300), shift=(0, 0), light=1.0, up=0):
    """배경 그림을 1080x1920 으로. at 을 축으로 zoom 배 키우고 shift 만큼 옮긴다 (바깥이 드러나지 않는 만큼만). up = 위로 올릴 px."""
    im = Image.fromarray(load(path).clip(0, 255).astype(np.uint8)).resize((W, H), Image.LANCZOS)
    im = Image.fromarray(lift(np.asarray(im), up))
    x = float(np.clip(at[0] - (at[0] + shift[0]) / zoom, 0, W - W / zoom))
    y = float(np.clip(at[1] - (at[1] + shift[1]) / zoom, 0, H - H / zoom))
    return np.asarray(im.resize((W, H), Image.BICUBIC, (x, y, x + W / zoom, y + H / zoom))).astype(np.float32) * np.float32(light)


def fit(path, keep, to, sy, light=1.0, spread=False):
    """배경의 세로만 sy 배로 줄여 높이 keep 을 to 에 맞춘다 (글자 자리를 비우려고). 남는 위쪽은 벽을 잇고 아래쪽은 바닥을 뒤집어 잇는다.
    spread = 바닥을 뒤집지 않고 끝까지 늘인다 (마루처럼 줄무늬가 있어 꺾인 자리가 보일 때)."""
    im = np.asarray(Image.fromarray(load(path).clip(0, 255).astype(np.uint8)).resize((W, H), Image.LANCZOS)).astype(np.float32)
    y = keep + (np.arange(H) - to) / sy
    if spread:
        y = np.where(np.arange(H) > to, keep + (np.arange(H) - to) * (H - 1 - keep) / (H - 1 - to), y)
    y = np.abs(np.where(y > H - 1, 2 * (H - 1) - y, y)).clip(0, H - 1.001)
    i, k = y.astype(int), (y % 1)[:, None, None].astype(np.float32)
    return (im[i] * (1 - k) + im[i + 1] * k) * np.float32(light)


def shoot(out, frame, n, part=(0, 1)):
    """frame(t) → (그림, {이름: 머리}) 를 30fps jpg 로 저장하고 머리 자리를 heads-<k>.json 에 적는다. part = (몇 번째, 전체 조각)."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    heads = {}
    for i in range(part[0], n, part[1]):
        img, hs = frame(i / 30)
        Image.fromarray(img.clip(0, 255).astype(np.uint8)).save(out / f"{i + 1:04d}.jpg", quality=95)
        heads[i + 1] = {k: [round(float(v), 1) for v in h] for k, h in hs.items()}
    (out / f"heads-{part[0]}.json").write_text(json.dumps(heads, ensure_ascii=False))
