from pathlib import Path
import pytest
from PIL import Image

from movie_as_code.qa_gates import (
    FIVE_QUESTION_CHECKLIST,
    GateBlockedError,
    build_contact_sheet,
    build_four_point_qa_commands,
    detect_tail_freeze,
    enforce_keyframe_gate,
    sample_four_point_timestamps,
    write_gate_review,
)


def test_contact_sheet_renders_valid_png(tmp_path: Path):
    items = []
    for idx, color in enumerate([(200, 80, 60), (60, 180, 120), (60, 100, 210), (220, 190, 60)], 1):
        p = tmp_path / f"shot_0{idx}.png"
        Image.new("RGB", (360, 640), color).save(p)
        items.append((p, f"shot_0{idx}"))

    out = build_contact_sheet(items, tmp_path / "sheet.png", title="Test Sheet", cols=2, tile_width=240)
    assert out.is_file()
    with Image.open(out) as im:
        assert im.width > 480
        assert im.height > 400


def test_keyframe_gate_blocks_when_missing_or_failed(tmp_path: Path):
    review = tmp_path / "contact_sheet_review.json"
    with pytest.raises(GateBlockedError):
        enforce_keyframe_gate(review)

    checks = {k: True for k in FIVE_QUESTION_CHECKLIST}
    checks["left_right_axis_preserved"] = False
    verdict = write_gate_review(review, checks=checks, reviewer="qa")
    assert verdict["passed"] is False
    with pytest.raises(GateBlockedError):
        enforce_keyframe_gate(review)

    checks["left_right_axis_preserved"] = True
    verdict2 = write_gate_review(review, checks=checks, reviewer="qa")
    assert verdict2["passed"] is True
    assert enforce_keyframe_gate(review)["passed"] is True


def test_four_point_timestamps_and_commands(tmp_path: Path):
    pts = sample_four_point_timestamps(5.0)
    assert [tag for tag, _ in pts] == ["00pct", "33pct", "66pct", "100pct"]
    assert pts[0][1] == 0.0
    assert pts[-1][1] < 5.0

    cmds = build_four_point_qa_commands(tmp_path / "shot_01.mp4", tmp_path / "qa", 5.0)
    assert len(cmds) == 4
    assert all(cmd[0] == "ffmpeg" for _, cmd in cmds)


def test_tail_freeze_detector_distinguishes_static_vs_moving(tmp_path: Path):
    f1 = tmp_path / "a.png"
    f2 = tmp_path / "b.png"
    f3 = tmp_path / "c.png"
    Image.new("RGB", (160, 160), (100, 110, 120)).save(f1)
    Image.new("RGB", (160, 160), (100, 110, 120)).save(f2)
    Image.new("RGB", (160, 160), (220, 40, 30)).save(f3)

    assert detect_tail_freeze(f1, f2)["frozen_tail"] is True
    assert detect_tail_freeze(f1, f3)["frozen_tail"] is False
