from pathlib import Path
from unittest.mock import MagicMock, patch
import json
import pytest

from movie_as_code.engines.grok_imagine import (
    DEFAULT_IMAGE_MODEL,
    DEFAULT_VIDEO_MODEL,
    GrokImagineClient,
    plan_grok_render_jobs,
)
from movie_as_code.schema import load_storyboard

EXAMPLE_SB = Path(__file__).resolve().parent.parent / "examples" / "rainy_station_30s" / "storyboard.json"


def test_plan_grok_render_jobs_uses_edits_for_continuity_and_end_frames():
    sb = load_storyboard(EXAMPLE_SB)
    jobs = plan_grok_render_jobs(sb)
    assert len(jobs) == 6
    # Shot 1 has no continuity_ref -> /images/generations
    assert jobs[0]["keyframe_job"]["endpoint"] == "/images/generations"
    assert jobs[0]["keyframe_job"]["payload"]["model"] == DEFAULT_IMAGE_MODEL
    # Shot 2 references shot_01 -> /images/edits
    assert jobs[1]["keyframe_job"]["endpoint"] == "/images/edits"
    assert jobs[1]["keyframe_job"]["payload"]["continuity_ref_shot"] == "shot_01"
    # Shot 4 has end_frame_prompt -> generates end_frame_job and passes end_image_source to video
    assert jobs[3]["end_frame_job"] is not None
    assert jobs[3]["video_job"]["payload"]["model"] == DEFAULT_VIDEO_MODEL
    assert jobs[3]["video_job"]["payload"]["end_image_source"] == "keyframes/shot_04_end.png"


def test_client_requires_api_key_for_live_calls(monkeypatch):
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    client = GrokImagineClient()
    with pytest.raises(RuntimeError, match="XAI_API_KEY"):
        client.generate_image("test prompt")


def test_client_submit_and_poll_video_async_lifecycle():
    client = GrokImagineClient(api_key="dummy-api-key-for-unit-test")
    responses = [
        {"request_id": "req_123", "status": "queued"},
        {"request_id": "req_123", "status": "processing"},
        {"request_id": "req_123", "status": "done", "video": {"url": "https://cdn.example/out.mp4"}},
    ]

    def fake_urlopen(req, timeout=30):
        payload = responses.pop(0)
        cm = MagicMock()
        cm.__enter__.return_value.read.return_value = json.dumps(payload).encode("utf-8")
        return cm

    with patch("urllib.request.urlopen", side_effect=fake_urlopen):
        sub = client.submit_video("rainy station", duration=5, aspect_ratio="9:16")
        assert sub["request_id"] == "req_123"
        final = client.poll_video("req_123", poll_interval_sec=0.0, max_wait_sec=5.0)
        assert final["status"] == "done"
        assert final["video"]["url"] == "https://cdn.example/out.mp4"
