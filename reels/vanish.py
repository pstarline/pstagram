"""2D 플랫 장면 '사라짐': 알림이 쌓이고, 약속이 지워지고, 알림이 꺼진 방에서 달을 보며 충전한다.

plan["vanish"] 가 있을 때 build.py 가 부른다. 노란목도리 캐릭터가 침대 끝에 앉아 있는 방 하나, 고정 카메라.
  hook → late → notmean → delay → weary → quiet → notcold → rest → charge
캐릭터·말풍선·글자·출력은 carry.py 의 부품을 그대로 쓴다. 모든 움직임은 시간 t 의 함수다.
"""
from __future__ import annotations

import math
import random
from functools import lru_cache

import cairo
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from . import carry
from .carry import (ARM_F, ARM_U, CX, GOLD, GROUND, H, HEAD_R, INK, LEG, LIMB, SAFE_R, SKIN, TORSO, W, WHITE, blob_shadow,
                    bubble, clamp, draw_body, draw_head, draw_sub, ease, fill, lerp, mix, pop, ramp, rich, rrect, text,
                    tube, width)

SEAT_X, BED = 300, 1148                      # 앉은 자리, 침대 윗면
PANEL = (548, 590, SAFE_R, 1000)             # 알림·달력이 뜨는 오른쪽 자리
WIN = (596, 592, SAFE_R, 924)
SCARF, SCARF_D, SCARF_L = (0.98, 0.77, 0.20), (0.84, 0.60, 0.12), (1.0, 0.91, 0.62)
CARD_H, CARD_GAP = 78, 88
MARKS = [(0, 3), (1, 1), (1, 4), (2, 2), (3, 0)]     # 달력에서 약속이 있는 날 (행, 열)


