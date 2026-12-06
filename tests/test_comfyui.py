from pathlib import Path
import pytest

from movie_as_code.engines.comfyui import build_acestep15_graph, build_comfy_i2v_plan
from movie_as_code.schema import load_storyboard

EXAMPLE_SB = Path(__file__).resolve().parent.parent / "examples" / "rainy_station_30s" / "storyboard.json"


def test_acestep15_graph_structure_and_params():
    g = build_acestep15_graph(
        tags="warm piano, soft rain",
        lyrics="[Instrumental]",
        duration=30.0,
        bpm=92,
        keyscale="F major",
        language="en",
        seed=42,
    )
    assert set(g.keys()) == {"97", "78", "94", "47", "98", "3", "18", "106"}
    assert g["94"]["class_type"] == "TextEncodeAceStepAudio1.5"
    assert g["94"]["inputs"]["bpm"] == 92
    assert g["94"]["inputs"]["duration"] == 30.0
    assert g["3"]["inputs"]["seed"] == 42
    assert g["106"]["class_type"] == "SaveAudio"


def test_acestep15_rejects_empty_tags():
    with pytest.raises(ValueError):
        build_acestep15_graph(tags="   ", lyrics="[Instrumental]")


def test_comfy_i2v_plan_flags_loopback_and_start_end_shots():
    sb = load_storyboard(EXAMPLE_SB)
    plan = build_comfy_i2v_plan(sb, comfy_url="http://127.0.0.1:8188")
    assert plan["loopback_tunnel"] is True
    assert len(plan["shots"]) == 6
    assert plan["shots"][3]["mode"] == "start_end_i2v"
    assert plan["shots"][0]["mode"] == "single_start_i2v"

    remote = build_comfy_i2v_plan(sb, comfy_url="http://198.51.100.10:8188")
    assert remote["loopback_tunnel"] is False
