#!/usr/bin/env python3
"""Return one compact workflow state and the only relevant next action."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def load(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}


def state_for(run: Path) -> dict:
    progress = load(run / "notes" / "run_progress.json")
    if progress.get("error"):
        if progress.get("retryable") and str(progress.get("failed_at_stage", "")).startswith("weread-"):
            action = progress.get("recovery_command") or f'python scripts/book_video.py research --run-dir "{run}"'
            return {
                "state": "research-retryable",
                "error": progress["error"],
                "next_actions": [action],
            }
        return {"state": "failed", "next_actions": ["inspect only the failing stage log"]}
    if (run / "notes" / "delivery_verification.json").exists():
        return {"state": "completed", "next_actions": ["report the verified publishing bundle"]}
    if not (run / "research" / "research.json").exists():
        return {"state": "research", "next_actions": ["run book_video.py advance"]}
    if not (run / "narration_approved.txt").exists() or not (run / "storyboard" / "creative_brief.json").exists():
        return {"state": "content", "next_actions": ["fill content_package.json and run book_video.py advance"]}
    branches = {
        "audio": all((run / item).exists() for item in ("audio/final_mix_bgm_up.wav", "captions/subtitle_aligned.json")),
        "visuals": (run / "notes" / "visual_validation.json").exists(),
        "translations": (run / "captions" / "caption_translations.json").exists(),
    }
    actions = []
    if not branches["audio"]:
        actions.append("run book_video.py audio and keep it attached")
    if not branches["visuals"]:
        actions.append("provide images, then run book_video.py assets")
    if not branches["translations"]:
        actions.append("translate prepared chunks, then run book_video.py translations")
    if not actions:
        actions.append("run book_video.py advance")
    return {"state": "parallel-preparation" if len(actions) > 1 or not all(branches.values()) else "ready-to-render", "branches": branches, "next_actions": actions}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, default=Path.cwd())
    args = parser.parse_args()
    run = args.run_dir.resolve()
    payload = state_for(run)
    progress = load(run / "notes" / "run_progress.json")
    if progress.get("failed_at_stage"):
        payload["failed_at_stage"] = progress["failed_at_stage"]
    if progress.get("error"):
        payload["error"] = progress["error"]
    print(json.dumps(payload, ensure_ascii=False))


if __name__ == "__main__":
    main()
