#!/usr/bin/env python3
"""Join completed audio, visual, and translation branches, then render once."""
from __future__ import annotations

import argparse
import fcntl
import json
import subprocess
import sys
from pathlib import Path

from workflow_state import atomic_json, cache_hit, now, store_cache, update_progress

SKILL_SCRIPTS = Path(__file__).resolve().parent
REQUIRED_BEFORE_RENDER = ("audio/final_mix_bgm_up.wav", "captions/subtitle_aligned.json", "captions/caption_translations.json", "storyboard/visual_assets.json")
HYPERFRAMES = ("npx", "--yes", "hyperframes")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, default=Path.cwd())
    return parser.parse_args()


def set_pipeline(run: Path, stage: str, detail: str) -> None:
    atomic_json(run / "notes" / "pipeline_state.json", {"status": "running", "stage": stage, "detail": detail})


def run_logged(command: list[str], run: Path, log_name: str) -> None:
    with (run / "notes" / log_name).open("a", encoding="utf-8") as log:
        subprocess.run(
            command,
            cwd=run,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            check=True,
        )


def require_files(run: Path, relative_paths: tuple[str, ...]) -> None:
    missing = [item for item in relative_paths if not (run / item).exists()]
    if missing:
        raise FileNotFoundError("missing readiness artifacts: " + ", ".join(missing))


def cached_command(run: Path, stage: str, command: list[str], inputs: list[Path], outputs: list[Path], log: str) -> bool:
    values = [" ".join(command)]
    hit = cache_hit(run, stage, inputs, outputs, values)
    update_progress(run, current=stage, cache_hit=hit, error=None)
    print(json.dumps({"ok": True, "state": "stage-start", "stage": stage, "cache_hit": hit}), flush=True)
    if not hit:
        run_logged(command, run, log)
        store_cache(run, stage, inputs, outputs, values)
    update_progress(run, completed=stage, current=stage, cache_hit=hit, error=None)
    print(json.dumps({"ok": True, "state": "stage-complete", "stage": stage, "cache_hit": hit}), flush=True)
    return hit


def scene_image_paths(run: Path) -> list[Path]:
    """Scene image bytes join downstream hashes so replaced user artwork
    invalidates build/check/render even when manifest bytes stay identical."""
    return sorted((run / "assets").glob("scene_*.jpg"))


def main() -> None:
    run = parse_args().run_dir.resolve()
    orchestrator_lock = (run / "notes" / "orchestrator.lock").open("a+")
    try:
        fcntl.flock(orchestrator_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print(json.dumps({"ok": True, "state": "already-running"}, ensure_ascii=False))
        return
    stage = "preparation"
    try:
        require_files(run, ("notes/effective_config.json", "storyboard/creative_brief.json"))
        config = json.loads((run / "notes" / "effective_config.json").read_text(encoding="utf-8"))
        set_pipeline(run, stage, "等待三个独立准备分支汇合")
        missing = [item for item in REQUIRED_BEFORE_RENDER if not (run / item).exists()]
        if not (run / "notes" / "visual_validation.json").exists():
            missing.append("notes/visual_validation.json")
        if missing:
            update_progress(run, current="awaiting-branches", paused_for_user=False, error=None)
            print(json.dumps({"ok": True, "state": "awaiting-branches", "missing": missing}, ensure_ascii=False))
            return

        update_progress(run, completed="audio-and-visual-validation", current="hyperframes", error=None)
        require_files(run, REQUIRED_BEFORE_RENDER)

        scene_images = scene_image_paths(run)
        build_inputs = [
            run / "notes" / "effective_config.json",
            run / "notes" / "run_manifest.json",
            run / "storyboard" / "storyboard.json",
        ] + [run / p for p in REQUIRED_BEFORE_RENDER] + scene_images + [SKILL_SCRIPTS / "build_composition.py"]
        stage = "hyperframes-build"
        cached_command(run, stage, [sys.executable, str(SKILL_SCRIPTS / "build_composition.py"), "--run-dir", str(run)], build_inputs, [run / "index.html"], "finalize_pipeline.log")

        qa_inputs = [run / "index.html", run / "storyboard" / "visual_assets.json"] + scene_images
        stage = "hyperframes-lint"
        cached_command(run, stage, [*HYPERFRAMES, "lint", "."], qa_inputs, [run / "index.html"], "hyperframes_qa.log")
        stage = "hyperframes-strict-check"
        cached_command(run, stage, [*HYPERFRAMES, "check", ".", "--at-transitions", "--strict"], qa_inputs, [run / "index.html"], "hyperframes_qa.log")

        output = run / "render" / "final.mp4"
        output.parent.mkdir(parents=True, exist_ok=True)
        render_inputs = [run / "index.html", run / "audio" / "final_mix_bgm_up.wav"] + scene_images
        video = config["video"]
        stage = "render"
        cached_command(run, stage, [*HYPERFRAMES, "render", ".", "--fps", str(video["fps"]), "--resolution", video["resolution"], "--quality", video["render_quality"], "--output", str(output)], render_inputs, [output], "hyperframes_render.log")

        stage = "final-verification"
        verification = run / "notes" / "final_verification.json"
        verify_values = ["ffprobe-streams-v2", json.dumps(video, sort_keys=True)]
        hit = cache_hit(run, stage, [output], [verification], verify_values)
        if not hit:
            probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration,size", "-show_entries", "stream=codec_type,width,height,r_frame_rate", "-of", "json", str(output)], capture_output=True, text=True, check=True)
            probe_data = json.loads(probe.stdout)
            data = probe_data.get("format", {})
            streams = probe_data.get("streams", [])
            video_streams = [item for item in streams if item.get("codec_type") == "video"]
            audio_streams = [item for item in streams if item.get("codec_type") == "audio"]
            valid_video = video_streams and video_streams[0].get("width") == video["width"] and video_streams[0].get("height") == video["height"] and video_streams[0].get("r_frame_rate") == f"{video['fps']}/1"
            if float(data.get("duration", 0)) <= 0 or int(data.get("size", 0)) <= 0 or not valid_video or not audio_streams:
                raise RuntimeError("final MP4 verification failed fixed stream contract")
            atomic_json(verification, {"ok": True, "output": str(output), "duration": float(data["duration"]), "size": int(data["size"]), "video": video_streams[0], "audio": audio_streams[0], "verified_at": now()})
            store_cache(run, stage, [output], [verification], verify_values)

        stage = "cover-generation"
        run_logged([sys.executable, str(SKILL_SCRIPTS / "generate_cover.py"), "--run-dir", str(run)], run, "cover_generation.log")
        stage = "delivery-validation"
        run_logged([sys.executable, str(SKILL_SCRIPTS / "validate_delivery.py"), "--run-dir", str(run)], run, "delivery_validation.log")
        update_progress(run, completed=stage, current="completed", cache_hit=hit, error=None, failed_at_stage=None, visual_branch="user-provided", final_output=str(output))
        atomic_json(run / "notes" / "pipeline_state.json", {"status": "completed", "stage": "completed", "detail": "完整发布包已验证", "output": str(output)})
        print(json.dumps({"ok": True, "output": str(output), "verification": str(verification), "cache_hit": hit}, ensure_ascii=False))
    except Exception as exc:
        update_progress(run, current=stage, failed_at_stage=stage, cache_hit=False, error=str(exc))
        atomic_json(run / "notes" / "pipeline_state.json", {"status": "failed", "stage": stage, "error": str(exc)})
        raise


if __name__ == "__main__":
    main()
