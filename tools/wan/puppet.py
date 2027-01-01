"""기준 캐릭터의 얼굴을 모든 컷에 똑같이 얹고, 작은 움직임을 준다.

기준 스틸에서 눈·볼·입을 '밝기 비율'로 떼어 두고, 컷마다 원래 얼굴을 지운 머리에 곱한다.
비율이라 그 컷의 조명이 그대로 남고, 눈 크기·간격·홍조는 어느 컷에서나 기준과 같다.
좌표는 모두 576x1024 기준. 크기는 머리 지름 D 에 대한 비율로 다룬다.
"""
from __future__ import annotations

import numpy as np
from PIL import Image
from scipy import ndimage as nd

# 기준 스틸(달 컷)에서 잰 자리: 이름 → (x, y, 떼어낼 반너비, 반높이)
REF_D = 201.0
REF_EYES = (220.7, 441.4)                       # 두 눈의 가운데
REF_GAP = 59.5 / REF_D                          # 두 눈 사이 / 머리 지름
PARTS = {"eye_l": (190.9, 441.2, 17, 21), "eye_r": (250.4, 441.7, 17, 21), "blush_l": (167.6, 466.0, 25, 23),
         "blush_r": (265.6, 465.0, 23, 22), "nose": (220.0, 458.0, 7, 8), "mouth": (219.5, 476.0, 16, 9)}


def load(path) -> np.ndarray:
    return np.asarray(Image.open(path).convert("RGB")).astype(np.float32)


def save(a, path):
    Image.fromarray(a.clip(0, 255).astype(np.uint8)).save(path)


def ellipse(shape, x, y, a, b, soft=0.25):
    yy, xx = np.mgrid[0:shape[0], 0:shape[1]]
    r = np.hypot((xx - x) / a, (yy - y) / b)
    k = ((1 + soft - r) / soft).clip(0, 1)
    return k * k * (3 - 2 * k)


def erase(img, spots):
    """spots [(x, y, 반너비, 반높이)] 를 주변 피부색으로 매끈하게 메운다."""
    hole = np.zeros(img.shape[:2], bool)
    for x, y, a, b in spots:
        hole |= ellipse(img.shape, x, y, a, b, 0.01) > 0.5
    return _fill(img, hole)


def _fill(img, hole):
    """구멍을 둘레 색에서 이어지게 메운다 (라플라스 보간, 거친 격자에서 고운 격자로)."""
    if not hole.any():
        return img.copy()
    ys, xs = np.where(hole)
    y0, y1, x0, x1 = max(ys.min() - 4, 0), ys.max() + 5, max(xs.min() - 4, 0), xs.max() + 5
    sub, h = img[y0:y1, x0:x1].copy(), hole[y0:y1, x0:x1]
    near = nd.distance_transform_edt(h, return_distances=False, return_indices=True)
    base = nd.gaussian_filter(sub, (1.5, 1.5, 0))
    sub[h] = base[near[0][h], near[1][h]]
    for step in (8, 4, 2, 1):
        for _ in range(60 * step if step > 1 else 150):
            avg = (np.roll(sub, step, 0) + np.roll(sub, -step, 0) + np.roll(sub, step, 1) + np.roll(sub, -step, 1)) / 4
            sub[h] = avg[h]
    out = img.copy()
    k = nd.gaussian_filter(h.astype(np.float32), 1.2)[..., None]
    out[y0:y1, x0:x1] = img[y0:y1, x0:x1] * (1 - k) + sub * k
    out[y0:y1, x0:x1][h] = sub[h]
    return out


