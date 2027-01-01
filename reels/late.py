"""AI 영상 장면 '뒤늦게 말이 떠오르는 사람': 웃고 떠드는 친구들 / 굳은 채 빈 말풍선(훅) → 1 혼자 남은 밤, 차오르는 말 → 2 얼어붙는 가슴과 말 → 3 머리 위에서 다시 도는 그 장면 → 큰 문장, 빛이 되는 말 → 댓글 질문.

plan["late"] 가 있을 때 build.py 가 부른다. 컷 폴더 규칙, 훅 자막, 큰 문장, 질문, 검사는 reply 와 같고 캐릭터 컷은 tools/wan/late_shots.py 가 그린다.
"""
from __future__ import annotations

import math

import cairo

from . import film, reply
from .carry import GOLD, INK, clamp, ease, lerp, pop, ramp, rrect, text, width
from .places import PALE

SHOTS = tuple((s, s) for s in ("hook", "alone", "freeze", "replay", "rest"))
ICE = (0.66, 0.86, 1.0)
SHARDS = ((-52, 0.62, 0.0), (-26, 0.86, 0.10), (2, 1.0, 0.0), (29, 0.80, 0.14), (55, 0.58, 0.06))     # 얼음 결정 (기울기, 길이 비율, 늦게 자라는 정도)
BACK = 0.55                                      # 되감는 데 걸리는 시간(초)