class Scene(carry.Scene):
    ACTS = ["hook", "late", "notmean", "delay", "weary", "quiet", "notcold", "rest", "charge"]
    KEY = "vanish"
    CARD_FADE = (576, 50)              # 위로 밀린 알림이 투명해지는 높이와 구간

    def setup(self):
        T = self.T
        self.gone = self.word("hook", "그냥", self.beats["hook"].end - 1.1) + 0.05
        self.back = T["late"] - 0.12
        self.wipe = self.word("late", "읽고도", T["late"] + 2.0) + 0.45
        self.reply_end = T["notmean"] + 0.9
        self.plug = self.word("charge", "충전", T["charge"] + 1.6)
        # 알림 도착: 첫 프레임에 이미 두 개, 훅에서 빠르게, 답장 단계에서도 계속
        ts, t = [-0.9, -0.45], 0.22
        while t < T["delay"] - 0.55:
            ts.append(t)
            t += 0.34 if t < self.gone + 0.6 else 0.62
        self.arrive = ts
        a, b = T["delay"] + 0.75, self.beats["weary"].end - 0.35
        self.cross = [lerp(a, b, i / (len(MARKS) - 1)) for i in range(len(MARKS))]

    @property
    def cta(self):
        return self.plug + 0.75

    # ── 상태 ─────────────────────────────────────
    def solid(self, t):
        """몸의 진하기: 훅에서 사라졌다가 다시 나타난다."""
        return max(1 - ramp(t, self.gone, self.gone + 0.5), ramp(t, self.back, self.back + 0.35))

    def cocoon(self, t):
        """이불을 뒤집어쓴 정도 0~1."""
        T = self.T
        return ramp(t, T["notmean"] + 0.05, T["notmean"] + 1.5) * (1 - ramp(t, T["quiet"] + 0.35, T["notcold"] + 0.35))

    def night(self, t):
        """커튼이 열린 정도 0~1."""
        return ramp(t, self.T["quiet"] + 0.5, self.T["notcold"] + 0.4)

    def battery(self, t):
        T = self.T
        pts = [(0, .52), (T["late"], .50), (T["delay"], .28), (T["quiet"], .07), (T["rest"], .07), (self.plug, .20),
               (self.plug + 1.2, .55), (self.total, .72)]
        for (t0, a), (t1, b) in zip(pts, pts[1:]):
            if t < t1:
                return lerp(a, b, ramp(t, t0, t1))
        return pts[-1][1]

    def hero(self, t):
        T, k = self.T, self.cocoon(t)
        breath = math.sin(t * 2 * math.pi / 3.6)
        sad = ramp(t, self.back, T["notmean"] + 0.6) * (1 - ramp(t, T["quiet"] + 0.4, T["notcold"] + 0.6))
        up = ramp(t, T["quiet"] + 0.8, T["notcold"] + 0.8) * (1 - ramp(t, self.plug - 0.1, self.plug + 0.5))
        glad = ramp(t, self.plug - 0.1, self.plug + 0.5)
        lean = 2 - 6 * sad + 1.2 * breath * 0.4 - 2 * glad
        nod = 3 + 13 * sad - 12 * up
        hip = (SEAT_X, BED - LIMB)
        a, b = math.radians(lean), math.radians(lean * 0.6 - nod)
        neck = (hip[0] - TORSO * math.sin(a), hip[1] - TORSO * math.cos(a) + 5 * sad - 1.5 * breath)
        head = (neck[0] - (HEAD_R + 4) * math.sin(b), neck[1] - (HEAD_R + 4) * math.cos(b))
        sh = mix(neck, hip, 0.12)

        def arm(u, f):
            u, f = math.radians(u), math.radians(f)
            el = (sh[0] + ARM_U * math.sin(u), sh[1] + ARM_U * math.cos(u))
            return [sh, el, (el[0] + ARM_F * math.sin(f), el[1] + ARM_F * math.cos(f))]

        def leg(ax):
            ank = (ax, GROUND - LIMB)
            dx, dy = ank[0] - hip[0], ank[1] - hip[1]
            d = math.hypot(dx, dy)
            h = math.sqrt(LEG ** 2 - (d / 2) ** 2)
            return [hip, (hip[0] + dx / 2 + dy / d * h, hip[1] + dy / 2 - dx / d * h), ank]
        lx, ly = lerp(1.0, 0.45, glad), 7 * sad - 12 * up
        return dict(face=1.0, look=lx, look_y=ly, hip=hip, neck=neck, head=head, near=arm(-4 + 3 * sad, 80), far=arm(2, 73),
                    leg_near=leg(SEAT_X + 146), leg_far=leg(SEAT_X + 178), feet=[(SEAT_X + 146, 0.0), (SEAT_X + 178, 0.0)],
                    x=SEAT_X, cocoon=k)

    def cards(self, t):
        """[(번호, 카드 윗변 y, x 밀림, 크기, 진하기)] 새 알림이 아래에서 들어오며 위로 민다."""
        out, off = [], ramp(t, self.T["delay"] - 0.35, self.T["delay"] + 0.15)
        for i, ta in enumerate(self.arrive):
            if t < ta or off >= 1:
                continue
            up = sum(ramp(t, tb, tb + 0.16) for tb in self.arrive[i + 1:i + 8])
            y = 1000 - CARD_H - up * CARD_GAP
            a = clamp((y - self.CARD_FADE[0]) / self.CARD_FADE[1])
            if a > 0:
                out.append((i, y, off * 420, pop(t, ta + 0.12, 0.2, 0.9) if ta >= 0 else 1.0, a * (1 - off)))
        return out

    def calendar(self, t):
        """(y 밀림, 크기, 진하기) 또는 None."""
        T = self.T
        if not T["delay"] - 0.02 <= t < T["quiet"] + 0.45:
            return None
        out = clamp((t - (T["quiet"] - 0.1)) / 0.5)
        return 260 * out * out, pop(t, T["delay"], 0.34, 1.1), 1 - out

    def speech(self, t):
        """주인공 말풍선: (글, 뜬 시각, 사라질 시각). 답장을 썼다 지우고, '다음에 보자'가 짧아진다."""
        T, cfg = self.T, self.cfg
        t0, t1 = T["late"] + 0.35, self.reply_end
        if t0 <= t < t1:
            s, wipe = cfg["reply"], self.wipe
            n = int((t - t0 - 0.15) / 0.085) if t < wipe else len(s) - int((t - wipe) / 0.05)
            return s[:max(0, min(n, len(s)))], t0, t1
        for i, tc in enumerate(self.cross):
            end = self.cross[i + 1] if i + 1 < len(self.cross) else T["quiet"] - 0.05
            if tc - 0.12 <= t < end - 0.12:
                return cfg["later"][i], tc - 0.12, end - 0.12
        return None

    def speech_box(self, t):
        sp = self.speech(t)
        if not sp:
            return None
        s, a, b = sp
        full = self.cfg["reply"] if a == self.T["late"] + 0.35 else s
        w = max(width(full, 42) + 76, 130)
        x0 = clamp(SEAT_X + 20 - w / 2, 170, PANEL[0] - 20 - w)            # 머리 위 가운데
        return s, (x0, 606, x0 + w, 700), pop(t, a, 0.24, 1.2) * (1 - ramp(t, b - 0.1, b)), a == self.T["late"] + 0.35

    def geometry(self, t):
        return dict(hero=self.hero(t))

    def mood(self, who, t):
        T = self.T
        seq = [(0, "smile"), (self.back, "flat"), (T["notmean"] + 0.1, "tired"), (T["delay"] + 0.1, "worry"),
               (T["weary"] + 0.2, "tired"), (T["quiet"] + 0.9, "flat"), (T["notcold"] + 0.5, "smile"), (self.plug, "happy")]
        return [m for s, m in seq if s <= t][-1]

    def key_times(self):
        T = self.T

        def calm(t):                                                    # 알림이 들어오는 중간은 피한다
            near = [max(t - 0.05 * i, 0.0) for i in range(8)]
            return max(near, key=lambda u: min(0.34, min((u - a for a in self.arrive if a <= u), default=1)))
        return [("첫 프레임", 0.0), ("훅: 화내지 않아요", calm(self.gone - 0.1)), ("훅: 사라져요", self.gone + 0.42),
                ("[1] 답장을 쓰다", calm(self.wipe - 0.1)), ("[1] 지우고 이불 속", calm(self.beats["notmean"].end - 0.1)),
                ("[2] 약속을 미룸", self.cross[1] + 0.3), ("[2] 다 지워짐", self.cross[-1] + 0.3),
                ("[3] 알림이 꺼짐", self.beats["quiet"].end - 0.1), ("[3] 달을 봄", self.beats["notcold"].end - 0.1),
                ("[3] 쉬는 중", self.beats["rest"].end - 0.8), ("충전 중", self.plug + 0.6), ("마무리 + 댓글", self.total - 0.4)]

    # ── 검사 ─────────────────────────────────────
    def layout(self, t):
        """화면 요소의 사각형 (서로 겹치면 안 되는 것들)."""
        r = self.overlay_rects(t)
        p = self.hero(t)
        rad = HEAD_R + 24 * clamp((p["cocoon"] - 0.55) / 0.2)
        if self.solid(t) > 0.05:
            r["머리"] = (p["head"][0] - rad, p["head"][1] - rad, p["head"][0] + rad, p["head"][1] + rad)
        r["휴대폰"] = (668, 1018, 732, 1130)
        return r

    def points(self, t):
        """순간이동을 검사할 점들."""
        p = self.hero(t)
        return {"머리": p["head"], "손": p["near"][2], "무릎": p["leg_near"][1]}

    def overlay_rects(self, t):
        T, r = self.T, {"제목": (96, 240, 828, 404)}
        if T["late"] <= t < T["charge"]:
            r["숫자"] = (70, 446, 156, 566)
        if t >= T["late"]:
            x, y, k = self.gauge(t)
            r["배터리"] = (x, y, x + 106 * k, y + 48 * k)
        sp = self.speech_box(t)
        if sp and sp[2] > 0.9:
            r["말풍선"] = sp[1]
        cs = [c for c in self.cards(t) if c[4] > 0.05]
        if cs:
            r["알림"] = (PANEL[0] + min(c[2] for c in cs), min(c[1] for c in cs), SAFE_R, 1000)
        cal = self.calendar(t)
        if cal and cal[2] > 0.05:
            r["달력"] = (PANEL[0], PANEL[1] + cal[0], PANEL[2], PANEL[3] + cal[0])
        if t >= self.cta:
            r["댓글"] = self.cta_box()
        return r

    def audit(self, fps=60):
        bad, prev = [], {}
        for k in range(int(self.total * fps)):
            t = k / fps
            r = self.layout(t)
            names = list(r)
            for i, a in enumerate(names):
                for b in names[i + 1:]:
                    if {a, b} == {"달력", "휴대폰"}:                     # 달력이 휴대폰 앞으로 떨어지는 연출
                        continue
                    A, B = r[a], r[b]
                    ov = min(min(A[2], B[2]) - max(A[0], B[0]), min(A[3], B[3]) - max(A[1], B[1]))
                    if ov > 1.5:
                        bad.append(f"{t:.2f}s {a}-{b} 겹침 {ov:.0f}px")
            for n in ("말풍선", "댓글", "제목"):
                if n in r and r[n][2] > SAFE_R:
                    bad.append(f"{t:.2f}s {n} 오른쪽 안전 영역 벗어남 {r[n][2] - SAFE_R:.0f}px")
            now = self.points(t)
            now |= {f"알림{i}": (x, y) for i, y, x, s, a in self.cards(t)}
            for n, q in now.items():
                if n in prev and (step := math.dist(q, prev[n]) * fps / 30) > 60:
                    bad.append(f"{t:.2f}s {n} 튐 {step:.0f}px")
            prev = now
            cs = [(y + CARD_H / 2, CARD_H / 2 * s) for _, y, _, s, a in self.cards(t) if a > 0.05 and s > 0.05]
            for (ya, ha), (yb, hb) in zip(cs, cs[1:]):
                if ha + hb - (yb - ya) > 1.5:
                    bad.append(f"{t:.2f}s 알림끼리 겹침 {ha + hb - (yb - ya):.0f}px")
        for s in self.cfg["messages"]:
            if width(s, 34) > PANEL[2] - PANEL[0] - 92:
                bad.append(f"알림 글이 카드보다 김: {s}")
        return bad

    # ── 그리기 ────────────────────────────────────
    def gauge(self, t):
        k = ramp(t, self.plug - 0.15, self.plug + 0.35)
        return lerp(182, 74, k), lerp(486, 466, k), lerp(1.0, 1.42, k)

    def cta_box(self):
        w = max(width(self.cfg["cta"][0], 38), width(self.cfg["cta"][1], 38) + 48) + 60
        return 56, 578, 56 + w, 578 + 136

    def draw(self, c, t):
        self.draw_room(c, t)
        self.draw_overlay(c, t)

    def draw_room(self, c, t):
        p, q = self.hero(t), self.night(t)
        c.set_source_surface(room(), 0, 0)
        c.paint()
        if q > 0:
            c.set_source_surface(moonbeam()[0], 0, 0)
            c.paint_with_alpha(q)
        draw_window(c, q, t)
        draw_bed(c)
        self.draw_phone(c, t)
        blob_shadow(c, SEAT_X + 160, 95, 0.4)

        k, solid = p["cocoon"], self.solid(t)
        if k < 0.02:
            draw_blanket(c, p, 0.0)
        if k > 0.55:                                                    # 후드 안감이 뒤에서 먼저 올라온다
            hood(c, p, ease(clamp((k - 0.55) / 0.225)), (0.33, 0.38, 0.64))
        c.push_group()
        draw_body(c, p, "hero")
        c.set_operator(cairo.OPERATOR_ATOP)
        tube(c, [(x, y + 5) for x, y in p["near"]], (0.70, 0.75, 0.91), LIMB + 5)
        c.set_operator(cairo.OPERATOR_OVER)
        tube(c, p["near"], SKIN["hero"][0])
        draw_scarf(c, p, t, tail=True)
        draw_head(c, p, "hero", self.mood("hero", t), t)
        draw_scarf(c, p, t, tail=False)
        c.pop_group_to_source()
        c.paint_with_alpha(solid)
        if solid < 0.99:
            draw_outline(c, p, (1 - solid) * 0.55)
            self.draw_poof(c, p, t)
        if k >= 0.02:
            draw_blanket(c, p, k)

    def draw_overlay(self, c, t):
        """그림 위에 얹는 것: 알림, 달력, 숫자, 배터리, 말풍선, 제목, 자막."""
        T, cfg = self.T, self.cfg
        p = self.hero(t)
        k = p["cocoon"]
        self.draw_cards(c, t)
        self.draw_calendar(c, t)

        # 숫자 라벨과 배터리
        for n, (a, b) in enumerate((("late", "delay"), ("delay", "quiet"), ("quiet", "charge")), 1):
            if T[a] <= t < T[b]:
                s = pop(t, T[a], 0.38) * (1 - ramp(t, T[b] - 0.12, T[b]))
                c.save()
                c.translate(112, 505)
                c.scale(max(s, 0.01), max(s, 0.01))
                text(c, str(n), 0, 56, 150, GOLD, lit=True)
                c.restore()
        if t >= T["late"]:
            x, y, s = self.gauge(t)
            draw_battery(c, x, y, s * max(pop(t, T["late"], 0.3), 0.01), self.battery(t), t, plug=ramp(t, self.plug - 0.1, self.plug + 0.2))
            a = ramp(t, self.plug, self.plug + 0.25)
            if a > 0:
                text(c, cfg["charging"], x + 106 * s + 26, 518, 56, GOLD, "left", a, lit=True)

        # 말풍선
        hx, hy = p["head"]
        sp = self.speech_box(t)
        if sp and sp[2] > 0.15:
            s, box, sc, typing = sp
            tip = (hx + 10, hy - HEAD_R - 6 - 22 * clamp((k - 0.55) / 0.2))
            bubble(c, *box, tip, clamp(hx + 24, box[0] + 60, box[2] - 60), sc)
            if typing:
                adv = text(c, s, box[0] + 38, 668, 42, anchor="left")
                if t % 0.7 < 0.42:
                    c.rectangle(box[0] + 42 + adv, 630, 5, 46)
                    fill(c, GOLD)
            else:
                text(c, s, (box[0] + box[2]) / 2, 668, 42)
            c.restore()
        if t >= self.cta:
            x0, y0, x1, y1 = self.cta_box()
            bubble(c, x0, y0, x1, y1, (hx + 6, hy - HEAD_R - 4), hx + 20, pop(t, self.cta, 0.34, 1.3))
            mid, l2 = (x0 + x1) / 2, cfg["cta"][1]
            rich(c, cfg["cta"][0], mid, y0 + 56, 38)
            w2 = width(l2, 38) + 48
            crescent(c, mid - w2 / 2 + 18, y0 + 93, 17)
            text(c, l2, mid - w2 / 2 + 48, y0 + 107, 38, anchor="left")
            c.restore()

        # 고정 제목
        s = max(pop(t, -0.16, 0.35), 0.01) if t < 0.2 else 1.0
        c.save()
        c.translate(CX, 330)
        c.scale(s, s)
        for line, y, size in zip(cfg["title"], (-34, 60), (62, 80)):
            rich(c, line, 0, y, size)
        c.restore()
        self.draw_subtitle(c, t)

    def draw_subtitle(self, c, t):
        draw_sub(c, self, t)

    def draw_poof(self, c, p, t):
        """사라질 때 위로 흩어지는 빛 + 침대에 남는 목도리."""
        u = t - self.gone
        rnd = random.Random(5)
        for _ in range(22):
            d, x, y = rnd.uniform(0, 0.35), rnd.uniform(215, 440), rnd.uniform(790, 1130)
            v = (u - d) / 0.9
            r = rnd.uniform(3, 7)
            if 0 < v < 1:
                c.arc(x + 14 * math.sin(v * 5 + x), y - 130 * ease(v), r * (1 - v * 0.6), 0, 7)
                fill(c, SCARF_L, 0.85 * (1 - v))
        fall = clamp((u - 0.12) / 0.5)
        a = ramp(t, self.gone + 0.05, self.gone + 0.3) * (1 - ramp(t, self.back, self.back + 0.25))
        if a > 0:
            y = lerp(p["neck"][1] + 10, BED - 16, fall * fall)
            c.push_group()
            c.save()
            c.translate(SEAT_X + 8, y)
            c.rotate(0.12 * math.sin(u * 7) * (1 - fall))
            squash = lerp(1, 0.72, ramp(u, 0.6, 0.72))
            c.scale(1.08, squash)
            for dx, dy, w_, h_, col in ((-66, -10, 132, 34, SCARF_D), (-58, -34, 112, 36, SCARF)):
                rrect(c, dx, dy, w_, h_, 17)
                fill(c, col)
            for i in range(3):
                rrect(c, -34 + i * 28, -34, 9, 36, 3)
                fill(c, SCARF_L)
            for i in range(4):
                rrect(c, 62 + (i % 2) * 3, -8 + i * 8, 20, 5, 2)
                fill(c, SCARF)
            c.restore()
            c.pop_group_to_source()
            c.paint_with_alpha(a)

    def draw_phone(self, c, t):
        rrect(c, 616, 1130, 172, 22, 8)                                  # 협탁
        fill(c, (0.30, 0.29, 0.50))
        rrect(c, 632, 1150, 140, 140, 8)
        fill(c, (0.21, 0.21, 0.40))
        rrect(c, 646, 1172, 112, 46, 6)
        fill(c, (0.26, 0.26, 0.47))
        c.arc(702, 1195, 6, 0, 7)
        fill(c, (0.55, 0.52, 0.74))
        last = max([a for a in self.arrive if a <= t], default=-9)
        live = t < self.T["delay"] - 0.3
        buzz = 4 * math.sin(t * 95) * (1 - clamp((t - last) / 0.22)) if live else 0
        on = 1 - ramp(t, self.T["quiet"] + 0.35, self.T["quiet"] + 0.6)
        if on > 0:
            g = cairo.RadialGradient(700, 1074, 20, 700, 1074, 130)
            g.add_color_stop_rgba(0, 0.55, 0.70, 1.0, 0.30 * on)
            g.add_color_stop_rgba(1, 0.55, 0.70, 1.0, 0)
            c.set_source(g)
            c.arc(700, 1074, 130, 0, 7)
            c.fill()
        rrect(c, 669 + buzz, 1018, 62, 112, 12)
        fill(c, (0.10, 0.11, 0.20))
        rrect(c, 675 + buzz, 1025, 50, 98, 7)
        fill(c, mix((0.13, 0.15, 0.27), (0.62, 0.76, 1.0), on))
        if on > 0.5:
            n = 8 + sum(a <= t for a in self.arrive)
            s = 1 + 0.22 * (1 - clamp((t - last) / 0.2)) if live else 1
            c.arc(729 + buzz, 1022, 23 * s, 0, 7)
            fill(c, (0.93, 0.36, 0.38))
            text(c, str(n), 729 + buzz, 1032, 28)
        a = ramp(t, self.T["quiet"] + 0.5, self.T["quiet"] + 0.75) * (1 - ramp(t, self.T["rest"] + 0.2, self.T["rest"] + 0.5))
        if a > 0:                                                         # 알림이 꺼졌다는 표시
            crescent(c, 700, 1072, 15, a)
            w_ = width(self.cfg["muted"], 32) + 44
            rrect(c, 700 - w_ / 2, 958, w_, 44, 22)
            fill(c, (0.16, 0.18, 0.34), a)
            text(c, self.cfg["muted"], 700, 991, 32, (0.85, 0.88, 1.0), alpha=a)

    def draw_cards(self, c, t):
        x0, x1, msgs = PANEL[0], PANEL[2], self.cfg["messages"]
        tint = [(0.47, 0.59, 0.87), (0.90, 0.66, 0.79), (0.45, 0.74, 0.68), (0.93, 0.66, 0.45)]
        for i, y, dx, s, a in self.cards(t):
            c.save()
            c.translate((x0 + x1) / 2 + dx, y + CARD_H / 2)
            c.scale(max(s, 0.01), max(s, 0.01))
            w = x1 - x0
            rrect(c, -w / 2, -CARD_H / 2, w, CARD_H, 22)
            fill(c, (0.93, 0.94, 1.0), a)
            c.arc(-w / 2 + 40, 0, 23, 0, 7)
            fill(c, tint[i % 4], a)
            for e in (-1, 1):
                c.arc(-w / 2 + 40 + e * 8, -3, 3, 0, 7)
                fill(c, INK, a)
            c.set_line_width(3)
            c.set_line_cap(cairo.LINE_CAP_ROUND)
            c.set_source_rgba(*INK, a)
            c.arc(-w / 2 + 40, 3, 7, math.radians(25), math.radians(155))
            c.stroke()
            text(c, msgs[i % len(msgs)], -w / 2 + 76, 12, 34, (0.10, 0.12, 0.25), "left", a)
            c.restore()

    def draw_calendar(self, c, t):
        cal = self.calendar(t)
        if not cal:
            return
        dy, s, a = cal
        x0, y0, x1, y1 = PANEL
        c.push_group()
        c.save()
        c.translate((x0 + x1) / 2, (y0 + y1) / 2 + dy)
        c.scale(max(s, 0.01), max(s, 0.01))
        c.translate(-(x0 + x1) / 2, -(y0 + y1) / 2)
        rrect(c, x0, y0, x1 - x0, y1 - y0, 24)
        fill(c, (0.97, 0.97, 1.0))
        rrect(c, x0, y0, x1 - x0, 84, 24)
        c.rectangle(x0, y0 + 50, x1 - x0, 34)
        fill(c, (0.47, 0.59, 0.87))
        text(c, self.cfg["calendar"], (x0 + x1) / 2, y0 + 57, 38)
        for i in range(2):
            rrect(c, x0 + 60 + i * 170, y0 - 14, 13, 34, 6)
            fill(c, (0.80, 0.83, 0.92))
        cw, ch = (x1 - x0 - 36) / 5, 74
        for r in range(4):
            for k in range(5):
                cx, cy = x0 + 18 + cw * (k + 0.5), y0 + 102 + ch * r + 32
                done = 0.0
                marked = (r, k) in MARKS
                if marked:
                    done = clamp((t - self.cross[MARKS.index((r, k))]) / 0.22)
                    rrect(c, cx - 25, cy - 27, 50, 54, 12)
                    fill(c, mix(GOLD, (0.88, 0.89, 0.95), ease(done)))
                col = (0.62, 0.65, 0.78) if not marked else mix((0.25, 0.18, 0.05), (0.70, 0.72, 0.83), done)
                text(c, str(r * 5 + k + 1), cx, cy + 11, 30, col)
                if done > 0:
                    c.set_line_width(7)
                    c.set_line_cap(cairo.LINE_CAP_ROUND)
                    c.set_source_rgb(0.93, 0.36, 0.38)
                    c.move_to(cx - 20, cy - 20)
                    d1, d2 = clamp(done * 2), clamp(done * 2 - 1)
                    c.line_to(cx - 20 + 40 * d1, cy - 20 + 40 * d1)
                    if d2 > 0:
                        c.move_to(cx + 20, cy - 20)
                        c.line_to(cx + 20 - 40 * d2, cy - 20 + 40 * d2)
                    c.stroke()
        c.restore()
        c.pop_group_to_source()
        c.paint_with_alpha(a)