class Face:
    """기준 스틸에서 떼어낸 얼굴."""

    def __init__(self, ref):
        img = load(ref)
        blank = erase(img, PARTS.values())
        ratio = (img / np.maximum(blank, 1)).clip(0, 1.25)
        self.part = {}
        weight = {n: ellipse(img.shape, *box, 0.35) for n, box in PARTS.items()}
        for n in ("blush_l", "blush_r"):                                    # 눈 옆 볼이 두 번 곱해지지 않게 자리를 나눈다
            weight[n] = weight[n] * (1 - weight["eye" + n[-2:]])
        for n, (x, y, a, b) in PARTS.items():
            w = weight[n][..., None]
            m = int(max(a, b) * 1.5) + 2
            cx, cy = int(round(x)), int(round(y))
            self.part[n] = (1 + w * (ratio - 1))[cy - m:cy + m + 1, cx - m:cx + m + 1], m + x - cx, m + y - cy
        for n in ("eye_l", "eye_r"):                                        # 눈은 검은 부분만: 옆에 묻은 볼 색이 눈 밑 붉은 자국이 된다
            q, px, py = self.part[n]
            q = q.mean(-1, keepdims=True).repeat(3, -1)
            lab, _ = nd.label(q[..., 0] < 0.62)
            m = nd.gaussian_filter(nd.binary_dilation(nd.binary_fill_holes(lab == lab[int(py), int(px)])).astype(np.float32), 0.6)[..., None]
            self.part[n] = (1 + m * (q - 1)).astype(np.float32), px, py
        q, px, py = self.part["blush_l"]                                    # 홍조는 기준 색 그대로, 테두리 없이 번지는 타원으로
        yy, xx = np.mgrid[0:q.shape[0], 0:q.shape[1]]
        near = np.hypot((xx - px) / 25, (yy - py) / 22)
        tone = np.median(q[near < 0.35], 0)
        soft = np.exp(-(near / 0.72) ** 2) * ((1.45 - near) / 0.35).clip(0, 1)
        q = (1 + soft[..., None] * (tone - 1)).astype(np.float32)
        self.part["blush_l"] = self.part["blush_r"] = (q, px, py)
        self.offset = {n: ((x - REF_EYES[0]) / REF_D, (y - REF_EYES[1]) / REF_D) for n, (x, y, *_) in PARTS.items()}

    def stamp(self, img, name, x, y, sx, sy, deg=0.0, power=1.0, flip=False):
        """부위 하나를 (x, y) 에 sx, sy 배로 곱한다. power 로 진하기를 조절한다."""
        p, px, py = self.part[name]
        r = int(max(p.shape[:2]) / 2 * max(sx, sy)) + 3
        x0, y0 = int(x) - r, int(y) - r
        yy, xx = np.mgrid[y0:y0 + 2 * r + 1, x0:x0 + 2 * r + 1].astype(np.float32)
        c, s = np.cos(np.deg2rad(deg)), np.sin(np.deg2rad(deg))
        u, v = xx - x, yy - y
        u, v = (u * c + v * s) / sx, (-u * s + v * c) / sy * (-1 if flip else 1)
        q = np.stack([nd.map_coordinates(p[..., k], [v + py, u + px], order=1, cval=1.0) for k in range(3)], -1)
        if min(sx, sy) < 0.75:                                              # 줄일 때 계단 현상 방지
            q = nd.gaussian_filter(q, (min(0.35 / sy, 0.9), 0.35 / sx, 0))
        h, w = img.shape[:2]
        a, b, c, d = max(y0, 0), min(y0 + 2 * r + 1, h), max(x0, 0), min(x0 + 2 * r + 1, w)
        if b <= a or d <= c:                                                # 화면 밖
            return
        img[a:b, c:d] *= q[a - y0:b - y0, c - x0:d - x0] ** power

    def draw(self, img, x, y, D, mood="smile", blush=1.0, squeeze=(1.0, 1.0), blink=0.0, deg=0.0):
        """두 눈의 가운데를 (x, y) 에 두고 얼굴 전체를 그린다. squeeze 는 고개를 돌려 좁아 보이는 쪽(왼, 오른)의 비율,
        blink 는 0(뜸)~1(감음), deg 는 고개 기울기.
        mood: smile(기준), flat(담담하게 다문 입), sad, none(입 없음)."""
        k = D / REF_D
        c, s = np.cos(np.deg2rad(deg)), np.sin(np.deg2rad(deg))
        for n, (ox, oy) in self.offset.items():
            side = squeeze[0] if ox < 0 else squeeze[1]
            if mood == "none" and n == "mouth":                             # 입은 부르는 쪽이 따로 그린다
                continue
            eye, sad = n[:3] == "eye", mood == "sad" and n == "mouth"
            ox, oy = ox * side, oy + (0.018 * blink if eye else 0)
            sx = k * (side if n[:3] in ("eye", "blu") else 1.0) * (1 + 0.15 * blink if eye else 1)
            sy = k * (max(1 - blink, 0.14) if eye else 0.8 if sad else 0.3 if mood == "flat" and n == "mouth" else 1.0)
            self.stamp(img, n, x + D * (ox * c - oy * s), y + D * (ox * s + oy * c), sx, sy, deg, blush if n[0] == "b" else 1.0, sad)
        return img


def sprite(ref, blank, bottom=694, box=(107, 322, 340), sky=(462, 474)):
    """기준 스틸에서 캐릭터만 오려낸 RGBA (얼굴 없는 상태). 하늘은 줄마다 색이 고르므로 하늘색과의 차이로 가른다."""
    a = nd.gaussian_filter(load(ref), (0.7, 0.7, 0))
    far = np.abs(a - np.median(a[:, sky[0]:sky[1]], 1)[:, None]).max(-1)
    yy, xx = np.mgrid[0:a.shape[0], 0:a.shape[1]]
    blue = (a[..., 2] - a[..., 0] > 40) & (a.mean(-1) < 125)                # 창가 쪽으로 밝아진 하늘
    m = (far > 26) & ~blue & (xx > box[0]) & (xx < box[1]) & (yy > box[2]) & (yy <= bottom)
    m = nd.binary_fill_holes(nd.binary_opening(nd.binary_closing(m, iterations=2), iterations=2))
    lab, n = nd.label(m)
    m = lab == 1 + np.argmax(nd.sum(m, lab, range(1, n + 1)))
    k = nd.gaussian_filter(nd.binary_erosion(m, iterations=2).astype(np.float32), 0.9)
    return np.dstack([load(blank), k * 255])


