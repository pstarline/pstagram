"""외부 API·모델 다운로드 없이 도는 테스트 (ffmpeg 렌더 스모크 포함)."""
import shutil
import subprocess
from pathlib import Path

import pytest

from reels import build, captions, render, research, skilltools, tts
from reels.media import duration


# ── research: outlier multiple (/ig-viral) ─────────
def test_outliers_rank_by_account_median():
    entries = [{"view_count": v, "duration": 30, "url": f"https://www.tiktok.com/@a/video/{i}", "title": "t"}
               for i, v in enumerate([1000, 1200, 900, 1100, 50_000, 800])]
    entries.append({"view_count": 99_999, "duration": 600, "url": "u-long", "title": "too long"})
    reels = research.outliers(entries, "a", "tiktok", None)
    assert all(r.median == 1100 for r in reels)
    top = max(reels, key=lambda r: r.outlier)
    assert top.views == 50_000 and top.outlier == pytest.approx(45.45, abs=0.01)
    assert all(r.url != "u-long" for r in reels)
    assert research.outliers(entries[:3], "a", "tiktok", None) == []  # 표본 5개 미만


def test_write_tsv_is_readable_by_swipe(tmp_path):
    r = research.Reel("@a", "tiktok", "https://x/1", 50_000, 1_100, 45.45, 30.0, "t",
                      hook="Nobody tells you\tthis", followers=None)
    p = tmp_path / "c.tsv"
    research.write_tsv([r], p)
    head, row = p.read_text().splitlines()
    assert head.split("\t")[:5] == ["account", "followers", "median", "views", "hook"]
    assert row.split("\t")[4] == "Nobody tells you this"


# ── tts alignment ────────────────────────────────
def test_align_words_uses_whisper_when_counts_match():
    heard = [tts.Word("기다리지", 0.1, 0.6), tts.Word("마세요.", 0.6, 1.2)]
    out = tts.align_words("기다리지 마세요.", heard, 1.4)
    assert [(w.text, w.start) for w in out] == [("기다리지", 0.1), ("마세요.", 0.6)]


def test_align_words_proportional_fallback():
    out = tts.align_words("가나 다라마바", [tts.Word("x", 0.0, 3.0)], 3.0)
    assert out[0].end == pytest.approx(1.0) and out[1].end == pytest.approx(3.0)


def test_similarity_ignores_punctuation():
    assert tts.similarity("오늘 십 분.", "오늘 십 분") == 1.0


# ── captions ─────────────────────────────────────
def W(t, s, e):
    return tts.Word(t, s, e)


def test_chunking_and_ass_layers():
    words = [W("아침에", 0, .4), W("이거", .4, .7), W("하지", .7, 1), W("마세요.", 1, 1.5), W("진짜", 1.6, 2)]
    assert [[w.text for w in c] for c in captions.chunk_words(words)] == [["아침에", "이거"], ["하지", "마세요."], ["진짜"]]
    ass = captions.build_ass(words, "Noto Sans CJK KR", [(0, 1.5, "훅{카드}"), (1.5, 2.5, "둘째 카드")])
    assert "Dialogue: 1,0:00:00.00,0:00:01.50,Hook,,0,0,0,,훅(카드)" in ass
    assert ",Card,," in ass
    assert len([l for l in ass.splitlines() if l.startswith("Dialogue: 0,")]) == len(words)
    assert "마세요." not in ass
    assert f",{captions.SAFE_RIGHT}," in ass  # 오른쪽 안전 영역


# ── build: plan 검수 / 컷 분할 / 체크 ─────────────
def plan(**kw):
    p = {"hooks": [{"gloss_en": "a"}] * 3,
         "beats": [{"text": "기다리지 마세요.", "onscreen": "오늘 10분"}, {"text": "둘째."}, {"text": "오늘 마세요."}],
         "hashtags": ["a", "b"]}
    p.update(kw)
    return p


def test_validate_rules():
    assert build.validate(plan()) == []
    errs = build.validate(plan(beats=[{"text": "3개만", "onscreen": "일 이 삼 사 오 육 칠"}, {"text": "{{숫자}}"},
                                      {"text": "x"}], hashtags=list("abcdef"), hooks=[]))
    joined = " ".join(errs)
    for needle in ("숫자 기호", "6단어", "placeholder", "해시태그", "훅 후보"):
        assert needle in joined


def test_shots_split_long_beats_and_checks():
    beats = [tts.Beat(0, "기다리지 마세요", 0, 3.4, [], "", 1.0), tts.Beat(1, "중간", 3.5, 9.0, [], "", 0.5),
             tts.Beat(2, "마세요 그러니까", 9.1, 11.0, [], "", 1.0)]
    shots = build.shots_for(beats, 11.4)
    assert [k for k, _, _ in shots] == [0, 1, 1, 2]
    assert shots[0][1] == 0 and shots[-1][2] == 11.4
    notes = " ".join(build.checks({}, beats, 11.4))
    assert "훅이 3.4s" in notes and "발음 의심" in notes and "길이" in notes and "루프 없음" not in notes


# ── skill tools 래퍼 (설치된 instagram-agent-skill 을 실제로 호출) ──
def test_hookscore_wrapper_single_and_many():
    one = skilltools.hookscore(["Stop waiting. Ten minutes today is enough."])
    assert one[0]["verdict"] == "STRONG"
    many = skilltools.hookscore(["Hey guys, today I want to talk", "I lost $18,000 on one missing contract."])
    assert many[0]["score"] < many[1]["score"]


def test_humanize_strips_invisible_and_em_dash():
    text, _ = skilltools.humanize("오늘\u200b 십 분 — 그거면 돼요")
    assert "\u200b" not in text and "—" not in text


def test_caption_lint_ko():
    res = {k: s for s, k, _ in skilltools.caption_lint_ko("오늘 10분만 해보세요.\n\n댓글에 적어 주세요.", ["a"] * 6)}
    assert res["HASHTAGS"] == "FAIL" and res["HOOK IS CONCRETE"] == "PASS" and res["ONE ASK"] == "PASS"


# ── render smoke test ─────────────────────────────
@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg 없음")
def test_render_smoke(tmp_path: Path):
    def gen(args, name):
        subprocess.run(["ffmpeg", "-y", "-v", "error", *args, str(tmp_path / name)], check=True)
        return tmp_path / name
    clips = [gen(["-f", "lavfi", "-i", "testsrc2=size=720x1280:rate=25", "-t", "1.5"], "c0.mp4"),
             gen(["-f", "lavfi", "-i", "mandelbrot=size=1280x720:rate=30", "-t", "4"], "c1.mp4")]
    voice = gen(["-f", "lavfi", "-i", "sine=frequency=300:duration=3", "-ar", "44100"], "voice.wav")
    words = [W("오늘", 0.1, 0.6), W("십", 0.6, 0.9), W("분.", 0.9, 1.3), W("시작", 1.6, 2.4)]
    (tmp_path / "subs.ass").write_text(captions.build_ass(words, "Noto Sans CJK KR", [(0, 1.5, "훅")]),
                                       encoding="utf-8")
    out = render.render(tmp_path, clips, [(0, 1.5), (1.5, 3.2)], voice, "subs.ass", "", None, 0.1)
    assert duration(out) == pytest.approx(3.2, abs=0.15)


