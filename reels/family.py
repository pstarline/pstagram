"""AI 영상 장면 '집에서 제일 어른': 모두가 기대는 사람 → 1 달래기·알아채기 → 2 "괜찮아" → 3 철들었네 → 혼자 → 큰 문장과 댓글 질문.

plan["family"] 가 있을 때 build.py 가 부른다. 컷은 places 와 같은 폴더 규칙이고 글자는 여기서 얹는다.
여러 명이 나오는 컷(hook, soothe, parents, kid, moon)은 tools/wan/family_shots.py 가 비트 길이에 맞춰 그리고,
머리 자리(heads-*.json)도 함께 남겨 글자와 겹치는지 장면마다 검사한다. 혼자인 컷(alone, tie)은 Wan 이 움직인다.
"""
from __future__ import annotations

import json
from pathlib import Path

import cairo

from . import carry, film, places
from .carry import CX, FPS, GOLD, bubble, clamp, lerp, pop, ramp, rich, text, width
from .places import PALE

ASK, HOLD = 3.0, 2.0                            # 댓글 질문이 떠 있는 최소 시간, 큰 문장이 다 뜬 뒤 머무는 최소 시간(초)
SHOTS = (("hook", "hook"), ("soothe", "soothe"), ("parents", "parents"), ("alone", "fine"), ("kid", "kid"), ("moon", "turn"), ("tie", "daughter"))
NUMBER = dict(soothe=1, parents=1, alone=2, kid=3)