def paste(img, spr, x, y, k, light=(1, 1, 1), anchor=(213.0, 694.0)):
    """스프라이트의 발밑(anchor)을 (x, y) 에 k 배로 놓는다."""
    yy, xx = np.mgrid[0:img.shape[0], 0:img.shape[1]].astype(np.float32)
    at = [(yy - y) / k + anchor[1], (xx - x) / k + anchor[0]]
    pre = spr[..., :3] * spr[..., 3:] / 255
    if k < 0.9:
        pre, al = nd.gaussian_filter(pre, (0.35 / k, 0.35 / k, 0)), nd.gaussian_filter(spr[..., 3], 0.35 / k)
    else:
        al = spr[..., 3]
    q = np.stack([nd.map_coordinates(pre[..., i], at, order=1) for i in range(3)], -1)
    w = nd.map_coordinates(al, at, order=1)[..., None] / 255
    return img * (1 - w) + q * np.asarray(light, np.float32)


def face_at(x, y, k, anchor=(213.0, 694.0)):
    """paste 로 놓은 캐릭터의 얼굴 자리 (Face.draw 에 넘길 x, y, D)."""
    return dict(x=x + (REF_EYES[0] - anchor[0]) * k, y=y + (REF_EYES[1] - anchor[1]) * k, D=REF_D * k)


def _poly(c):
    c = c.reshape(-1, 3) / 255
    r, g, b = c[:, 0], c[:, 1], c[:, 2]
    return np.stack([np.ones_like(r), r, g, b, r * r, g * g, b * b, r * g, g * b, b * r], 1)


def color_map(src, dst, rounds=4):
    """src 의 색을 dst 의 색으로 바꾸는 2차식. 움직여서 어긋난 픽셀은 버리며 여러 번 맞춘다."""
    s, d = nd.gaussian_filter(src, (3, 3, 0))[::4, ::4].reshape(-1, 3), nd.gaussian_filter(dst, (3, 3, 0))[::4, ::4].reshape(-1, 3)
    A, keep = _poly(s), np.ones(len(s), bool)
    for _ in range(rounds):
        R = np.vstack([A[keep], np.eye(10) * 1.5])                          # 항등식 쪽으로 살짝 당겨 튀지 않게
        T = np.vstack([d[keep] / 255, np.eye(10)[:, 1:4] * 1.5])
        M = np.linalg.lstsq(R, T, rcond=None)[0]
        e = np.abs(A @ M - d / 255).max(1)
        keep = e < max(np.quantile(e, 0.8), 0.02)
    return M


def recolor(img, M):
    return (_poly(img) @ M).reshape(img.shape).clip(0, 1) * 255


def _tones(img):
    """움직여도 짝지을 수 있는 색: 눈(가장 어두움), 볼(분홍), 목도리(노랑)의 평균."""
    c = nd.gaussian_filter(img, (1.2, 1.2, 0))[::2, ::2].reshape(-1, 3)
    r, g, b = c.T
    lum = c.mean(1)
    out = {"eye": c[lum <= np.quantile(lum, 0.002)].mean(0)}
    pink = (lum > 95) & (r - g > 14) & (b - g > -12)
    if pink.sum() >= 25:
        k = (r - g)[pink]
        out["blush"] = c[pink][k >= np.quantile(k, 0.6)].mean(0)
    yarn = (r - b > 60) & (r > 85) & (g < 205)
    if yarn.sum() >= 60:
        k = lum[yarn]
        out["yarn_lit"], out["yarn_dark"] = (c[yarn][m].mean(0) for m in (k >= np.quantile(k, 0.6), k <= np.quantile(k, 0.3)))
    return out


def _body(img, head, near=None):
    """캐릭터(흰 몸·노란 목도리)가 있는 곳. 여기는 자리별 보정을 하지 않아 옛 얼굴이 비치지 않는다."""
    r, g, b = nd.gaussian_filter(img, (1.5, 1.5, 0)).transpose(2, 0, 1)
    skin = (np.minimum(np.minimum(r, g), b) > 105) & (np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b) < 60)
    yarn = (r - b > 60) & (r > 85) & (g < 205)
    m = nd.binary_opening(skin | yarn, iterations=3)
    if near is not None:
        m &= near
    else:                                                                   # 머리와 이어진 덩어리만 (달·창틀 제외)
        lab, _ = nd.label(m)
        m = lab == lab[int(head[1]), int(head[0])]
    return m, nd.gaussian_filter(nd.binary_dilation(nd.binary_fill_holes(m), iterations=6).astype(np.float32), 3)