# ── 부품 ────────────────────────────────────────
def crescent(c, x, y, r, alpha=1.0):
    c.new_path()                                                        # 앞 글자의 끝점과 선으로 이어지지 않게
    c.push_group()
    c.arc(x, y, r, 0, 7)
    fill(c, (1.0, 0.90, 0.58))
    c.set_operator(cairo.OPERATOR_DEST_OUT)
    c.arc(x + r * 0.48, y - r * 0.22, r * 0.86, 0, 7)
    c.set_source_rgba(0, 0, 0, 1)
    c.fill()
    c.set_operator(cairo.OPERATOR_OVER)
    c.pop_group_to_source()
    c.paint_with_alpha(alpha)


def draw_scarf(c, p, t, tail):
    """목에 두른 뜨개 목도리. tail=True 는 가슴 앞으로 늘어진 끝(머리보다 먼저 그린다)."""
    nx, ny = p["neck"]
    sway = 5 * math.sin(t * 1.9)
    if tail:
        x0, y0 = nx + 10, ny + 22
        x1, y1 = nx + 2 + sway, ny + 148
        c.set_line_cap(cairo.LINE_CAP_BUTT)
        for w_, col in ((46, SCARF_D), (40, SCARF)):
            c.move_to(x0, y0)
            c.curve_to(x0 + 6, y0 + 44, x1 + 6, y1 - 50, x1, y1)
            c.set_line_width(w_)
            c.set_source_rgb(*col)
            c.stroke()
        for i in range(2):                                              # 밝은 줄무늬
            rrect(c, x1 - 20, y1 - 26 - i * 20, 40, 9, 2)
            fill(c, SCARF_L)
        for i in range(5):                                              # 술
            rrect(c, x1 - 20 + i * 8.6, y1 - 2, 5.5, 19, 2.5)
            fill(c, SCARF)
        return
    for w_, h_, dy, col in ((104, 44, 5, SCARF_D), (100, 38, 3, SCARF)):
        rrect(c, nx - w_ / 2 + 3, ny - h_ / 2 + dy, w_, h_, h_ / 2)
        fill(c, col)
    c.set_line_width(3)
    c.set_source_rgba(*SCARF_D, 0.8)
    c.move_to(nx - 38, ny + 1)
    c.curve_to(nx - 12, ny + 13, nx + 20, ny + 13, nx + 44, ny)
    c.stroke()