def test_motion3d_events_from_beats():
    from reels.motion3d import events_from
    from reels.tts import Beat
    plan = {"beats": [{"act": "hold"}, {"act": "putback"}, {"act": "item", "item": 1}, {"text": "no act"}]}
    beats = [Beat(i, "x", i * 2.0, i * 2.0 + 1.5, [], "", 1.0) for i in range(4)]
    ev = events_from(plan, beats)
    assert [e["act"] for e in ev] == ["hold", "putback", "item"]
    assert ev[0]["t"] == 0.0 and ev[1]["t"] == 2.0 and ev[2]["item"] == 1


# ── carry: 2D '떠안기' 장면 ─────────────────────────
def _carry_scene(durs):
    from reels import carry
    beats, t = [], 0.0
    for i, d in enumerate(durs):
        ws = [tts.Word(w, t + d * k / 3, t + d * (k + 1) / 3) for k, w in enumerate(("오늘은", "네,", "끝."))]
        beats.append(tts.Beat(i, "오늘은 네, 끝.", t, t + d, ws, "", 1.0))
        t += d + 0.12
    plan = {"carry": {}, "beats": [{"act": a} for a in carry.ACTS]}
    return carry.Scene(plan, beats, [w for b in beats for w in b.words], t + 0.3)


@pytest.mark.parametrize("scale", [0.9, 1.0, 1.15])
def test_carry_has_no_overlap_slip_or_jump(scale):
    """음성 길이가 달라져도 물건이 겹치거나, 디딘 발이 미끄러지거나, 순간이동하지 않는다."""
    from reels import carry
    durs = [2.9, 3.8, 2.5, 3.8, 3.1, 3.0, 3.1, 2.1, 3.8, 2.9, 2.2, 1.8]
    assert carry.audit(_carry_scene([d * scale for d in durs]), fps=30) == []


def test_carry_audit_catches_problems(monkeypatch):
    """검사기가 실제로 겹침과 미끄러짐을 잡는지."""
    from reels import carry
    sc = _carry_scene([3.0] * 12)
    monkeypatch.setitem(carry.SLOT, "box2", (0, 60, 1))
    foot = carry.Walk.foot
    monkeypatch.setattr(carry.Walk, "foot", lambda self, f, t: (foot(self, f, t)[0] + t * 20, foot(self, f, t)[1]))
    bad = " ".join(carry.audit(sc, fps=30))
    assert "box1-box2 겹침" in bad and "발 미끄러짐" in bad


def test_carry_plan_needs_every_act_in_order():
    from reels import carry
    plan = {"carry": {"title": []}, "hooks": [{}] * 3, "beats": [{"text": "가", "onscreen": "가", "act": a} for a in carry.ACTS]}
    assert build.validate(plan) == []
    plan["beats"].reverse()
    assert any("act" in e for e in build.validate(plan))


def test_loop_check_ignores_korean_particles():
    def notes(last):
        bs = [tts.Beat(0, "먼저 지치는 이유, 세 가지예요.", 0, 2.6, [], "", 1.0), tts.Beat(1, last, 18, 20, [], "", 1.0)]
        return [n for n in build.checks({}, bs, 20.4) if "루프" in n]
    assert notes("이유만 줄이면 돼요.") == []
    assert notes("오늘 다시 시작해요.")


def test_carry_subtitles_have_no_orphan_word():
    from reels import carry
    ws = [tts.Word(w, i, i + 1) for i, w in enumerate(
        "그럼 상대는 그 이유를 하나씩 풀어줘요. 그다음은, 그냥 조용히 있으면 돼요.".split())]
    lines = [" ".join(w.text for w in c) for c in carry.subtitle_chunks(ws)]
    assert lines == ["그럼 상대는 그 이유를", "하나씩 풀어줘요.", "그다음은,", "그냥 조용히 있으면 돼요."]


# ── vanish: 2D '사라짐' 장면 + 직접 만든 BGM ────────────
VANISH = {"title": ["가", "*나*"], "messages": ["오늘 뭐 해?", "밥은 먹었어?"], "reply": "미안, 요즘 내가",
          "later": ["다음에 보자!", "다음에 보자", "다음에…", "다음에…", "…"], "calendar": "이번 달 약속",
          "muted": "알림 꺼짐", "charging": "충전 중", "cta": ["사라지고 싶었던 적 있으면", "하나만 남겨보세요"]}


def _vanish_scene(scale, **cfg):
    from reels import vanish
    durs, beats, t = [2.4, 3.4, 2.2, 2.4, 2.4, 1.7, 1.2, 2.7, 2.6], [], 0.0
    for i, d in enumerate(d * scale for d in durs):
        ws = [tts.Word(w, t + d * k / 4, t + d * (k + 1) / 4) for k, w in enumerate(("착한", "읽고도", "그냥", "충전"))]
        beats.append(tts.Beat(i, "착한 읽고도 그냥 충전", t, t + d, ws, "", 1.0))
        t += d + 0.25
    plan = {"vanish": VANISH | cfg, "beats": [{"act": a} for a in vanish.Scene.ACTS]}
    return vanish.Scene(plan, beats, [w for b in beats for w in b.words], t + 1.2)


@pytest.mark.parametrize("scale", [0.9, 1.0, 1.15])
def test_vanish_has_no_overlap_or_jump(scale):
    pytest.importorskip("cairo")
    assert _vanish_scene(scale).audit(fps=30) == []


def test_vanish_audit_catches_problems():
    pytest.importorskip("cairo")
    bad = " ".join(_vanish_scene(1.0, reply="미안한데 요즘 내가 정말 답장할 힘이 없어", messages=["카드보다 훨씬 긴 알림 문장"]).audit(fps=30))
    assert "말풍선-알림 겹침" in bad and "카드보다 김" in bad


def test_vanish_draws_every_key_frame():
    pytest.importorskip("cairo")
    from reels import carry
    sc = _vanish_scene(1.0)
    frames = {bytes(carry.frame(sc, t).get_data()) for _, t in sc.key_times()}
    assert len(frames) == len(sc.key_times()) == 12


def test_scene_class_follows_plan_key():
    pytest.importorskip("cairo")
    from reels import carry, vanish
    assert build.scene_class({"vanish": VANISH}) is vanish.Scene
    assert build.scene_class({"carry": {"title": []}}) is carry.Scene
    assert build.scene_class({}) is None


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg 필요")
def test_bgm_level_does_not_duck_under_voice(tmp_path):
    """목소리가 있는 앞부분과 없는 뒷부분에서 BGM 크기가 같아야 한다."""
    import numpy as np
    from reels import sound
    n, sr = 6 * sound.SR, sound.SR
    t = np.arange(n) / sr
    voice = (0.3 * np.sin(2 * np.pi * 317 * t) * (t < 3))[:, None].repeat(2, 1)
    music = 0.3 * np.random.default_rng(0).normal(size=(n, 2)).clip(-3, 3) / 3
    r = sound.mixdown(tmp_path, sound._save(tmp_path / "v.wav", voice), sound._save(tmp_path / "m.wav", music), 6.0)
    mix, bgm = sound._load(r["path"]), sound._load(tmp_path / "m.wav")

    def level(a, b):
        x, y = bgm[int(a * sr):int(b * sr), 0], mix[int(a * sr):int(b * sr), 0]
        return float(x @ y / (x @ x))
    assert level(0.5, 2.5) == pytest.approx(level(3.5, 5.3), rel=0.03)
    assert r["credit"] is None and r["peak"] <= 0.89


