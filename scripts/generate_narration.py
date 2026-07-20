#!/usr/bin/env python3
"""Generate one complete approved narration from files and fixed configuration."""

from __future__ import annotations

import argparse
import fcntl
import gc
import json
import random
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from voxcpm import VoxCPM


DEFAULT_CONFIG = Path(__file__).resolve().parents[1] / "config" / "defaults.json"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--text", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    return parser.parse_args()


def release_accelerator_memory() -> dict[str, bool]:
    """Return cached accelerator memory before another VoxCPM run can start."""
    released = {"python_gc": False, "cuda_cache": False, "mps_cache": False}
    gc.collect()
    released["python_gc"] = True

    if torch.cuda.is_available():
        torch.cuda.synchronize()
        torch.cuda.empty_cache()
        if hasattr(torch.cuda, "ipc_collect"):
            torch.cuda.ipc_collect()
        released["cuda_cache"] = True

    mps = getattr(torch, "mps", None)
    mps_backend = getattr(torch.backends, "mps", None)
    if mps is not None and mps_backend is not None and mps_backend.is_available():
        if hasattr(mps, "synchronize"):
            mps.synchronize()
        mps.empty_cache()
        released["mps_cache"] = True
    return released


def main() -> None:
    args = parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    params = config["voxcpm"]
    text = args.text.read_text(encoding="utf-8").strip()
    if not text:
        raise ValueError("approved narration is empty")
    reference = Path(config["resources_dir"]) / config["reference_wav"]
    if not reference.exists():
        raise FileNotFoundError(reference)
    prompt = Path(config["resources_dir"]) / config["prompt_wav"]
    if not prompt.exists():
        raise FileNotFoundError(prompt)
    prompt_text = str(config["prompt_text"]).strip()
    if not prompt_text:
        raise ValueError("configured prompt_text is empty")

    lock_path = Path(config["voxcpm_cache"]) / "generation.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    model = None
    waveform = None
    duration = 0.0
    released: dict[str, bool] = {}
    with lock_path.open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            seed = int(params["seed"])
            random.seed(seed)
            np.random.seed(seed)
            torch.manual_seed(seed)
            model = VoxCPM.from_pretrained(
                config["voxcpm_model"],
                cache_dir=config["voxcpm_cache"],
                local_files_only=params["local_files_only"],
                load_denoiser=params["load_denoiser"],
                optimize=params["optimize"],
                device=params["device"],
            )
            waveform = model.generate(
                text=text,
                prompt_wav_path=str(prompt),
                prompt_text=prompt_text,
                reference_wav_path=str(reference),
                cfg_value=params["cfg_value"],
                inference_timesteps=params["inference_timesteps"],
            )
            sample_rate = model.tts_model.sample_rate
            duration = round(len(waveform) / sample_rate, 3)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            sf.write(args.output, waveform, sample_rate)
        finally:
            waveform = None
            model = None
            released = release_accelerator_memory()
    print(json.dumps({
        "ok": True,
        "output": str(args.output.resolve()),
        "duration": duration,
        "resources_released": released,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