def draw_outline(c, p, alpha):
    """사라진 자리에 남는 옅은 윤곽선."""
    def shape(extra):
        for pts in ([p["neck"], *p["leg_near"]], [p["neck"], *p["leg_far"]], p["near"], p["far"]):
            tube(c, pts, (0.80, 0.86, 1.0), LIMB + extra)
        for leg in (p["leg_near"], p["leg_far"]):
            c.move_to(*leg[-1])
            c.line_to(leg[-1][0] + 24, leg[-1][1])
            c.set_line_width((LIMB + extra) * 2)
            c.stroke()
        c.arc(*p["head"], HEAD_R + extra, 0, 7)
        c.fill()
    c.push_group()
    shape(0)
    c.set_operator(cairo.OPERATOR_DEST_OUT)
    shape(-4)
    c.set_operator(cairo.OPERATOR_OVER)
    c.pop_group_to_source()
    c.paint_with_alpha(alpha)


def hood(c, p, k, rgb):
    """머리와 어깨를 덮는 후드 윤곽. k=0 목 뒤에 숨음, 1 머리 위까지."""
    (hx, hy), (nx, ny) = p["head"], p["neck"]
    r, cx, cy = lerp(56, HEAD_R + 24, k), lerp(nx, hx, k), lerp(ny + 46, hy, k)
    c.new_path()
    c.arc(cx, cy, r, 0, 7)
    fill(c, rgb)
    c.move_to(cx - r * 0.96, cy + r * 0.25)
    c.line_to(cx + r * 0.96, cy + r * 0.25)
    c.line_to(nx + lerp(80, 138, k), ny + 90)
    c.line_to(nx - lerp(80, 138, k), ny + 90)
    c.close_path()
    fill(c, rgb)


