import json
from pathlib import Path

from movie_as_code.cli import main

EXAMPLE_SB = Path(__file__).resolve().parent.parent / "examples" / "rainy_station_30s" / "storyboard.json"


def test_cli_validate_and_dry_run_render(capsys):
    assert main(["validate", str(EXAMPLE_SB), "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is True
    assert out["shot_count"] == 6

    assert main(["render", str(EXAMPLE_SB), "--engine", "grok", "--dry-run"]) == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["engine"] == "grok"
    assert len(plan["jobs"]) == 6


def test_cli_render_live_blocked_until_gate_approved(tmp_path: Path, capsys):
    review = tmp_path / "contact_sheet_review.json"
    # Without approval -> exit code 2 (GateBlockedError)
    assert main(["render", str(EXAMPLE_SB), "--engine", "grok", "--review-json", str(review)]) == 2
    capsys.readouterr()

    # Partial failure -> exit code 1
    assert main(["approve-gate", str(review), "--fail", "lighting_baseline_coherent"]) == 1
    capsys.readouterr()
    assert main(["render", str(EXAMPLE_SB), "--engine", "grok", "--review-json", str(review)]) == 2
    capsys.readouterr()

    # Full pass -> exit code 0
    assert main(["approve-gate", str(review), "--reviewer", "qa", "--notes", "all clean"]) == 0
    capsys.readouterr()
    assert main(["render", str(EXAMPLE_SB), "--engine", "grok", "--review-json", str(review)]) == 0


def test_cli_init_and_audio_graph_and_stitch_dry_run(tmp_path: Path, capsys):
    proj_dir = tmp_path / "my_short"
    assert main(["init", str(proj_dir), "--id", "my_short", "--title", "My Short"]) == 0
    capsys.readouterr()

    sb_path = proj_dir / "storyboard.json"
    assert main(["validate", str(sb_path)]) == 0
    capsys.readouterr()

    assert main(["audio-graph", str(sb_path), "--dry-run"]) == 0
    ag = json.loads(capsys.readouterr().out)
    assert ag["node_count"] == 8

    assert main(["stitch", str(sb_path), "--clips-dir", str(tmp_path / "clips"), "--dry-run"]) == 0
    st = json.loads(capsys.readouterr().out)
    assert st["ffmpeg_cmd"][0] == "ffmpeg"
