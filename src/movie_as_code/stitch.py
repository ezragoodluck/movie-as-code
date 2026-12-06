"""Deterministic zero-CU local FFmpeg assembly for multi-shot AI short films."""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from movie_as_code.schema import compute_subtitle_cues

ASPECT_DIMENSIONS = {
    "9:16": (1080, 1920),
    "16:9": (1920, 1080),
    "1:1": (1080, 1080),
    "4:5": (1080, 1350),
    "3:4": (1080, 1440),
}


def format_srt_timestamp(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    h, rem = divmod(ms_total, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_srt(storyboard: dict[str, Any], out_path: Path) -> Path:
    """Write deterministic SRT subtitle file aligned to storyboard shot durations."""
    cues = compute_subtitle_cues(storyboard)
    blocks: list[str] = []
    for idx, cue in enumerate(cues, 1):
        blocks.append(
            f"{idx}\n"
            f"{format_srt_timestamp(cue['start_sec'])} --> {format_srt_timestamp(cue['end_sec'])}\n"
            f"{cue['text']}\n"
        )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(blocks), encoding="utf-8")
    return out_path


def build_stitch_command(
    storyboard: dict[str, Any],
    clip_paths: list[Path],
    output_path: Path,
    *,
    bgm_path: Path | None = None,
    srt_path: Path | None = None,
) -> list[str]:
    """Build deterministic FFmpeg command with fadeblack transitions, loudnorm audio, and optional SRT."""
    shots = storyboard.get("shots") or []
    if len(clip_paths) != len(shots) or not clip_paths:
        raise ValueError(f"Expected {len(shots)} clip paths, got {len(clip_paths)}")

    aspect = str(storyboard.get("aspect_ratio") or "9:16")
    w, h = ASPECT_DIMENSIONS.get(aspect, (1080, 1920))
    fps = int(storyboard.get("fps", 24))
    audio_cfg = storyboard.get("audio") or {}
    bgm_gain = float(audio_cfg.get("bgm_gain", 0.22))
    lufs = float(audio_cfg.get("loudnorm_lufs", -14.5))

    cmd = ["ffmpeg", "-y", "-v", "error"]
    for cp in clip_paths:
        cmd += ["-i", str(cp)]
    if bgm_path is not None:
        cmd += ["-i", str(bgm_path)]

    filter_parts: list[str] = []
    concat_inputs: list[str] = []
    for idx, shot in enumerate(shots):
        dur = float(shot.get("duration_sec", 5.0))
        trans = str(shot.get("transition_in") or "cut")
        vchain = [
            f"scale={w}:{h}:force_original_aspect_ratio=increase",
            f"crop={w}:{h}",
            f"fps={fps}",
            f"trim=duration={dur:.3f}",
            "setpts=PTS-STARTPTS",
        ]
        if trans == "fadeblack":
            vchain.append("fade=t=in:st=0:d=0.35")
        filter_parts.append(f"[{idx}:v]" + ",".join(vchain) + f"[v{idx}]")
        concat_inputs.append(f"[v{idx}]")

    v_out = "vcat"
    filter_parts.append(f"{''.join(concat_inputs)}concat=n={len(shots)}:v=1:a=0[{v_out}]")

    if srt_path is not None:
        escaped_srt = str(srt_path).replace("\\", "\\\\").replace(":", "\\:")
        filter_parts.append(f"[{v_out}]subtitles='{escaped_srt}'[vfinal]")
        v_out = "vfinal"

    maps = ["-map", f"[{v_out}]"]
    if bgm_path is not None:
        bgm_idx = len(clip_paths)
        filter_parts.append(
            f"[{bgm_idx}:a]volume={bgm_gain:.3f},loudnorm=I={lufs:.1f}:TP=-1.5:LRA=11[afinal]"
        )
        maps += ["-map", "[afinal]", "-shortest"]

    cmd += [
        "-filter_complex", ";".join(filter_parts),
        *maps,
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-preset", "medium",
        "-movflags", "+faststart",
    ]
    if bgm_path is not None:
        cmd += ["-c:a", "aac", "-b:a", "192k", "-ar", "48000"]
    cmd.append(str(output_path))
    return cmd


def stitch_film(
    storyboard: dict[str, Any],
    clip_paths: list[Path],
    output_path: Path,
    *,
    bgm_path: Path | None = None,
    srt_path: Path | None = None,
    dry_run: bool = False,
) -> list[str]:
    """Execute or dry-run local FFmpeg film assembly."""
    cmd = build_stitch_command(storyboard, clip_paths, output_path, bgm_path=bgm_path, srt_path=srt_path)
    if not dry_run:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(cmd, check=True)
    return cmd