def draw_blanket(c, p, k):
    """k=0: 침대 위에 놓인 이불, 0.55: 어깨까지, 1: 머리까지 뒤집어쓰고 얼굴만."""
    base, shade, star = (0.42, 0.48, 0.76), (0.33, 0.38, 0.64), (0.62, 0.68, 0.92)
    hx, hy = p["head"]
    nx, ny = p["neck"]
    a, b = clamp(k / 0.55), clamp((k - 0.55) / 0.45)
    left, right = lerp(52, SEAT_X - 168, ease(a)), lerp(232, SEAT_X + 172, ease(a))
    top, peak, bot = lerp(BED - 36, ny - 6, ease(a)), lerp(140, nx, ease(a)), BED + 12
    half = lerp(70, 66, a)

    def dome():
        c.move_to(left + 12, bot)
        c.curve_to(left - 14, bot - (bot - top) * 0.55, peak - half - 26, top, peak, top)
        c.curve_to(peak + half + 26, top, right + 14, bot - (bot - top) * 0.62, right - 12, bot)
        c.close_path()
    c.push_group()
    dome()
    fill(c, base)
    if b >= 0.5:
        hood(c, p, 1.0, base)
    c.set_operator(cairo.OPERATOR_ATOP)                                 # 무늬는 이불 안쪽에만
    rnd = random.Random(3)
    for _ in range(26):
        x, y = rnd.uniform(-0.5, 0.5), rnd.uniform(0, 1)
        c.arc(peak + x * (right - left), lerp(top - 220 * b, bot, y), 4.5, 0, 7)
        fill(c, star, 0.75)
    c.rectangle(left - 40, bot - 24, right - left + 80, 30)
    fill(c, shade)
    if a > 0.3:                                                         # 앞섶 주름
        c.set_line_width(5)
        c.set_line_cap(cairo.LINE_CAP_ROUND)
        c.set_source_rgba(*shade, (a - 0.3) / 0.7)
        for dx in (-70, 24, 92):
            c.move_to(nx + dx * 0.45, ny + 60)
            c.curve_to(nx + dx * 0.7, ny + 110, nx + dx, ny + 130, nx + dx * 1.15, bot - 30)
            c.stroke()
    if b >= 0.5:                                                        # 얼굴 둘레가 밖에서 안으로 오므라든다
        k2 = ease((b - 0.5) / 0.5)
        ox, oy, ro = p["look"] * 16 * k2, lerp(0, 8 + p["look_y"] * 0.6, k2), lerp(HEAD_R + 26, 68, k2)
        for grow, op in ((8 * k2, None), (0, cairo.OPERATOR_DEST_OUT)):
            if op is not None:
                c.set_operator(op)
            c.save()
            c.translate(hx + ox, hy + oy)
            c.scale(1, lerp(1, 0.88, k2))
            c.arc(0, 0, ro + grow, 0, 7)
            c.restore()
            fill(c, shade)
    c.set_operator(cairo.OPERATOR_OVER)
    c.pop_group_to_source()
    c.paint()