def restore(frames, ref, head, settle=5):
    """Wan 영상은 몇 장 만에 색이 진해진다. 스틸(ref)의 부드러운 색으로 되돌린다. frames: (n, h, w, 3).
    head: 스틸에서 얼굴 부위가 없는 머리 위 한 점 (x, y). 캐릭터 덩어리를 찾는 데 쓴다."""
    v = frames.astype(np.float32)
    n = len(v)
    late = v[min(settle, n - 2):]
    still = np.exp(-(nd.gaussian_filter(late.std(0).max(-1), 2) / 5.0) ** 2)
    still = nd.gaussian_filter(nd.minimum_filter(still, 9), 4)              # 움직이지 않은 곳 = 1
    small = lambda a: nd.gaussian_filter(a, (3, 3, 0))[::4, ::4].reshape(-1, 3)
    d, w = small(ref) / 255, still[::4, ::4].ravel()
    aim = _tones(ref)
    maps = []
    for f in v:
        A = _poly(small(f))
        tone = _tones(f)
        pairs = [(tone[k], aim[k], 25.0 if k == "eye" else 9.0) for k in aim if k in tone]
        W = w.copy()
        for _ in range(4):
            q = np.sqrt(W)[:, None]
            R = np.vstack([A * q, np.eye(10) * 1.2] + [_poly(s) * k for s, _, k in pairs])
            T = np.vstack([d * q, np.eye(10)[:, 1:4] * 1.2] + [t[None] / 255 * k for _, t, k in pairs])
            M = np.linalg.lstsq(R, T, rcond=None)[0]
            e = np.abs(A @ M - d).max(1)
            W = w / (1 + (e / 0.03) ** 2)
        maps.append(M)
    maps = nd.gaussian_filter1d(np.stack(maps), 1.5, axis=0, mode="nearest")
    out = np.empty_like(v)
    m, body = _body(ref, head)
    near = nd.binary_dilation(m, iterations=22)
    for i, f in enumerate(v):
        g = recolor(f, maps[i])
        s = (still * (1 - np.maximum(body, _body(f, head, near)[1])).clip(0, 1))[..., None]
        fix = nd.gaussian_filter((ref - g) * s, (7, 7, 0)) / np.maximum(nd.gaussian_filter(s, (7, 7, 0)), 0.15)
        out[i] = (g + fix * s).clip(0, 255)                                 # 배경은 스틸의 빛 그대로
    return out


def outline(frames, head, start=None):
    """머리 테두리를 타원으로 맞춘다. 크기는 첫 장에서 한 번, 자리는 매 장. → [(가운데 x, y, 가로 반지름, 세로 반지름)].
    테두리에서 밖으로 갈수록 색이 크게 바뀌는 자리를 고른다. 아래쪽은 목도리라 옆과 위만 본다.
    start 에 스틸에서 맞춘 타원을 주면 크기는 그대로 두고 자리만 따라간다."""
    X, Y, D = head
    a = np.radians(np.linspace(-205, 25, 116))
    cos, sin, out = np.cos(a), np.sin(a), []

    def edge(blur, cx, cy, rx, ry):
        at = lambda k: np.stack([nd.map_coordinates(c, [cy + (ry + k) * sin, cx + (rx + k) * cos], order=1, mode="nearest") for c in blur])
        return np.minimum(np.abs(at(3) - at(-3)).max(0), 45).mean()

    def climb(blur, v, step, free):
        best = edge(blur, *v)
        while step >= 0.5:
            tries = [tuple(v[c] + d * step * (c == k) for c in range(4)) for k in free for d in (-1, 1)]
            top, w = max((edge(blur, *w), w) for w in tries)
            best, v, step = (top, w, step) if top > best else (best, v, step / 2)
        return v

    v = None if start is None else tuple(map(float, start))
    for f in frames:
        blur = [nd.gaussian_filter(f[..., c], 1.0) for c in range(3)]
        if v is None:                                                       # 첫 장: 여러 크기에서 시작해 가장 뚜렷한 테두리
            seeds = [climb(blur, (X, Y, D * r, D * r * q), 0.03 * D, range(4)) for r in (0.48, 0.52, 0.56) for q in (0.9, 1.0)]
            v = max(seeds, key=lambda w: edge(blur, *w))
        v = climb(blur, v, 0.02 * D, (0, 1))
        out.append(v)
    out = np.array(out)
    out[:, :2] = nd.gaussian_filter1d(out[:, :2], 0.8, axis=0, mode="nearest")
    return out


def _scarf(img, rim):
    """머리 아래쪽을 두른 노란 목도리 자리. 따뜻한 조명을 받은 볼은 파란 성분이 남아 있어 걸리지 않는다."""
    low = np.arange(img.shape[0])[:, None] > rim[1] + 0.5 * rim[3]
    return nd.binary_dilation(low & (nd.uniform_filter(img[..., 2] - 0.35 * img[..., 0], 5) < 0), iterations=3)


def _level(mask, wide):
    """목도리 윗선에서 폭 wide 보다 좁게 솟은 혹을 깎는다: 턱에 비친 노란 반사광은 목도리가 아니다."""
    cols = np.flatnonzero(mask.any(0))
    if not len(cols):
        return mask
    top = np.interp(np.arange(mask.shape[1]), cols, mask.argmax(0)[cols])
    return mask & (np.arange(mask.shape[0])[:, None] >= nd.grey_closing(top, int(wide), mode="nearest"))


