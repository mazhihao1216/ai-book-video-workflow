#!/usr/bin/env python3
"""Validate the complete publishing bundle after video and cover generation."""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

from project_catalog import refresh_catalog_for_run
from workflow_state import atomic_json, now, update_progress


def probe_cover(path: Path) -> tuple[int, int]:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "json", str(path)],
        check=True,
        capture_output=True,
        text=True,
    )
    stream = json.loads(result.stdout).get("streams", [{}])[0]
    return int(stream.get("width", 0)), int(stream.get("height", 0))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, default=Path.cwd())
    args = parser.parse_args()
    run = args.run_dir.resolve()
    video = run / "render" / "final.mp4"
    cover = run / "render" / "cover.png"
    copy = run / "render" / "publish_copy.txt"
    verification = run / "notes" / "final_verification.json"
    missing = [str(path.relative_to(run)) for path in (video, cover, copy, verification) if not path.exists() or path.stat().st_size == 0]
    if missing:
        raise FileNotFoundError("missing publishing deliverables: " + ", ".join(missing))
    width, height = probe_cover(cover)
    if width <= 0 or height <= 0 or abs(width / height - 9 / 16) > 0.02:
        raise ValueError(f"cover must use a 9:16 portrait ratio, got {width}x{height}")
    publish_copy = copy.read_text(encoding="utf-8").strip()
    if not 50 <= len(publish_copy) <= 300:
        raise ValueError("publish_copy.txt must contain 50-300 characters")
    payload = {
        "ok": True,
        "video": str(video),
        "cover": str(cover),
        "publish_copy": str(copy),
        "cover_size": {"width": width, "height": height},
        "verified_at": now(),
    }
    atomic_json(run / "notes" / "delivery_verification.json", payload)
    update_progress(run, completed="publishing-bundle", current="completed", paused_for_user=False, delivery=payload, error=None)
    refresh_catalog_for_run(run)
    print(json.dumps(payload, ensure_ascii=False))


if __name__ == "__main__":
    main()
