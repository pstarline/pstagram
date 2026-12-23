"""3D 장면(reels/scene3d.py, Blender) 렌더 → 2D 오버레이(제목·라벨·자막) 합성 → final.mp4.

build.py 가 plan["scene3d"] 가 있을 때 부른다. 비트의 "act"(hold|putback|item|ghosts|reach|letgo|loop)와
실제 음성 타이밍으로 3D 타임라인을 만든다. 3D 는 15fps 로 렌더하고 30fps 로 출력(모션그래픽 '투즈').
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path

import cairo

from .captions import chunk_words
from .motion import GOLD, SAFE_RIGHT, W, H, ease_out_back, ease_out_cubic, draw_subtitle, fit_size, text
from .tts import Beat, Word

FPS_OUT, FPS_3D = 30, 15
SCENE_VERSION = 3  # reels/scene3d.py 의 장면을 바꾸면 올린다 (예전 프레임 무효화)
ROOT = Path(__file__).resolve().parent.parent


def events_from(plan: dict, beats: list[Beat]) -> list[dict]:
    ev = []
    for k, (b, pb) in enumerate(zip(beats, plan["beats"])):
        if pb.get("act"):
            ev.append({"act": pb["act"], "t": 0.0 if k == 0 else round(b.start, 3), "item": pb.get("item", 0)})
    return ev


def _key(job):
    if not job:
        return None
    return (job.get("scene_v"), round(job["total"], 1), job["items"], job["res"], job["samples"],
            [(e["act"], e.get("item"), round(e["t"], 1)) for e in job["events"]])


def render_3d(work: Path, plan: dict, beats: list[Beat], total: float, samples: int = 8) -> tuple[Path, list]:
    sc = plan["scene3d"]
    out = work / "frames3d"
    job = {"scene_v": SCENE_VERSION, "out": str(out), "fps": FPS_3D, "total": total, "res": [540, 960], "samples": samples,
           "events": events_from(plan, beats),
           "items": [{"kind": i["kind"], "ghost": i.get("ghost")} for i in sc["items"]]}  # 라벨은 2D 라서 제외
    jp = work / "scene3d.json"
    old = json.loads(jp.read_text()) if jp.exists() else None
    if _key(old) != _key(job) and out.exists():  # 타이밍이 (0.1초 넘게) 바뀌면 프레임 다시
        for f in out.glob("*.png"):
            f.unlink()
    jp.write_text(json.dumps(job, ensure_ascii=False, indent=1))
    subprocess.run([sys.executable, "-m", "reels.scene3d", str(jp)], cwd=ROOT, check=True,
                   stdout=subprocess.DEVNULL)
    return out, json.loads((out / "anchors.json").read_text())


def _label(c, x, y, value, sub=None, alpha=1.0, pop=1.0, size=54, rgb=GOLD):
    x = min(max(x, 150), W - SAFE_RIGHT - 40)
    c.save()
    c.translate(x, y)
    pop = max(pop, 0.01)
    c.scale(pop, pop)
    text(c, value, 0, 0, size, rgb=rgb, alpha=alpha)
    if sub:
        text(c, sub, 0, size * 0.85, size * 0.62, alpha=alpha)
    c.restore()


def render(work: Path, plan: dict, beats: list[Beat], words: list[Word], voice: Path, total: float,
           music: Path | None = None, music_volume: float = 0.12, out_name: str = "final.mp4") -> Path:
    frames_dir, anchors = render_3d(work, plan, beats, total)
    sc = plan["scene3d"]
    items = sc["items"]
    title = sc.get("title") or plan["beats"][0].get("onscreen", "")
    ev = events_from(plan, beats)
    t_of = lambda act: next((e["t"] for e in ev if e["act"] == act), None)
    t_ghost, t_let, t_loop = t_of("ghosts"), t_of("letgo"), t_of("loop")
    item_ev = {e["item"]: e["t"] for e in ev if e["act"] == "item"}

    chunks = chunk_words(words, max_words=3, max_chars=14)
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
    c = cairo.Context(surf)
    title_size = fit_size(c, title, 72, W - SAFE_RIGHT - 60)

    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{W}x{H}",
           "-r", str(FPS_OUT), "-i", "-", "-i", voice.name]
    if music:
        cmd += ["-stream_loop", "-1", "-i", str(music.resolve())]
        af = (f"[1:a]aresample=44100,apad[v];[2:a]aresample=44100,volume={music_volume}[m];"
              f"[v][m]amix=inputs=2:duration=first:dropout_transition=0[a]")
    else:
        af = "[1:a]aresample=44100,apad[a]"
    cmd += ["-filter_complex", af, "-map", "0:v", "-map", "[a]", "-t", f"{total:.3f}",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
            "-profile:v", "high", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out_name]
    proc = subprocess.Popen(cmd, cwd=work, stdin=subprocess.PIPE)

    n3d = len(anchors)
    cache: dict[int, cairo.ImageSurface] = {}
    for fi in range(int(math.ceil(total * FPS_OUT))):
        t = fi / FPS_OUT
        k = min(int(t * FPS_3D), n3d - 1)
        if k not in cache:
            cache.clear()
            cache[k] = cairo.ImageSurface.create_from_png(str(frames_dir / f"{k + 1:04d}.png"))
        a = anchors[k]
        c.save()
        c.scale(W / 540, H / 960)
        pat = cairo.SurfacePattern(cache[k])
        pat.set_filter(cairo.FILTER_GOOD)
        c.set_source(pat)
        c.paint()
        c.restore()

        # 위쪽 그라데이션 (제목 가독성)
        g = cairo.LinearGradient(0, 0, 0, 620)
        g.add_color_stop_rgba(0, 0, 0, 0, 0.55)
        g.add_color_stop_rgba(1, 0, 0, 0, 0)
        c.set_source(g)
        c.rectangle(0, 0, W, 620)
        c.fill()
        # 제목: 고정 위치, 첫 0.3초 팝
        tp = max(0.01, ease_out_back(t / 0.3)) if t < 0.3 else 1.0
        c.save()
        c.translate((W - SAFE_RIGHT) / 2 + 60, 318)
        c.scale(tp, tp)
        text(c, title, 0, 0, title_size)
        c.restore()

        # 오른쪽 빈 벽에 고정 라벨: 물건 목록(현재 것은 금색) → '되고 싶었던 나'
        LX, LY = 625, 800
        if t_ghost is None or t < t_ghost:
            shown = [i for i, s_ in sorted(item_ev.items()) if s_ <= t]
            for rank, i in enumerate(reversed(shown)):
                ts = item_ev[i]
                cur = rank == 0
                pop = max(0.01, ease_out_back((t - ts) / 0.3)) if cur else 1.0
                c.save()
                c.translate(LX, LY - rank * 78)
                c.scale(pop, pop)
                text(c, items[i].get("label", ""), 0, 0, 54 if cur else 42, rgb=GOLD if cur else (1, 1, 1),
                     anchor="left", alpha=1.0 if cur else 0.7)
                c.restore()
        elif t_let is None or t < t_let + 2.6:
            # 유령 머리 위 라벨 (유령을 따라 움직임)
            pop = max(0.01, ease_out_back((t - t_ghost - 0.3) / 0.35)) if t > t_ghost + 0.3 else 0.01
            gx, gy = a["ghosts"][0][0] * W, a["ghosts"][0][1] * H
            _label(c, gx, max(gy, 425), sc.get("ghost_label", "되고 싶었던 나"), pop=pop, size=46)

        draw_subtitle(c, t, chunks, y=1440)
        surf.flush()
        proc.stdin.write(surf.get_data())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg 인코딩 실패")
    return work / out_name