def _marks(img, D, rim):
    """머리 안의 어두운 부위들 [(가운데 x, y, 너비, 높이, 넓이)], 그 자리, 옅은 자리, 머리 자리(bool)."""
    lum = nd.gaussian_filter(img.mean(-1), 0.7)
    skull = ellipse(img.shape, *rim[:2], rim[2] - 3, rim[3] - 3, 0.01) > 0.5
    skull &= ~_scarf(img, rim)
    skin = nd.gaussian_filter(nd.grey_closing(lum, size=(int(D * 0.24),) * 2), D * 0.02)
    dark = (lum < skin * 0.66) & skull
    black = (lum < skin * 0.42) & skull                                     # 눈 짝은 새까만 곳만: 옆 그늘이 붙으면 기울어 보인다
    lab, _ = nd.label(nd.binary_dilation(black))
    parts = []
    for k, box in enumerate(nd.find_objects(lab), 1):
        m = (lab[box] == k) & black[box]
        if m.sum() >= 5:
            ys, xs = np.where(m)
            parts.append((box[1].start + (xs.min() + xs.max()) / 2, box[0].start + (ys.min() + ys.max()) / 2,
                          np.ptp(xs) + 1, np.ptp(ys) + 1, m.sum()))
    faint = (lum < skin * 0.89) & nd.binary_erosion(skull, iterations=max(int(0.02 * D), 2))   # 막 생기는 눈썹·감은 눈꺼풀
    return parts, dark, faint, skull


def track(frames, head, rims=None):
    """프레임마다 두 눈을 찾는다. head = (머리 가운데 x, y, 지름), rims = outline() → (x, y, 기울기, 눈 사이/지름), 감김 0~1.
    뜬 눈은 크고 세로로 긴 두 점이라 눈썹·코·입과 헷갈리지 않는다. 그런 짝이 없는 장은 눈을 감은 것으로 보고 앞뒤를 잇는다."""
    D, full, rows = head[2], None, []
    for f, rim in zip(frames, outline(frames, head) if rims is None else rims):
        best = None
        for a in (parts := [q for q in _marks(f, D, rim)[0] if q[3] > 0.85 * q[2] and q[4] > (0.4 * full if full else 0.003 * D * D)]):
            for b in parts:
                gap, slope = (b[0] - a[0]) / D, abs(b[1] - a[1]) / D
                if 0.14 < gap < 0.42 and slope < 0.09:
                    score = np.sqrt(min(a[4], b[4])) / D - slope - 0.3 * abs(gap - REF_GAP)
                    if best is None or score > best[0]:
                        best = (score, a, b)
        if best is None:
            rows.append(None)
            continue
        _, a, b = best
        full = full or max(a[4], b[4])
        rows.append(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, np.degrees(np.arctan2(b[1] - a[1], b[0] - a[0])), (b[0] - a[0]) / D))
    ok = [i for i, r in enumerate(rows) if r]
    if len(ok) < len(rows) * 0.25:
        raise RuntimeError(f"눈을 찾지 못함: {len(ok)}/{len(rows)}장")
    n = np.arange(len(rows))
    t = np.stack([nd.gaussian_filter1d(np.interp(n, ok, [rows[k][c] for k in ok]), 1.0, mode="nearest") for c in range(4)], 1)
    shut = np.array([0.0 if r else 1.0 for r in rows])
    return t, np.maximum(shut, nd.gaussian_filter1d(shut, 0.6, mode="nearest"))


