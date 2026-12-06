from pathlib import Path
import pytest

from movie_as_code.schema import load_storyboard
from movie_as_code.stitch import build_stitch_command, format_srt_timestamp, write_srt

EXAMPLE_SB = Path(__file__).resolve().parent.parent / "examples" / "rainy_station_30s" / "storyboard.json"


def test_format_srt_timestamp():
    assert format_srt_timestamp(0.0) == "00:00:00,000"
    assert format_srt_timestamp(65.25) == "00:01:05,250"
    assert format_srt_timestamp(3661.5) == "01:01:01,500"


def test_write_srt_contains_all_shot_subtitles(tmp_path: Path):
    sb = load_storyboard(EXAMPLE_SB)
    srt = write_srt(sb, tmp_path / "subtitles.srt")
    txt = srt.read_text(encoding="utf-8")
    assert "The 7:15 train was always late on Fridays." in txt
    assert "See you next Friday." in txt
    assert "-->" in txt


def test_build_stitch_command_includes_fadeblack_loudnorm_and_srt(tmp_path: Path):
    sb = load_storyboard(EXAMPLE_SB)
    clips = [tmp_path / f"shot_0{i}.mp4" for i in range(1, 7)]
    cmd = build_stitch_command(
        sb,
        clips,
        tmp_path / "final.mp4",
        bgm_path=tmp_path / "bgm.wav",
        srt_path=tmp_path / "subtitles.srt",
    )
    assert cmd[0] == "ffmpeg"
    fc = cmd[cmd.index("-filter_complex") + 1]
    assert "scale=1080:1920" in fc
    assert "fade=t=in:st=0:d=0.35" in fc
    assert "concat=n=6:v=1:a=0" in fc
    assert "loudnorm=I=-14.5" in fc
    assert "subtitles=" in fc


def test_build_stitch_command_rejects_mismatched_clip_count(tmp_path: Path):
    sb = load_storyboard(EXAMPLE_SB)
    with pytest.raises(ValueError):
        build_stitch_command(sb, [tmp_path / "only_one.mp4"], tmp_path / "final.mp4")
