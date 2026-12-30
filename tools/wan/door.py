"""여닫히는 문: 경첩을 축으로 도는 두께 있는 문짝을 원근대로 그리고, 틈으로 새는 빛을 바닥과 벽에 얹는다.

좌표는 1080x1920, 벽이 있는 평면에서 1px = 1단위. 앞으로 나온 만큼 크게 보인다(소실점 VX, VY / 거리 DIST).
각도는 0 = 닫힘, 양수 = 보는 쪽으로 열림, 음수 = 방 안쪽으로 열림.
"""
import numpy as np
from scipy import ndimage as nd

W, H, VX, VY, DIST = 1080, 1920, 540, 900, 2200


def project(x, y, d):
    k = DIST / (DIST - d)
    return VX + (x - VX) * k, VY + (y - VY) * k


def panel(w, h, col=(104, 84, 92), knob=True, seed=3):
    """문짝 앞면 그림: 옅은 나뭇결, 움푹한 판 두 개, 둥근 손잡이 (s=0 이 경첩 쪽)."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    grain = nd.gaussian_filter(np.random.default_rng(seed).normal(size=(h, w)), (60, 1.6))
    v = 1 + 0.035 * grain / grain.std()
    for y0, y1 in ((0.07, 0.44), (0.52, 0.93)):
        near = np.stack([xx - 0.15 * w, yy - y0 * h, 0.85 * w - xx, y1 * h - yy])    # 왼, 위, 오른, 아래 변까지
        d, side = near.min(0), np.where(near.argmin(0) < 2, -1.0, 1.0)      # 파인 홈: 위·왼쪽은 그늘, 아래·오른쪽은 빛
        v += side * (0.20 * np.exp(-((d - 5) / 6.0) ** 2) - 0.12 * np.exp(-((d - 20) / 6.0) ** 2))
        v = np.where(d > 20, v * 1.04, v)
    img = np.float32(col) * nd.gaussian_filter(v, 0.8)[..., None]
    if knob:
        u, q = (xx - 0.905 * w) / 15, (yy - 0.545 * h) / 15
        r = np.hypot(u, q)
        sh = np.exp(-(np.hypot(u - 0.35, q - 0.6) / 1.25) ** 4)[..., None]
        img *= 1 - 0.45 * sh
        k = ((1 - r) * 15 / 1.5 + 0.5).clip(0, 1)[..., None]
        lum = (0.62 + 0.55 * (1 - np.hypot(u + 0.35, q + 0.4) / 1.4)).clip(0.3, 1.25)[..., None]
        img = img * (1 - k) + np.float32([214, 170, 92]) * lum * k
    return img


def _quad(img, tex, pts, light=(1, 1, 1), mask=None):
    """사각형 그림 tex 를 화면의 네 점(왼위, 오른위, 오른아래, 왼아래)에 원근대로 붙인다."""
    h, w = tex.shape[:2]
    A, b = [], []
    for (x, y), (u, v) in zip(pts, ((0, 0), (w - 1, 0), (w - 1, h - 1), (0, h - 1))):
        A += [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
        b += [u, v]
    m = np.append(np.linalg.solve(np.float64(A), np.float64(b)), 1).reshape(3, 3)
    P = np.float64(pts)
    x0, y0 = np.maximum(np.floor(P.min(0)).astype(int) - 2, 0)
    x1, y1 = np.minimum(np.ceil(P.max(0)).astype(int) + 3, (W, H))
    if x1 <= x0 or y1 <= y0:
        return
    Y, X = np.mgrid[y0:y1, x0:x1].astype(np.float64)
    k = m[2, 0] * X + m[2, 1] * Y + 1
    u, v = (m[0, 0] * X + m[0, 1] * Y + m[0, 2]) / k, (m[1, 0] * X + m[1, 1] * Y + m[1, 2]) / k
    a = np.ones(X.shape)                                                    # 변마다 화면 px 거리로 부드럽게 자른다
    ctr = P.mean(0)
    for p, q in zip(P, np.roll(P, -1, 0)):
        n = np.array([-(q - p)[1], (q - p)[0]])
        L = np.hypot(*n)
        if L < 1e-6:
            continue
        n = n / L * np.sign(n @ (ctr - p) or 1)
        a = np.minimum(a, ((X - p[0]) * n[0] + (Y - p[1]) * n[1] + 0.5).clip(0, 1))
    if mask is not None:
        a = a * mask[y0:y1, x0:x1]
    sx = max(w / max(np.hypot(*(P[1] - P[0])), 1), 1)                       # 비스듬할 때 결이 자글거리지 않게
    t = nd.gaussian_filter(tex, (0, 0.4 * (sx - 1), 0)) if sx > 1.05 else tex
    col = np.stack([nd.map_coordinates(t[..., c], [v, u], order=1, mode="nearest") for c in range(3)], -1)
    img[y0:y1, x0:x1] = img[y0:y1, x0:x1] * (1 - a[..., None]) + (col * np.float32(light)).clip(0, 255) * a[..., None]


class Door:
    """경첩 x, 닫혔을 때 끝 x, 위·아래 y. 문짝은 문틀 안에 딱 맞는다."""

    def __init__(self, hinge, latch, top, floor, col=(104, 84, 92), thick=24):
        self.hx, self.lx, self.top, self.floor, self.th = hinge, latch, top, floor, thick
        self.w, self.dir = abs(latch - hinge), 1 if latch > hinge else -1
        self.tex = panel(int(self.w), int(floor - top), col)
        g = np.linspace(1.12, 0.88, int(floor - top))[:, None, None]
        self.rim = np.ones((int(floor - top), 24, 3), np.float32) * np.float32(col) * 1.25 * g

    def at(self, s, n, deg):
        """문짝 위 s(경첩에서 거리), n(앞면에서 두께 방향)의 (x, 앞으로 나온 거리)."""
        r = np.radians(deg)
        return self.hx + self.dir * (s * np.cos(r) - n * np.sin(r)), s * np.sin(r) + n * np.cos(r)

    def edge(self, deg, y, s=None):
        """문 끝(손이 잡는 곳)의 화면 자리."""
        x, d = self.at(self.w if s is None else s, 0, deg)
        return project(x, y, d)

    def draw(self, img, deg, light=(1, 1, 1), inner=(1.9, 1.45, 0.95), rim=(2.2, 1.7, 1.1), mask=None):
        """light = 복도 쪽 면, inner = 방 쪽 면, rim = 두께 면에 닿는 빛."""
        def quad(p, q):
            (xa, da), (xb, db) = self.at(*p, deg), self.at(*q, deg)
            return [project(xa, self.top, da), project(xb, self.top, db), project(xb, self.floor, db), project(xa, self.floor, da)]
        w, th = self.w, self.th
        faces = [(quad((0, 0), (w, 0)), self.tex, light, 1), (quad((0, -th), (w, -th)), self.tex, inner, -1), (quad((w, 0), (w, -th)), self.rim, rim, 1)]
        for pts, tex, col, side in faces:
            (x0, y0), (x1, y1), (x2, y2), _ = pts
            if ((x1 - x0) * (y2 - y1) - (y1 - y0) * (x2 - x1)) * side * self.dir > 0:      # 보이는 면만
                _quad(img, tex, pts, col, mask)


def limb(img, p, q, r0, r1, col, light=(1, 1, 1), melt=0.0):
    """둥근 팔·손: p 에서 q 로, 굵기 r0 → r1. 몸과 같은 찰흙 질감으로 위쪽이 밝다. melt = p 쪽이 몸에 스며드는 길이(px)."""
    p, q = np.float32(p), np.float32(q)
    m = max(r0, r1) + 4
    x0, y0 = np.maximum((np.minimum(p, q) - m).astype(int), 0)
    x1, y1 = np.minimum((np.maximum(p, q) + m).astype(int) + 1, (W, H))
    if x1 <= x0 or y1 <= y0:
        return
    Y, X = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    v = q - p
    k = (((X - p[0]) * v[0] + (Y - p[1]) * v[1]) / max(v @ v, 1e-3)).clip(0, 1)
    r = r0 + (r1 - r0) * k
    nx, ny = (X - p[0] - k * v[0]) / r, (Y - p[1] - k * v[1]) / r
    d = np.hypot(nx, ny)
    a = ((1 - d) * r / 1.3 + 0.5).clip(0, 1)
    if melt:
        m = ((((X - p[0]) * v[0] + (Y - p[1]) * v[1]) / np.hypot(*v) + r0 * 0.5) / melt).clip(0, 1)
        a = a * m * m * (3 - 2 * m)
    a = a[..., None]
    nz = np.sqrt((1 - d * d).clip(0, 1))
    lum = (0.50 + 0.62 * (-0.35 * nx - 0.55 * ny + 0.76 * nz).clip(0, 1))[..., None]
    img[y0:y1, x0:x1] = img[y0:y1, x0:x1] * (1 - a) + (np.float32(col) * np.float32(light) * lum).clip(0, 255) * a


def spill(gap0, gap1, floor, lean=((190, 1.5), (545, 2.5)), soft=26):
    """문틈 [gap0, gap1] 으로 새어 바닥에 비치는 빛의 자리(0~1). lean = 문의 (왼쪽 x, 기울기), (오른쪽 x, 기울기): 방 안의 등에서 퍼져 나온다."""
    out = np.zeros((H, W), np.float32)
    if gap1 - gap0 < 1:
        return out
    Y, X = np.mgrid[int(floor):H, 0:W].astype(np.float32)
    a, b = (g + np.interp(g, *zip(*lean)) * (Y - floor) for g in (gap0, gap1))
    s = 4 + soft * (Y - floor) / 200
    out[int(floor):] = ((X - a) / s + 0.5).clip(0, 1) * ((b - X) / s + 0.5).clip(0, 1)
    return out
