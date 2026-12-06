"""Unified CLI for movie-as-code."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from movie_as_code.engines.comfyui import DEFAULT_COMFY_URL, build_acestep15_graph, build_comfy_i2v_plan
from movie_as_code.engines.grok_imagine import plan_grok_render_jobs
from movie_as_code.qa_gates import (
    FIVE_QUESTION_CHECKLIST,
    GateBlockedError,
    build_contact_sheet,
    enforce_keyframe_gate,
    extract_four_point_frames,
    write_gate_review,
)
from movie_as_code.schema import load_storyboard, scaffold_project, validate_storyboard
from movie_as_code.stitch import build_stitch_command, stitch_film, write_srt


def _resolve_out_dir(storyboard_path: Path, project_id: str, out_arg: str | None) -> Path:
    if out_arg:
        return Path(out_arg)
    return storyboard_path.parent / "outputs" / project_id


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="movie-as-code",
        description="Declarative AI short-film pipeline (QA gates · Grok Imagine & ComfyUI · FFmpeg assembly)",
    )
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="Scaffold a new starter storyboard.json")
    p_init.add_argument("project_dir", help="Target directory for the new short film")
    p_init.add_argument("--id", dest="project_id", required=True, help="Project identifier")
    p_init.add_argument("--title", default="Untitled Short Film")

    p_val = sub.add_parser("validate", help="Validate storyboard schema, continuity refs, and timing")
    p_val.add_argument("storyboard", help="Path to storyboard.json")
    p_val.add_argument("--json", action="store_true")

    p_cs = sub.add_parser("contact-sheet", help="Assemble labeled 3x2 keyframe contact sheet")
    p_cs.add_argument("storyboard", help="Path to storyboard.json")
    p_cs.add_argument("--keyframes-dir", required=True, help="Directory containing <shot_id>.png images")
    p_cs.add_argument("--out", default=None, help="Output PNG path")

    p_gate = sub.add_parser("approve-gate", help="Record 5-question keyframe review verdict")
    p_gate.add_argument("review_json", help="Path to write contact_sheet_review.json")
    p_gate.add_argument("--reviewer", default="human")
    p_gate.add_argument("--notes", default="")
    p_gate.add_argument("--fail", action="append", default=[], choices=FIVE_QUESTION_CHECKLIST, help="Mark specific checks failed")

    p_ren = sub.add_parser("render", help="Plan or execute video rendering (enforces keyframe QA gate)")
    p_ren.add_argument("storyboard", help="Path to storyboard.json")
    p_ren.add_argument("--engine", default="grok", choices=["grok", "comfyui"])
    p_ren.add_argument("--comfy-url", default=DEFAULT_COMFY_URL)
    p_ren.add_argument("--review-json", default=None, help="Path to contact_sheet_review.json")
    p_ren.add_argument("--dry-run", action="store_true", help="Print deterministic job plan without billing API/GPU")

    p_aud = sub.add_parser("audio-graph", help="Emit ComfyUI ACE-Step 1.5 Turbo AIO audio workflow graph")
    p_aud.add_argument("storyboard", help="Path to storyboard.json")
    p_aud.add_argument("--seed", type=int, default=20261201)
    p_aud.add_argument("--dry-run", action="store_true")

    p_st = sub.add_parser("stitch", help="Build or run local 0-CU FFmpeg assembly + SRT subtitles")
    p_st.add_argument("storyboard", help="Path to storyboard.json")
    p_st.add_argument("--clips-dir", required=True, help="Directory containing <shot_id>.mp4 clips")
    p_st.add_argument("--bgm", default=None, help="Optional BGM/vocal WAV/MP3 path")
    p_st.add_argument("--out", default=None, help="Output MP4 path")
    p_st.add_argument("--dry-run", action="store_true")

    p_qa = sub.add_parser("qa-frames", help="Extract 0%%/33%%/66%%/100%% frames from a clip for tail-freeze QA")
    p_qa.add_argument("video", help="Path to MP4 clip")
    p_qa.add_argument("--duration", type=float, required=True)
    p_qa.add_argument("--out-dir", required=True)

    args = ap.parse_args(argv)

    if args.cmd == "init":
        sb_path = scaffold_project(args.project_dir, args.project_id, args.title)
        print(f"[INIT] Created {sb_path}")
        return 0

    if args.cmd == "validate":
        sb = load_storyboard(args.storyboard)
        rep = validate_storyboard(sb)
        if args.json:
            print(json.dumps(rep.to_dict(), indent=2, ensure_ascii=False))
        else:
            status = "PASS" if rep.ok else "FAIL"
            print(f"[VALIDATE {status}] project={rep.project_id} shots={rep.shot_count} duration={rep.total_duration_sec:.1f}s")
            for e in rep.errors:
                print(f"  ERROR: {e}")
            for w in rep.warnings:
                print(f"  WARN:  {w}")
        return 0 if rep.ok else 1

    if args.cmd == "contact-sheet":
        sb_path = Path(args.storyboard)
        sb = load_storyboard(sb_path)
        kf_dir = Path(args.keyframes_dir)
        items = [(kf_dir / f"{s['id']}.png", f"{s['id']} · {s.get('scene', '')}") for s in sb.get("shots", [])]
        out_png = Path(args.out) if args.out else _resolve_out_dir(sb_path, sb["project_id"], None) / "contact_sheet.png"
        build_contact_sheet(items, out_png, title=f"{sb.get('title', sb['project_id'])} · Keyframes")
        print(f"[CONTACT-SHEET] Saved {out_png}")
        return 0

    if args.cmd == "approve-gate":
        failed = set(args.fail or [])
        checks = {k: (k not in failed) for k in FIVE_QUESTION_CHECKLIST}
        verdict = write_gate_review(Path(args.review_json), checks=checks, reviewer=args.reviewer, notes=args.notes)
        print(json.dumps(verdict, indent=2, ensure_ascii=False))
        return 0 if verdict["passed"] else 1

    if args.cmd == "render":
        sb_path = Path(args.storyboard)
        sb = load_storyboard(sb_path)
        rep = validate_storyboard(sb)
        if not rep.ok:
            print(f"[RENDER BLOCKED] Storyboard validation failed: {rep.errors}", file=sys.stderr)
            return 1

        if not args.dry_run:
            review_path = Path(args.review_json) if args.review_json else _resolve_out_dir(sb_path, sb["project_id"], None) / "contact_sheet_review.json"
            try:
                enforce_keyframe_gate(review_path)
            except GateBlockedError as exc:
                print(f"[RENDER BLOCKED] {exc}", file=sys.stderr)
                return 2
            print(
                f"[RENDER] Gate passed. Use movie_as_code.engines.{args.engine} with your configured credentials/endpoint to execute live jobs."
            )
            return 0

        if args.engine == "grok":
            plan = {"dry_run": True, "engine": "grok", "project_id": sb["project_id"], "jobs": plan_grok_render_jobs(sb)}
        else:
            plan = {"dry_run": True, **build_comfy_i2v_plan(sb, comfy_url=args.comfy_url)}
        print(json.dumps(plan, indent=2, ensure_ascii=False))
        return 0

    if args.cmd == "audio-graph":
        sb = load_storyboard(args.storyboard)
        ac = (sb.get("audio") or {}).get("acestep") or {}
        graph = build_acestep15_graph(
            tags=str(ac.get("tags") or "cinematic ambient"),
            lyrics=str(ac.get("lyrics") or "[Instrumental]"),
            duration=float(ac.get("duration", sb.get("target_duration_sec", 30.0))),
            bpm=int(ac.get("bpm", 96)),
            keyscale=str(ac.get("keyscale", "C major")),
            language=str(ac.get("language", "en")),
            seed=args.seed,
            filename_prefix=f"audio/{sb['project_id']}_track",
        )
        if args.dry_run:
            print(json.dumps({"dry_run": True, "project_id": sb["project_id"], "node_count": len(graph), "nodes": list(graph.keys())}, indent=2))
        else:
            print(json.dumps(graph, indent=2, ensure_ascii=False))
        return 0

    if args.cmd == "stitch":
        sb_path = Path(args.storyboard)
        sb = load_storyboard(sb_path)
        clips_dir = Path(args.clips_dir)
        clip_paths = [clips_dir / f"{s['id']}.mp4" for s in sb.get("shots", [])]
        out_dir = _resolve_out_dir(sb_path, sb["project_id"], None)
        out_mp4 = Path(args.out) if args.out else out_dir / "final.mp4"
        srt_path = out_dir / "subtitles.srt"
        if args.dry_run:
            cmd = build_stitch_command(sb, clip_paths, out_mp4, bgm_path=Path(args.bgm) if args.bgm else None, srt_path=srt_path)
            print(json.dumps({"dry_run": True, "ffmpeg_cmd": cmd}, indent=2))
        else:
            write_srt(sb, srt_path)
            stitch_film(sb, clip_paths, out_mp4, bgm_path=Path(args.bgm) if args.bgm else None, srt_path=srt_path, dry_run=False)
            print(f"[STITCH] Rendered {out_mp4}")
        return 0

    if args.cmd == "qa-frames":
        written = extract_four_point_frames(Path(args.video), Path(args.out_dir), args.duration)
        for p in written:
            print(f"[QA-FRAME] {p}")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
