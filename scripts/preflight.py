#!/usr/bin/env python3
"""Run or reuse compact environment checks for the book-video workflow."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import time
from pathlib import Path


SKILL_DIR = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = SKILL_DIR / "config" / "defaults.json"
HYPERFRAMES = ("npx", "--yes", "hyperframes")


def run_check(command: list[str], timeout: float = 45) -> tuple[bool, str]:
    try:
        result = subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return False, str(error)
    detail = (result.stdout or result.stderr).strip().splitlines()
    return result.returncode == 0, detail[-1] if detail else ""


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--refresh", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    workspace = Path(config["workspace"])
    cache_path = workspace / ".cache" / "ai-book-video-preflight.json"
    ttl = float(config.get("preflight_cache_hours", 168)) * 3600

    if cache_path.exists() and not args.refresh:
        cached = json.loads(cache_path.read_text(encoding="utf-8"))
        if cached.get("ok") and time.time() - cached.get("checked_at", 0) < ttl:
            print(json.dumps({"ok": True, "cached": True, "cache": str(cache_path)}, ensure_ascii=False))
            return

    resources = Path(config["resources_dir"])
    required_paths = {
        "reference_wav": resources / config["reference_wav"],
        "prompt_wav": resources / config["prompt_wav"],
        "bgm": resources / config["bgm"],
        "fixed_chinese_font": Path(config["fixed_chinese_font"]),
        "voxcpm_python": Path(config["voxcpm_python"]),
        "subtitle_python": Path(config["subtitle_python"]),
        "voxcpm_cache": Path(config["voxcpm_cache"]),
    }
    checks: dict[str, dict[str, object]] = {}
    for name, path in required_paths.items():
        checks[name] = {"ok": path.exists(), "path": str(path)}

    font_path = Path(config["fixed_chinese_font"])
    if font_path.exists():
        try:
            from PIL import Image, ImageDraw, ImageFont

            probe = str(config["font_probe_text"])
            probe_font = ImageFont.truetype(str(font_path), size=48)
            probe_image = Image.new("L", (1200, 120), 0)
            probe_draw = ImageDraw.Draw(probe_image)
            probe_draw.text((0, 0), probe, font=probe_font, fill=255)
            bbox = probe_image.getbbox()
            checks["fixed_chinese_font_probe"] = {"ok": bbox is not None and bbox[2] > 0, "text": probe}
        except Exception as error:
            checks["fixed_chinese_font_probe"] = {"ok": False, "error": str(error)}
    else:
        checks["fixed_chinese_font_probe"] = {"ok": False, "error": "fixed font file missing"}

    for name in ("ffmpeg", "ffprobe", "npx"):
        located = shutil.which(name)
        checks[name] = {"ok": bool(located), "path": located or ""}

    if checks["voxcpm_python"]["ok"]:
        ok, detail = run_check([str(required_paths["voxcpm_python"]), "-c", "import voxcpm; print('voxcpm ok')"])
        checks["voxcpm_import"] = {"ok": ok, "detail": detail}
    else:
        checks["voxcpm_import"] = {"ok": False, "detail": "python missing"}

    if checks["subtitle_python"]["ok"]:
        ok, detail = run_check([
            str(required_paths["subtitle_python"]),
            "-c",
            "import PIL, faster_whisper; print('subtitle env ok')",
        ])
        checks["subtitle_imports"] = {"ok": ok, "detail": detail}
    else:
        checks["subtitle_imports"] = {"ok": False, "detail": "python missing"}

    if checks["npx"]["ok"]:
        ok, detail = run_check([*HYPERFRAMES, "--help"], timeout=120)
        checks["hyperframes"] = {"ok": ok, "detail": detail}
    else:
        checks["hyperframes"] = {"ok": False, "detail": "npx missing"}

    payload = {
        "ok": all(bool(item["ok"]) for item in checks.values()),
        "cached": False,
        "checked_at": time.time(),
        "checks": checks,
    }
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False))
    if not payload["ok"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
