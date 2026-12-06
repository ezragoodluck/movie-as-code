"""Declarative storyboard.json schema validation, continuity checks, and project scaffolding."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

VALID_ASPECT_RATIOS = {"9:16", "16:9", "1:1", "4:5", "3:4"}
VALID_TRANSITIONS = {"none", "cut", "fadeblack", "dissolve"}
SHOT_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{2,48}$")


@dataclass
class ValidationReport:
    ok: bool
    project_id: str
    shot_count: int
    total_duration_sec: float
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "project_id": self.project_id,
            "shot_count": self.shot_count,
            "total_duration_sec": round(self.total_duration_sec, 3),
            "errors": self.errors,
            "warnings": self.warnings,
        }


def load_storyboard(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"Storyboard file not found: {p}")
    return json.loads(p.read_text(encoding="utf-8"))


def validate_storyboard(data: dict[str, Any]) -> ValidationReport:
    """Validate storyboard structure, shot continuity references, timing, and AI disclosure."""
    errors: list[str] = []
    warnings: list[str] = []

    project_id = str(data.get("project_id") or "").strip()
    if not project_id or not SHOT_ID_RE.match(project_id):
        errors.append("project_id must match ^[a-zA-Z0-9_-]{2,48}$")

    if not str(data.get("title") or "").strip():
        errors.append("title is required")

    aspect = str(data.get("aspect_ratio") or "")
    if aspect not in VALID_ASPECT_RATIOS:
        errors.append(f"aspect_ratio {aspect!r} must be one of {sorted(VALID_ASPECT_RATIOS)}")

    fps = data.get("fps", 24)
    if not isinstance(fps, int) or not (12 <= fps <= 60):
        errors.append("fps must be an integer between 12 and 60")

    style = data.get("style_bible")
    if not isinstance(style, dict) or not str(style.get("visual_style") or "").strip():
        errors.append("style_bible.visual_style is required for cross-shot coherence")
    elif not str(style.get("character_anchor") or "").strip():
        warnings.append("style_bible.character_anchor is empty; character consistency may drift")

    disclosure = data.get("disclosure")
    if not isinstance(disclosure, dict) or disclosure.get("ai_generated") is not True:
        warnings.append("disclosure.ai_generated should be explicitly set to true for platform compliance")

    audio = data.get("audio") or {}
    bgm_gain = audio.get("bgm_gain", 0.25)
    if not isinstance(bgm_gain, (int, float)) or not (0.0 <= float(bgm_gain) <= 1.0):
        errors.append("audio.bgm_gain must be between 0.0 and 1.0")
    elif float(bgm_gain) > 0.35:
        warnings.append(f"audio.bgm_gain={bgm_gain} is high; <= 0.25 is recommended when dialogue is present")

    shots = data.get("shots")
    if not isinstance(shots, list) or len(shots) == 0:
        errors.append("shots must be a non-empty list")
        return ValidationReport(False, project_id, 0, 0.0, errors, warnings)

    seen_ids: set[str] = set()
    total_dur = 0.0
    prev_scene = None

    for idx, shot in enumerate(shots):
        prefix = f"shots[{idx}]"
        if not isinstance(shot, dict):
            errors.append(f"{prefix} must be an object")
            continue

        sid = str(shot.get("id") or "").strip()
        if not sid or not SHOT_ID_RE.match(sid):
            errors.append(f"{prefix}.id invalid: {sid!r}")
        elif sid in seen_ids:
            errors.append(f"duplicate shot id: {sid!r}")

        dur = shot.get("duration_sec")
        if not isinstance(dur, (int, float)) or not (1.0 <= float(dur) <= 15.0):
            errors.append(f"{prefix} ({sid}): duration_sec must be between 1.0 and 15.0")
        else:
            total_dur += float(dur)

        prompt = str(shot.get("prompt") or "").strip()
        if len(prompt) < 15:
            errors.append(f"{prefix} ({sid}): prompt too short (<15 chars)")

        trans = str(shot.get("transition_in") or "cut")
        if trans not in VALID_TRANSITIONS:
            errors.append(f"{prefix} ({sid}): transition_in {trans!r} not in {sorted(VALID_TRANSITIONS)}")
        if idx == 0 and trans not in ("none", "cut"):
            warnings.append(f"{prefix} ({sid}): opening shot normally uses transition_in='none'")

        cref = shot.get("continuity_ref")
        if cref is not None:
            if not isinstance(cref, str) or cref not in seen_ids:
                errors.append(f"{prefix} ({sid}): continuity_ref {cref!r} must reference an earlier shot id")

        scene = str(shot.get("scene") or "").strip()
        if prev_scene and scene and scene != prev_scene and trans == "cut":
            warnings.append(
                f"{prefix} ({sid}): scene changes ({prev_scene} -> {scene}) on hard cut; consider 'fadeblack' or explicit continuity_ref"
            )
        if scene:
            prev_scene = scene

        sub = str(shot.get("subtitle") or "").strip()
        if sub and isinstance(dur, (int, float)) and len(sub) > int(float(dur) * 18):
            warnings.append(f"{prefix} ({sid}): subtitle may be too long to read within {dur}s")

        if sid:
            seen_ids.add(sid)

    target_dur = data.get("target_duration_sec")
    if isinstance(target_dur, (int, float)) and abs(total_dur - float(target_dur)) > 2.0:
        warnings.append(
            f"sum of shot durations ({total_dur:.1f}s) differs from target_duration_sec ({target_dur}s) by > 2.0s"
        )

    return ValidationReport(
        ok=len(errors) == 0,
        project_id=project_id,
        shot_count=len(shots),
        total_duration_sec=total_dur,
        errors=errors,
        warnings=warnings,
    )


def compute_subtitle_cues(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Derive deterministic timeline cues (start_sec, end_sec, text) from storyboard shots."""
    cues: list[dict[str, Any]] = []
    cursor = 0.0
    for shot in data.get("shots") or []:
        dur = float(shot.get("duration_sec", 5.0))
        sub = str(shot.get("subtitle") or "").strip()
        if sub:
            cues.append({
                "shot_id": shot.get("id", ""),
                "start_sec": round(cursor + 0.15, 3),
                "end_sec": round(cursor + max(dur - 0.15, 0.5), 3),
                "text": sub,
            })
        cursor += dur
    return cues


