#!/usr/bin/env python3
"""Run deterministic caption, asset, narration, audio, and alignment stages."""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from workflow_state import cache_hit, store_cache, update_progress

SKILL_SCRIPTS = Path(__file__).resolve().parent


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, default=Path.cwd())
    return parser.parse_args()


def execute(command: list[str], cwd: Path) -> None:
    subprocess.run(command, cwd=cwd, check=True)


def main() -> None:
    run = parse_args().run_dir.resolve()
    required = [run / "narration_approved.txt", run / "storyboard" / "visual_assets.json"]
    for path in required:
        if not path.exists():
            raise FileNotFoundError(path)
    stage = "audio-stages"
    try:
        execute([sys.executable, str(SKILL_SCRIPTS / "run_audio_stages.py"), "--run-dir", str(run)], run)
        # Scene image bytes join the hash so a swapped image (same manifest bytes)
        # still invalidates validation and the downstream build/render chain.
        visual_inputs = [
            run / "storyboard" / "visual_assets.json", run / "captions" / "subtitle_chunks.txt",
            SKILL_SCRIPTS / "bind_storyboard.py", SKILL_SCRIPTS / "validate_storyboard.py",
            SKILL_SCRIPTS / "validate_visual_stages.py",
        ] + sorted((run / "assets").glob("scene_*.jpg"))
        visual_outputs = [run / "storyboard" / "visual_assets.json", run / "notes" / "visual_validation.json"]
        stage = "visual-validation"
        hit = cache_hit(run, stage, visual_inputs, visual_outputs)
        update_progress(run, current=stage, cache_hit=hit, error=None)
        if not hit:
            execute([sys.executable, str(SKILL_SCRIPTS / "validate_visual_stages.py"), "--run-dir", str(run)], run)
            store_cache(run, stage, visual_inputs, visual_outputs)
        update_progress(run, completed="audio-and-visual-validation", current="hyperframes", cache_hit=hit, error=None)
        print({"ok": True, "run_dir": str(run), "next_stage": "hyperframes", "cache_hit": hit})
    except Exception as exc:
        update_progress(run, current=stage, cache_hit=False, error=str(exc), failed_at_stage=stage)
        raise


if __name__ == "__main__":
    main()
