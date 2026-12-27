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
    """spots [(x, y, 반너비, 반높이)] 를 주변 피부색으로 매끈하게 메운다 (라플라스 보간)."""
    hole = np.zeros(img.shape[:2], bool)
    for x, y, a, b in spots:
        hole |= ellipse(img.shape, x, y, a, b, 0.01) > 0.5
    ys, xs = np.where(hole)
    y0, y1, x0, x1 = ys.min() - 3, ys.max() + 4, xs.min() - 3, xs.max() + 4
    sub, h = img[y0:y1, x0:x1].copy(), hole[y0:y1, x0:x1]
    near = nd.distance_transform_edt(h, return_distances=False, return_indices=True)
    base = nd.gaussian_filter(sub, (1.5, 1.5, 0))
    sub[h] = base[near[0][h], near[1][h]]
    for _ in range(1500):
        avg = (np.roll(sub, 1, 0) + np.roll(sub, -1, 0) + np.roll(sub, 1, 1) + np.roll(sub, -1, 1)) / 4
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
        q, px, py = self.part["blush_l"]                                    # 홍조는 테두리 없이 번지게, 양쪽 같은 진하기로
        q = nd.gaussian_filter(q, (3.0, 3.0, 0), mode="nearest")
        self.part["blush_l"], self.part["blush_r"] = (q, px, py), (q[:, ::-1], q.shape[1] - 1 - px, py)
        self.offset = {n: ((x - REF_EYES[0]) / REF_D, (y - REF_EYES[1]) / REF_D) for n, (x, y, *_) in PARTS.items()}

    def stamp(self, img, name, x, y, sx, sy, power=1.0, flip=False):
        """부위 하나를 (x, y) 에 sx, sy 배로 곱한다. power 로 진하기를 조절한다."""
        p, px, py = self.part[name]
        r = int(max(p.shape[:2]) / 2 * max(sx, sy)) + 3
        x0, y0 = int(x) - r, int(y) - r
        yy, xx = np.mgrid[y0:y0 + 2 * r + 1, x0:x0 + 2 * r + 1].astype(np.float32)
        u, v = (xx - x) / sx, (yy - y) / sy * (-1 if flip else 1)
        q = np.stack([nd.map_coordinates(p[..., k], [v + py, u + px], order=1, cval=1.0) for k in range(3)], -1)
        if min(sx, sy) < 0.75:                                              # 줄일 때 계단 현상 방지
            q = nd.gaussian_filter(q, (0.35 / sy, 0.35 / sx, 0))
        h, w = img.shape[:2]
        a, b, c, d = max(y0, 0), min(y0 + 2 * r + 1, h), max(x0, 0), min(x0 + 2 * r + 1, w)
        img[a:b, c:d] *= q[a - y0:b - y0, c - x0:d - x0] ** power

    def draw(self, img, x, y, D, mood="smile", blush=1.0, squeeze=(1.0, 1.0)):
        """두 눈의 가운데를 (x, y) 에 두고 얼굴 전체를 그린다. squeeze 는 고개를 돌려 좁아 보이는 쪽(왼, 오른)의 비율."""
        k = D / REF_D
        for n, (ox, oy) in self.offset.items():
            side = squeeze[0] if ox < 0 else squeeze[1]
            sad = mood == "sad" and n == "mouth"
            wide = side if n[:3] in ("eye", "blu") else 1.0
            self.stamp(img, n, x + D * ox * side, y + D * oy, k * wide, k * (0.8 if sad else 1.0), blush if n[0] == "b" else 1.0, sad)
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


def clip(src, still, head, out, seconds, skip=3, pingpong=False, down=0):
    """Wan mp4 → 스틸 색으로 되돌리고 → 필요한 길이로 천천히 늘려 30fps jpg 로 저장 (reels/film.py 가 읽는다)."""
    import subprocess
    from pathlib import Path
    ref = load(still)
    h, w = ref.shape[:2]
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(src), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    v = restore(np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3), ref, head)[skip:]
    if pingpong:                                                            # 앞으로 갔다가 되돌아오면 같은 컷으로 두 배를 쓴다
        v = np.concatenate([v, v[-2:0:-1]])
    if down:                                                                # 말풍선 자리를 위해 화면을 조금 내린다
        v = np.concatenate([np.repeat(v[:, :1], down, 1), v[:, :-down]], 1)
    out, need = Path(out), int(float(seconds) * 30) + 1
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.jpg"):
        f.unlink()
    rate = (len(v) - 1) / float(seconds)
    vf = ("minterpolate=fps=30:mi_mode=mci:mc_mode=aobmc:vsbmc=1:scd=none,tpad=stop_mode=clone:stop=15,"
          "scale=1080:1920:flags=lanczos,unsharp=5:5:0.45:5:5:0")
    p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", f"{rate:.5f}", "-i", "-",
                          "-vf", vf, "-frames:v", str(need), "-q:v", "2", f"{out}/%04d.jpg"], stdin=subprocess.PIPE)
    p.communicate(v.round().astype(np.uint8).tobytes())
    if p.returncode:
        raise RuntimeError(f"컷 변환 실패: {src}")
    print(f"{out.name}: {len(v)}장 → {len(list(out.glob('*.jpg')))}장, {rate:.1f}장/초")


if __name__ == "__main__":
    import json
    import sys
    # puppet.py clip jobs.json : [{"src","still","head":[x,y],"out","seconds","skip","pingpong","down"}]
    for j in json.load(open(sys.argv[2])):
        clip(**j)