def wipe(frames, head, face, still=None):
    """Wan 이 그린 얼굴(눈썹·커진 눈 포함)을 지운다. → 얼굴 없는 프레임, 얼굴 자리 (x, y, 기울기, 눈 사이), 감김.
    still 을 주면 머리 안쪽을 그 스틸의 머리 표면으로 덮는다. 무늬 없는 공이라 돌아가도 표면은 같고, 얼룩과 일렁임이 없어진다."""
    X, Y, D = head
    h, w = frames.shape[1:3]
    y0, y1, x0, x1 = max(int(Y - 0.8 * D), 0), min(int(Y + 0.8 * D), h), max(int(X - 0.8 * D), 0), min(int(X + 0.8 * D), w)
    head, sub, out = (X - x0, Y - y0, D), frames[:, y0:y1, x0:x1], frames.copy()
    home = None if still is None else outline(still[None, y0:y1, x0:x1], head)[0]
    rims = outline(sub, head, home)
    t, shut = track(sub, head, rims)
    for i, (f, rim, (x, y, _, gap)) in enumerate(zip(sub, rims, t)):
        _, dark, faint, skull = _marks(f, D, rim)
        zone = ellipse(f.shape, x, y + 0.02 * D, (0.36 + 0.08 * shut[i]) * D, 0.3 * D, 0.01) > 0.5
        inner = ellipse(f.shape, *rim[:2], rim[2] * 0.86, rim[3] * 0.9, 0.01) > 0.5
        hole = nd.binary_dilation((dark | faint & inner) & zone, iterations=max(int(0.022 * D), 3))
        for n, side in zip(("blush_l", "blush_r"), _squeeze(x - head[0], gap)):
            ox, oy = face.offset[n]
            hole |= ellipse(f.shape, x + D * ox * side, y + D * oy, 0.15 * D, 0.125 * D, 0.01) > 0.5
        wide = (int(0.3 * D),) * 2                                          # 자리에서 벗어난 홍조와 눈꺼풀 하이라이트까지
        pink, lit = nd.gaussian_filter(f[..., 0] - f[..., 1], 1.5), nd.gaussian_filter(f.mean(-1), 1.0)
        cheeks = (ellipse(f.shape, x, y + 0.1 * D, 0.5 * D, 0.2 * D, 0.01) > 0.5) & inner
        spot = ((pink - nd.grey_opening(pink, wide) > 5) & cheeks) | ((lit > 1.05 * nd.grey_opening(lit, wide)) & zone & (shut[i] > 0.1))
        hole |= nd.binary_dilation(nd.binary_opening(spot, iterations=1), iterations=5)
        out[i, y0:y1, x0:x1] = _fill(f, hole & skull)
    if still is not None:
        ball = _ball(still[y0:y1, x0:x1], head, home)
        yy, xx = np.mgrid[0:ball.shape[0], 0:ball.shape[1]].astype(np.float32)
        for f, rim in zip(out[:, y0:y1, x0:x1], rims):
            m = ((0.97 - np.hypot((xx - rim[0]) / rim[2], (yy - rim[1]) / rim[3])) / 0.14).clip(0, 1)
            m = m * m * (3 - 2 * m) * (1 - nd.gaussian_filter(_level(_scarf(f, rim), 0.36 * D).astype(np.float32), 1.0))
            f += m[..., None] * (nd.shift(ball, (rim[1] - home[1], rim[0] - home[0], 0), order=1, mode="nearest") - f)
    # 많이 돌린 고개는 눈이 테두리에 걸린다: 가운데에서 0.22 D 안쪽으로 부드럽게 묶고, 돌아간 만큼 좁힌다
    dx = 0.26 * np.tanh((t[:, 0] - rims[:, 0]) / D / 0.26)
    t[:, 0], t[:, 3] = rims[:, 0] + dx * D, np.maximum(t[:, 3], REF_GAP * np.sqrt(1 - (dx / 0.5) ** 2))
    return out, t + [x0, y0, 0, 0], shut


def _ball(still, head, rim):
    """스틸의 머리 표면만 남긴다: 얼굴이 없는 이마·옆·턱의 명암에 매끈한 3차 곡면을 맞춰 얼굴 자리까지 잇는다."""
    D = head[2]
    (x, y, *_), = track(still[None], head, rim[None])[0]
    yy, xx = np.mgrid[0:still.shape[0], 0:still.shape[1]].astype(np.float32)
    u, v = (xx - rim[0]) / rim[2], (yy - rim[1]) / rim[3]
    face = ellipse(still.shape, x, y + 0.07 * D, 0.37 * D, 0.2 * D, 0.01) > 0.5
    use = (np.hypot(u, v) < 0.86) & ~face & ~_scarf(still, rim)
    terms = np.stack([u ** a * v ** b for a in range(4) for b in range(4 - a)], -1)
    fit = np.linalg.lstsq(terms[use], still[use], rcond=None)[0]
    lo, hi = np.percentile(still[use], (0.5, 99.5), axis=0)
    return (terms @ fit).clip(lo * 0.92, hi).astype(np.float32)


def _squeeze(dx, gap):
    """고개를 돌리면 돌아간 쪽 얼굴이 좁아 보인다. → (왼, 오른) 비율."""
    turn = min(gap / REF_GAP, 1.0)
    return (1.0, turn) if dx > 0 else (turn, 1.0)


def nestle(blank, eyes, D, seconds, sink=7, top=60, bottom=60, close=1.0):
    """정지 컷 한 장으로 이불 속에 파묻히며 눈을 감는 움직임을 만든다 (Wan 이 이불을 다른 물건으로 바꿔 그릴 때 쓴다).
    blank = 얼굴을 지운 스틸, eyes = 두 눈 가운데, top/bottom = 눈 위아래로 움직임이 사라지기까지의 거리, close = 눈을 감기 시작하는 초.
    → 프레임, 얼굴 자리, 감김 (30fps, wipe 와 같은 모양)"""
    n = np.arange(int(seconds * 30) + 1) / 30
    ease = lambda a, b: (lambda k: k * k * (3 - 2 * k))(((n - a) / (b - a)).clip(0, 1))
    dy = sink * ease(close - 0.1, close + 1.2) + 1.1 * np.sin(2 * np.pi * n / 2.6)          # 파묻힘 + 숨
    yy, xx = np.mgrid[0:blank.shape[0], 0:blank.shape[1]].astype(np.float32)
    x, y = eyes
    soft = lambda k: (lambda q: q * q * (3 - 2 * q))(k.clip(0, 1))
    w = soft((yy - (y - 0.55 * D - top)) / top) * soft((y + 0.12 * D + bottom - yy) / bottom)   # 머리는 통째로, 앞 이불에서 0 으로
    a, b = int(y - 0.55 * D - top), int(y + 0.12 * D + bottom) + 1
    coef = [nd.spline_filter(blank[..., c]) for c in range(3)]
    out = np.repeat(blank[None], len(n), 0)
    for f, d in zip(out, dy):
        for c in range(3):
            f[a:b, :, c] = nd.map_coordinates(coef[c], [(yy - d * w)[a:b], xx[a:b]], order=3, prefilter=False, mode="nearest")
    t = np.stack([np.full(len(n), x), y + dy, np.zeros(len(n)), np.full(len(n), REF_GAP)], 1)
    return out.clip(0, 255), t, ease(close, close + 0.35)


