"""AI 영상 장면 '문밖의 막내': 웃는 가족 / 문밖에서 듣는 막내 → 1 혼자만 물음표 → 2 닫히는 문 → 3 빈 식탁 → 큰 문장 → 열리는 문과 댓글 질문.

plan["youngest"] 가 있을 때 build.py 가 부른다. 컷 폴더 규칙·말풍선·머리 자리 검사는 family 와 같다.
hook, later, kid, table, tell 은 tools/wan/youngest_shots.py 가 비트 길이에 맞춰 그리고, grown 은 Wan 이 움직인다.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import cairo

from . import carry, family, film
from .carry import CX, GOLD, bubble, pop, ramp, rich, text, width

ASK, HOLD = family.ASK, family.HOLD
SHOTS = tuple((s, s) for s in ("hook", "later", "kid", "table", "grown", "tell"))
NUMBER = dict(later=1, kid=2, table=3)
FINAL = ((530, 74), (638, 84))                   # 큰 문장 두 줄의 (글자 밑선 y, 크기)
CTA = 48


class Scene(family.Scene):
    ACTS = [a for _, a in SHOTS]
    KEY = "youngest"

    def setup(self):
        T = self.T
        self.dir = Path(self.cfg["dir"])
        n = len(self.beats["hook"].words)                                  # 훅 자막은 첫 프레임부터 문장 전체가, 컷이 끝날 때까지
        line, rest = [w for ch in self.chunks for w in ch][:n], [ch for ch in self.chunks if ch[0].start >= T["later"] - 0.01]
        line[0] = carry.Word(line[0].text, 0.0, line[0].end)
        line[-1] = carry.Word(line[-1].text, line[-1].start, max(line[-1].end, T["later"] - 0.3))
        rest = [ch for ch in rest if not T["grown"] - 0.01 <= ch[0].start < T["tell"] - 0.01]          # 이 문장은 큰 글자가 대신한다
        last = [w for ch in rest if ch[0].start >= T["tell"] - 0.01 for w in ch]
        last[-1] = carry.Word(last[-1].text, last[-1].start, self.total)   # 마지막 문장은 질문과 함께 끝까지 남는다
        self.chunks = [line] + [ch for ch in rest if ch[0].start < T["tell"] - 0.01] + [last]
        ends = [T[a] for _, a in SHOTS[1:]] + [self.total]
        self.shots = [(s, T[a], e) for (s, a), e in zip(SHOTS, ends)]
        self.count = {s: len(list((self.dir / s).glob("*.jpg"))) for s, _ in SHOTS}
        self.spots = {s: {int(k): v for f in (self.dir / s).glob("heads-*.json")
                          for k, v in json.loads(f.read_text(encoding="utf-8")).items()} for s, _ in SHOTS}
        self.puzzled = T["later"] + self.cfg["marks"]["only"] + 0.12       # 막내 머리 위 물음표
        self.second = self.word("grown", "혼자", T["grown"] + 1.4)
        self.ask = T["tell"] + 0.3

    def question(self, t):
        """물음표의 (가운데 x, 밑선 y, 커진 정도). 막내 머리를 따라다닌다."""
        if self.shot(t)[0] != "later" or t < self.puzzled:
            return None
        x, y, r = self.raw_heads(t)["주인공"]
        return x + 8, y - r - 34 + 5 * math.sin((t - self.puzzled) * 3.2), pop(t, self.puzzled, 0.3, 1.25)

    def cta(self):
        w = width(self.cfg["cta"], CTA) + 72
        return CX - w / 2, 1436, CX + w / 2, 1544

    def draw(self, c, t):
        cur = self.shot(t)
        self.paint(c, cur, t)
        if (k := self.dark(t)) > 0:
            c.set_source_rgba(*film.NIGHT, 0.94 * k)
            c.paint()
        sid = cur[0]
        for q in self.talk(t):
            self.say(c, *q)
        marks = [(112, 561, 150, str(NUMBER[sid]), max(pop(t, cur[1], 0.3), 0.01))] if sid in NUMBER else []
        if q := self.question(t):
            marks.append((q[0], q[1], 168, "?", max(q[2], 0.01)))
        for x, y, size, s, k in marks:                                     # 노란 숫자와 물음표
            c.save()
            c.translate(x, y)
            c.scale(k, k)
            text(c, s, 0, 0, size, GOLD, lit=True)
            c.restore()
        if sid == "grown":
            g = cairo.LinearGradient(0, 390, 0, 760)                       # 밝은 문 위에서도 큰 글자가 읽히게 그 높이만 어둡게
            for o, m in ((0, 0), (0.22, 0.74), (0.72, 0.74), (1, 0)):
                g.add_color_stop_rgba(o, *film.NIGHT, m)
            c.set_source(g)
            c.rectangle(0, 390, carry.W, 370)
            c.fill()
            for line, (y, size), t0 in zip(self.cfg["final"], FINAL, (self.T["grown"], self.second)):
                if (a := ramp(t, t0 - 0.05, t0 + 0.2)) > 0:
                    rich(c, line, CX, y + 14 * (1 - ramp(t, t0 - 0.05, t0 + 0.25)), size, a)
        rich(c, self.cfg["title"], CX, 366, 116)                           # 고정 제목
        if sid != "grown":
            film.plated_sub(c, self, t)
        if t >= self.ask:
            x0, y0, x1, y1 = self.cta()
            c.push_group()
            bubble(c, x0, y0, x1, y1, None, None)
            text(c, self.cfg["cta"], CX, y0 + 71, CTA)
            c.restore()
            c.pop_group_to_source()
            c.paint_with_alpha(ramp(t, self.ask, self.ask + 0.2))

    # ── 검사 ─────────────────────────────────────
    def layout(self, t):
        sid, r = self.shot(t)[0], {}
        w = width(self.cfg["title"].replace("*", ""), 116) / 2
        r["제목"] = (CX - w, 262, CX + w, 392)
        if sid in NUMBER:
            r["숫자"] = (70, 446, 156, 566)
        for i, q in enumerate(self.talk(t)):
            r[f"말풍선{i + 1}"] = q[1]
        if q := self.question(t):
            r["물음표"] = (q[0] - 48, q[1] - 126, q[0] + 48, q[1] + 6)
        if sid == "grown":
            w = max(width(s.replace("*", ""), z) for s, (_, z) in zip(self.cfg["final"], FINAL)) / 2
            r["큰 문장"] = (CX - w, 462, CX + w, 664)
        elif any(ch[0].start - 0.04 <= t < ch[-1].end + 0.22 for ch in self.chunks):
            r["자막"] = (CX - 385, 1330, CX + 385, 1422)
        if t >= self.ask:
            r["질문"] = self.cta()
        return r

    def audit(self, fps=60):
        bad = [b for b in super().audit(fps) if not b.startswith(("마지막 문장이", "댓글 질문이"))]
        if self.T["tell"] - self.second < HOLD:
            bad.append("큰 문장이 2초보다 짧게 떠 있음: gap 을 늘리세요")
        if self.total - self.ask < ASK:
            bad.append("댓글 질문이 3초보다 짧음: tail 을 늘리세요")
        return [b.replace("family_shots", "youngest_shots") for b in bad]