def test_one_loud_moment_does_not_lower_the_whole_mix(tmp_path):
    """목소리와 BGM 의 꼭대기가 겹쳐도 BGM 은 정해진 크기 그대로다."""
    import numpy as np
    from reels import sound
    n, t = 6 * sound.SR, np.arange(6 * sound.SR) / sound.SR
    voice = (0.2 * np.sin(2 * np.pi * 317 * t) * (t < 5))
    voice[3 * sound.SR:3 * sound.SR + 400] *= 4
    music = 0.2 * np.sin(2 * np.pi * 110 * t)
    music[3 * sound.SR:3 * sound.SR + 400] *= 3
    r = sound.mixdown(tmp_path, sound._save(tmp_path / "v.wav", voice[:, None].repeat(2, 1)), sound._save(tmp_path / "m.wav", music[:, None].repeat(2, 1)), 6.0)
    mix, bgm = sound._load(r["path"]), sound._load(tmp_path / "m.wav")
    x, y = bgm[int(5.1 * sound.SR):int(5.4 * sound.SR), 0], mix[int(5.1 * sound.SR):int(5.4 * sound.SR), 0]
    assert float(x @ y / (x @ x)) == pytest.approx(r["bgm_gain"], rel=0.01) and r["peak"] <= 0.89


def test_night_bgm_is_repeatable_and_clean():
    import numpy as np
    from reels import sound
    a, b = sound.night_bgm(4.0), sound.night_bgm(4.0)
    assert a.shape == (4 * sound.SR, 2) and np.array_equal(a, b)
    assert np.isfinite(a).all() and np.abs(a).max() <= 0.81


def test_tighten_shortens_silence_only(tmp_path):
    import wave
    import numpy as np
    sr = 44100
    tone = (8000 * np.sin(2 * np.pi * 220 * np.arange(sr) / sr)).astype(np.int16)
    x = np.concatenate([np.zeros(sr, np.int16), tone, np.zeros(sr, np.int16), tone, np.zeros(sr, np.int16)])
    p = tmp_path / "a.wav"
    with wave.open(str(p), "wb") as f:
        f.setnchannels(1), f.setsampwidth(2), f.setframerate(sr)
        f.writeframes(x.tobytes())
    tts.tighten(p, max_gap=0.2)
    assert 2.15 <= duration(p) <= 2.4


# ── film: Wan 컷 위에 글자 얹기 ─────────────────────
def _film_scene(tmp_path, scale=1.0, skip=(), **cfg):
    from PIL import Image
    from reels import film
    base = _vanish_scene(scale)
    for i, (sid, _) in enumerate(film.SHOTS):
        if sid not in skip:
            Image.new("RGB", (54, 96), (20 + 20 * i, 30, 60)).save(tmp_path / f"{sid}.png")
    heads = {"sit": [330, 870, 170], "empty": [330, 870, 170], "phone": [390, 945, 218], "blanket": [370, 925, 155],
             "lump": [400, 1000, 180], "off": [152, 827, 125], "moon": [405, 820, 188], "close": [461, 1031, 262]}
    plan = {"film": VANISH | {"dir": str(tmp_path), "heads": heads, "phone_off": [593, 1000]} | cfg,
            "beats": [{"act": a} for a in film.Scene.ACTS]}
    beats = [base.beats[a] for a in film.Scene.ACTS]
    return film.Scene(plan, beats, [w for b in beats for w in b.words], base.total)


@pytest.mark.parametrize("scale", [0.9, 1.0, 1.15])
def test_film_overlays_do_not_collide(tmp_path, scale):
    pytest.importorskip("cairo")
    assert _film_scene(tmp_path, scale).audit(fps=30) == []


def test_film_reports_missing_and_short_shots(tmp_path):
    pytest.importorskip("cairo")
    from PIL import Image
    (tmp_path / "moon").mkdir()
    Image.new("RGB", (54, 96)).save(tmp_path / "moon" / "0001.jpg")
    bad = " ".join(_film_scene(tmp_path, skip=("phone",)).audit(fps=10))
    assert "컷 없음: phone" in bad and "컷이 짧음: moon" in bad


def test_film_shows_each_shot_in_its_act(tmp_path):
    pytest.importorskip("cairo")
    from reels import carry, film
    sc = _film_scene(tmp_path)
    assert [sc.shot((a + b) / 2)[0] for _, a, b in sc.shots] == [s for s, _ in film.SHOTS]
    assert sc.shot(0.0)[0] == "sit" and sc.shot(sc.total)[0] == "close"
    mid = [bytes(carry.frame(sc, (a + b) / 2).get_data())[960 * 1080 * 4 + 1000 * 4 + 2] for _, a, b in sc.shots]
    assert mid == sorted(mid) and len(set(mid)) == len(mid)                 # 컷마다 정한 배경색(빨강 값)이 순서대로 보인다


def test_film_dips_to_dark_between_shots_without_mixing_them(tmp_path):
    pytest.importorskip("cairo")
    from reels import carry, film
    sc = _film_scene(tmp_path)
    red = lambda t: bytes(carry.frame(sc, t).get_data())[960 * 1080 * 4 + 1000 * 4 + 2]
    for (_, a, b), (sid, a2, b2) in zip(sc.shots, sc.shots[1:]):
        if sid != "empty":                                                  # 사라지는 컷만 겹쳐 넘어간다
            assert red(a2 + 0.4 * film.FADE) < 0.5 * max(red((a + b) / 2), 20)


def test_film_calendar_is_gone_before_the_phone_shot(tmp_path):
    pytest.importorskip("cairo")
    from reels import film
    sc = _film_scene(tmp_path)
    q = sc.T["quiet"]
    assert sc.calendar(q - 0.5)[2] == 1 and sc.calendar(q + 0.4 * film.FADE) is None


def test_film_reports_overlay_on_round_head(tmp_path):
    pytest.importorskip("cairo")
    sc = _film_scene(tmp_path)
    t = sc.T["late"] + 1.5
    x0, y0, x1, y1 = sc.layout(t)["알림"]
    r = 100
    sc.cfg["heads"]["phone"] = [x0 - r * 0.6, y1 + r * 0.6, r]              # 원은 모서리에 닿는다
    assert [n for n, _ in sc.head_hits(t)] == ["알림"]
    sc.cfg["heads"]["phone"] = [x0 - r * 0.8, y1 + r * 0.8, r]              # 사각형으로는 겹쳐도 원은 떨어져 있다
    assert sc.head_hits(t) == []