def scaffold_project(project_dir: str | Path, project_id: str, title: str = "Untitled Short Film") -> Path:
    """Create a starter storyboard.json in project_dir."""
    root = Path(project_dir)
    root.mkdir(parents=True, exist_ok=True)
    sb_path = root / "storyboard.json"
    starter = {
        "schema_version": "1.0",
        "project_id": project_id,
        "title": title,
        "aspect_ratio": "9:16",
        "fps": 24,
        "target_duration_sec": 15.0,
        "style_bible": {
            "visual_style": "Cinematic warm anime illustration, soft natural daylight, gentle film grain",
            "character_anchor": "Protagonist wearing a navy jacket and red scarf",
            "lighting_baseline": "Golden late-afternoon sunlight",
        },
        "audio": {
            "bgm_gain": 0.22,
            "loudnorm_lufs": -14.5,
            "acestep": {
                "tags": "warm acoustic guitar, gentle piano, cinematic ambient 96 bpm",
                "lyrics": "[Instrumental]",
                "duration": 15.0,
                "bpm": 96,
                "keyscale": "C major",
                "language": "en",
            },
        },
        "disclosure": {"ai_generated": True, "label": "Created with AI-assisted imagery and audio"},
        "shots": [
            {
                "id": "shot_01",
                "scene": "opening",
                "duration_sec": 5.0,
                "camera": "wide establishing, slow dolly in",
                "prompt": "Warm cinematic anime wide shot of a quiet coastal street at golden hour, protagonist in navy jacket and red scarf",
                "continuity_ref": None,
                "transition_in": "none",
                "subtitle": "Every quiet afternoon carries a story.",
            },
            {
                "id": "shot_02",
                "scene": "opening",
                "duration_sec": 5.0,
                "camera": "medium close-up",
                "prompt": "Same protagonist in navy jacket and red scarf pausing by a wooden railing as sea breeze lifts the scarf",
                "continuity_ref": "shot_01",
                "transition_in": "cut",
                "subtitle": "Pause long enough and you can hear it.",
            },
            {
                "id": "shot_03",
                "scene": "horizon",
                "duration_sec": 5.0,
                "camera": "slow pull-back",
                "prompt": "Wide backlit silhouette of the protagonist in navy jacket and red scarf looking out over golden sunlit waves",
                "continuity_ref": "shot_02",
                "transition_in": "fadeblack",
                "subtitle": "Tomorrow starts right here.",
            },
        ],
    }
    sb_path.write_text(json.dumps(starter, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return sb_path
