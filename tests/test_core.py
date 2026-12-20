"""유료 API 를 부르지 않는 단위 테스트 + ffmpeg 렌더 스모크 테스트."""
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

from reels import analyze, captions, discover, render, voice
from reels.media import duration


# ── discover ──────────────────────────────────────
TIKTOK_ITEM = {
    "id": "735", "text": "Stop doing this every morning", "webVideoUrl": "https://www.tiktok.com/@a/video/735",
    "playCount": 2_000_000, "diggCount": 150_000, "shareCount": 20_000, "commentCount": 3000,
    "videoMeta": {"duration": 32}, "createTimeISO": "2026-12-10T10:00:00.000Z",
}
IG_ITEM = {
    "shortCode": "Cxyz", "url": "https://www.instagram.com/reel/Cxyz/", "caption": "3 habits",
    "videoPlayCount": 900_000, "likesCount": 40_000, "commentsCount": 800, "videoDuration": 21.5,
    "videoUrl": "https://cdn.example/v.mp4", "timestamp": "2026-12-15T00:00:00.000Z", "type": "Video",
}


def test_normalize_tiktok_and_instagram():
    t = discover.normalize(TIKTOK_ITEM)
    assert (t.platform, t.views, t.likes, t.duration) == ("tiktok", 2_000_000, 150_000, 32.0)
    i = discover.normalize(IG_ITEM)
    assert (i.platform, i.id, i.views, i.video_url) == ("instagram", "Cxyz", 900_000, "https://cdn.example/v.mp4")
    assert discover.normalize({"url": "https://www.instagram.com/p/x/", "type": "Image"}) is None
    assert discover.normalize({"error": "blocked"}) is None


def test_rank_filters_and_dedupes():
    now = datetime(2026, 12, 20, tzinfo=timezone.utc)
    t, i = discover.normalize(TIKTOK_ITEM), discover.normalize(IG_ITEM)
    old = discover.normalize({**TIKTOK_ITEM, "id": "1", "createTimeISO": "2025-01-01T00:00:00Z"})
    long = discover.normalize({**TIKTOK_ITEM, "id": "2", "videoMeta": {"duration": 300}})
    out = discover.rank([i, t, t, old, long], {"min_views": 100_000, "max_age_days": 30}, set(), now)
    assert [c.id for c in out] == ["735", "Cxyz"]
    out = discover.rank([i, t], {}, {"tiktok:735"}, now)
    assert [c.id for c in out] == ["Cxyz"]


# ── voice timing ─────────────────────────────────
SEGS = [{"text": "아침에 이거 하지 마세요.", "broll_query": "a"}, {"text": "진짜 손해예요!", "broll_query": "b"}]


def fake_alignment(text, per=0.1):
    return {"characters": list(text),
            "character_start_times_seconds": [k * per for k in range(len(text))],
            "character_end_times_seconds": [(k + 1) * per for k in range(len(text))]}


def test_words_and_segment_bounds():
    text, offsets = voice.join_segments(SEGS)
    assert text == "아침에 이거 하지 마세요. 진짜 손해예요!"
    assert offsets == [0, len(SEGS[0]["text"]) + 1]
    times = voice.char_times(text, fake_alignment(text), 99)
    words = voice.words_from_times(text, times)
    assert [w.text for w in words] == ["아침에", "이거", "하지", "마세요.", "진짜", "손해예요!"]
    assert words[1].start == pytest.approx(0.4) and words[1].end == pytest.approx(0.6)
    total = len(text) * 0.1
    b = voice.segment_bounds(offsets, times, total)
    assert b[0][0] == 0 and b[0][1] == pytest.approx(offsets[1] * 0.1)
    assert b[1][1] == pytest.approx(total + 0.35)


def test_char_times_fallback_when_alignment_mismatch():
    times = voice.char_times("abcd", {"characters": ["x"]}, 4.0)
    assert times == [(0, 1), (1, 2), (2, 3), (3, 4)]


# ── captions ─────────────────────────────────────
def test_chunking_and_ass():
    text, _ = voice.join_segments(SEGS)
    words = voice.words_from_times(text, voice.char_times(text, fake_alignment(text), 0))
    chunks = captions.chunk_words(words)
    assert [[w.text for w in c] for c in chunks] == [["아침에", "이거"], ["하지", "마세요."], ["진짜", "손해예요!"]]
    ass = captions.build_ass(words, "Noto Sans CJK KR", "아침 루틴{주의}")
    assert "Style: Cap,Noto Sans CJK KR" in ass
    assert "아침 루틴(주의)" in ass  # 중괄호 이스케이프
    dialogues = [l for l in ass.splitlines() if l.startswith("Dialogue: 0,")]
    assert len(dialogues) == len(words)
    assert "마세요." not in ass and "마세요" in ass  # 마침표 제거
    assert captions.ts(61.234) == "0:01:01.23"


def test_clean_plan_and_caption():
    plan = analyze.clean_plan({"segments": [{"text": " 안녕  하세요 ", "broll_query": ""}, {"text": "", "broll_query": "x"}],
                               "hashtags": ["#생산성", "아침 루틴"], "caption": "캡션"})
    assert plan["segments"] == [{"text": "안녕 하세요", "broll_query": "abstract background"}]
    assert analyze.full_caption(plan) == "캡션\n\n#생산성 #아침루틴"


# ── render smoke test (ffmpeg 필요, 네트워크/유료 API 불필요) ──
@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg 없음")
def test_render_smoke(tmp_path: Path):
    def gen(args, name):
        subprocess.run(["ffmpeg", "-y", "-v", "error", *args, str(tmp_path / name)], check=True)
        return tmp_path / name
    clips = [gen(["-f", "lavfi", "-i", "testsrc2=size=720x1280:rate=25", "-t", "1.5"], "c0.mp4"),
             gen(["-f", "lavfi", "-i", "mandelbrot=size=1280x720:rate=30", "-t", "4"], "c1.mp4")]
    text, offsets = voice.join_segments(SEGS)
    total = len(text) * 0.1
    voice_path = gen(["-f", "lavfi", "-i", f"sine=frequency=300:duration={total}", "-c:a", "libmp3lame"], "voice.mp3")
    times = voice.char_times(text, fake_alignment(text), total)
    words = voice.words_from_times(text, times)
    bounds = voice.segment_bounds(offsets, times, duration(voice_path))
    (tmp_path / "subs.ass").write_text(captions.build_ass(words, "Noto Sans CJK KR", "테스트 훅"), encoding="utf-8")
    out = render.render(tmp_path, clips, bounds, voice_path, "subs.ass", "", None, 0.1)
    assert out.exists()
    assert duration(out) == pytest.approx(bounds[-1][1], abs=0.15)
