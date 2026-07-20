#!/usr/bin/env python3
"""Build a seamless, duration-matched BGM bed before final mixing."""

from __future__ import annotations

import argparse
import json
import math
import subprocess
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--duration", required=True, type=float)
    parser.add_argument("--start", default=3.0, type=float)
    parser.add_argument("--segment-seconds", default=14.0, type=float)
    parser.add_argument("--crossfade", default=0.7, type=float)
    parser.add_argument("--fade-in", default=0.4, type=float)
    parser.add_argument("--fade-out", default=0.7, type=float)
    return parser.parse_args()


def duration(path: Path) -> float:
    result = subprocess.run([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=nw=1:nk=1", str(path),
    ], check=True, capture_output=True, text=True)
    return float(result.stdout.strip())


def main() -> None:
    args = parse_args()
    if args.duration <= 0 or args.segment_seconds <= args.crossfade:
        raise ValueError("duration and loop segment must be longer than the crossfade")

    source_duration = duration(args.input)
    available = source_duration - args.start
    if available <= args.crossfade:
        raise ValueError("BGM has no usable audio after the configured start")

    fade_start = max(0.0, args.duration - args.fade_out)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if available + 0.05 >= args.duration:
        subprocess.run([
            "ffmpeg", "-y", "-ss", f"{args.start:.3f}", "-i", str(args.input),
            "-t", f"{args.duration:.3f}", "-af",
            f"aformat=sample_rates=48000:channel_layouts=stereo,"
            f"afade=t=in:st=0:d={args.fade_in:.3f},"
            f"afade=t=out:st={fade_start:.3f}:d={args.fade_out:.3f}",
            "-c:a", "pcm_s24le", str(args.output),
        ], check=True)
        print(json.dumps({
            "ok": True,
            "output": str(args.output.resolve()),
            "duration": args.duration,
            "copies": 1,
            "mode": "continuous",
        }))
        return

    segment_seconds = min(args.segment_seconds, available)
    if segment_seconds <= args.crossfade:
        raise ValueError("usable BGM segment must be longer than the crossfade")
    copies = max(2, math.ceil((args.duration - args.crossfade) / (segment_seconds - args.crossfade)))
    filters = [
        f"[{index}:a]atrim=start={args.start:.3f}:duration={segment_seconds:.3f},"
        f"asetpts=PTS-STARTPTS,aformat=sample_rates=48000:channel_layouts=stereo[loop{index}]"
        for index in range(copies)
    ]
    current = "loop0"
    for index in range(1, copies):
        output = f"xf{index}"
        filters.append(f"[{current}][loop{index}]acrossfade=d={args.crossfade:.3f}:c1=tri:c2=tri[{output}]")
        current = output
    filters.append(
        f"[{current}]atrim=duration={args.duration:.3f},asetpts=PTS-STARTPTS,"
        f"afade=t=in:st=0:d={args.fade_in:.3f},"
        f"afade=t=out:st={fade_start:.3f}:d={args.fade_out:.3f}[out]"
    )

    inputs = [value for _ in range(copies) for value in ("-i", str(args.input))]
    subprocess.run([
        "ffmpeg", "-y", *inputs, "-filter_complex", ";".join(filters),
        "-map", "[out]", "-t", f"{args.duration:.3f}", "-c:a", "pcm_s24le", str(args.output),
    ], check=True)
    print(json.dumps({
        "ok": True,
        "output": str(args.output.resolve()),
        "duration": args.duration,
        "copies": copies,
        "mode": "crossfade-loop",
    }))


if __name__ == "__main__":
    main()