# ── places: 좌우 대비 → 세 장소 → 큰 문장 ────────────────
PLACES = dict(title=["장소마다", "*성격이 달라지는* 사람"],
              heads=dict(friends=[579, 887, 180], desk=[544, 844, 236], home=[322, 943, 187], end=[402, 1127, 152]),
              pals=dict(blue=[180, 1000, 143], pink=[939, 1020, 131]),
              loud_small=[["그래서 있잖아!", 238, 644, 36, 1], ["ㅋㅋㅋㅋ", 130, 460, 36, 0], ["진짜?!", 410, 460, 36, 0]],
              loud=[["그래서 있잖아!", 535, 592, 42, "hero"], ["ㅋㅋㅋㅋㅋ", 190, 748, 42, "blue"], ["또 해줘!", 760, 478, 38, None]],
              brief=["네, 확인했습니다.", "네.", "…"], final=["전부 *진짜 나*예요", "배터리만 다를 뿐이에요"],
              cta=["어디서 제일 말이 많아져요?", "친구 / 직장 / 집"])


def _places_scene(tmp_path, tail=4.6, frames=0, **cfg):
    from PIL import Image

    from reels import places
    for i, sid in enumerate(("friends", "desk", "home", "end")):
        Image.new("RGB", (108, 192), (60 * i, 40, 90)).save(tmp_path / f"{sid}.png")
        for k in range(frames):
            (tmp_path / sid).mkdir(exist_ok=True)
            Image.new("RGB", (108, 192), (0, 20 * k, 0)).save(tmp_path / sid / f"{k + 1:04d}.jpg")
    says = ["친구들 앞에선 제일 시끄러운데, 집에만 오면 말이 없어져요.", "분위기를 띄우고,", "조용하고 진지해져요.", "아무 말도 하기 싫어져요.",
            "가식이라서가 아니에요.", "사람마다 꺼내는 면이 다를 뿐이에요.", "전부 진짜 나예요. 배터리만 다를 뿐이에요."]
    beats, t = [], 0.0
    for i, s in enumerate(says):
        d = 0.33 * len(s.split()) + 0.4
        beats.append(tts.Beat(i, s, t, t + d, tts.align_words(s, [], d) and [W(w.text, w.start + t, w.end + t) for w in tts.align_words(s, [], d)], s, 1.0))
        t += d + 0.5
    plan = {"places": PLACES | {"dir": str(tmp_path)} | cfg, "beats": [{"act": a} for a in places.Scene.ACTS]}
    return places.Scene(plan, beats, [w for b in beats for w in b.words], beats[-1].end + tail)


def test_places_has_no_overlap_and_holds_the_last_line(tmp_path):
    pytest.importorskip("cairo")
    sc = _places_scene(tmp_path)
    assert sc.audit(fps=30) == []
    assert sc.total - sc.ask >= 3 and sc.ask - 0.25 - sc.second >= 2         # 댓글 질문 3초 이상, 큰 문장 2초 이상
    assert "마지막 문장이" in " ".join(_places_scene(tmp_path, tail=2.0).audit(fps=5))


def test_places_audit_catches_bubble_on_head_and_missing_shot(tmp_path):
    pytest.importorskip("cairo")
    sc = _places_scene(tmp_path, loud=[["그래서 있잖아!", 579, 780, 42, "hero"]])
    (tmp_path / "home.png").unlink()
    bad = " ".join(sc.audit(fps=10))
    assert "말풍선1-머리 겹침" in bad and "컷 없음: home" in bad


def test_places_clip_plays_back_and_forth(tmp_path):
    pytest.importorskip("cairo")
    sc = _places_scene(tmp_path, frames=4)
    seen = [bytes(sc.picture("desk", (i + 0.5) / 30).get_data())[1] for i in range(8)]
    assert seen[:4] == sorted(seen[:4]) and seen[4:7] == seen[2::-1] and seen[7] == seen[1]


def test_places_first_frame_has_title_contrast_and_subtitle(tmp_path):
    pytest.importorskip("cairo")
    from reels import carry
    sc = _places_scene(tmp_path)
    assert {"제목", "말풍선1", "말풍선2", "자막"} <= set(sc.layout(0.0)) and set(sc.heads(0.0)) == {"왼쪽 머리", "오른쪽 머리"}
    for _, t in sc.key_times():
        carry.frame(sc, t)


def test_places_switches_picture_and_labels_in_the_dark(tmp_path):
    pytest.importorskip("cairo")
    sc = _places_scene(tmp_path)
    for _, b, _ in sc.shots[1:]:
        assert sc.dark(b) == 1 and sc.dark(b - 0.2) == 0 and sc.dark(b + 0.2) == 0
        assert sc.dark(b - 1 / 60) > 0.7                                    # 바뀌기 직전에 이미 어둡다


# ── family: 여러 명 컷의 머리 자리까지 검사 ────────────────
def _family_scene(tmp_path, tail=4.3, **cfg):
    import json

    from PIL import Image

    from reels import family
    says = ["맏딸은 집에서 제일 어른이에요.", "동생이 울면 달래고,", "부모님이 힘들어하면 먼저 알아채요.", '그런데 정작 본인이 힘들 땐, "괜찮아" 한마디로 끝내요.',
            "어릴 때부터 철들었다는 말이 칭찬인 줄 알았거든요.", "사실은, 기댈 차례를 계속 미뤄온 거예요.", "오늘은 맏딸도 그냥 딸이어도 돼요."]
    beats, t = [], 0.0
    for i, s in enumerate(says):
        d = 0.33 * len(s.split()) + 0.4
        ws = tts.align_words(s, [], d)
        beats.append(tts.Beat(i, s, t, t + d, [W(w.text, w.start + t, w.end + t) for w in ws], s, 1.0))
        t += d + 0.5
    for sid, _ in family.SHOTS:
        Image.new("RGB", (108, 192), (40, 40, 90)).save(tmp_path / f"{sid}.png")
    for k in range(200):                                                    # 달래기 컷만 머리 자리가 적힌 여러 장으로
        (tmp_path / "soothe").mkdir(exist_ok=True)
        Image.new("RGB", (108, 192), (40, 60, 90)).save(tmp_path / "soothe" / f"{k + 1:04d}.jpg")
    (tmp_path / "soothe" / "heads-0.json").write_text(json.dumps({k + 1: {"주인공": [360, 770, 165], "동생": [440 + 4 * k, 1010, 96]} for k in range(200)}))
    fam = dict(title="*맏딸*의 역설", dir=str(tmp_path), final=["오늘은 맏딸도", "그냥 *딸이어도* 돼요"], cta="맏딸이면 🌙 하나만 남겨요",
               heads={s: [470, 900, 150] for s, _ in family.SHOTS},
               say=[["soothe", "주인공", "뚝, 내가 있잖아", "soothe", None, 0.2, None, 440, 478, 46], ["alone", "주인공", "괜찮아", "fine", '"괜찮아', 0, None, 420, 580, 56]]) | cfg
    return family.Scene({"family": fam, "beats": [{"act": a} for a in family.Scene.ACTS]}, beats, [w for b in beats for w in b.words], beats[-1].end + tail)


