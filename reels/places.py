"""AI 영상 장면 '장소마다 다른 나': 친구 앞 / 집을 좌우로 대비하고, 세 장소를 지나 한 문장으로 끝난다.

plan["places"] 가 있을 때 build.py 가 부른다. 캐릭터와 방은 Wan 컷(film 과 같은 폴더 규칙), 글자는 전부 여기서 얹는다.
  hook(좌우 두 칸) → friends[1] → work[2] → home[3] → fake·sides(세 칸) → same(큰 문장 → 댓글 질문)
컷 id: friends, desk, home, end. 컷은 앞뒤로 왕복 재생하므로 짧아도 끊기지 않는다.
"""
from __future__ import annotations

import math
from pathlib import Path

import cairo

from . import carry, film, vanish
from .carry import CX, FPS, GOLD, H, INK, SAFE_R, W, WHITE, bubble, clamp, fill, lerp, pop, ramp, rich, rrect, text, width

NIGHT, FADE, PUSH = film.NIGHT, film.FADE, film.PUSH
PALE = (0.70, 0.78, 1.0)                        # 친구들 말풍선 테두리
TWO = ((24, 440, 532, 1296), (548, 440, 1056, 1296))                     # 훅: 좌우 두 칸
THREE = ((24, 580, 348, 1230), (378, 580, 702, 1230), (732, 580, 1056, 1230))
HOLD, ASK = 2.0, 3.4                            # 마지막 문장이 다 뜬 뒤 머무는 최소 시간, 댓글 질문이 떠 있는 시간(초)


