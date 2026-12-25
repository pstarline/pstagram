"""설치한 instagram-agent-skill 의 파이썬 도구를 그대로 호출하는 래퍼 + 한국어 보정.

스킬 도구는 영어 정규식 기반이라:
- hookscore.py: 훅의 영어 직역(gloss_en)으로 점수 (참조 원본 훅은 원래 영어라 그대로)
- humanize.py: 보이지 않는 문자/타이포 정리는 언어 무관 → 한국어 캡션에도 그대로 사용
- caption.py: 한글 해시태그/숫자를 못 읽어서, 같은 항목을 한국어로 다시 검사 (caption_lint_ko)
"""
from __future__ import annotations

import json
import re
import subprocess
import sys

from .config import ROOT

SKILLS = ROOT / ".claude" / "skills"
HASHTAG_CAP = 5        # 2025-12-18 부터 게시물당 해시태그 5개 (스킬 README)
FEED_WINDOW = 125      # 피드에서 '... 더 보기' 전에 보이는 글자 수


def _py(script: str, *args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SKILLS / script), *args], input=stdin,
                          capture_output=True, text=True)


def hookscore(lines: list[str]) -> list[dict]:
    r = _py("ig-reel/hookscore.py", "-", "--json", stdin="\n".join(lines) + "\n")
    if not r.stdout.strip():
        raise RuntimeError(f"hookscore 실패: {r.stderr[-400:]}")
    data = json.loads(r.stdout)
    if isinstance(data, dict):  # 훅이 하나면 리스트가 아니라 객체 하나
        data = [data]
    by_hook = {d["hook"]: d for d in data}
    return [by_hook.get(l.strip(), {"score": 0, "verdict": "?", "weakest": "?", "flags": []}) for l in lines]


def humanize(text: str) -> tuple[str, dict]:
    r = _py("ig-human/humanize.py", "-", "--json", stdin=text)
    if r.returncode != 0 or not r.stdout.strip():
        return text, {"error": r.stderr[-300:]}
    d = json.loads(r.stdout)
    return d.get("text", text), d.get("report", {})


def detect(text: str) -> str:
    return _py("ig-human/detect.py", "-", stdin=text).stdout


HASHTAG_RE = re.compile(r"#[\w가-힣]+")
NUM_RE = re.compile(r"\d|[일이삼사오육칠팔구십백천만](?:\s?)(?:가지|개|분|초|시간|일|주|달|년|배|번|명|원|%)"
                    r"|한\s?(?:가지|개|번|달|주)|두\s?(?:가지|개|번)|세\s?(?:가지|개|번)")
ASK_RE = re.compile(r"댓글|저장|팔로우|공유|DM|디엠|적어\s?(?:주|보)|남겨|알려\s?주")


def caption_lint_ko(caption: str, hashtags: list[str]) -> list[tuple[str, str, str]]:
    """(PASS|WARN|FAIL, 항목, 설명) 목록. caption.py 의 검사 항목을 한국어에 맞춘 것."""
    out = []
    body = caption.strip()
    first = body.split("\n", 1)[0]
    window = body[:FEED_WINDOW]
    total = len(body) + sum(len(h) + 2 for h in hashtags)
    out.append(("PASS" if total <= 2200 else "FAIL", "LENGTH", f"{total} / 2200자"))
    out.append(("PASS" if len(first) <= FEED_WINDOW else "WARN", "FIRST LINE",
                f"첫 줄 {len(first)}자" + ("" if len(first) <= FEED_WINDOW else f", {FEED_WINDOW}자에서 잘림")))
    out.append(("PASS" if NUM_RE.search(window) else "WARN", "HOOK IS CONCRETE",
                "보이는 구간에 숫자/구체 표현 있음" if NUM_RE.search(window) else "더보기 전 구간에 숫자·구체 표현이 없음"))
    inline = HASHTAG_RE.findall(body)
    n = len(hashtags) + len(inline)
    out.append(("PASS" if n <= HASHTAG_CAP else "FAIL", "HASHTAGS", f"{n}개 (상한 {HASHTAG_CAP})"))
    sentences = [s for s in re.split(r"(?<=[.!?。])\s+|\n+", body) if s.strip()]
    asks = sum(1 for s in sentences if ASK_RE.search(s))  # 단어가 아니라 요청 문장 수
    out.append(("PASS" if asks == 1 else "WARN", "ONE ASK", f"요청 {asks}개 (1개 권장)"))
    return out


def feed_preview(caption: str) -> str:
    w = caption.strip()[:FEED_WINDOW]
    more = " ... 더 보기" if len(caption.strip()) > FEED_WINDOW else ""
    return f"┌ 피드에 보이는 부분 ─────────\n│ {w.replace(chr(10), chr(10) + '│ ')}{more}\n└──────────────────────────"
