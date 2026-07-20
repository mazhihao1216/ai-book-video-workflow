#!/usr/bin/env python3
"""Bind user-provided visual scenes to prepared caption ranges."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, default=Path.cwd())
    return parser.parse_args()


def main() -> None:
    run = parse_args().run_dir.resolve()
    visuals_path = run / "storyboard" / "visual_assets.json"
    chunks_path = run / "captions" / "subtitle_chunks.txt"
    if not visuals_path.exists():
        raise FileNotFoundError(visuals_path)
    if not chunks_path.exists():
        raise FileNotFoundError(chunks_path)

    board = json.loads(visuals_path.read_text(encoding="utf-8"))
    scenes = board.get("scenes") or []
    chunks = [line.strip() for line in chunks_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not 4 <= len(scenes) <= 6:
        raise ValueError("visual assets must contain 4 to 6 scenes")
    if len(chunks) < len(scenes):
        raise ValueError("caption count must be at least the scene count")

    count, remainder = divmod(len(chunks), len(scenes))
    for index, scene in enumerate(scenes):
        start = index * count + min(index, remainder)
        scene["caption_start"] = start
        scene["caption_end"] = start + count + (1 if index < remainder else 0) - 1

    output = run / "storyboard" / "storyboard.json"
    output.write_text(json.dumps(board, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"ok": True, "scenes": len(scenes), "captions": len(chunks), "storyboard": str(output)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