class Scene(carry.Scene):
    ACTS = ["hook", "friends", "work", "home", "fake", "sides", "same"]
    KEY = "places"

    def setup(self):
        T = self.T
        self.dir = Path(self.cfg["dir"])
        self.turn = self.word("hook", "집에만", 1.9)                       # 왼쪽(시끄러움) → 오른쪽(조용함)
        self.hush = self.word("hook", "말이", self.turn + 0.9)
        self.second = self.word("same", "배터리만", T["same"] + 1.5)
        self.ask = self.total - ASK
        first = self.chunks[0]                                             # 자막은 첫 프레임부터
        first[0] = carry.Word(first[0].text, 0.0, first[0].end)
        self.shots = [("two", 0.0, T["friends"]), ("friends", T["friends"], T["work"]), ("desk", T["work"], T["home"]),
                      ("home", T["home"], T["fake"]), ("three", T["fake"], T["same"]), ("end", T["same"], self.total)]
        self.count = {s: len(list((self.dir / s).glob("*.jpg"))) for s in ("friends", "desk", "home", "end")}

    # ── 컷 ──────────────────────────────────────
    def shot(self, t):
        return next((s for s in reversed(self.shots) if t >= s[1]), self.shots[0])

    def picture(self, sid, u):
        """컷 sid 의 u 초 장면. 끝까지 가면 되돌아온다."""
        n = self.count[sid]
        if not n:
            return film._surface(str(self.dir / f"{sid}.png"))[0]
        i = int(max(u, 0) * FPS) % max(2 * n - 2, 1)
        return film._surface(str(self.dir / sid / f"{min(i, 2 * n - 2 - i) + 1:04d}.jpg"))[0]

    def zoom(self, shot, t):
        return 1.0 + PUSH * clamp((t - shot[1]) / max(shot[2] - shot[1], 0.1))

    def crop(self, sid, box, k):
        """칸 안에 놓을 그림의 왼쪽 위 (화면 좌표). 머리가 칸의 가운데보다 조금 아래에 오게 하고, 그림 밖은 보이지 않게 묶는다."""
        x, y, _ = self.cfg["heads"][sid]
        x0, y0, x1, y1 = box
        ox, oy = (x0 + x1) / 2 - x * k, lerp(y0, y1, 0.52) - y * k
        return clamp(ox, x1 - W * k, x0), clamp(oy, y1 - H * k, y0)

    def head(self, sid, box=None, k=1.0):
        x, y, r = self.cfg["heads"][sid]
        ox, oy = self.crop(sid, box, k) if box else (0, 0)
        return ox + x * k, oy + y * k, r * k

    def card(self, c, sid, u, box, k, light=1.0, edge=0.0, scale=1.0):
        x0, y0, x1, y1 = box
        ox, oy = self.crop(sid, box, k)
        c.save()
        c.translate((x0 + x1) / 2, (y0 + y1) / 2)
        c.scale(max(scale, 0.01), max(scale, 0.01))
        c.translate(-(x0 + x1) / 2, -(y0 + y1) / 2)
        rrect(c, x0, y0, x1 - x0, y1 - y0, 34)
        c.save()
        c.clip()
        c.translate(ox, oy)
        c.scale(k, k)
        c.set_source_surface(self.picture(sid, u), 0, 0)
        c.get_source().set_filter(cairo.FILTER_GOOD)
        c.paint()
        c.set_source_rgba(*NIGHT, 0.62 * (1 - light))
        c.paint()
        c.restore()
        rrect(c, x0, y0, x1 - x0, y1 - y0, 34)
        c.set_line_width(5)
        c.set_source_rgba(*carry.mix((0.30, 0.33, 0.52), GOLD, edge), 1)
        c.stroke()
        c.restore()

    def backdrop(self, c):
        g = cairo.LinearGradient(0, 0, 0, H)
        for o, col in ((0, (0.035, 0.042, 0.10)), (0.5, (0.075, 0.085, 0.18)), (1, (0.03, 0.035, 0.08))):
            g.add_color_stop_rgb(o, *col)
        c.set_source(g)
        c.paint()

    def paint(self, c, shot, t):
        sid, a, b = shot
        if sid == "two":
            self.backdrop(c)
            q = self.quiet(t)
            self.card(c, "friends", t, TWO[0], 0.80, 1 - q, 1 - q)
            self.card(c, "home", t, TWO[1], 0.80, 0.35 + 0.65 * q, q)
        elif sid == "three":
            self.backdrop(c)
            for i, name in enumerate(("friends", "desk", "home")):
                s, on = self.panel(i, t)
                if s > 0.02:
                    self.card(c, name, t, THREE[i], 0.60, 0.45 + 0.55 * on, on, s)
        else:
            z = self.zoom(shot, t)
            c.save()
            c.translate(CX, 900)
            c.scale(z, z)
            c.translate(-CX, -900)
            c.set_source_surface(self.picture(sid, t if sid == "friends" else t - a), 0, 0)
            c.get_source().set_filter(cairo.FILTER_BILINEAR)
            c.paint()
            c.restore()
            for y0, y1, al in ((0, 640, 0.66), (H, 1210, 0.80)):             # 제목·자막이 또렷하게 위아래를 어둡게
                g = cairo.LinearGradient(0, y0, 0, y1)
                for o, m in ((0, 1.0), (0.55, 0.72), (1, 0)):
                    g.add_color_stop_rgba(o, *NIGHT, al * m)
                c.set_source(g)
                c.rectangle(0, min(y0, y1), W, abs(y1 - y0))
                c.fill()

    # ── 상태 ─────────────────────────────────────
    def dark(self, t):
        """컷이 바뀌는 순간 1, 그 앞뒤로 짧게 0 까지."""
        return max([ramp(t, b - 0.4 * FADE, b) if t < b else 1 - ramp(t, b, b + 0.6 * FADE)
                    for _, b, _ in self.shots[1:] if b - FADE < t < b + FADE], default=0.0)

    def quiet(self, t):
        return ramp(t, self.turn - 0.1, self.turn + 0.35)

    def panel(self, i, t):
        """세 칸: (커진 정도, 켜진 정도). 하나씩 뜨고, 말에 맞춰 차례로 켜졌다가 마지막엔 모두 켜진다."""
        T = self.T
        marks = [self.word("sides", w, T["sides"] + d) for w, d in (("사람마다", 0.0), ("꺼내는", 0.6), ("면이", 1.1))]
        s = 0.94 + 0.06 * min(pop(t, T["fake"] + 0.10 * i, 0.3, 1.0), 1.0)
        return s, max(ramp(t, marks[i], marks[i] + 0.2), 0.55 * (1 - ramp(t, T["sides"] - 0.2, T["sides"])))

    def battery(self, t):
        T = self.T
        pts = [(T["friends"], .95), (T["work"] - 0.1, .78), (T["work"], .46), (T["home"] - 0.1, .34), (T["home"], .08),
               (T["home"] + 1.2, .08), (T["fake"], .22), (T["same"], .30), (self.total, .85)]
        for (t0, a), (t1, b) in zip(pts, pts[1:]):
            if t < t1:
                return lerp(a, b, clamp((t - t0) / (t1 - t0)))
        return pts[-1][1]

    def talk(self, t):
        """지금 떠 있는 말풍선 [(글, (x0,y0,x1,y1), 꼬리 끝|None, 크기, 테두리, 글자 크기)]."""
        sid, a, b = self.shot(t)
        out = []

        def put(s, cx, y, size, col, t0, t1=1e9, tip=None):
            if t0 <= t < t1:
                w, h = width(s, size) + size * 1.35, size * 1.75
                x0 = clamp(cx - w / 2, 30, 1050 - w if sid == "two" else SAFE_R + 60 - w)
                k = pop(t, t0, 0.26, 1.3) if t0 >= 0 else 1.0
                out.append((s, (x0, y, x0 + w, y + h), tip, k * (1 - ramp(t, t1 - 0.12, t1)), col, size))
        if sid == "two":
            hx, hy, r = self.head("friends", TWO[0], 0.80)
            for i, (s, cx, y, size, hero) in enumerate(self.cfg["loud_small"]):
                put(s, cx, y, size, GOLD if hero else PALE, -1 if i < 2 else 0.12 + 0.36 * (i - 2),
                    tip=(hx + 6, hy - r - 10) if i == 0 else None)
            hx, hy, r = self.head("home", TWO[1], 0.80)
            put("…", hx + 40, hy - r - 128, 44, GOLD, self.hush, tip=(hx + 10, hy - r - 12))
        elif sid == "friends":
            hx, hy, r = self.head("friends")
            for i, (s, cx, y, size, who) in enumerate(self.cfg["loud"]):
                tip = None
                if who:
                    px, py, pr = self.cfg["pals"][who] if who != "hero" else (hx, hy, r)
                    tip = (px, py - pr - 14)
                put(s, cx, y, size, GOLD if who == "hero" else PALE, a + 0.05 + 0.26 * i, tip=tip)
        elif sid == "desk":
            hx, hy, r = self.head("desk")
            step = (b - a - 0.25) / 3
            for i, (s, size) in enumerate(zip(self.cfg["brief"], (52, 42, 32))):   # 말풍선이 점점 작아진다
                put(s, hx + 60, hy - r - 40 - size * 1.75, size, GOLD, a + 0.15 + i * step,
                    a + 0.15 + (i + 1) * step if i < 2 else 1e9, tip=(hx + 14, hy - r - 12))
        return out

    def cta(self):
        w = max(width(self.cfg["cta"][0], 54), width(self.cfg["cta"][1], 72)) + 76
        return CX - w / 2, 486, CX + w / 2, 706

    # ── 그리기 ────────────────────────────────────
    def draw(self, c, t):
        cur = self.shot(t)
        self.paint(c, cur, t)
        if (k := self.dark(t)) > 0:                                        # 가장 어두운 순간에 그림과 글자가 함께 바뀐다
            c.set_source_rgba(*NIGHT, 0.94 * k)
            c.paint()
        sid = cur[0]
        for s, box, tip, sc, col, size in self.talk(t):
            self.say(c, s, box, tip, sc, col, size)
        n = {"friends": 1, "desk": 2, "home": 3}.get(sid)
        if n:                                                              # 숫자는 장면과 동시에
            s = max(pop(t, cur[1], 0.3), 0.01)
            c.save()
            c.translate(112, 505)
            c.scale(s, s)
            text(c, str(n), 0, 56, 150, GOLD, lit=True)
            c.restore()
            plug = ramp(t, self.T["home"] + 1.2, self.T["home"] + 1.5) if n == 3 else 0.0
            vanish.draw_battery(c, 182, 486, s, self.battery(t), t, plug)
        if sid == "three":
            for j, (x0, y0, x1, _) in enumerate(THREE):
                on = self.panel(j, t)[1]
                text(c, str(j + 1), x0 + 58, y0 - 22, 96, GOLD, alpha=0.5 + 0.5 * on, lit=on > 0.5)
                vanish.draw_battery(c, x0 + 122, y0 - 84, 1.0, (0.92, 0.45, 0.14)[j], t, 1.0 if j == 2 else 0.0)
        if sid == "end":
            self.draw_end(c, t)

        s = max(pop(t, -0.4, 0.35), 0.01) if t < 0.2 else 1.0              # 고정 제목 (첫 프레임부터 다 떠 있다)
        c.save()
        c.translate(CX, 330)
        c.scale(s, s)
        for line, y, size in zip(self.cfg["title"], (-34, 60), (62, 80)):
            rich(c, line, 0, y, size)
        c.restore()
        if t < self.T["same"] - 0.05:                                      # 마지막 문장은 큰 자막이 대신한다
            film.plated_sub(c, self, t)

    def say(self, c, s, box, tip, sc, col, size):
        x0, y0, x1, y1 = box
        if col is GOLD and tip:
            bubble(c, x0, y0, x1, y1, tip, clamp(tip[0], x0 + 46, x1 - 46), sc)
        else:
            c.save()
            c.translate((x0 + x1) / 2, y1)
            c.scale(max(sc, 0.01), max(sc, 0.01))
            c.translate(-(x0 + x1) / 2, -y1)
            if tip:
                b = clamp(tip[0], x0 + 46, x1 - 46)
                c.move_to(b - 16, y1 - 4)
                c.line_to(*tip)
                c.line_to(b + 16, y1 - 4)
                c.close_path()
                fill(c, col)
            rrect(c, x0, y0, x1 - x0, y1 - y0, 30)
            c.set_source_rgb(*INK)
            c.fill_preserve()
            c.set_line_width(4)
            c.set_source_rgb(*col)
            c.stroke()
        text(c, s, (x0 + x1) / 2, (y0 + y1) / 2 + size * 0.36, size, WHITE)
        c.restore()

    def draw_end(self, c, t):
        T, out = self.T, 1 - ramp(t, self.ask - 0.25, self.ask)
        if out > 0:
            for line, y, size, t0 in zip(self.cfg["final"], (560, 668), (92, 76), (T["same"], self.second)):
                a = ramp(t, t0 - 0.05, t0 + 0.2) * out
                if a > 0:
                    rich(c, line, CX, y + 14 * (1 - ramp(t, t0 - 0.05, t0 + 0.25)), size, a)
        if t >= self.ask:
            x0, y0, x1, y1 = self.cta()
            hx = self.head("end")[0]
            bubble(c, x0, y0, x1, y1, (hx + 2, y1 + 64), clamp(hx + 24, x0 + 60, x1 - 60), pop(t, self.ask, 0.34, 1.2))
            text(c, self.cfg["cta"][0], CX, y0 + 86, 54)
            text(c, self.cfg["cta"][1], CX, y0 + 176, 72, GOLD, lit=True)
            c.restore()

    # ── 검사 ─────────────────────────────────────
    def key_times(self):
        T = self.T
        return [("첫 프레임", 0.0), ("훅: 시끄러움", self.turn - 0.15), ("훅: 집에선 조용", self.beats["hook"].end - 0.1),
                ("[1] 시작", T["friends"] + 0.35), ("[1] 말풍선 가득", T["work"] - 0.1), ("[2] 첫마디", T["work"] + 0.6),
                ("[2] 말이 줄어듦", T["home"] - 0.15), ("[3] 창가", T["fake"] - 0.5), ("세 칸", T["sides"] - 0.3),
                ("세 칸 모두 켜짐", T["same"] - 0.2), ("큰 문장", self.ask - 0.5), ("댓글 질문", self.total - 0.4)]

    def layout(self, t):
        """겹치면 안 되는 사각형들. 말풍선은 다 커졌을 때의 크기로 본다."""
        sid = self.shot(t)[0]
        r = {"제목": (96, 240, 828, 404)}
        if sid in ("friends", "desk", "home"):
            r["숫자"], r["배터리"] = (70, 446, 156, 566), (182, 486, 288, 534)
        if sid == "three":
            for j, (x0, y0, _, _) in enumerate(THREE):
                r[f"숫자{j + 1}"], r[f"배터리{j + 1}"] = (x0 + 24, y0 - 96, x0 + 92, y0 - 12), (x0 + 122, y0 - 84, x0 + 228, y0 - 36)
        for i, q in enumerate(self.talk(t)):
            r[f"말풍선{i + 1}"] = q[1]
        if sid == "end":
            r["질문" if t >= self.ask else "큰 문장"] = self.cta() if t >= self.ask else (CX - 384, 470, CX + 384, 696)
        if any(ch[0].start - 0.04 <= t < ch[-1].end + 0.22 for ch in self.chunks) and t < self.T["same"] - 0.05:
            r["자막"] = (CX - 385, 1330, CX + 385, 1422)
        return r

    def heads(self, t):
        shot = self.shot(t)
        sid, z = shot[0], self.zoom(shot, t)
        if sid == "two":
            return {"왼쪽 머리": self.head("friends", TWO[0], 0.80), "오른쪽 머리": self.head("home", TWO[1], 0.80)}
        if sid == "three":
            return {f"머리{j + 1}": self.head(n, THREE[j], 0.60) for j, n in enumerate(("friends", "desk", "home"))}
        hs = {"머리": self.head(sid)}
        if sid == "friends":
            hs |= {f"친구 {n}": tuple(q) for n, q in self.cfg["pals"].items()}
        return {n: (CX + (x - CX) * z, 900 + (y - 900) * z, r * z) for n, (x, y, r) in hs.items()}

    def audit(self, fps=60):
        bad = []
        for i in range(int(self.total * fps)):
            t = i / fps
            r = self.layout(t)
            names = list(r)
            for j, a in enumerate(names):
                A = r[a]
                if A[0] < 24 or A[2] > (1056 if self.shot(t)[0] in ("two", "three") else SAFE_R + 62):
                    bad.append(f"{t:.2f}s {a} 가로 안전 영역 벗어남 {A[0]:.0f}~{A[2]:.0f}")
                for b in names[j + 1:]:
                    B = r[b]
                    ov = min(min(A[2], B[2]) - max(A[0], B[0]), min(A[3], B[3]) - max(A[1], B[1]))
                    if ov > 1.5:
                        bad.append(f"{t:.2f}s {a}-{b} 겹침 {ov:.0f}px")
            for n, (x, y, q) in self.heads(t).items():
                for m, (x0, y0, x1, y1) in r.items():
                    d = q - math.hypot(max(x0 - x, x - x1, 0), max(y0 - y, y - y1, 0))
                    if d > 1:
                        bad.append(f"{t:.2f}s {m}-{n} 겹침 {d:.0f}px")
        if (hold := self.ask - 0.25 - self.second) < HOLD:
            bad.append(f"마지막 문장이 {hold:.1f}초만 떠 있음 (최소 {HOLD}초): tail 을 늘리세요")
        for sid, n in self.count.items():
            if not n and not (self.dir / f"{sid}.png").exists():
                bad.append(f"컷 없음: {sid}")
        return bad
