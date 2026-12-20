"""Submagic / Hormozi 스타일 자막(ASS): 1~2단어씩 크게, 현재 단어 강조 + 팝 애니메이션."""
from __future__ import annotations

from .voice import Word

W, H = 1080, 1920
HIGHLIGHT = "&H0000E5FF&"  # ASS 는 &HBBGGRR → 골드 옐로우
SENT_END = (".", "?", "!", "…", ",", "。")


def ts(t: float) -> str:
    t = max(t, 0.0)
    cs = int(round(t * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def esc(s: str) -> str:
    return s.replace("\\", "＼").replace("{", "(").replace("}", ")").replace("\n", " ")


def display(word: str) -> str:
    return word.rstrip(".,。")


def chunk_words(words: list[Word], max_words: int = 2, max_chars: int = 12) -> list[list[Word]]:
    chunks: list[list[Word]] = []
    cur: list[Word] = []
    for w in words:
        cur_len = sum(len(x.text) for x in cur)
        if cur and (len(cur) >= max_words or cur_len + len(w.text) > max_chars):
            chunks.append(cur)
            cur = []
        cur.append(w)
        if w.text.endswith(SENT_END):
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    return chunks


def header(font: str) -> str:
    return f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{font},96,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,7,3,2,60,60,560,1
Style: Hook,{font},76,&H00000000,&H00000000,&H00FFFFFF,&H00000000,-1,0,0,0,100,100,0,0,3,20,0,8,80,80,260,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def build_ass(words: list[Word], font: str, hook_text: str = "", hook_secs: float = 3.0) -> str:
    lines = [header(font)]
    if hook_text:
        lines.append(f"Dialogue: 1,{ts(0)},{ts(hook_secs)},Hook,,0,0,0,,"
                     f"{{\\fad(0,250)}}{esc(hook_text)}")
    chunks = chunk_words(words)
    for ci, ch in enumerate(chunks):
        nxt = chunks[ci + 1][0].start if ci + 1 < len(chunks) else ch[-1].end + 0.6
        chunk_end = min(ch[-1].end + 0.25, nxt) if nxt > ch[-1].end else nxt
        for wi, w in enumerate(ch):
            start = w.start
            end = ch[wi + 1].start if wi + 1 < len(ch) else chunk_end
            if end <= start:
                continue
            parts = []
            for k, x in enumerate(ch):
                t = esc(display(x.text))
                parts.append(f"{{\\c{HIGHLIGHT}}}{t}{{\\c&H00FFFFFF&}}" if k == wi else t)
            pop = "{\\fscx82\\fscy82\\t(0,90,\\fscx100\\fscy100)}" if wi == 0 else ""
            lines.append(f"Dialogue: 0,{ts(start)},{ts(end)},Cap,,0,0,0,,{pop}{' '.join(parts)}")
    return "\n".join(lines) + "\n"