def test_family_has_no_overlap_and_asks_for_three_seconds(tmp_path):
    pytest.importorskip("cairo")
    from reels import carry
    sc = _family_scene(tmp_path)
    assert sc.audit(fps=30) == []
    assert {"제목", "자막"} <= set(sc.layout(0.0))                           # 첫 프레임부터 제목과 자막
    for _, t in sc.key_times():
        carry.frame(sc, t)
    assert "댓글 질문이 3초보다" in " ".join(_family_scene(tmp_path, tail=2.0).audit(fps=5))


def test_family_audit_follows_the_moving_head(tmp_path):
    pytest.importorskip("cairo")
    say = [["soothe", "동생", "으앙…", "soothe", None, 0.0, None, 900, 960, 46]]
    bad = [b for b in _family_scene(tmp_path, say=say).audit(fps=30) if "동생 겹침" in b]
    assert bad and float(bad[0].split("s")[0]) > 2.6                        # 머리가 다가온 뒤에만 걸린다


# ── youngest: 문밖의 막내 ────────────────────────────
def _youngest_scene(tmp_path, gap=0.8, tail=4.4, **cfg):
    from PIL import Image

    from reels import youngest
    says = ["막내는 사랑받은 게 아니에요.", "가족이 다 아는 이야기를, 막내만 나중에 들어요.", '어릴 땐 "넌 몰라도 돼"가 보호인 줄 알았거든요.',
            "그런데 크고 나면, 그게 제일 외로운 말이에요.", "사랑받았다는 말 뒤에서, 혼자 큰 막내도 있어요.", "오늘은 막내한테 먼저 말해줘요."]
    beats, t = [], 0.0
    for i, s in enumerate(says):
        d = 0.33 * len(s.split()) + 0.6
        ws = tts.align_words(s, [], d)
        beats.append(tts.Beat(i, s, t, t + d, [W(w.text, w.start + t, w.end + t) for w in ws], s, 1.0))
        t += d + gap
    for sid, _ in youngest.SHOTS:
        Image.new("RGB", (108, 192), (40, 40, 90)).save(tmp_path / f"{sid}.png")
    conf = dict(title="*막내*의 역설", dir=str(tmp_path), final=["사랑받았다는 말 뒤에서", "*혼자 큰* 막내도 있어요"],
                cta="보호받은 막내예요, 혼자 큰 막내예요?", marks=dict(only=1.6), heads={s: [640, 980, 150] for s, _ in youngest.SHOTS},
                say=[["kid", "어른", "넌 몰라도 돼", "kid", '"넌', 0, 1.9, 440, 596, 56]]) | cfg
    return youngest.Scene({"youngest": conf, "beats": [{"act": a} for a in youngest.Scene.ACTS]}, beats, [w for b in beats for w in b.words], beats[-1].end + tail)


def test_youngest_first_frame_big_line_and_question(tmp_path):
    pytest.importorskip("cairo")
    from reels import carry
    sc = _youngest_scene(tmp_path)
    assert sc.audit(fps=30) == []
    assert {"제목", "자막"} <= set(sc.layout(0.0))                           # 첫 프레임부터 제목과 훅 자막
    assert "자막" not in sc.layout(sc.T["grown"] + 1) and "큰 문장" in sc.layout(sc.T["grown"] + 1)
    assert {"자막", "질문"} <= set(sc.layout(sc.total - 0.05))               # 마지막 문장과 댓글 질문이 끝까지 함께
    for _, t in sc.key_times():
        carry.frame(sc, t)
    assert "댓글 질문이 3초보다" in " ".join(_youngest_scene(tmp_path, tail=0.4).audit(fps=5))


def test_youngest_question_mark_only_above_the_youngest(tmp_path):
    pytest.importorskip("cairo")
    sc = _youngest_scene(tmp_path)
    assert sc.question(sc.puzzled - 0.05) is None and sc.question(sc.T["kid"] + 0.1) is None
    x, y, _ = sc.question(sc.puzzled + 0.5)
    assert abs(x - 640) < 20 and y < 980 - 150                              # 머리 바로 위


# ── puppet: 기준 얼굴 옮기기, 색 되돌리기 ──────────────
def _puppet():
    pytest.importorskip("scipy")
    import sys
    sys.path.insert(0, str(Path(__file__).parents[1] / "tools" / "wan"))
    import puppet
    return puppet


def _doll(P, size=(1024, 576)):
    import numpy as np
    img = np.full((*size, 3), (40, 50, 90), np.float32)
    head = P.ellipse(size, 213, 443, 100, 96, 0.03)[..., None]
    img = img * (1 - head) + np.float32([225, 215, 220]) * head
    blank = img.copy()
    for n, (x, y, a, b) in P.PARTS.items():
        c = {"e": (15, 15, 18), "b": (230, 160, 170), "n": (120, 70, 60), "m": (90, 50, 50)}[n[0]]
        k = P.ellipse(size, x, y, a * 0.55, b * 0.6, 0.3)[..., None] * (0.6 if n[0] == "b" else 1)
        img = img * (1 - k) + np.float32(c) * k
    return img, blank


def test_puppet_face_is_same_size_relative_to_head(tmp_path):
    P = _puppet()
    import numpy as np
    img, blank = _doll(P)
    P.save(img, tmp_path / "ref.png")
    face = P.Face(tmp_path / "ref.png")
    assert np.abs(P.erase(img, P.PARTS.values()) - blank).mean() < 0.5      # 얼굴이 자국 없이 지워진다
    for D in (P.REF_D, P.REF_D * 1.4):
        out = face.draw(np.full((1024, 576, 3), 220, np.float32), 288, 500, D)
        ys, xs = np.where(out.mean(-1) < 60)
        eyes = [xs[xs < 288], xs[xs >= 288]]
        assert abs((eyes[1].mean() - eyes[0].mean()) / D - 59.5 / P.REF_D) < 0.01
        assert (np.ptp(eyes[0]) + 1) / D < 0.13


def test_puppet_restores_still_colours(tmp_path):
    P = _puppet()
    import numpy as np
    img, _ = _doll(P)
    img[600:680, 150:280] = (200, 150, 40)
    vivid = 255 * (np.clip((img / 255 - 0.5) * 1.25 + 0.52, 0, 1))
    clip = np.stack([img] + [vivid] * 9)
    back = P.restore(clip, img, (213, 380))
    assert np.abs(vivid - img).mean() > 8
    assert np.abs(back[-1] - img).mean() < 3


