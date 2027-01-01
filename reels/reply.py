"""AI 영상 장면 '답장을 미루는 사람': 쌓이는 메시지 / 엎어 둔 휴대폰(훅) → 1 들었다 내려놓기 → 2 답장 하나와 줄줄이 설명 → 3 시계가 붙는 메시지 → 큰 문장 → 댓글 질문.

plan["reply"] 가 있을 때 build.py 가 부른다. 컷 폴더 규칙과 검사는 family/youngest 와 같고, 캐릭터 컷(달 포함)은 tools/wan/reply_shots.py 가 그린다.
메시지·답장·설명 풍선과 시계는 여기서 시간 t 의 함수로 그린다. 앱 화면을 흉내 내지 않고 풍선과 막대, 점으로만 나타낸다.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import cairo

from . import carry, family, film, youngest
from .carry import CX, GOLD, INK, bubble, ease, pop, ramp, rich, rrect, text, width
from .places import PALE

ASK, HOLD = family.ASK, family.HOLD
SHOTS = (("hook", "hook"), ("hold", "hold"), ("explain", "explain"), ("later", "later"), ("rest", "rest"))
NUMBER = dict(hold=1, explain=2, later=3)
FINAL = ((526, 72), (614, 72), (702, 72))        # 큰 문장 세 줄의 (글자 밑선 y, 크기)
TITLE, CTA = ((304, 98), (412, 98)), 56          # 고정 제목 두 줄
WIDE, TALL, GAP = (236, 158, 262, 190, 244, 146, 214), 52, 9        # 메시지 풍선의 너비, 높이, 사이
PILE = len(WIDE)                                 # 메시지는 모두 일곱: 훅에서 다 쌓이고 그 뒤로는 그대로 남아 있다


class Scene(youngest.Scene):
    ACTS = ["hook", "hold", "explain", "later", "rest", "ask"]
    KEY = "reply"
    NUMBER, TITLE, FINAL = NUMBER, TITLE, FINAL

    def open(self, shots):
        """훅 자막과 나머지 자막, 컷 순서, 머리 자리를 읽는다. shots = ((컷, 시작 act), ...), 마지막 컷은 rest(큰 문장과 질문)."""
        T, after = self.T, shots[1][1]
        self.dir = Path(self.cfg["dir"])
        n = len(self.beats["hook"].words)                                  # 훅 자막은 첫 프레임부터 문장 전체가, 컷이 끝날 때까지
        line, rest = [w for ch in self.chunks for w in ch][:n], [ch for ch in self.chunks if ch[0].start >= T[after] - 0.01]
        cut = self.cfg.get("hook_break", 0)                                # 한 줄에 다 안 들어가는 훅은 둘로 나눈다
        self.lead = [" ".join(w.text for w in line[:cut]), " ".join(w.text for w in line[cut:])] if cut else []
        line[0] = carry.Word(line[0].text, 0.0, line[0].end)
        line[-1] = carry.Word(line[-1].text, line[-1].start, max(line[-1].end, T[after] - 0.3))
        self.hook_words = line
        self.chunks = [ch for ch in rest if ch[0].start < T["rest"] - 0.01]                            # 큰 문장과 질문은 큰 글자가 대신한다
        for act, ns in self.cfg.get("lines", {}).items():                  # 자막을 뜻 단위로 끊는다 (act 마다 줄별 낱말 수)
            ws = [w for ch in self.chunks for w in ch if self.beats[act].start - 0.01 <= w.start <= self.beats[act].end]
            keep = [ch for ch in self.chunks if ch[0] not in ws]
            if sum(ns) == len(ws):
                self.chunks = sorted(keep + [ws[sum(ns[:i]):sum(ns[:i + 1])] for i in range(len(ns))], key=lambda ch: ch[0].start)
        if not cut:
            self.chunks.insert(0, line)
        ends = [T[a] for _, a in shots[1:]] + [self.total]
        self.shots = [(s, T[a], e) for (s, a), e in zip(shots, ends)]
        self.count = {s: len(list((self.dir / s).glob("*.jpg"))) for s, _ in shots}
        self.spots = {s: {int(k): v for f in (self.dir / s).glob("heads-*.json")
                          for k, v in json.loads(f.read_text(encoding="utf-8")).items()} for s, _ in shots}

    def setup(self):
        T = self.T
        self.open(SHOTS)
        first = PILE - self.cfg.get("first", 4)                            # 첫 프레임에 이미 네 개, 나머지는 훅 동안 하나씩 온다
        span = T["hold"] - 1.0
        self.born = [-1.0] * (PILE - first) + [0.35 + span * i / max(first, 1) for i in range(first)]
        self.stuck = self.word("hold", "손가락만", T["hold"] + 1.2)         # 답장 칸이 뜨고 커서만 깜빡인다
        self.sent = self.word("explain", "답하면", T["explain"] + 2.4)      # 답장 하나가 사라지고
        self.pour = self.word("explain", "설명해야", self.sent + 0.9) - 0.25   # 설명이 줄줄이 붙는다
        marks = [self.word("later", w, T["later"] + d) for w, d in (("읽고", 0.5), ("미루고", 1.0), ("미룬", 1.6))]
        last = self.beats["later"].end - 0.35
        self.late = [marks[0], marks[1], marks[1] + 0.3] + [marks[2] + (last - marks[2]) * i / (PILE - 4) for i in range(PILE - 3)]
        self.second = self.word("rest", "오늘은", T["rest"] + 1.8)
        self.third = self.word("rest", "쉬고", self.second + 1.2)
        self.ask = T["ask"] - 0.1

    # ── 메시지 더미 ──────────────────────────────
    def messages(self, t):
        """[(번호, 사각형, 커진 정도, 시계 진하기)]. 새 메시지는 맨 아래에 오고 앞의 것을 밀어 올린다."""
        sid = self.shot(t)[0]
        if sid not in self.cfg["stack"]:
            return []
        x, base = self.cfg["stack"][sid]
        k = [ease((t - b) / 0.26) if sid == "hook" else 1.0 for b in self.born]
        out, y = [], base
        for i in reversed(range(PILE)):
            h = (TALL + GAP) * k[i]
            if k[i] > 0:
                clock = pop(t, self.late[i], 0.26, 1.3) if sid == "later" else 0.0
                sway = 1.6 * math.sin(1.4 * t + 0.3 * i)                   # 제자리에서 아주 조금 숨 쉰다
                out.append((i, (x, y - TALL * k[i] + sway, x + WIDE[i] * k[i], y + sway), k[i], clock))
            y -= h
        return out[::-1]

    def explains(self, t):
        """[(글, 사각형, 커진 정도)]. 답장 하나 뒤에 줄줄이 붙는 설명 풍선."""
        if self.shot(t)[0] != "explain":
            return []
        q, out = self.cfg["explain"], []
        for i, (s, cx, cy) in enumerate(q["say"]):
            k = pop(t, self.pour + i * q.get("step", 0.3), 0.24, 1.3)
            if k > 0:
                w = width(s, q["size"]) + q["size"] * 1.2
                y = cy + 2.0 * math.sin(1.7 * t + 1.3 * i)
                out.append((s, (cx - w / 2, y - q["size"] * 0.86, cx + w / 2, y + q["size"] * 0.86), k))
        return out

    def answer(self, t):
        """답장 풍선 (글, 사각형, 꼬리 끝, 진하기). 1번에서는 비어 있고 커서만 깜빡이고, 2번에서는 떴다가 사라진다."""
        sid = self.shot(t)[0]
        if sid not in self.cfg["answer"]:
            return None
        s, (x0, y0, x1, y1), tip = self.cfg["answer"][sid]
        t0, t1 = (self.stuck - 0.1, 1e9) if sid == "hold" else (self.T["explain"] + 0.3, self.sent + 0.3)
        return (s, (x0, y0, x1, y1), tip, pop(t, t0, 0.26, 1.2) * (1 - ramp(t, t1 - 0.3, t1))) if t0 < t < t1 else None

    def ring(self, t):
        """메시지가 올 때 휴대폰이 울리는 세기 0~1."""
        return max([0.35 * (t % 1.0 < 0.4)] + [1 - ramp(t, b, b + 0.6) for b in self.born if b <= t]) if self.shot(t)[0] == "hook" else 0.0

    # ── 그리기 ───────────────────────────────────
    def draw_message(self, c, i, box, k, clock, t):
        x0, y0, x1, y1 = box
        c.push_group()
        c.save()
        c.translate(x0, y1)
        c.scale(max(k, 0.01), max(k, 0.01))
        w, h = WIDE[i], TALL
        c.new_path()                                                       # 왼쪽 아래가 뾰족한 풍선
        r = 21
        c.move_to(0, 0)
        c.line_to(0, -h + r)
        c.arc(r, -h + r, r, math.pi, 1.5 * math.pi)
        c.arc(w - r, -h + r, r, -0.5 * math.pi, 0)
        c.arc(w - r, -r, r, 0, 0.5 * math.pi)
        c.close_path()
        c.set_line_join(cairo.LINE_JOIN_ROUND)
        c.set_source_rgb(*INK)
        c.fill_preserve()
        c.set_source_rgb(*PALE)
        c.set_line_width(3.6)
        c.stroke()
        if i % 3 == 1:                                                     # 점 셋 또는 글을 대신하는 막대
            for j in range(3):
                c.arc(w / 2 + (j - 1) * 26, -h / 2, 6.5, 0, 7)
                c.fill()
        else:
            bars = (0.70, 0.44) if w > 190 else (0.70,)
            for j, q in enumerate(bars):
                rrect(c, 26, -h / 2 - 5 + (j - (len(bars) - 1) / 2) * 16, (w - 52) * q / 0.70, 9, 4.5)
                c.set_source_rgba(*PALE, 0.80 - 0.25 * j)
                c.fill()
        c.restore()
        c.pop_group_to_source()
        c.paint_with_alpha(min(k * 1.4, 1))
        if clock > 0:
            self.draw_clock(c, x1 + 33, (y0 + y1) / 2, 19 * clock, t - self.late[i], i)

    def draw_clock(self, c, x, y, r, u, i=0):
        """작은 시계. 긴바늘이 빠르게 돌아 시간이 지나간다."""
        c.new_path()
        c.arc(x, y, r, 0, 7)
        c.set_source_rgb(*INK)
        c.fill_preserve()
        c.set_source_rgb(*GOLD)
        c.set_line_width(3.4)
        c.stroke()
        c.set_line_cap(cairo.LINE_CAP_ROUND)
        for a, q in ((2.4 * u + 0.8 * i, 0.68), (0.2 * u + 1.1 * i, 0.44)):
            c.move_to(x, y)
            c.line_to(x + r * q * math.sin(a), y - r * q * math.cos(a))
            c.stroke()

    def draw_ring(self, c, t):
        """울리는 휴대폰 양옆의 떨림 선."""
        k = self.ring(t)
        x, y, w, h = self.cfg["ring"]
        for side in (-1, 1):
            for j in (0, 1):
                q = h * (0.24 + 0.10 * j)
                X = x + side * (w / 2 + 20 + 20 * j + 5 * math.sin(26 * t))
                c.move_to(X, y - q)
                c.curve_to(X + side * 12, y - q * 0.4, X + side * 12, y + q * 0.4, X, y + q)
                c.set_line_cap(cairo.LINE_CAP_ROUND)
                c.set_line_width(5)
                c.set_source_rgba(*PALE, k * (0.9 - 0.35 * j))
                c.stroke()

    def tag(self, t):
        """가장 오래된 메시지 옆의 '3시간 전' (글, x, 밑선 y, 크기): 대본의 '세 시간 전' 과 같은 수."""
        if self.shot(t)[0] != "hook" or not self.cfg.get("ago"):
            return None
        _, (x0, y0, x1, y1), _, _ = self.messages(t)[0]
        return self.cfg["ago"], x1 + 66, (y0 + y1) / 2 + 13, 36

    def cta(self):
        w = max(width(s.replace("*", ""), CTA) for s in self.cfg["cta"]) + 88
        y = self.cfg.get("cta_y", 1392)
        return CX - w / 2, y, CX + w / 2, y + 190

    def draw(self, c, t):
        cur = self.shot(t)
        sid = cur[0]
        self.paint(c, cur, t)
        dim = self.dark(t)
        if dim > 0:
            c.set_source_rgba(*film.NIGHT, 0.94 * dim)
            c.paint()
        c.push_group()
        self.draw_bubbles(c, sid, t)
        c.pop_group_to_source()
        c.paint_with_alpha(1 - dim)
        if sid in self.NUMBER:
            k = max(pop(t, cur[1], 0.3), 0.01)
            c.save()
            c.translate(112, 505)
            c.scale(k, k)
            text(c, str(self.NUMBER[sid]), 0, 56, 150, GOLD, lit=True)
            c.restore()
        if sid == "rest" and t < self.ask + 0.1:
            out = 1 - ramp(t, self.ask - 0.2, self.ask)
            for line, (y, size), t0 in zip(self.cfg["final"], self.FINAL, (self.T["rest"], self.second, self.third)):
                if (a := ramp(t, t0 - 0.05, t0 + 0.2) * out) > 0:
                    rich(c, line, CX, y + 14 * (1 - ramp(t, t0 - 0.05, t0 + 0.25)), size, a)
        for line, (y, size) in zip(self.cfg["title"], self.TITLE):              # 고정 제목
            rich(c, line, CX, y, size)
        if sid == "hook" and self.lead:
            self.draw_lead(c, t)
        elif sid != "rest":
            film.plated_sub(c, self, t)
        if t >= self.ask:
            x0, y0, x1, y1 = self.cta()
            c.push_group()
            bubble(c, x0, y0, x1, y1, None, None)
            for i, s in enumerate(self.cfg["cta"]):
                rich(c, s, CX, y0 + 78 + 74 * i, CTA)
            c.restore()
            c.pop_group_to_source()
            c.paint_with_alpha(ramp(t, self.ask, self.ask + 0.2))

    def draw_bubbles(self, c, sid, t):
        if sid == "hook":
            self.draw_ring(c, t)
        for q in self.messages(t):
            self.draw_message(c, *q, t)
        if g := self.tag(t):
            s, x, y, size = g
            self.draw_clock(c, x - 28, y - 13, 19, t * 0.25, 2)
            text(c, s, x + width(s, size) / 2, y, size, GOLD)
        size = self.cfg["explain"]["size"]
        for s, (x0, y0, x1, y1), k in self.explains(t):
            c.save()
            c.translate((x0 + x1) / 2, (y0 + y1) / 2)
            c.scale(k, k)
            rrect(c, (x0 - x1) / 2, (y0 - y1) / 2, x1 - x0, y1 - y0, 28)
            c.set_source_rgb(*INK)
            c.fill_preserve()
            c.set_source_rgb(*PALE)
            c.set_line_width(3.6)
            c.stroke()
            text(c, s, 0, 0.35 * size, size)
            c.restore()
        if a := self.answer(t):
            s, (x0, y0, x1, y1), tip, k = a
            c.push_group()
            bubble(c, x0, y0, x1, y1, tip, min(max(tip[0], x0 + 60), x1 - 60), max(k, 0.01))
            if s:
                text(c, s, (x0 + x1) / 2, (y0 + y1) / 2 + 17, 48)
            elif (t - self.stuck) % 0.9 < 0.55:                            # 빈 답장 칸: 커서만 깜빡인다
                rrect(c, x0 + 40, (y0 + y1) / 2 - 24, 7, 48, 3)
                c.set_source_rgb(*GOLD)
                c.fill()
            c.restore()
            c.pop_group_to_source()
            c.paint_with_alpha(min(k * 1.3, 1))

    def lead_box(self):
        w = max(width(s.rstrip(".,"), 56) for s in self.lead) + 72
        return CX - w / 2, 1330, CX + w / 2, 1498

    def draw_lead(self, c, t):
        """두 줄짜리 훅 자막: 첫 프레임부터 전부 떠 있고, 말하는 낱말만 노랗다."""
        x0, y0, x1, y1 = self.lead_box()
        rrect(c, x0, y0, x1 - x0, y1 - y0, 30)
        c.set_source_rgba(*film.NIGHT, 0.66)
        c.fill()
        i = 0
        for j, s in enumerate(self.lead):
            ws = s.split()
            now = [k for k, w in enumerate(self.hook_words[i:i + len(ws)]) if w.start <= t < w.end + 0.05]
            i += len(ws)
            ws = [w.rstrip(".,") for w in ws]
            rich(c, " ".join(f"*{w}*" if k in now[-1:] else w for k, w in enumerate(ws)), CX, y0 + 68 + 72 * j, 56)

    # ── 검사 ─────────────────────────────────────
    def key_times(self):
        T = self.T
        return [("첫 프레임", 0.0), ("훅 끝", T["hold"] - 0.25), ("[1] 들기", T["hold"] + 0.9), ("[1] 멈춤", T["explain"] - 0.25), ("[2] 답장", self.sent - 0.4), ("[2] 설명", T["later"] - 0.25),
                ("[3] 앞", T["later"] + 1.1), ("[3] 끝", T["rest"] - 0.25), ("큰 문장 앞", self.second - 0.2), ("큰 문장", self.ask - 0.4), ("질문", self.ask + 1.0), ("끝", self.total - 0.05)]

    def layout(self, t):
        sid, r = self.shot(t)[0], {}
        w = max(width(s.replace("*", ""), z) for s, (_, z) in zip(self.cfg["title"], self.TITLE)) / 2
        r["제목"] = (CX - w, 220, CX + w, 434)
        if sid in self.NUMBER:
            r["숫자"] = (70, 446, 156, 566)
        r |= self.boxes(t)
        if sid == "rest" and t < self.ask:
            w = max(width(s.replace("*", ""), z) for s, (_, z) in zip(self.cfg["final"], self.FINAL)) / 2
            (top, a), (low, b) = self.FINAL[0], self.FINAL[-1]
            r["큰 문장"] = (CX - w, top - 0.89 * a, CX + w, low + 0.25 * b)
        elif sid == "hook" and self.lead:
            r["자막"] = self.lead_box()
        elif any(ch[0].start - 0.04 <= t < ch[-1].end + 0.22 for ch in self.chunks):
            r["자막"] = (CX - 385, 1330, CX + 385, 1422)
        if t >= self.ask:
            r["질문"] = self.cta()
        return r

    def boxes(self, t):
        """이 편에만 있는 것들의 자리."""
        r = {}
        for i, (x0, y0, x1, y1), _, clock in self.messages(t):
            r[f"메시지{i + 1}"] = (x0, y0, x1 + (56 if clock else 0), y1)
        if g := self.tag(t):
            r["3시간 전"] = (g[1] - 50, g[2] - 34, g[1] + width(g[0], g[3]), g[2] + 8)
        for i, (s, b, _) in enumerate(self.explains(t)):
            r[f"설명{i + 1} {s}"] = b
        if a := self.answer(t):
            r["답장"] = a[1]
        if self.shot(t)[0] == "hook":
            x, y, w, h = self.cfg["ring"]
            r["휴대폰"] = (max(x - w / 2 - 50, 24), y - h / 2, x + w / 2 + 50, y + h / 2)
        return r

    def rules(self):
        """이 편에만 있는 규칙: 어긴 것의 설명을 돌려준다."""
        if (n := len(self.messages(self.T["hold"] - 0.1))) != PILE:
            return [f"훅이 끝날 때 메시지가 {n}개: 다음 컷의 {PILE}개와 다름"]
        return []

    def audit(self, fps=60):
        skip = ("마지막 문장이", "댓글 질문이", "큰 문장이")
        bad = [b for b in family.Scene.audit(self, fps) if not b.startswith(skip)]
        if self.ask - 0.2 - self.third < HOLD - 0.6:                       # 세 줄이 다 뜬 뒤 (첫 줄은 그보다 3초 먼저 뜬다)
            bad.append("큰 문장이 다 뜬 뒤 너무 짧음: gap 을 늘리세요")
        if self.total - self.ask < ASK:
            bad.append("댓글 질문이 3초보다 짧음: tail 을 늘리세요")
        return [b.replace("family_shots", f"{self.KEY}_shots") for b in bad + self.rules()]
