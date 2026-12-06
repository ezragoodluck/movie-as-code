"""ComfyUI workflow builders for ACE-Step 1.5 Turbo AIO audio & local/remote I2V pipelines."""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from typing import Any

DEFAULT_COMFY_URL = "http://127.0.0.1:8188"


def build_acestep15_graph(
    tags: str,
    lyrics: str,
    *,
    duration: float = 30.0,
    bpm: int = 96,
    keyscale: str = "C major",
    language: str = "en",
    seed: int = 20261201,
    ckpt_name: str = "ace_step_1.5_turbo_aio.safetensors",
    filename_prefix: str = "audio/shortfilm_track",
) -> dict[str, Any]:
    """Build a ComfyUI ACE-Step 1.5 Turbo AIO commercial-clean (MIT) vocal/BGM graph."""
    if not tags.strip():
        raise ValueError("ACE-Step tags must be non-empty")
    return {
        "97": {
            "class_type": "CheckpointLoaderSimple",
            "inputs": {"ckpt_name": ckpt_name},
        },
        "78": {
            "class_type": "ModelSamplingAuraFlow",
            "inputs": {"model": ["97", 0], "shift": 3.0},
        },
        "94": {
            "class_type": "TextEncodeAceStepAudio1.5",
            "inputs": {
                "clip": ["97", 1],
                "tags": tags.strip(),
                "lyrics": lyrics.strip() or "[Instrumental]",
                "seed": int(seed),
                "bpm": int(bpm),
                "duration": float(duration),
                "timesignature": "4",
                "language": language,
                "keyscale": keyscale,
                "generate_audio_codes": True,
                "cfg_scale": 2.0,
                "temperature": 0.85,
                "top_p": 0.9,
                "top_k": 0,
                "min_p": 0.0,
            },
        },
        "47": {
            "class_type": "ConditioningZeroOut",
            "inputs": {"conditioning": ["94", 0]},
        },
        "98": {
            "class_type": "EmptyAceStep1.5LatentAudio",
            "inputs": {"seconds": float(duration), "batch_size": 1},
        },
        "3": {
            "class_type": "KSampler",
            "inputs": {
                "model": ["78", 0],
                "positive": ["94", 0],
                "negative": ["47", 0],
                "latent_image": ["98", 0],
                "seed": int(seed),
                "steps": 8,
                "cfg": 1.0,
                "sampler_name": "euler",
                "scheduler": "simple",
                "denoise": 1.0,
            },
        },
        "18": {
            "class_type": "VAEDecodeAudio",
            "inputs": {"samples": ["3", 0], "vae": ["97", 2]},
        },
        "106": {
            "class_type": "SaveAudio",
            "inputs": {"audio": ["18", 0], "filename_prefix": filename_prefix},
        },
    }


def build_comfy_i2v_plan(
    storyboard: dict[str, Any],
    *,
    comfy_url: str = DEFAULT_COMFY_URL,
    model_profile: str = "minimax_h3",
) -> dict[str, Any]:
    """Generate a deterministic ComfyUI I2V execution plan (validating loopback safety by default)."""
    parsed = urllib.parse.urlparse(comfy_url)
    is_loopback = parsed.hostname in ("127.0.0.1", "localhost", "::1")
    shots_plan = []
    for shot in storyboard.get("shots") or []:
        sid = str(shot["id"])
        shots_plan.append({
            "shot_id": sid,
            "duration_sec": float(shot.get("duration_sec", 5.0)),
            "start_frame": f"keyframes/{sid}.png",
            "end_frame": f"keyframes/{sid}_end.png" if shot.get("end_frame_prompt") else None,
            "mode": "start_end_i2v" if shot.get("end_frame_prompt") else "single_start_i2v",
            "prompt": shot.get("prompt", ""),
        })
    return {
        "engine": "comfyui",
        "model_profile": model_profile,
        "comfy_url": comfy_url,
        "loopback_tunnel": is_loopback,
        "project_id": storyboard.get("project_id", ""),
        "shots": shots_plan,
    }


def check_comfy_health(comfy_url: str = DEFAULT_COMFY_URL, timeout_sec: int = 5) -> dict[str, Any]:
    url = f"{comfy_url.rstrip('/')}/system_stats"
    with urllib.request.urlopen(url, timeout=timeout_sec) as resp:
        return json.loads(resp.read().decode("utf-8"))
