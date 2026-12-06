from pathlib import Path

from movie_as_code.schema import (
    compute_subtitle_cues,
    load_storyboard,
    scaffold_project,
    validate_storyboard,
)

EXAMPLE_SB = Path(__file__).resolve().parent.parent / "examples" / "rainy_station_30s" / "storyboard.json"


def test_example_storyboard_validates_cleanly():
    sb = load_storyboard(EXAMPLE_SB)
    rep = validate_storyboard(sb)
    assert rep.ok is True
    assert rep.project_id == "rainy_station_30s"
    assert rep.shot_count == 6
    assert rep.total_duration_sec == 30.0
    assert rep.errors == []


def test_continuity_ref_must_reference_earlier_shot():
    sb = load_storyboard(EXAMPLE_SB)
    sb["shots"][0]["continuity_ref"] = "shot_02"
    rep = validate_storyboard(sb)
    assert rep.ok is False
    assert any("continuity_ref" in e for e in rep.errors)


def test_duplicate_shot_id_rejected():
    sb = load_storyboard(EXAMPLE_SB)
    sb["shots"][1]["id"] = sb["shots"][0]["id"]
    rep = validate_storyboard(sb)
    assert rep.ok is False
    assert any("duplicate shot id" in e for e in rep.errors)


def test_invalid_aspect_and_bgm_gain_rejected():
    sb = load_storyboard(EXAMPLE_SB)
    sb["aspect_ratio"] = "21:9"
    sb["audio"]["bgm_gain"] = 1.5
    rep = validate_storyboard(sb)
    assert rep.ok is False
    assert any("aspect_ratio" in e for e in rep.errors)
    assert any("bgm_gain" in e for e in rep.errors)


def test_subtitle_cues_monotonic_and_bounded():
    sb = load_storyboard(EXAMPLE_SB)
    cues = compute_subtitle_cues(sb)
    assert len(cues) == 6
    for prev, cur in zip(cues, cues[1:]):
        assert prev["start_sec"] < prev["end_sec"]
        assert prev["end_sec"] < cur["start_sec"]


def test_scaffold_project_creates_valid_storyboard(tmp_path: Path):
    sb_path = scaffold_project(tmp_path / "demo", "demo_film", "Demo Title")
    assert sb_path.is_file()
    rep = validate_storyboard(load_storyboard(sb_path))
    assert rep.ok is True
    assert rep.shot_count == 3
