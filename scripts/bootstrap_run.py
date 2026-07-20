#!/usr/bin/env python3
"""Create a clean self-contained run without making the model write boilerplate."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from project_catalog import refresh_catalog


SKILL_DIR = Path(__file__).resolve().parents[1]
CONFIG = SKILL_DIR / "config" / "defaults.json"
RUN_DIRS = ("research", "audio", "captions", "assets", "storyboard", "preview", "render", "notes")


def safe_name(title: str) -> str:
    value = re.sub(r"[\\/:*?\"<>|\x00-\x1f]", "", title.strip())
    value = re.sub(r"\s+", "-", value).strip(".-")
    return value or "book-video"


def next_run_path(base: Path, title: str) -> Path:
    candidate = base / safe_name(title)
    if not candidate.exists():
        return candidate
    version = 2
    while (base / f"{candidate.name}-v{version}").exists():
        version += 1
    return base / f"{candidate.name}-v{version}"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--book", required=True)
    parser.add_argument("--author", default="")
    parser.add_argument("--runs-dir", type=Path)
    parser.add_argument("--refresh-env", action="store_true")
    parser.add_argument("--skip-preflight", action="store_true", help=argparse.SUPPRESS)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if not CONFIG.is_file():
        raise SystemExit(
            "Missing config/defaults.json. Run scripts/configure.py with your local "
            "voice, BGM, font, and Python paths first."
        )
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    if not args.skip_preflight:
        preflight = [sys.executable, str(SKILL_DIR / "scripts" / "preflight.py")]
        if args.refresh_env:
            preflight.append("--refresh")
        subprocess.run(preflight, check=True, capture_output=True, text=True)

    run = next_run_path(args.runs_dir or Path(config["runs_dir"]), args.book)
    for folder in RUN_DIRS:
        (run / folder).mkdir(parents=True, exist_ok=False)
    (run / "assets" / "user").mkdir()
    (run / "vendor").mkdir()
    shutil.copy2(SKILL_DIR / "assets" / "vendor" / "gsap.min.js", run / "vendor" / "gsap.min.js")
    shutil.copy2(CONFIG, run / "notes" / "effective_config.json")

    (run / "caption-overrides.json").write_text("{}\n", encoding="utf-8")
    manifest = {
        "schema_version": 1,
        "book": {"title": args.book, "author": args.author},
        "run_dir": str(run),
        "config": "notes/effective_config.json",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    progress = {
        "current_stage": "research",
        "completed_stages": ["initialized", "preflight"],
        "paused_for_user": False,
    }
    (run / "notes" / "run_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (run / "notes" / "run_progress.json").write_text(
        json.dumps(progress, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    refresh_catalog(Path(config["workspace"]))
    print(json.dumps({"ok": True, "run_dir": str(run)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
