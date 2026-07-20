#!/usr/bin/env python3
"""Normalize a user image folder and create the fixed visual-assets manifest."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from PIL import Image, ImageOps

from workflow_state import atomic_json, update_progress


SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}


def normalize_image(source: Path, output: Path, width: int, height: int) -> str:
    with Image.open(source) as opened:
        if getattr(opened, "is_animated", False) or getattr(opened, "n_frames", 1) > 1:
            raise ValueError(f"animated image is not allowed: {source}")
        image = ImageOps.exif_transpose(opened).convert("RGB")
        source_ratio = image.width / image.height
        target_ratio = width / height
        if source_ratio > target_ratio:
            crop_width = round(image.height * target_ratio)
            left = (image.width - crop_width) // 2
            image = image.crop((left, 0, left + crop_width, image.height))
        else:
            crop_height = round(image.width / target_ratio)
            top = (image.height - crop_height) // 2
            image = image.crop((0, top, image.width, top + crop_height))
        image = image.resize((width, height), Image.Resampling.LANCZOS)
        output.parent.mkdir(parents=True, exist_ok=True)
        image.save(output, "JPEG", quality=94, optimize=True)
    return hashlib.sha256(output.read_bytes()).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, default=Path.cwd())
    parser.add_argument("--input-dir", type=Path)
    parser.add_argument("--input", type=Path, action="append")
    args = parser.parse_args()
    run = args.run_dir.resolve()
    if args.input and args.input_dir:
        raise ValueError("use either --input files or --input-dir, not both")
    if args.input:
        files = [path.resolve() for path in args.input]
    else:
        source_dir = (args.input_dir or run / "assets" / "user").resolve()
        files = sorted(path for path in source_dir.iterdir() if path.is_file() and path.suffix.lower() in SUFFIXES)
    if any(not path.is_file() or path.suffix.lower() not in SUFFIXES for path in files):
        raise ValueError("all user assets must be existing JPG, PNG, or WebP files")
    config = json.loads((run / "notes" / "effective_config.json").read_text(encoding="utf-8"))
    brief = json.loads((run / "storyboard" / "creative_brief.json").read_text(encoding="utf-8"))
    scenes = brief.get("scenes") or []
    if not 4 <= len(scenes) <= 6:
        raise ValueError("creative brief must contain 4 to 6 scenes")
    if len(files) != len(scenes):
        raise ValueError(f"user image count {len(files)} must equal scene count {len(scenes)}")
    video = config["video"]
    selected = []
    for index, (source, scene) in enumerate(zip(files, scenes), 1):
        output = run / "assets" / f"scene_{index:02d}.jpg"
        digest = normalize_image(source, output, int(video["width"]), int(video["height"]))
        selected.append({
            "id": f"scene_{index:02d}",
            "purpose": scene["meaning"],
            "asset": f"assets/{output.name}",
            "source_type": "user-provided",
            "source_url": str(source),
            "license": "provided by user",
            "sha256": digest,
        })
    board = {
        "visual_bible": {"source": "user-provided", "format": "normalized portrait 9:16"},
        "angle": brief.get("angle", ""),
        "scenes": selected,
    }
    atomic_json(run / "storyboard" / "visual_assets.json", board)
    atomic_json(run / "notes" / "visual_assets_receipt.json", {"source": "user-provided", "scene_count": len(selected)})
    update_progress(run, completed="user-assets-imported", current="ready-to-run", material_source="user-provided", error=None)
    print(json.dumps({"ok": True, "scenes": len(selected), "visual_assets": str(run / "storyboard" / "visual_assets.json")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
