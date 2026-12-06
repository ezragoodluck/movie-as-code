"""xAI Grok Imagine API adapter (grok-imagine-image-2.0 & grok-imagine-video-1.5).

Uses official xAI endpoints:
  - POST /v1/images/generations  (establishing keyframes)
  - POST /v1/images/edits        (continuity-referenced & end-frame pixel-locked keyframes)
  - POST /v1/videos/generations  (async I2V with native audio/speech sync -> request_id)
  - GET  /v1/videos/{request_id} (status polling -> video.url)

Authentication is read exclusively from the XAI_API_KEY environment variable.
"""
from __future__ import annotations

import json
import os
import time
import urllib.request
from pathlib import Path
from typing import Any

DEFAULT_XAI_BASE_URL = "https://api.x.ai/v1"
DEFAULT_IMAGE_MODEL = "grok-imagine-image-2.0"
DEFAULT_VIDEO_MODEL = "grok-imagine-video-1.5"


def compose_shot_prompt(storyboard: dict[str, Any], shot: dict[str, Any], *, end_frame: bool = False) -> str:
    """Compose a consistency-anchored prompt combining style_bible and shot directives."""
    style = storyboard.get("style_bible") or {}
    parts = [
        str(style.get("visual_style") or "").strip(),
        str(style.get("character_anchor") or "").strip(),
        str(style.get("lighting_baseline") or "").strip(),
        str(shot.get("camera") or "").strip(),
        str(shot.get("end_frame_prompt") if end_frame else shot.get("prompt") or "").strip(),
    ]
    return ". ".join(p for p in parts if p)


def plan_grok_render_jobs(
    storyboard: dict[str, Any],
    *,
    image_model: str = DEFAULT_IMAGE_MODEL,
    video_model: str = DEFAULT_VIDEO_MODEL,
) -> list[dict[str, Any]]:
    """Build deterministic keyframe + video generation job payloads for every storyboard shot."""
    aspect = str(storyboard.get("aspect_ratio") or "9:16")
    jobs: list[dict[str, Any]] = []

    for shot in storyboard.get("shots") or []:
        sid = str(shot["id"])
        dur = int(round(float(shot.get("duration_sec", 5.0))))
        cref = shot.get("continuity_ref")
        prompt = compose_shot_prompt(storyboard, shot, end_frame=False)

        kf_endpoint = "/images/edits" if cref else "/images/generations"
        kf_payload: dict[str, Any] = {
            "model": image_model,
            "prompt": prompt,
            "aspect_ratio": aspect,
        }
        if cref:
            kf_payload["continuity_ref_shot"] = cref

        end_job = None
        if shot.get("end_frame_prompt"):
            end_job = {
                "endpoint": "/images/edits",
                "payload": {
                    "model": image_model,
                    "prompt": compose_shot_prompt(storyboard, shot, end_frame=True),
                    "aspect_ratio": aspect,
                    "source_shot": sid,
                },
            }

        video_payload: dict[str, Any] = {
            "model": video_model,
            "prompt": prompt,
            "duration": dur,
            "aspect_ratio": aspect,
            "image_source": f"keyframes/{sid}.png",
        }
        if end_job is not None:
            video_payload["end_image_source"] = f"keyframes/{sid}_end.png"

        jobs.append({
            "shot_id": sid,
            "keyframe_job": {"endpoint": kf_endpoint, "payload": kf_payload},
            "end_frame_job": end_job,
            "video_job": {"endpoint": "/videos/generations", "payload": video_payload},
        })
    return jobs


class GrokImagineClient:
    """Zero-dependency HTTP client for xAI Grok Imagine image and async video endpoints."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        base_url: str = DEFAULT_XAI_BASE_URL,
        timeout_sec: int = 30,
    ) -> None:
        self._api_key = (api_key if api_key is not None else os.environ.get("XAI_API_KEY", "")).strip()
        self.base_url = base_url.rstrip("/")
        self.timeout_sec = timeout_sec

    def _headers(self) -> dict[str, str]:
        if not self._api_key:
            raise RuntimeError("XAI_API_KEY environment variable is required for live Grok Imagine calls.")
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def _request_json(self, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        url = f"{self.base_url}/{path.lstrip('/')}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(url, data=data, headers=self._headers(), method=method)
        with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def generate_image(
        self,
        prompt: str,
        *,
        model: str = DEFAULT_IMAGE_MODEL,
        aspect_ratio: str = "9:16",
    ) -> dict[str, Any]:
        return self._request_json(
            "POST",
            "/images/generations",
            {"model": model, "prompt": prompt, "aspect_ratio": aspect_ratio},
        )

    def submit_video(
        self,
        prompt: str,
        *,
        duration: int = 5,
        aspect_ratio: str = "9:16",
        image_url: str | None = None,
        model: str = DEFAULT_VIDEO_MODEL,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": model,
            "prompt": prompt,
            "duration": int(duration),
            "aspect_ratio": aspect_ratio,
        }
        if image_url:
            payload["image_url"] = image_url
        return self._request_json("POST", "/videos/generations", payload)

    def poll_video(
        self,
        request_id: str,
        *,
        poll_interval_sec: float = 5.0,
        max_wait_sec: float = 300.0,
    ) -> dict[str, Any]:
        deadline = time.monotonic() + max_wait_sec
        while True:
            res = self._request_json("GET", f"/videos/{request_id}")
            status = str(res.get("status") or "").lower()
            if status in ("done", "completed", "succeeded"):
                return res
            if status in ("failed", "error", "cancelled"):
                raise RuntimeError(f"Grok video generation failed for {request_id}: {res}")
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Timed out waiting for Grok video {request_id} (last status={status!r})")
            time.sleep(poll_interval_sec)

    def download_asset(self, asset_url: str, destination: Path) -> Path:
        destination.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(asset_url, headers={"User-Agent": "movie-as-code/0.2"})
        with urllib.request.urlopen(req, timeout=max(self.timeout_sec, 60)) as resp:
            destination.write_bytes(resp.read())
        return destination