def test_puppet_refaces_moving_head_with_reference_face(tmp_path):
    P = _puppet()
    import numpy as np
    img, blank = _doll(P)
    P.save(img, tmp_path / "ref.png")
    face, head = P.Face(tmp_path / "ref.png"), (213, 443, P.REF_D)
    frames, blinks = [], (4, 5)
    for i in range(10):
        f, dx = blank.copy(), 2 * i
        for x in (190, 250):                                                # Wan 이 키운 눈과 없던 눈썹
            eye = P.ellipse(f.shape, x + dx, 441, 15, 2 if i in blinks else 24, 0.1)[..., None]
            brow = P.ellipse(f.shape, x + dx, 405, 11, 3, 0.2)[..., None] * (i > 5)
            f = f * (1 - np.maximum(eye, brow)) + 14 * np.maximum(eye, brow)
        frames.append(f)
    t, shut = P.track(np.stack(frames), head)
    assert np.abs(t[:, 0] - (220 + 2 * np.arange(10))).max() < 2.5 and np.abs(t[:, 1] - 441).max() < 1.5
    assert [i for i in range(10) if shut[i] == 1] == list(blinks)
    out, at, _ = P.wipe(np.stack(frames), head, face)
    assert out[8, 395:415, 180:290].min() > 150                             # 눈썹까지 지워졌다
    x, y, deg, gap = at[8]
    done = face.draw(out[8].copy(), x, y, P.REF_D, deg=deg)
    ys, _ = np.where(done[415:475, 180:235].mean(-1) < 60)
    assert np.ptp(ys) + 1 < 34                                              # 48 이던 눈이 기준 크기로


def test_puppet_nestle_moves_head_and_keeps_the_rest_still():
    P = _puppet()
    import numpy as np
    yy, xx = np.mgrid[0:1024, 0:576]
    still = np.stack([yy / 5, xx / 3, (yy + xx) / 8], -1).astype(np.float32)
    v, t, shut = P.nestle(still, (180, 483), 158, 2.0)
    assert len(v) == len(t) == len(shut) == 61
    assert np.abs(v[-1, :330] - still[:330]).max() < 1e-3 and np.abs(v[-1, 570:] - still[570:]).max() < 1e-3   # 배경과 앞 이불은 그대로
    moved = t[-1, 1] - t[0, 1]
    assert 4 < moved < 9 and abs((still[470, 180, 0] - v[-1, 470, 180, 0]) * 5 - moved) < 0.3                  # 머리와 얼굴이 같이 움직인다
    assert shut[0] == 0 and shut[-1] == 1



def test_puppet_unify_replaces_a_crooked_face(tmp_path):
    P = _puppet()
    import numpy as np
    img, blank = _doll(P)
    P.save(img, tmp_path / "ref.png")
    bad = blank.copy()
    for x, y in ((190, 455), (262, 430), (240, 480)):
        k = P.ellipse(bad.shape[:2], x, y, 12, 16, 0.3)[..., None]
        bad = bad * (1 - k) + np.float32([20, 15, 20]) * k
    clean, out, heads = P.unify(bad, [(213, 443, 200, 0.03, 0.0)], P.Face(tmp_path / "ref.png"), scarf=False)
    assert np.abs(clean - blank)[380:500, 140:290].mean() < 3               # 삐뚤어진 얼굴이 자국 없이 사라진다
    assert abs(heads[0][2] - 200) < 8
    ys, xs = np.where(out.mean(-1)[380:500, 120:300] < 60)
    assert np.ptp(xs) / 200 < 0.45 and len(xs) > 50


def test_cast_stands_on_its_feet_and_never_slides(tmp_path):
    P = _puppet()
    import numpy as np
    from PIL import Image
    assert P
    import cast
    c, bg = cast.Cast(), np.full((1920, 1080, 3), 60, np.float32)
    a, b = bg.copy(), bg.copy()
    ha = c.put(a, "blue", 500, 1300, 0.6)
    hb = c.put(b, "blue", 500, 1300, 0.6, bend=40)
    assert hb[0] - ha[0] > 20 and abs(hb[1] - ha[1]) < 2                    # 머리는 기울고
    assert np.abs(a - b)[1292:1300].mean() < 0.6                            # 발은 그대로
    out = bg.copy()
    c.put(out, "blue", -90, 1300, 0.6)                                      # 화면 밖으로 나가도 멈추지 않는다
    c.put(out, "hero", 1500, 1300, 0.6)
    assert Image.fromarray(out.clip(0, 255).astype(np.uint8)).size == (1080, 1920)


def test_door_swings_on_its_hinge_and_leaves_a_gap():
    assert _puppet()
    import numpy as np
    import door
    d = door.Door(190, 545, 640, 1244)
    assert abs(d.edge(0, 960)[0] - 545) < 0.5                               # 닫히면 문틀에 딱 맞고
    xs = [d.edge(a, 960)[0] for a in (0, 20, 45, 70)]
    assert xs == sorted(xs, reverse=True)                                   # 열수록 끝이 경첩 쪽으로 온다
    room = np.zeros((1920, 1080, 3), np.float32)
    room[640:1244, 190:545] = 255
    shut, ajar = room.copy(), room.copy()
    d.draw(shut, 0), d.draw(ajar, 60)
    assert shut[700:900, 200:535].max() < 200 and ajar[900, 500].min() == 255    # 닫히면 방이 안 보이고, 열리면 틈으로 보인다
    assert door.spill(500, 545, 1244).sum() < door.spill(300, 545, 1244).sum()     # 틈이 넓을수록 빛도 넓다


def test_reflected_light_on_the_chin_is_not_scarf():
    import numpy as np
    puppet = _puppet()
    mask = np.zeros((60, 200), bool)
    mask[30:, 20:180] = True
    mask[24:30, 90:120] = True                                              # 턱에 비친 노란 빛
    mask[26:30, 20:40] = mask[26:30, 160:180] = True                        # 양 끝은 원래 올라가 있다
    out = puppet._level(mask, 76)
    assert not out[:30, 60:150].any() and out[30:, 20:180].all()
    assert out[26:30, 20:40].all() and out[26:30, 160:180].all()


def test_nudge_moves_the_hands_and_leaves_the_feet():
    import numpy as np
    puppet = _puppet()
    img = np.random.default_rng(0).uniform(0, 255, (200, 120, 3)).astype(np.float32)
    move = {"x": [20, 40, 80, 100], "y": [40, 60, 100, 140], "dy": [[0, 0], [1, 8]]}
    same, _ = puppet.nudge(img, [move], 0.0)
    out, push = puppet.nudge(img, [move], 1.0)
    assert np.array_equal(same, img) and np.array_equal(out[141:], img[141:]) and np.array_equal(out[:, 101:], img[:, 101:])
    assert np.allclose(out[70:95, 45:75], img[62:87, 45:75], atol=0.1) and float(push(60, 80)[1]) == 8.0