def draw_battery(c, x, y, s, level, t, plug=0.0):
    """왼쪽 위가 (x, y). 20% 아래면 빨갛게, 충전 중이면 금색 + 번개."""
    c.save()
    c.translate(x, y)
    c.scale(s, s)
    low = level < 0.2 and plug < 0.5
    col = (0.95, 0.38, 0.38) if low else GOLD if plug >= 0.5 or level < 0.4 else (0.45, 0.80, 0.62)
    rrect(c, 3, 3, 88, 42, 12)
    c.set_line_width(6)
    c.set_source_rgb(0.92, 0.94, 1.0)
    c.stroke()
    rrect(c, 95, 15, 9, 18, 4)
    fill(c, (0.92, 0.94, 1.0))
    blink = 0.45 + 0.55 * (math.sin(t * 7) > -0.2) if low else 1
    rrect(c, 11, 11, max(8, 72 * level), 26, 6)
    fill(c, col, blink)
    if plug > 0:
        c.translate(47, 24)
        c.scale(plug, plug)
        c.move_to(5, -19)
        for q in ((-11, 3), (-2, 3), (-6, 19), (11, -4), (1, -4)):
            c.line_to(*q)
        c.close_path()
        c.set_source_rgb(*INK)
        c.fill()
    c.restore()