def unify(img, heads, face, blush=0.75, scarf=True):
    """새 정지 컷의 얼굴을 기준 얼굴로 바꾼다. → (얼굴 없는 그림, 얼굴 그린 그림, 맞춘 머리 [(x, y, 지름)]).
    heads = [(머리 x, y, 지름, 두 눈 가운데의 dx, dy(지름 비율))]. 눈을 찾지 않으므로 Wan 이 얼굴을 삐뚤게 그렸어도 된다."""
    blank, fitted = img.copy(), []
    yy, xx = np.mgrid[0:img.shape[0], 0:img.shape[1]].astype(np.float32)
    for X, Y, D, *_ in heads:
        rim = outline(blank[None], (X, Y, D))[0]
        u, v = (xx - rim[0]) / rim[2], (yy - rim[1]) / rim[3]
        q, yarn = np.hypot(u, v), _scarf(blank, rim) if scarf else np.zeros(img.shape[:2], bool)
        use = (q < 0.9) & (np.hypot(u / 0.8, (v - 0.14) / 0.52) >= 1) & ~yarn
        terms = np.stack([u ** a * v ** b for a in range(4) for b in range(4 - a)], -1)
        T, C = terms[use], blank[use]
        for _ in range(4):                                                  # 자리를 벗어난 눈·입 조각은 버리며 맞춘다
            fit = np.linalg.lstsq(T, C, rcond=None)[0]
            e = np.abs(T @ fit - C).max(1)
            T, C = T[k := e < max(3 * np.median(e), 6)], C[k]
        lo, hi = np.percentile(C, (0.5, 99.5), axis=0)
        m = ((0.97 - q) / 0.14).clip(0, 1)
        m = (m * m * (3 - 2 * m) * (1 - nd.gaussian_filter(yarn.astype(np.float32), 1.0)))[..., None]
        blank = blank * (1 - m) + (terms @ fit).clip(lo * 0.92, hi) * m
        fitted.append((float(rim[0]), float(rim[1]), float(2 * rim[2])))
    out = blank.copy().astype(np.float32)
    for (x, y, d), (*_, dx, dy) in zip(fitted, heads):
        face.draw(out, x + dx * d, y + dy * d, d, "smile", blush)
    return blank, out, fitted


def _keys(t, keys):
    """[(초, 값), ...] 사이를 부드럽게 잇는다."""
    ts, vs = zip(*keys)
    i = int(np.clip(np.searchsorted(ts, t) - 1, 0, max(len(ts) - 2, 0)))
    if len(ts) < 2 or t <= ts[0]:
        return vs[0]
    k = min((t - ts[i]) / (ts[i + 1] - ts[i]), 1.0)
    return vs[i] + (vs[i + 1] - vs[i]) * k * k * (3 - 2 * k)


def _hold(v, a, b, c, d):
    """a 에서 0, b~c 에서 1, d 에서 다시 0."""
    k = np.minimum((v - a) / (b - a), (d - v) / (d - c)).clip(0, 1)
    return k * k * (3 - 2 * k)


def nudge(img, moves, t, z=1.0):
    """그림의 한 부분만 밀어 움직인다. moves = [{"x": [a,b,c,d], "y": [a,b,c,d], "dx": [(초, 칸)], "dy": [(초, 칸)]}]: 상자 밖(발, 문)은 꼼짝하지 않는다.
    (그림, 자리 (x, y) 가 얼마나 밀렸는지 알려 주는 함수) 를 돌려준다. 칸 단위는 스틸 기준, z = 그림/스틸 배율."""
    now = [(m["x"], m["y"], _keys(t, m.get("dx", [(0, 0)])) * z, _keys(t, m.get("dy", [(0, 0)])) * z) for m in moves]
    if not any(abs(dx) + abs(dy) > 0.02 for _, _, dx, dy in now):
        return img, lambda x, y: (0.0, 0.0)

    def push(x, y):
        w = [_hold(x / z, *bx) * _hold(y / z, *by) for bx, by, _, _ in now]
        return sum(k * m[2] for k, m in zip(w, now)), sum(k * m[3] for k, m in zip(w, now))
    x0, x1 = (int(f(f(m["x"]) for m in moves) * z) for f in (min, max))
    y0, y1 = (int(f(f(m["y"]) for m in moves) * z) for f in (min, max))
    x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1 + 1, img.shape[1]), min(y1 + 1, img.shape[0])
    Y, X = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    dx, dy = push(X, Y)
    out = img.copy()
    for c in range(3):
        out[y0:y1, x0:x1, c] = nd.map_coordinates(img[..., c], (Y - dy, X - dx), order=1, mode="nearest")
    return out, push