# ── twins: 5월과 6월의 쌍둥이 ─────────────────────────
def _twins_scene(tmp_path, gap=0.8, tail=2.6, **cfg):
    from PIL import Image

    from reels import twins
    says = ["오월 쌍둥이와 유월 쌍둥이는 달라요.", "오월생은 겉은 차분한데, 속에선 생각이 백 개쯤 돌아요.", "유월생은 말하다 보면, 그제야 자기 마음을 알아요.",
            "같은 별자리인데, 마음이 정리되는 방식이 반대예요.", "조용하다고 가벼운 게 아니고, 시끄럽다고 얕은 것도 아니에요.", "당신은 오월이에요, 유월이에요?"]
    beats, t = [], 0.0
    for i, s in enumerate(says):
        d = 0.42 * len(s.split()) + 0.6
        ws = tts.align_words(s, [], d)
        beats.append(tts.Beat(i, s, t, t + d, [W(w.text, w.start + t, w.end + t) for w in ws], s, 1.0))
        t += d + gap
    for sid, _ in twins.SHOTS:
        Image.new("RGB", (108, 192), (40, 40, 90)).save(tmp_path / f"{sid}.png")
    conf = dict(title="*쌍둥이자리*의 역설", dir=str(tmp_path), final=["*조용하다고* 가벼운 게 아니고", "*시끄럽다고* 얕은 것도 아니에요"], cta="당신은 *5월*이에요, *6월*이에요?",
                heads=dict(hook=[282, 840, 121], may=[540, 845, 142], june=[372, 845, 142], both=[336, 839, 107], pair=[384, 890, 146]),
                thoughts=dict(hook=dict(head=[282, 840], r0=176, size=28, n=34, region=[30, 424, 530, 880]),
                              may=dict(head=[540, 845], r0=196, size=26.5, n=100, region=[36, 424, 1044, 910], avoid=[[60, 430, 176, 580]]), both=True),
                talks=dict(hook=dict(head=[738, 840, 121], region=[556, 424, 1064, 1200], rays=[118, 88, 58, 31, 9, -12]),
                           june=dict(head=[372, 845, 142], region=[486, 424, 1056, 1290], rays=[47, 24, 3, -18]),
                           both=dict(head=[744, 839, 107], region=[600, 600, 1060, 1160], rays=[62, 34, 11, -11]),
                           both_in=dict(head=[336, 839, 107], region=[24, 600, 480, 1160], rays=[190, 164, 138, 112])),
                knot=[372, 558, 98], stars=dict(both=[540, 432, 250], pair=[540, 432, 230]), tags=dict(hook=[[282, 1310, 60], [738, 1310, 60]])) | cfg
    return twins.Scene({"twins": conf, "beats": [{"act": a} for a in twins.Scene.ACTS]}, beats, [w for b in beats for w in b.words], beats[-1].end + tail)


def test_twins_first_frame_contrast_and_question(tmp_path):
    pytest.importorskip("cairo")
    from reels import carry
    sc = _twins_scene(tmp_path)
    assert sc.audit(fps=20) == []
    assert {"제목", "자막", "이름표 5월", "이름표 6월"} <= set(sc.layout(0.0))
    assert len(sc.thoughts(0.0)) >= 30 and len([q for q in sc.talks(0.0) if q[3] > 0.5]) >= 5              # 첫 프레임부터 좌우 대비
    assert "큰 문장" in sc.layout(sc.second + 1) and "질문" in sc.layout(sc.total - 0.05) and sc.total - sc.ask >= 3
    said = " ".join(w.text for ch in sc.chunks for w in ch)
    assert "오월" not in said and "5월생은" in said and "6월생은" in said    # 소리는 오월, 자막은 5월
    assert any("백 개쯤" in " ".join(w.text for w in ch) for ch in sc.chunks)                              # 수와 단위가 다른 줄로 갈리지 않는다
    for _, t in sc.key_times():
        carry.frame(sc, t)


def test_twins_thoughts_grow_one_by_one_to_exactly_a_hundred(tmp_path):
    pytest.importorskip("cairo")
    sc = _twins_scene(tmp_path)
    a, b = sc.T["may"], sc.T["june"]
    n = [len(sc.thoughts(a + 0.06 + i * (b - a - 0.2) / 40)) for i in range(41)]
    assert n == sorted(n) and n[0] <= 3 and n[-1] == 100
    few = _twins_scene(tmp_path, thoughts=dict(may=dict(head=[540, 845], r0=196, size=26.5, n=60, region=[36, 424, 1044, 910])))
    assert "백 개쯤" in " ".join(few.audit(fps=2))


def test_twins_knot_opens_into_a_heart_and_talk_stops(tmp_path):
    pytest.importorskip("cairo")
    from reels import twins
    sc = _twins_scene(tmp_path)
    assert sc.knot(sc.T["june"])[3] == 0 and sc.knot(sc.T["both"] - 0.1)[3] == 1
    assert sc.talks(sc.T["june"] + 0.5) and not sc.talks(sc.T["both"] - 0.1)
    tip, left, right = (twins.scribble(s, 0, 1) for s in (0.5, 0.75, 0.25))
    assert abs(tip[0]) < 1e-6 and tip[1] > 0.9 and abs(left[0] + right[0]) < 1e-6                           # 아래가 뾰족하고 좌우가 같은 하트


def _reply_scene(tmp_path, gap=0.6, tail=1.8, **cfg):
    from PIL import Image

    from reels import reply
    says = ["세 시간 전에 읽었는데, 아직도 답을 못 했어요.", "휴대폰은 손에 있는데, 손가락만 멈춰요.", "뭐라고 답할지 몰라서가 아니에요. 답하면 또 설명해야 할 것 같아서요.",
            "그래서 읽고, 미루고, 미룬 만큼 더 미안해져요.", "사람이 싫은 게 아니에요. 오늘은 마음이 먼저 쉬고 싶은 거예요.", "읽고 미루는 편이에요, 안 읽고 미루는 편이에요?"]
    beats, t = [], 0.0
    for i, s in enumerate(says):
        d = 0.40 * len(s.split()) + 0.4
        ws = tts.align_words(s, [], d)
        beats.append(tts.Beat(i, s, t, t + d, [W(w.text, w.start + t, w.end + t) for w in ws], s, 1.0))
        t += d + gap
    for sid, _ in reply.SHOTS:
        Image.new("RGB", (108, 192), (40, 40, 90)).save(tmp_path / f"{sid}.png")
    conf = dict(title=["*답장을 미루는*", "사람의 역설"], dir=str(tmp_path), hook_break=4, first=4, ago="3시간 전",
                stack=dict(hook=[52, 990], hold=[52, 1180], later=[52, 1180]), ring=[230, 1130, 118, 212],
                answer=dict(hold=["", [560, 560, 850, 656], [660, 684]], explain=["응, 좋아!", [420, 548, 720, 650], [600, 684]]),
                explain=dict(size=40, step=0.3, say=[["그게 아니라", 560, 640], ["왜 늦었냐면", 300, 640], ["사실은", 800, 640], ["오해하지 마", 420, 556], ["요즘 좀", 690, 556]]),
                final=["사람이 *싫은 게* 아니에요", "오늘은 *마음이 먼저*", "쉬고 싶은 거예요"], cta=["*읽고* 미루는 편이에요,", "*안 읽고* 미루는 편이에요?"],
                heads=dict(hook=[760, 860, 150], hold=[640, 850, 150], explain=[540, 850, 150], later=[560, 880, 140], rest=[430, 890, 160])) | cfg
    return reply.Scene({"reply": conf, "beats": [{"act": a} for a in reply.Scene.ACTS]}, beats, [w for b in beats for w in b.words], beats[-1].end + tail)


