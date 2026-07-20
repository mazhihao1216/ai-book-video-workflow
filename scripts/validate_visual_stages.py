#!/usr/bin/env python3
"""Validate storyboard coverage and still-image assets independently of audio work."""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path


SKILL_SCRIPTS = Path(__file__).resolve().parent

from workflow_state import atomic_json, update_progress


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, default=Path.cwd())
    return parser.parse_args()


def main() -> None:
    run = parse_args().run_dir.resolve()
    visuals = run / "storyboard" / "visual_assets.json"
    chunks = run / "captions" / "subtitle_chunks.txt"
    if not visuals.exists():
        raise FileNotFoundError(visuals)
    if not chunks.exists():
        raise FileNotFoundError(chunks)

    config = json.loads((run / "notes" / "effective_config.json").read_text(encoding="utf-8"))
    subprocess.run([
        config["subtitle_python"], str(SKILL_SCRIPTS / "bind_storyboard.py"), "--run-dir", str(run),
    ], cwd=run, check=True)
    subprocess.run([
        config["subtitle_python"], str(SKILL_SCRIPTS / "validate_storyboard.py"),
        str(run / "storyboard" / "storyboard.json"), "--chunks", str(run / "captions" / "subtitle_chunks.txt"),
    ], cwd=run, check=True)

    progress_path = run / "notes" / "run_progress.json"
    progress = json.loads(progress_path.read_text(encoding="utf-8")) if progress_path.exists() else {}
    next_stage = "awaiting-audio" if "caption-alignment" not in progress.get("completed_stages", []) else "hyperframes"
    atomic_json(run / "notes" / "visual_validation.json", {"ok": True, "storyboard": str(run / "storyboard" / "storyboard.json")})
    update_progress(run, completed="visual-validation", current=next_stage, cache_hit=False, error=None)
    print(json.dumps({"ok": True, "run_dir": str(run), "pipeline": "visual"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