def draw_bed(c):
    rrect(c, 26, 1010, 26, 280, 10)                                     # 머리판
    fill(c, (0.30, 0.29, 0.50))
    rrect(c, 40, BED + 40, 366, 56, 12)
    fill(c, (0.24, 0.24, 0.44))
    for x in (60, 372):
        rrect(c, x, BED + 90, 22, GROUND - BED - 90, 5)
        fill(c, (0.20, 0.20, 0.38))
    rrect(c, 44, BED, 362, 58, 18)
    fill(c, (0.70, 0.74, 0.90))
    rrect(c, 44, BED + 32, 362, 26, 12)
    fill(c, (0.58, 0.62, 0.81))
    rrect(c, 54, BED - 46, 118, 54, 24)
    fill(c, (0.86, 0.88, 0.98))


def draw_window(c, q, t):
    """창문. q 만큼 커튼이 열리고 달이 보인다."""
    x0, y0, x1, y1 = WIN
    if q > 0:
        g = cairo.RadialGradient(723, 760, 60, 723, 760, 420)
        g.add_color_stop_rgba(0, 1.0, 0.90, 0.62, 0.22 * q)
        g.add_color_stop_rgba(1, 1.0, 0.90, 0.62, 0)
        c.set_source(g)
        c.rectangle(260, 300, W - 260, GROUND - 300)
        c.fill()
    rrect(c, x0 - 12, y0 - 12, x1 - x0 + 24, y1 - y0 + 24, 14)
    fill(c, (0.27, 0.28, 0.50))
    c.save()
    rrect(c, x0, y0, x1 - x0, y1 - y0, 6)
    c.clip()
    g = cairo.LinearGradient(0, y0, 0, y1)
    g.add_color_stop_rgb(0, 0.055, 0.075, 0.19)
    g.add_color_stop_rgb(1, 0.16, 0.19, 0.40)
    c.set_source(g)
    c.paint()
    rnd = random.Random(9)
    for _ in range(26):
        x, y, r = rnd.uniform(x0, x1), rnd.uniform(y0, y1), rnd.uniform(1.4, 3.2)
        c.arc(x, y, r, 0, 7)
        fill(c, (1, 1, 1), 0.45 + 0.35 * math.sin(t * 1.6 + x))
    g = cairo.RadialGradient(723, 735, 20, 723, 735, 150)
    g.add_color_stop_rgba(0, 1.0, 0.92, 0.65, 0.40)
    g.add_color_stop_rgba(1, 1.0, 0.92, 0.65, 0)
    c.set_source(g)
    c.paint()
    crescent(c, 723, 735, 58)
    c.rectangle(x0, 852, x1 - x0, 10)
    fill(c, (0.27, 0.28, 0.50))
    full = (x1 - x0) / 2 + 2                                           # 커튼
    w = lerp(full, 40, q)
    for side in (0, 1):
        for i in range(4):
            fx = x0 + w * i / 4 if side == 0 else x1 - w * (i + 1) / 4
            c.rectangle(fx, y0, w / 4 + 1, y1 - y0)
            fill(c, (0.30, 0.28, 0.52) if i % 2 else (0.35, 0.33, 0.58))
    c.restore()
    rrect(c, x0 - 26, y0 - 26, x1 - x0 + 52, 12, 6)
    fill(c, (0.46, 0.44, 0.68))