def test_reply_first_frame_contrast_and_question(tmp_path):
    pytest.importorskip("cairo")
    from reels import carry
    sc = _reply_scene(tmp_path)
    assert sc.audit(fps=20) == []
    assert {"제목", "자막", "휴대폰", "3시간 전", "메시지1", "메시지4"} <= set(sc.layout(0.0))           # 첫 프레임부터 쌓인 메시지와 제목·훅
    assert " ".join(sc.lead) == "세 시간 전에 읽었는데, 아직도 답을 못 했어요."
    assert "큰 문장" in sc.layout(sc.third + 0.5) and "질문" in sc.layout(sc.total - 0.05) and sc.total - sc.ask >= 3
    for _, t in sc.key_times():
        carry.frame(sc, t)


def test_reply_messages_pile_up_and_stay(tmp_path):
    pytest.importorskip("cairo")
    from reels import reply
    sc = _reply_scene(tmp_path)
    n = [len(sc.messages(i * sc.T["hold"] / 50)) for i in range(50)]
    assert n == sorted(n) and n[0] == 4 and n[-1] == reply.PILE
    assert len(sc.messages(sc.T["hold"] + 1)) == len(sc.messages(sc.T["later"] + 1)) == reply.PILE            # 답하지 않았으니 그대로 쌓여 있다
    clocks = [sum(m[3] > 0 for m in sc.messages(sc.T["later"] + i * (sc.T["rest"] - sc.T["later"]) / 30)) for i in range(30)]
    assert clocks == sorted(clocks) and clocks[0] == 0 and clocks[-1] == reply.PILE


def test_reply_answer_goes_away_before_explanations(tmp_path):
    pytest.importorskip("cairo")
    sc = _reply_scene(tmp_path)
    assert sc.answer(sc.sent - 0.3)[0] == "응, 좋아!" and not sc.explains(sc.sent - 0.3)
    assert sc.answer(sc.T["later"] - 0.1) is None and len(sc.explains(sc.T["later"] - 0.1)) == 5
    assert sc.answer(sc.T["explain"] - 0.1)[0] == ""                       # 1번의 답장 칸은 비어 있다


def _late_scene(tmp_path, gap=0.6, tail=1.7, **cfg):
    from PIL import Image

    from reels import late
    says = ["할 말이 없는 게 아니에요. 늘 세 시간 늦게 와요.", "사람들 앞에서는 웃고 넘겼는데, 혼자 남으면 문장이 줄줄이 떠올라요.", "말이 느린 게 아니에요. 그 순간엔 마음이 먼저 얼어버린 거예요.",
            "그래서 밤마다 그 장면을 다시 돌려봐요.", "늦게 떠오른 말도, 진짜 내 마음이에요.", "그 자리에서 말하는 편이에요, 집에 와서 떠오르는 편이에요?"]
    beats, t = [], 0.0
    for i, s in enumerate(says):
        d = 0.42 * len(s.split()) + 0.4
        ws = tts.align_words(s, [], d)
        beats.append(tts.Beat(i, s, t, t + d, [W(w.text, w.start + t, w.end + t) for w in ws], s, 1.0))
        t += d + gap
    for sid, _ in late.SHOTS:
        Image.new("RGB", (108, 192), (40, 40, 90)).save(tmp_path / f"{sid}.png")
    conf = dict(title=["*뒤늦게 말이 떠오르는*", "사람의 역설"], dir=str(tmp_path), hook_break=5, after="3시간 뒤", empty=[652, 566, 884, 690],
                say=[["hook", "친구1", "ㅋㅋㅋ", "hook", None, -1.0, 2.2, 150, 716, 38], ["hook", "친구2", "진짜?", "hook", None, -0.4, 9, 420, 690, 38],
                     ["freeze", "친구1", "너는 어때?", "freeze", None, 0.15, 9, 190, 690, 42]],
                stuck=[320, 846, 488, 936], chest=[706, 1120, 96],
                words=[["아, 그때 말할걸", 470, 736], ["그 말은 좀 아팠어", 300, 656], ["사실은 서운했어", 690, 656], ["나도 할 말 있었는데", 400, 576], ["왜 웃었지", 760, 530]],
                screen=[186, 466, 700, 760], crop=[20, 545, 920, 1060], final=["늦게 떠오른 말도,", "*진짜 내 마음*이에요"],
                cta=["*그 자리에서* 말하는 편이에요,", "*집에 와서* 떠오르는 편이에요?"], cta_y=1388,
                lights=[["그 말은 좀 아팠어", 200, 750, 150, 800], ["왜 웃었지", 800, 900, 850, 940]],
                heads=dict(hook=[768, 880, 130], alone=[470, 950, 150], freeze=[706, 830, 150], replay=[430, 960, 150], rest=[462, 980, 156])) | cfg
    return late.Scene({"late": conf, "beats": [{"act": a} for a in late.Scene.ACTS]}, beats, [w for b in beats for w in b.words], beats[-1].end + tail)


def test_late_first_frame_contrast_and_question(tmp_path):
    pytest.importorskip("cairo")
    from reels import carry
    sc = _late_scene(tmp_path)
    assert sc.audit(fps=20) == []
    assert {"제목", "자막", "빈 말풍선", "말풍선1", "말풍선2"} <= set(sc.layout(0.0))                       # 첫 프레임부터 오가는 말과 빈 말풍선, 제목, 훅
    assert " ".join(sc.lead) == "할 말이 없는 게 아니에요. 늘 세 시간 늦게 와요." and sc.tag(sc.T["alone"] + 0.5)[0] == "3시간 뒤"
    assert "큰 문장" in sc.layout(sc.second + 0.5) and "질문" in sc.layout(sc.total - 0.05) and sc.total - sc.ask >= 3
    for _, t in sc.key_times():
        carry.frame(sc, t)
    assert "첫 프레임에" in " ".join(_late_scene(tmp_path, say=[]).audit(fps=2))


def test_late_words_fill_up_then_turn_into_light(tmp_path):
    pytest.importorskip("cairo")
    sc = _late_scene(tmp_path)
    a, b = sc.T["alone"], sc.T["freeze"]
    n = [len(sc.words(a + i * (b - a - 0.05) / 40)) for i in range(41)]
    assert n == sorted(n) and n[0] == 0 and n[-1] == 5                     # 하나씩 차오르고 줄어들지 않는다
    assert {g for *_, g, _ in sc.words(sc.warm - 0.1)} == {0.0} and {g for *_, g, _ in sc.words(sc.ask)} == {1.0}


def test_late_word_freezes_before_it_is_said_and_scene_replays(tmp_path):
    pytest.importorskip("cairo")
    sc = _late_scene(tmp_path)
    assert sc.stuck(sc.reach - 0.01) is None and sc.stuck(sc.chill)[2] == 0 and sc.ice(sc.chill) == 0
    end = sc.T["replay"] - 0.05
    assert sc.stuck(end)[2] == sc.ice(end) == 1 and abs(sc.stuck(end)[3]) == 0                            # 다 얼면 떨림도 멎는다
    before, (now, rewinding), after = sc.scene_time(sc.back - 0.01)[0], sc.scene_time(sc.back + 0.3), sc.scene_time(sc.back + 0.6)
    assert rewinding and now < before and not after[1] and after[0] < 0.5
    assert max(sc.scene_time(sc.T["replay"] + i / 50)[0] for i in range(200)) <= sc.T["alone"] - 0.3        # 되감는 화면은 훅 장면을 넘지 않는다
