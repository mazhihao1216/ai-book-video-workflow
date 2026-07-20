#!/usr/bin/env python3
"""Validate scene-to-caption coverage and user-provided portrait assets."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("storyboard", type=Path)
    parser.add_argument("--min-width", type=int, default=900)
    parser.add_argument("--min-height", type=int, default=1400)
    parser.add_argument("--chunks", type=Path, default=Path("subtitle_chunks.txt"))
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    board_path = args.storyboard.resolve()
    board = json.loads(board_path.read_text(encoding="utf-8"))
    scenes = board.get("scenes") or []
    if not 4 <= len(scenes) <= 6:
        raise ValueError("storyboard must contain 4 to 6 scenes")
    if not board.get("visual_bible"):
        raise ValueError("storyboard requires visual_bible")

    if args.chunks.is_absolute():
        chunks_path = args.chunks
    else:
        chunks_path = board_path.parent / args.chunks
        if not chunks_path.exists():
            chunks_path = board_path.parent.parent / "captions" / args.chunks.name
    chunks = [line.strip() for line in chunks_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    expected_start = 0
    digests: set[str] = set()
    assets: list[Path] = []
    asset_errors: list[str] = []

    try:
        from PIL import Image
    except ImportError:
        Image = None

    def media_size(path: Path) -> tuple[int, int]:
        if path.suffix.lower() not in IMAGE_SUFFIXES:
            raise ValueError(f"scene asset must be a still JPG, PNG, or WebP image: {path}")
        if Image is not None:
            with Image.open(path) as image:
                if getattr(image, "is_animated", False) or getattr(image, "n_frames", 1) > 1:
                    raise ValueError(f"scene asset must not be animated: {path}")
                return image.size
        result = subprocess.run(
            ["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(path)],
            check=True,
            capture_output=True,
            text=True,
        )
        width_match = re.search(r"pixelWidth:\s*(\d+)", result.stdout)
        height_match = re.search(r"pixelHeight:\s*(\d+)", result.stdout)
        if not width_match or not height_match:
            raise RuntimeError(f"Could not read image dimensions: {path}")
        return int(width_match.group(1)), int(height_match.group(1))

    for index, scene in enumerate(scenes):
        for key in ("id", "purpose", "caption_start", "caption_end", "asset", "source_type"):
            if key not in scene:
                raise ValueError(f"scene {index} is missing {key}")
        start, end = int(scene["caption_start"]), int(scene["caption_end"])
        if start != expected_start or end < start:
            raise ValueError(f"scene {index} caption range must be contiguous; expected start {expected_start}")
        expected_start = end + 1

        asset = Path(scene["asset"])
        if not asset.is_absolute():
            asset = board_path.parent / asset
            if not asset.exists():
                asset = board_path.parent.parent / scene["asset"]
        if not asset.exists():
            asset_errors.append(f"{scene['id']}: asset not found: {asset}")
            continue
        digest_hash = hashlib.sha256()
        with asset.open("rb") as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                digest_hash.update(block)
        digest = digest_hash.hexdigest()
        if digest in digests:
            asset_errors.append(f"{scene['id']}: duplicated scene asset: {asset}")
        else:
            digests.add(digest)
        assets.append(asset)

        try:
            width, height = media_size(asset)
        except (OSError, RuntimeError, ValueError) as exc:
            asset_errors.append(f"{scene['id']}: {exc}")
            continue
        if width < args.min_width or height < args.min_height:
            asset_errors.append(
                f"{scene['id']}: asset too small ({width}x{height}, need at least "
                f"{args.min_width}x{args.min_height}): {asset}"
            )
        if height <= width:
            asset_errors.append(f"{scene['id']}: asset is not portrait ({width}x{height}): {asset}")
        print(f"[asset] {scene['id']} {width}x{height} {asset}")

    if asset_errors:
        raise ValueError("scene asset validation failed:\n- " + "\n- ".join(asset_errors))

    if expected_start != len(chunks):

        raise ValueError(f"scene ranges cover {expected_start} captions but {len(chunks)} exist")

    print(f"[ok] {len(scenes)} unique portrait assets cover {len(chunks)} captions")


if __name__ == "__main__":
    main()