class Scene(places.Scene):
    ACTS = [a for _, a in SHOTS]
    KEY = "family"

    def setup(self):
        T = self.T
        self.dir = Path(self.cfg["dir"])
        n = len(self.beats["hook"].words)                                  # 훅 자막은 첫 프레임부터 문장 전체가, 컷이 끝날 때까지
        line, rest = [w for ch in self.chunks for w in ch][:n], [ch for ch in self.chunks if ch[0].start >= T["soothe"] - 0.01]
        line[0] = carry.Word(line[0].text, 0.0, line[0].end)
        line[-1] = carry.Word(line[-1].text, line[-1].start, max(line[-1].end, T["soothe"] - 0.3))
        self.chunks = [line] + rest
        ends = [T[a] for _, a in SHOTS[1:]] + [self.total]
        self.shots = [(s, T[a], e) for (s, a), e in zip(SHOTS, ends)]
        self.count = {s: len(list((self.dir / s).glob("*.jpg"))) for s, _ in SHOTS}
        self.spots = {}
        for s, _ in SHOTS:
            self.spots[s] = {int(k): v for f in (self.dir / s).glob("heads-*.json")
                             for k, v in json.loads(f.read_text(encoding="utf-8")).items()}
        self.second = self.word("daughter", "그냥", T["daughter"] + 1.0)
        self.ask = self.beats["daughter"].end + 0.15

    def talk(self, t):
        sid, a, b = self.shot(t)
        out, hs = [], self.raw_heads(t)
        for sh, who, s, act, word, late, gone, cx, y, size in self.cfg["say"]:
            if sh != sid:
                continue
            t0 = (self.word(act, word, a) if word else a) + late
            t1 = t0 + gone if gone else 1e9
            if t0 <= t < t1:
                x, hy, r = hs.get(who) or hs["주인공"]
                w, h = width(s, size) + size * 1.35, size * 1.75
                x0 = clamp(cx - w / 2, 30, places.SAFE_R + 60 - w)
                out.append((s, (x0, y, x0 + w, y + h), (clamp(x, x0 + 20, x0 + w - 20), min(hy - r - 12, y + h + 60)),
                            pop(t, t0, 0.24, 1.25) * (1 - ramp(t, t1 - 0.12, t1)), GOLD if who == "주인공" else PALE, size))
        return out

    def cta(self):
        w = width(self.cfg["cta"].replace("🌙", ""), 56) + 216
        return CX - w / 2, 1430, CX + w / 2, 1546

    def draw(self, c, t):
        cur = self.shot(t)
        self.paint(c, cur, t)
        if (k := self.dark(t)) > 0:
            c.set_source_rgba(*film.NIGHT, 0.94 * k)
            c.paint()
        sid = cur[0]
        for q in self.talk(t):
            self.say(c, *q)
        if n := NUMBER.get(sid):
            s = 1.0 if sid == "parents" else max(pop(t, cur[1], 0.3), 0.01)  # 1번은 두 컷에 걸쳐 있다
            c.save()
            c.translate(112, 505)
            c.scale(s, s)
            text(c, str(n), 0, 56, 150, GOLD, lit=True)
            c.restore()
        if sid == "tie":
            self.draw_end(c, t)
        rich(c, self.cfg["title"], CX, 366, 116)                           # 고정 제목
        if t < self.T["daughter"] - 0.05:
            film.plated_sub(c, self, t)

    def draw_end(self, c, t):
        for line, y, size, t0 in zip(self.cfg["final"], (530, 638), (76, 84), (self.T["daughter"], self.second)):
            if (a := ramp(t, t0 - 0.05, t0 + 0.2)) > 0:
                rich(c, line, CX, y + 14 * (1 - ramp(t, t0 - 0.05, t0 + 0.25)), size, a)
        if t >= self.ask:
            x0, y0, x1, y1 = self.cta()
            bubble(c, x0, y0, x1, y1, None, None)
            left, right = (s.strip() for s in self.cfg["cta"].split("🌙"))
            wl, wr = width(left, 56), width(right, 56)
            x = CX - (wl + wr + 116) / 2
            text(c, left, x + wl / 2, y0 + 78, 56)
            crescent(c, x + wl + 60, y0 + 57, 30)
            text(c, right, x + wl + 116 + wr / 2, y0 + 78, 56)
            c.restore()

    # ── 검사 ─────────────────────────────────────
    def key_times(self):
        out = [("첫 프레임", 0.0)]
        for sid, a, b in self.shots:
            out += [(f"{sid} 앞", lerp(a, b, 0.42)), (f"{sid} 끝", b - 0.2)]
        return out

    def layout(self, t):
        sid, r = self.shot(t)[0], {}
        w = width(self.cfg["title"].replace("*", ""), 116) / 2
        r["제목"] = (CX - w, 262, CX + w, 392)
        if sid in NUMBER:
            r["숫자"] = (70, 446, 156, 566)
        for i, q in enumerate(self.talk(t)):
            r[f"말풍선{i + 1}"] = q[1]
        if sid == "tie":
            w = max(width(s.replace("*", ""), z) for s, z in zip(self.cfg["final"], (76, 84))) / 2
            r["큰 문장"] = (CX - w, 462, CX + w, 664)
            if t >= self.ask:
                r["질문"] = self.cta()
        elif any(ch[0].start - 0.04 <= t < ch[-1].end + 0.22 for ch in self.chunks):
            r["자막"] = (CX - 385, 1330, CX + 385, 1422)
        return r

    def raw_heads(self, t):
        sid, a, _ = self.shot(t)
        n = len(self.spots[sid])
        if n:
            return self.spots[sid][min(int(max(t - a, 0) * FPS), n - 1) + 1]
        return {"주인공": self.cfg["heads"][sid]}

    def heads(self, t):
        z = self.zoom(self.shot(t), t)
        return {n: (CX + (x - CX) * z, 900 + (y - 900) * z, r * z) for n, (x, y, r) in self.raw_heads(t).items()}

    def audit(self, fps=60):
        bad = [b for b in super().audit(fps) if not b.startswith("마지막 문장이")]
        if self.total - self.second < HOLD + 0.5:
            bad.append("마지막 문장이 너무 짧게 떠 있음: tail 을 늘리세요")
        if self.total - self.ask < ASK:
            bad.append("댓글 질문이 3초보다 짧음: tail 을 늘리세요")
        for sid, a, b in self.shots:
            if self.spots[sid] and self.count[sid] < (b - a) * FPS:
                bad.append(f"{sid} 컷이 비트보다 짧음: family_shots.py 를 다시 돌리세요")
        return bad


def crescent(c, x, y, r):
    c.push_group()
    c.new_path()                                                           # 앞에 쓴 글자 끝에서 선이 이어지지 않게
    c.arc(x, y, r, 0, 7)
    c.set_source_rgb(*GOLD)
    c.fill()
    c.set_operator(cairo.OPERATOR_DEST_OUT)
    c.arc(x + r * 0.46, y - r * 0.22, r * 0.84, 0, 7)
    c.fill()
    c.pop_group_to_source()
    c.paint()
