#!/usr/bin/env python3
"""Generate the fixed publishing cover with the configured Chinese font."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

TITLE_FONT_START = 72
TITLE_FONT_MIN = 56
HOOK_FONT_START = 60
HOOK_FONT_MIN = 48


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, default=Path.cwd())
    args = parser.parse_args()
    run = args.run_dir.resolve()
    config = json.loads((run / "notes" / "effective_config.json").read_text(encoding="utf-8"))
    manifest = json.loads((run / "notes" / "run_manifest.json").read_text(encoding="utf-8"))
    brief = json.loads((run / "storyboard" / "cover_brief.json").read_text(encoding="utf-8"))
    board = json.loads((run / "storyboard" / "storyboard.json").read_text(encoding="utf-8"))
    font_path = Path(config["fixed_chinese_font"])
    if not font_path.exists():
        raise FileNotFoundError(f"fixed Chinese font not found: {font_path}")
    first_asset = Path(board["scenes"][0]["asset"])
    if not first_asset.is_absolute():
        first_asset = (run / first_asset).resolve()
    source = Image.open(first_asset).convert("RGB")
    width, height = 1080, 1920
    scale = max(width / source.width, height / source.height)
    source = source.resize((round(source.width * scale), round(source.height * scale)), Image.Resampling.LANCZOS)
    left, top = (source.width - width) // 2, (source.height - height) // 2
    canvas = source.crop((left, top, left + width, top + height)).convert("RGBA")
    canvas = Image.alpha_composite(canvas, Image.new("RGBA", (width, height), (5, 12, 12, 108)))
    draw = ImageDraw.Draw(canvas)

    def font(size: int) -> ImageFont.FreeTypeFont:
        return ImageFont.truetype(str(font_path), size=size)

    def fit(text: str, maximum: int, start: int, minimum: int) -> ImageFont.FreeTypeFont:
        for size in range(start, minimum - 1, -2):
            candidate = font(size)
            if draw.textbbox((0, 0), text, font=candidate)[2] <= maximum:
                return candidate
        return font(minimum)

    def centered(y: int, text: str, selected: ImageFont.FreeTypeFont, fill: tuple[int, int, int, int], stroke: int = 2) -> None:
        bounds = draw.textbbox((0, 0), text, font=selected, stroke_width=stroke)
        x = (width - (bounds[2] - bounds[0])) / 2
        draw.text((x, y), text, font=selected, fill=fill, stroke_width=stroke, stroke_fill=(0, 0, 0, 225))

    book = manifest.get("book") or {}
    title = f"《{book.get('title', '')}》"
    author = str(book.get("author") or "")
    hook = str(brief["hook"])
    title_font = fit(title, 900, TITLE_FONT_START, TITLE_FONT_MIN)
    hook_font = fit(hook, 900, HOOK_FONT_START, HOOK_FONT_MIN)
    centered(560, title, title_font, (255, 248, 233, 255), 3)
    draw.rectangle((240, 680, 840, 686), fill=(216, 173, 98, 245))
    centered(730, f"{author} 著 · 书评", font(36), (255, 255, 255, 235), 2)
    centered(915, hook, hook_font, (255, 224, 163, 255), 3)
    handle = str(config.get("brand", {}).get("handle") or "").strip()
    if handle:
        centered(1715, handle, font(32), (255, 255, 255, 235), 2)
    output = run / "render" / "cover.png"
    output.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(output, quality=95)
    print(json.dumps({
        "ok": True,
        "cover": str(output),
        "font": str(font_path),
        "layout": {"title_font_size": title_font.size, "hook_font_size": hook_font.size, "hook_lines": [hook]},
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
