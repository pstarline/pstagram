"""Wan 정지 컷(얼굴 지운 그림) 한 장을 움직이는 컷으로 만들 때 함께 쓰는 것들: 자리 옮기기, 떼어 낸 물건, 몸짓 상자, 기준 얼굴, 달."""
import numpy as np
from PIL import Image
from scipy import ndimage as nd

from cast import H, HERE, W, Z
from puppet import Face, _keys, load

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