@lru_cache(maxsize=1)
def moonbeam():
    """창에서 바닥으로 번지는 달빛 (흐린 마스크 한 장, 띠가 안 생기게 노이즈를 섞는다)."""
    m = Image.new("L", (W, H), 0)
    ImageDraw.Draw(m).polygon([(700, 610), (700, 920), (430, GROUND), (30, GROUND)], fill=255)
    a = np.asarray(m.filter(ImageFilter.GaussianBlur(46)), np.float64) / 255
    a *= np.clip(1.15 - (np.arange(H)[:, None] - 600) / 900, 0, 1) * 0.17
    a[GROUND:] = 0
    a = np.clip(a * 255 + np.random.default_rng(1).uniform(-0.5, 0.5, a.shape), 0, 255) * (a > 0.002)
    px = np.zeros((H, W, 4), np.uint8)
    for k, v in enumerate((0.70, 0.93, 1.0, 1.0)):                      # BGRA, 알파 곱한 값
        px[..., k] = np.floor(np.round(a) * v)
    return cairo.ImageSurface.create_for_data(px, cairo.FORMAT_ARGB32, W, H), px


@lru_cache(maxsize=1)
def room() -> cairo.ImageSurface:
    s = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H)
    c = cairo.Context(s)
    g = cairo.LinearGradient(0, 0, 0, GROUND)
    g.add_color_stop_rgb(0, 0.040, 0.047, 0.105)
    g.add_color_stop_rgb(1, 0.098, 0.108, 0.225)
    c.set_source(g)
    c.paint()
    for x in range(-20, W, 120):                                        # 옅은 벽지 줄
        c.rectangle(x, 0, 60, GROUND)
        fill(c, (1, 1, 1), 0.012)
    g = cairo.RadialGradient(CX - 150, 150, 40, CX - 150, 620, 760)
    g.add_color_stop_rgba(0, 0.95, 0.72, 0.36, 0.17)
    g.add_color_stop_rgba(0.55, 0.85, 0.66, 0.40, 0.08)
    g.add_color_stop_rgba(1, 0.8, 0.6, 0.4, 0)
    c.set_source(g)
    c.rectangle(0, 0, W, GROUND)
    c.fill()
    rrect(c, 905, 700, 120, 150, 8)                                     # 액자 (버튼 영역이라 장식만)
    fill(c, (0.22, 0.23, 0.42))
    rrect(c, 917, 712, 96, 126, 4)
    fill(c, (0.13, 0.15, 0.30))
    c.arc(965, 775, 22, 0, 7)
    fill(c, SCARF, 0.55)
    for a, x in ((-0.5, 940), (0, 965), (0.5, 990)):                     # 화분
        c.save()
        c.translate(965, 1200)
        c.rotate(a)
        c.scale(0.32, 1)
        c.arc(0, -70, 70, 0, 7)
        c.restore()
        fill(c, (0.24, 0.40, 0.42))
    rrect(c, 925, 1195, 80, 95, 12)
    fill(c, (0.52, 0.40, 0.46))
    g = cairo.LinearGradient(0, GROUND, 0, H)
    g.add_color_stop_rgb(0, 0.135, 0.130, 0.250)
    g.add_color_stop_rgb(0.16, 0.070, 0.072, 0.150)
    g.add_color_stop_rgb(1, 0.033, 0.038, 0.085)
    c.set_source(g)
    c.rectangle(0, GROUND, W, H - GROUND)
    c.fill()
    c.rectangle(0, GROUND - 3, W, 6)
    fill(c, (0.34, 0.35, 0.58))
    return s
