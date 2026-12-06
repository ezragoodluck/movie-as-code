"""Hard QA gates: 0-VLM keyframe contact-sheet review gate & 4-point video strip inspection."""
from __future__ import annotations

import datetime
import json
import math
import subprocess
from pathlib import Path
from typing import Any

FIVE_QUESTION_CHECKLIST = [
    "character_identity_consistent",   # Face, hair, wardrobe match across shots
    "prop_and_footing_consistent",     # Key props, shoes/socks, posture stay coherent
    "left_right_axis_preserved",       # 180-degree axis and animal/character orientation preserved
    "lighting_baseline_coherent",      # Exposure and color temperature match style_bible
    "no_text_or_anatomy_artifacts",    # No garbled text, extra limbs, or frame-border defects
]


class GateBlockedError(RuntimeError):
    """Raised when a render step is blocked by an unapproved or failed QA gate."""


def build_contact_sheet(
    image_items: list[tuple[Path, str]],
    out_path: Path,
    *,
    title: str = "Keyframe Contact Sheet",
    cols: int = 3,
    tile_width: int = 480,
) -> Path:
    """Assemble labeled keyframes into a high-resolution review grid (requires Pillow)."""
    if not image_items:
        raise ValueError("image_items must be non-empty")
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError as exc:
        raise RuntimeError("Pillow is required to render contact sheets: pip install 'movie-as-code[imaging]'") from exc

    loaded = []
    for p, label in image_items:
        if not Path(p).is_file():
            raise FileNotFoundError(f"Keyframe not found: {p}")
        loaded.append((Image.open(p).convert("RGB"), label))

    w0, h0 = loaded[0][0].size
    tile_h = max(64, int(round(h0 * tile_width / max(w0, 1))))
    pad = 24
    header_h = 56
    label_h = 38
    rows = math.ceil(len(loaded) / max(cols, 1))

    canvas_w = pad + cols * (tile_width + pad)
    canvas_h = header_h + pad + rows * (tile_h + label_h + pad)
    canvas = Image.new("RGB", (canvas_w, canvas_h), (18, 18, 22))
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default()

    draw.text((pad, 18), title[:90], fill=(240, 236, 228), font=font)
    for idx, (im, label) in enumerate(loaded):
        r, c = divmod(idx, cols)
        x = pad + c * (tile_width + pad)
        y = header_h + pad + r * (tile_h + label_h + pad)
        resized = im.resize((tile_width, tile_h), Image.Resampling.LANCZOS)
        canvas.paste(resized, (x, y))
        draw.rectangle([x, y, x + tile_width - 1, y + tile_h - 1], outline=(72, 74, 84), width=2)
        draw.text((x + 6, y + tile_h + 10), label[:64], fill=(235, 228, 215), font=font)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, quality=95)
    return out_path


def write_gate_review(
    review_path: Path,
    *,
    checks: dict[str, bool],
    reviewer: str = "human",
    notes: str = "",
) -> dict[str, Any]:
    """Persist the 5-question keyframe review verdict; passes ONLY if all 5 checks are True."""
    missing = [k for k in FIVE_QUESTION_CHECKLIST if k not in checks]
    if missing:
        raise ValueError(f"Missing required checklist keys: {missing}")
    passed = all(bool(checks[k]) for k in FIVE_QUESTION_CHECKLIST)
    payload = {
        "schema_version": "1.0",
        "reviewed_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "reviewer": reviewer,
        "checks": {k: bool(checks[k]) for k in FIVE_QUESTION_CHECKLIST},
        "passed": passed,
        "notes": notes,
    }
    review_path.parent.mkdir(parents=True, exist_ok=True)
    review_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return payload


def enforce_keyframe_gate(review_path: Path) -> dict[str, Any]:
    """Hard gate invoked prior to expensive GPU/API video generation."""
    if not review_path.is_file():
        raise GateBlockedError(
            f"Keyframe review gate missing ({review_path}). "
            "Inspect contact_sheet.png and run `movie-as-code approve-gate` before video rendering."
        )
    data = json.loads(review_path.read_text(encoding="utf-8"))
    checks = data.get("checks") or {}
    failed_keys = [k for k in FIVE_QUESTION_CHECKLIST if checks.get(k) is not True]
    if data.get("passed") is not True or failed_keys:
        raise GateBlockedError(
            f"Keyframe review gate NOT passed (failed checks: {failed_keys}). Fix keyframes before rendering video."
        )
    return data


def sample_four_point_timestamps(duration_sec: float) -> list[tuple[str, float]]:
    """Return 0%, 33%, 66%, 100% (clamped safely inside clip end) inspection timestamps."""
    d = max(float(duration_sec), 0.2)
    end_t = max(0.0, d - 0.08)
    return [
        ("00pct", 0.0),
        ("33pct", round(d * 0.33, 3)),
        ("66pct", round(d * 0.66, 3)),
        ("100pct", round(end_t, 3)),
    ]


def build_four_point_qa_commands(video_path: Path, out_dir: Path, duration_sec: float) -> list[tuple[Path, list[str]]]:
    """Construct FFmpeg extraction commands for 0% / 33% / 66% / 100% tail-freeze & continuity QA."""
    cmds: list[tuple[Path, list[str]]] = []
    for tag, ts in sample_four_point_timestamps(duration_sec):
        dst = out_dir / f"{video_path.stem}_{tag}.png"
        cmd = [
            "ffmpeg", "-y", "-v", "error",
            "-ss", f"{ts:.3f}",
            "-i", str(video_path),
            "-frames:v", "1",
            str(dst),
        ]
        cmds.append((dst, cmd))
    return cmds


def extract_four_point_frames(video_path: Path, out_dir: Path, duration_sec: float) -> list[Path]:
    """Execute FFmpeg 4-point frame extraction for a rendered clip."""
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for dst, cmd in build_four_point_qa_commands(video_path, out_dir, duration_sec):
        subprocess.run(cmd, check=True)
        written.append(dst)
    return written


def detect_tail_freeze(frame_66_path: Path, frame_100_path: Path, *, mad_threshold: float = 1.5) -> dict[str, Any]:
    """Compare 66% and 100% frames using mean absolute pixel difference to flag frozen video tails."""
    from PIL import Image, ImageChops, ImageStat

    im1 = Image.open(frame_66_path).convert("RGB").resize((160, 160))
    im2 = Image.open(frame_100_path).convert("RGB").resize((160, 160))
    diff = ImageChops.difference(im1, im2)
    mean_abs_diff = sum(ImageStat.Stat(diff).mean) / 3.0
    return {
        "mean_abs_diff": round(mean_abs_diff, 3),
        "threshold": mad_threshold,
        "frozen_tail": mean_abs_diff < mad_threshold,
    }