def clip(src, still, head, out, seconds, face, mood="smile", blush=0.7, skip=3, until=None, pingpong=False, down=0,
         blinks=(), cover=(), moves=(), glance=()):
    """Wan mp4 → 스틸 색으로 → 얼굴을 지우고 필요한 길이의 30fps 로 → 매 장 기준 얼굴을 그려 jpg 로 저장 (reels/film.py 가 읽는다).
    head = 스틸에서 머리의 (가운데 x, y, 지름). skip/until 은 버릴 앞 장 수와 쓸 마지막 장.
    blinks = 눈을 깜빡일 시각(초), cover = 메울 자리 [(x, y, 반너비, 반높이)]: Wan 이 멋대로 그린 상표 같은 것.
    moves = Wan 움직임이 작을 때 더하는 몸짓(nudge), glance = [(초, 얼굴을 옆으로 돌리는 양)]: 머리 지름의 비율, 왼쪽이 음수."""
    import subprocess
    import tempfile
    from pathlib import Path
    ref, face, D = load(still), Face(face), head[2]
    h, w = ref.shape[:2]
    if src:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(src), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
        v = restore(np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3), ref, (head[0], head[1] - 0.3 * D))[skip:until]
        v, t, shut = wipe(v, head, face, ref)
    else:                                                                   # Wan 움직임 없이: still 은 얼굴을 지운 스틸, head 는 (두 눈 가운데, 지름)
        v, t, shut = nestle(ref, head[:2], D, seconds)
    if cover:
        v = np.stack([erase(f, cover) for f in v])
    if pingpong:                                                            # 앞으로 갔다가 되돌아오면 같은 컷으로 두 배를 쓴다
        v, t, shut = (np.concatenate([a, a[-2:0:-1]]) for a in (v, t, shut))
    if down:                                                                # 말풍선 자리를 위해 화면을 조금 내린다
        top = nd.gaussian_filter1d(v[:, :6].mean(1, keepdims=True), 25, axis=2, mode="nearest")   # 세로줄이 생기지 않게 번진 색으로
        fade = np.linspace(1, 0, 24)[None, :, None, None]
        v = np.concatenate([np.repeat(top, down, 1), top * fade + v[:, :24] * (1 - fade), v[:, 24:-down]], 1)
        t = t + [0, down, 0, 0]
    out, need, rate, z = Path(out), int(float(seconds) * 30) + 1, (len(v) - 1) / float(seconds), 1080 / w
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.jpg"):
        f.unlink()
    vf = ("minterpolate=fps=30:mi_mode=mci:mc_mode=aobmc:vsbmc=1:scd=none,tpad=stop_mode=clone:stop=30,"
          "scale=1080:1920:flags=lanczos,unsharp=5:5:0.45:5:5:0")
    with tempfile.NamedTemporaryFile(suffix=".rgb") as tmp:
        v.round().astype(np.uint8).tofile(tmp.name)
        p = subprocess.Popen(["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", f"{rate:.5f}", "-i", tmp.name,
                              "-vf", vf, "-frames:v", str(need), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
        for i in range(need):
            img = np.frombuffer(p.stdout.read(1080 * 1920 * 3), np.uint8).reshape(1920, 1080, 3).astype(np.float32)
            k = min(i / 30 * rate, len(t) - 1)
            x, y, deg, gap = (np.interp(k, np.arange(len(t)), t[:, c]) for c in range(4))
            eye = max([np.interp(k, np.arange(len(t)), shut)] + [max(0.0, 1 - abs(i / 30 - q) / 0.1) for q in blinks])
            x, y, turn = x * z, y * z, 0.0
            if moves:
                img, push = nudge(img, moves, i / 30, z)
                dx, dy = push(x, y)
                x, y = x + float(dx), y + float(dy)
            if glance:
                turn = _keys(i / 30, glance)
                gap = gap * (1 - 0.9 * abs(turn))
            face.draw(img, x + turn * D * z, y, D * z, mood, blush, _squeeze(x / z + turn * D - head[0], gap), eye, deg)
            Image.fromarray(img.clip(0, 255).astype(np.uint8)).save(out / f"{i + 1:04d}.jpg", quality=95)
        p.stdout.close()
        p.wait()
    print(f"{out.name}: {len(v)}장 → {need}장, {rate:.1f}장/초")


if __name__ == "__main__":
    import json
    import sys
    # puppet.py clip jobs.json [번호] : [{"src","still","head":[x,y,지름],"out","seconds","face":기준 스틸, ...}]
    jobs = json.load(open(sys.argv[2]))
    for j in jobs if len(sys.argv) < 4 else [jobs[int(sys.argv[3])]]:
        clip(**j)
