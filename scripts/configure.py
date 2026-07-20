#!/usr/bin/env python3
"""Create a private local configuration without publishing user media or paths."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path


SKILL_DIR = Path(__file__).resolve().parents[1]
EXAMPLE_CONFIG = SKILL_DIR / "config" / "defaults.example.json"
OUTPUT_CONFIG = SKILL_DIR / "config" / "defaults.json"
RESOURCES = SKILL_DIR / "resources"


def existing_file(value: str) -> Path:
    path = Path(value).expanduser().resolve()
    if not path.is_file():
        raise argparse.ArgumentTypeError(f"file does not exist: {path}")
    return path


def executable(value: str) -> Path:
    candidate = shutil.which(value)
    path = Path(candidate or value).expanduser().resolve()
    if not path.is_file():
        raise argparse.ArgumentTypeError(f"executable does not exist: {path}")
    return path


def copy_private(source: Path, target_name: str) -> str:
    RESOURCES.mkdir(parents=True, exist_ok=True)
    target = RESOURCES / target_name
    if source.resolve() != target.resolve():
        shutil.copy2(source, target)
    return target.name


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--voxcpm-python", type=executable, required=True)
    parser.add_argument("--subtitle-python", type=executable, default=Path(sys.executable))
    parser.add_argument("--whisper-model", required=True)
    parser.add_argument("--font", type=existing_file, required=True)
    parser.add_argument("--reference-wav", type=existing_file, required=True)
    parser.add_argument("--prompt-wav", type=existing_file, required=True)
    parser.add_argument("--prompt-text", required=True)
    parser.add_argument("--bgm", type=existing_file, required=True)
    parser.add_argument("--handle", default="")
    parser.add_argument("--device", choices=("mps", "cuda", "cpu"), default="mps")
    parser.add_argument("--allow-model-download", action="store_true")
    args = parser.parse_args()
    if not args.prompt_text.strip():
        parser.error("--prompt-text cannot be empty")

    workspace = args.workspace.expanduser().resolve()
    workspace.mkdir(parents=True, exist_ok=True)
    config = json.loads(EXAMPLE_CONFIG.read_text(encoding="utf-8"))
    config.update({
        "workspace": str(workspace),
        "runs_dir": str(workspace / "runs"),
        "resources_dir": str(RESOURCES.resolve()),
        "fixed_chinese_font": str(args.font),
        "voxcpm_python": str(args.voxcpm_python),
        "subtitle_python": str(args.subtitle_python),
        "whisper_model": args.whisper_model,
        "voxcpm_cache": str((workspace / ".voxcpm-cache").resolve()),
        "reference_wav": copy_private(args.reference_wav, "voice_reference.wav"),
        "prompt_wav": copy_private(args.prompt_wav, "voice_prompt.wav"),
        "prompt_text": args.prompt_text.strip(),
        "bgm": copy_private(args.bgm, f"bgm{args.bgm.suffix.lower()}"),
    })
    config["brand"]["handle"] = args.handle
    config["voxcpm"]["device"] = args.device
    config["voxcpm"]["local_files_only"] = not args.allow_model_download
    OUTPUT_CONFIG.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "ok": True,
        "config": str(OUTPUT_CONFIG),
        "workspace": str(workspace),
        "private_resources": str(RESOURCES),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