class Scene(reply.Scene):
    ACTS = ["hook", "alone", "freeze", "replay", "rest", "ask"]
    KEY = "late"
    NUMBER = dict(alone=1, freeze=2, replay=3)
    TITLE = ((304, 92), (412, 98))
    FINAL = ((548, 84), (652, 84))               # 큰 문장 두 줄의 (글자 밑선 y, 크기)

    def setup(self):
        T = self.T
        self.open(SHOTS)
        say, end = self.cfg["words"], self.beats["alone"].end
        a = self.word("alone", "혼자", T["alone"] + 2.2)                    # 혼자 남으면 하나, 그 뒤로 줄줄이
        b = self.word("alone", "줄줄이", a + 1.0) - 0.1
        self.born = [a + 0.1] + [b + (end - 0.15 - b) * i / max(len(say) - 1, 1) for i in range(len(say) - 1)]
        self.reach = T["freeze"] + self.cfg.get("reach", 1.0)              # 말이 입 앞까지 나온다
        self.chill = self.word("freeze", "마음이", T["freeze"] + 2.4) - 0.1   # 가슴에 얼음이 맺히기 시작해서
        self.froze = self.word("freeze", "얼어버린", self.chill + 0.8)      # 말까지 얼어붙는다
        self.back = self.word("replay", "다시", T["replay"] + 1.3) - 0.1    # 그 장면을 되감는다
        self.second = self.third = self.word("rest", "진짜", T["rest"] + 1.6)
        self.warm = self.second - 0.1                                      # 떠오른 말이 빛이 된다
        self.ask = T["ask"] - 0.1

    # ── 시간의 함수들 ────────────────────────────
    def empty(self, t):
        """훅에서 주인공 머리 위의 빈 말풍선 (사각형, 꼬리 끝)."""
        if self.shot(t)[0] != "hook":
            return None
        x0, y0, x1, y1 = self.cfg["empty"]
        return (x0, y0, x1, y1), ((x0 + x1) / 2 + 8, y1 + 34)

    def words(self, t):
        """[(글, 사각형, 커진 정도, 빛이 된 정도, 빛의 자리)]. 1번에서 하나씩 차오르고, 마지막 장면에서 빛으로 바뀐다."""
        sid, out = self.shot(t)[0], []
        if sid == "alone":
            for i, (s, cx, cy) in enumerate(self.cfg["words"]):
                if (k := pop(t, self.born[i], 0.26, 1.3)) > 0:
                    out.append((s, self._box(s, cx, cy + 2.0 * math.sin(1.6 * t + 1.3 * i), 40), k, 0.0, (cx, cy)))
        elif sid == "rest":
            for i, (s, cx, cy, ox, oy) in enumerate(self.cfg["lights"]):
                g = ramp(t, self.warm + 0.12 * i, self.warm + 0.12 * i + 0.8)
                drift = 5 * math.sin(0.9 * t + 2.1 * i)
                m = ramp(g, 0.45, 1.0)                                     # 작아진 뒤에 떠간다
                x, y = lerp(cx, ox, m), lerp(cy, oy, m) + drift
                out.append((s, self._box(s, x, y, 34), 1.0, g, (x, y)))
        return out

    @staticmethod
    def _box(s, cx, cy, size):
        w, h = width(s, size) + size * 1.1, size * 1.66
        return cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2

    def stuck(self, t):
        """입 앞까지 나왔다가 멈춘 말 (사각형, 커진 정도, 언 정도, 떨림)."""
        if self.shot(t)[0] != "freeze" or t < self.reach:
            return None
        cold = ramp(t, self.chill + 0.3, self.froze + 0.3)
        k = 0.55 * pop(t, self.reach, 0.3, 1.2) + 0.45 * ease((t - self.reach - 0.3) / 0.7)
        shake = 3.0 * math.sin(38 * t) * ramp(t, self.reach + 0.8, self.chill) * (1 - cold)
        return self.cfg["stuck"], k, cold, shake

    def ice(self, t):
        """가슴의 얼음 결정이 자란 정도 0~1."""
        return ramp(t, self.chill, self.froze + 0.45) if self.shot(t)[0] == "freeze" else 0.0

    def scene_time(self, t):
        """3번의 작은 화면이 보여 주는 훅의 시각, 그리고 지금 되감는 중인지. 앞으로 흐르다 되감고 다시 흐른다."""
        u, b = t - self.T["replay"], self.back - self.T["replay"]
        start, last = 0.1, self.T["alone"] - 0.3
        if u < b:
            return min(start + u, last), False
        if u < b + BACK:
            return lerp(min(start + b, last), start, ease((u - b) / BACK)), True
        return min(start + u - b - BACK, last), False

    def screen(self, t):
        """작은 화면의 (사각형, 커진 정도)."""
        if self.shot(t)[0] != "replay":
            return None
        x0, y0, x1, y1 = self.cfg["screen"]
        dy = 3 * math.sin(1.3 * t)
        return (x0, y0 + dy, x1, y1 + dy), pop(t, self.T["replay"] + 0.12, 0.34, 1.15)

    def tag(self, t):
        """1번 앞부분의 '3시간 뒤' (글, x, 밑선 y, 크기, 진하기): 첫 문장의 '세 시간' 과 같은 수."""
        if self.shot(t)[0] != "alone" or not self.cfg.get("after"):
            return None
        k = ramp(t, self.T["alone"] + 0.1, self.T["alone"] + 0.35) * (1 - ramp(t, self.born[0] - 0.3, self.born[0] - 0.05))
        return (self.cfg["after"], 268, 528, 60, k) if k > 0 else None

    # ── 그리기 ───────────────────────────────────
    def draw_bubbles(self, c, sid, t):
        if sid in ("hook", "freeze"):
            self.draw_talk(c, t)
        if g := self.tag(t):
            s, x, y, size, k = g
            c.push_group()
            self.draw_clock(c, x - 44, y - 21, 30, 2.2 * (t - self.T["alone"]), 2)
            text(c, s, x + width(s, size) / 2, y, size, GOLD)
            c.pop_group_to_source()
            c.paint_with_alpha(k)
        for i, q in enumerate(self.words(t)):
            self.draw_word(c, *q, t, i)
        if sid == "freeze":
            self.draw_stuck(c, t)
            self.draw_ice(c, t)
        if sid == "replay":
            self.draw_screen(c, t)

    def draw_talk(self, c, t):
        """친구들의 말풍선과 주인공의 빈 말풍선."""
        for q in self.talk(t):
            self.say(c, *q)
        if e := self.empty(t):
            (x0, y0, x1, y1), tip = e
            c.push_group()
            outline(c, x0, y0, x1, y1, tip)
            c.set_source_rgba(*INK, 0.72)
            c.fill_preserve()
            c.set_source_rgb(*GOLD)
            c.set_line_width(5.5)
            c.set_line_join(cairo.LINE_JOIN_ROUND)
            c.set_line_cap(cairo.LINE_CAP_ROUND)
            c.set_dash([17, 15], -14 * t)
            c.stroke()
            c.set_dash([])
            c.pop_group_to_source()
            c.paint_with_alpha(0.86 + 0.14 * math.sin(4.2 * t + 1.6))

    def draw_word(self, c, s, box, k, g, at, t, i):
        """떠오른 말 하나. g 만큼 따뜻한 빛으로 바뀐다."""
        x0, y0, x1, y1 = box
        cx, cy, w, h = (x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0
        size = h / 1.66
        if g > 0:                                                          # 빛: 작은 알갱이와 둘레로 번지는 노란 빛
            r, a = lerp(20, 15, g) * (1 + 0.06 * math.sin(2.3 * t + i)), ramp(g, 0.25, 0.9)
            for q, m in ((6.5, 0.34 * a), (2.3, 0.75 * a), (1.0, a)):
                grad = cairo.RadialGradient(cx, cy, 0, cx, cy, r * q)
                grad.add_color_stop_rgba(0, 1, 0.93, 0.70, m)
                grad.add_color_stop_rgba(0.45, 1, 0.80, 0.38, 0.55 * m)
                grad.add_color_stop_rgba(1, 1, 0.74, 0.28, 0)
                c.set_source(grad)
                c.arc(cx, cy, r * q, 0, 7)
                c.fill()
        if g >= 1:
            return
        z, m = k * (1 - 0.72 * ramp(g, 0.35, 1.0)), 1 - ramp(g, 0.45, 0.95)
        col = [lerp(a, b, ramp(g, 0, 0.45)) for a, b in zip(PALE, GOLD)]
        c.push_group()
        c.save()
        c.translate(cx, cy)
        c.scale(max(z, 0.01), max(z, 0.01))
        rrect(c, -w / 2, -h / 2, w, h, h * 0.42)
        c.set_source_rgb(*INK)
        c.fill_preserve()
        c.set_source_rgb(*col)
        c.set_line_width(3.8)
        c.stroke()
        text(c, s, 0, 0.35 * size, size)
        c.restore()
        c.pop_group_to_source()
        c.paint_with_alpha(min(k * 1.4, 1) * m)

    def draw_stuck(self, c, t):
        """입 앞에서 멈춘 말: 떨다가 가장자리부터 얼어붙는다."""
        if not (q := self.stuck(t)):
            return
        (x0, y0, x1, y1), k, cold, shake = q
        tip = (x1 + 30, (y0 + y1) / 2 + 8)
        c.save()
        c.translate(tip[0] + shake, tip[1])
        c.scale(max(k, 0.01), max(k, 0.01))
        c.translate(-tip[0], -tip[1])
        r, m = 32, (y0 + y1) / 2
        c.new_path()
        c.arc(x1 - r, y0 + r, r, -math.pi / 2, 0)
        c.line_to(x1, m - 12)
        c.line_to(*tip)
        c.line_to(x1, m + 22)
        c.arc(x1 - r, y1 - r, r, 0, math.pi / 2)
        c.arc(x0 + r, y1 - r, r, math.pi / 2, math.pi)
        c.arc(x0 + r, y0 + r, r, math.pi, 1.5 * math.pi)
        c.close_path()
        path = c.copy_path()
        c.set_source_rgb(*[lerp(a, b, 0.42 * cold) for a, b in zip(INK, ICE)])
        c.fill_preserve()
        c.set_line_join(cairo.LINE_JOIN_ROUND)
        c.set_source_rgb(*[lerp(a, b, cold) for a, b in zip(GOLD, ICE)])
        c.set_line_width(5)
        c.stroke()
        for j in range(3):                                                 # 하려던 말: 점 셋
            c.arc((x0 + x1) / 2 + (j - 1) * 34, m, 9, 0, 7)
            c.set_source_rgba(1, 1, 1, 0.95 - 0.35 * cold)
            c.fill()
        if cold > 0:                                                       # 성에: 네 귀퉁이에서 안쪽으로 뻗는 가지
            c.save()
            c.append_path(path)
            c.clip()
            c.set_line_cap(cairo.LINE_CAP_ROUND)
            c.set_line_width(2.6)
            c.set_source_rgba(0.90, 0.97, 1, 0.85 * cold)
            for X, Y, sx, sy in ((x0 + 6, y0 + 6, 1, 1), (x1 - 6, y0 + 6, -1, 1), (x0 + 6, y1 - 6, 1, -1), (x1 - 6, y1 - 6, -1, -1)):
                for a, n in ((18, 62), (45, 50), (72, 40)):
                    ux, uy, L = sx * math.cos(math.radians(a)), sy * math.sin(math.radians(a)), n * cold
                    c.move_to(X, Y)
                    c.line_to(X + ux * L, Y + uy * L)
                    for q in (0.45, 0.72):
                        for s in (-1, 1):
                            b = math.radians(a + s * 48)
                            c.move_to(X + ux * L * q, Y + uy * L * q)
                            c.line_to(X + ux * L * q + sx * math.cos(b) * L * 0.2, Y + uy * L * q + sy * math.sin(b) * L * 0.2)
                    c.stroke()
            c.restore()
        c.restore()

    def draw_ice(self, c, t):
        """가슴께에 맺히는 작은 얼음 결정."""
        k = self.ice(t)
        if k <= 0:
            return
        x, y, size = self.cfg["chest"]
        g = cairo.RadialGradient(x, y - 0.3 * size, 0, x, y - 0.3 * size, 2.0 * size)
        g.add_color_stop_rgba(0, 0.55, 0.80, 1, 0.50 * k)
        g.add_color_stop_rgba(1, 0.55, 0.80, 1, 0)
        c.set_source(g)
        c.arc(x, y - 0.3 * size, 2.0 * size, 0, 7)
        c.fill()
        for deg, n, late in sorted(SHARDS, key=lambda q: -abs(q[0])):      # 바깥 것부터, 가운데가 맨 앞
            q = ease((k - late) / (1 - late))
            if q <= 0:
                continue
            c.save()
            c.translate(x, y)
            c.rotate(math.radians(deg))
            L, w = size * n * q, size * 0.17 * (0.5 + 0.5 * q)
            edge = [(-0.75 * w, 0), (-w, -0.70 * L), (0, -L), (w, -0.70 * L), (0.75 * w, 0)]
            g = cairo.LinearGradient(-w, 0, w, 0)
            for o, col in ((0, (0.93, 0.98, 1)), (0.48, (0.74, 0.90, 1)), (0.52, (0.50, 0.74, 0.98)), (1, (0.40, 0.63, 0.94))):
                g.add_color_stop_rgba(o, *col, 0.96)
            c.move_to(*edge[0])
            for p in edge[1:]:
                c.line_to(*p)
            c.close_path()
            c.set_source(g)
            c.fill_preserve()
            c.set_line_join(cairo.LINE_JOIN_ROUND)
            c.set_source_rgba(0.95, 0.99, 1, 0.95)
            c.set_line_width(2.4 * (0.35 + 0.65 * q))
            c.stroke()
            c.move_to(-w, -0.70 * L)                                       # 모서리 면
            c.line_to(0, -0.60 * L)
            c.line_to(w, -0.70 * L)
            c.move_to(0, -0.60 * L)
            c.line_to(0, -0.04 * L)
            c.set_line_width(1.6 * q)
            c.set_source_rgba(1, 1, 1, 0.75)
            c.stroke()
            c.restore()

    def draw_screen(self, c, t):
        """머리 위 작은 화면: 훅 장면을 그대로 다시 틀고 되감는다."""
        (x0, y0, x1, y1), k = self.screen(t)
        if k <= 0:
            return
        u, rewind = self.scene_time(t)
        for x, y, r in self.cfg.get("dots", []):                           # 머리에서 화면으로 이어지는 생각 방울
            c.arc(x, y, r * min(k, 1), 0, 7)
            c.set_source_rgb(*INK)
            c.fill_preserve()
            c.set_source_rgb(*PALE)
            c.set_line_width(3.4)
            c.stroke()
        c.save()
        c.translate((x0 + x1) / 2, y1)
        c.scale(max(k, 0.01), max(k, 0.01))
        c.translate(-(x0 + x1) / 2, -y1)
        rrect(c, x0, y0, x1 - x0, y1 - y0, 26)
        c.set_source_rgba(*PALE, 0.20)
        c.set_line_width(20)
        c.stroke()
        c.save()
        rrect(c, x0, y0, x1 - x0, y1 - y0, 26)
        c.clip()
        a, b, _, _ = self.cfg["crop"]
        z = (x1 - x0) / (self.cfg["crop"][2] - a)
        c.translate(x0, y0)
        c.scale(z, z)
        c.translate(-a, -b)
        c.set_source_surface(self.picture("hook", u), 0, 0)
        c.get_source().set_filter(cairo.FILTER_GOOD)
        c.paint()
        self.draw_talk(c, u)
        c.restore()
        if rewind:                                                         # 되감는 동안: 가로줄과 두 겹 화살표
            c.save()
            rrect(c, x0, y0, x1 - x0, y1 - y0, 26)
            c.clip()
            c.set_source_rgba(*film.NIGHT, 0.42)
            c.paint()
            for j in range(4):
                y = y0 + ((j * 0.27 + 2.6 * (t - self.back)) % 1) * (y1 - y0)
                c.set_source_rgba(1, 1, 1, 0.16)
                c.rectangle(x0, y, x1 - x0, 7)
                c.fill()
            X, Y = (x0 + x1) / 2 - 6, (y0 + y1) / 2
            for j in (0, 1):
                c.move_to(X - 46 + 50 * j, Y)
                c.line_to(X + 50 * j, Y - 34)
                c.line_to(X + 50 * j, Y + 34)
                c.close_path()
                c.set_source_rgba(1, 1, 1, 0.92)
                c.fill()
            c.restore()
        rrect(c, x0, y0, x1 - x0, y1 - y0, 26)
        c.set_source_rgb(*PALE)
        c.set_line_width(5)
        c.stroke()
        c.restore()

    # ── 검사 ─────────────────────────────────────
    def key_times(self):
        T = self.T
        return [("첫 프레임", 0.0), ("훅 끝", T["alone"] - 0.25), ("[1] 3시간 뒤", T["alone"] + 0.9), ("[1] 차오름", T["freeze"] - 0.25), ("[2] 입 앞", self.chill - 0.1), ("[2] 얼음", T["replay"] - 0.25),
                ("[3] 화면", self.back - 0.1), ("[3] 되감기", self.back + 0.3), ("큰 문장 앞", self.second - 0.2), ("큰 문장", self.ask - 0.4), ("질문", self.ask + 1.0), ("끝", self.total - 0.05)]

    def boxes(self, t):
        r, sid = {}, self.shot(t)[0]
        for i, q in enumerate(self.talk(t)):
            r[f"말풍선{i + 1}"] = q[1]
        if e := self.empty(t):
            r["빈 말풍선"] = e[0]
        if g := self.tag(t):
            r["3시간 뒤"] = (g[1] - 78, g[2] - 54, g[1] + width(g[0], g[3]), g[2] + 12)
        for s, box, k, g, (x, y) in self.words(t):
            r[f"말 {s}"] = box if g < 0.5 else (x - 24, y - 24, x + 24, y + 24)
        if q := self.stuck(t):
            r["멈춘 말"] = (*q[0][:2], q[0][2] + 30, q[0][3])
        if sid == "replay":
            r["작은 화면"] = self.screen(t)[0]
            for i, (x, y, q) in enumerate(self.cfg.get("dots", [])):
                r[f"방울{i + 1}"] = (x - q, y - q, x + q, y + q)
        return r

    def rules(self):
        T, bad = self.T, []
        if (n := len(self.words(T["freeze"] - 0.1))) != len(self.cfg["words"]):
            bad.append(f"1번이 끝날 때 떠오른 말이 {n}개뿐: 음성 길이를 확인하세요")
        if len(self.talk(0.0)) < 2 or not self.empty(0.0):
            bad.append("첫 프레임에 오가는 말풍선 둘과 빈 말풍선이 모두 있어야 함")
        if self.back + BACK + 0.4 > T["rest"]:
            bad.append("되감은 뒤 다시 도는 시간이 모자람: gap 을 늘리세요")
        return bad


def outline(c, x0, y0, x1, y1, tip):
    """아래로 꼬리가 난 말풍선의 윤곽선."""
    r, b = min(40, (y1 - y0) / 2), clamp(tip[0], x0 + 60, x1 - 60)
    c.new_path()
    c.arc(x1 - r, y0 + r, r, -math.pi / 2, 0)
    c.arc(x1 - r, y1 - r, r, 0, math.pi / 2)
    c.line_to(b + 20, y1)
    c.line_to(*tip)
    c.line_to(b - 20, y1)
    c.arc(x0 + r, y1 - r, r, math.pi / 2, math.pi)
    c.arc(x0 + r, y0 + r, r, math.pi, 1.5 * math.pi)
    c.close_path()
