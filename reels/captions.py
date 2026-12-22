"""자막(ASS): /ig-reel 규칙대로 두 층.

- 화면 텍스트(on-screen): 대사와 별도로 쓴 6단어 이하 카드. 첫 프레임부터 훅 카드가 떠 있다.
- 번인 자막(body captions): Submagic/Hormozi 스타일 1~2단어, 현재 단어 강조 + 팝.

인스타 UI 안전 영역(1080x1920): y 230~1440 안쪽, 오른쪽 230px 비움.
"""
from __future__ import annotations

from .tts import Word

W, H = 1080, 1920
SAFE_TOP, SAFE_BOTTOM, SAFE_RIGHT = 230, 1440, 230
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
    cap_mv = H - SAFE_BOTTOM + 40          # 자막 아랫선이 y=1400 근처
    hook_mv = SAFE_TOP + 120
    card_mv = SAFE_TOP + 330
    return f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{font},92,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,7,3,2,70,{SAFE_RIGHT},{cap_mv},1
Style: Hook,{font},96,&H00000000,&H00000000,&H00FFFFFF,&H00000000,-1,0,0,0,100,100,0,0,3,24,0,8,70,{SAFE_RIGHT},{hook_mv},1
Style: Card,{font},118,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,-1,0,0,0,100,100,-2,0,1,8,4,8,70,{SAFE_RIGHT},{card_mv},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def build_ass(words: list[Word], font: str, cards: list[tuple[float, float, str]] | None = None) -> str:
    """cards: (start, end, text). 첫 카드(훅)는 흰 박스 스타일."""
    lines = [header(font)]
    for k, (s, e, text) in enumerate(cards or []):
        if not text.strip():
            continue
        style = "Hook" if k == 0 else "Card"
        fx = "" if k == 0 else "{\\fad(120,0)}"
        lines.append(f"Dialogue: 1,{ts(s)},{ts(e)},{style},,0,0,0,,{fx}{esc(text)}")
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
