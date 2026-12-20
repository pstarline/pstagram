"""ffmpeg 로 B-roll + 내레이션 + 자막 + (선택) 배경음악을 1080x1920 릴스로 합친다."""
from __future__ import annotations

import random
from pathlib import Path

from .media import run

VF_FIT = "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,setsar=1,format=yuv420p"


def render_segment(src: Path, dur: float, dest: Path, zoom: bool = True) -> Path:
    vf = VF_FIT
    if zoom:  # 스톡 영상에 살짝 줌인 (Ken Burns) → 컷마다 움직임이 생겨 이탈률 감소
        vf += (",zoompan=z='min(1+0.0009*on,1.08)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
               ":d=1:s=1080x1920:fps=30")
    run(["ffmpeg", "-y", "-v", "error", "-stream_loop", "-1", "-i", src, "-t", f"{dur:.3f}",
         "-vf", vf, "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
         "-r", "30", "-pix_fmt", "yuv420p", dest])
    return dest


def pick_music(music_dir: Path) -> Path | None:
    if not music_dir.exists():
        return None
    tracks = [p for p in music_dir.iterdir() if p.suffix.lower() in (".mp3", ".m4a", ".wav", ".aac")]
    return random.choice(tracks) if tracks else None


def render(work: Path, clips: list[Path], bounds: list[tuple[float, float]], voice: Path,
           ass_name: str, font_dir: str, music: Path | None, music_volume: float,
           out_name: str = "final.mp4") -> Path:
    seg_paths = []
    for i, (clip, (s, e)) in enumerate(zip(clips, bounds)):
        seg_paths.append(render_segment(clip, e - s, work / f"seg_{i}.mp4"))
    concat_list = work / "concat.txt"
    concat_list.write_text("".join(f"file '{p.name}'\n" for p in seg_paths))
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", concat_list.name,
         "-c", "copy", "body.mp4"], cwd=work)

    total = bounds[-1][1]
    ass_opt = f"ass={ass_name}" + (f":fontsdir={font_dir}" if font_dir else "")
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", "body.mp4", "-i", voice.name]
    if music:
        cmd += ["-stream_loop", "-1", "-i", str(music.resolve())]
        afilter = (f"[1:a]aresample=44100,apad[v];[2:a]aresample=44100,volume={music_volume}[m];"
                   f"[v][m]amix=inputs=2:duration=first:dropout_transition=0,"
                   f"afade=t=out:st={max(total - 0.6, 0):.2f}:d=0.6[a]")
    else:
        afilter = "[1:a]aresample=44100,apad[a]"
    cmd += ["-filter_complex", f"[0:v]{ass_opt}[vout];{afilter}",
            "-map", "[vout]", "-map", "[a]", "-t", f"{total:.3f}",
            "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-profile:v", "high", "-level", "4.1",
            "-pix_fmt", "yuv420p", "-r", "30", "-c:a", "aac", "-b:a", "160k", "-ar", "44100",
            "-movflags", "+faststart", out_name]
    run(cmd, cwd=work)
    return work / out_name
