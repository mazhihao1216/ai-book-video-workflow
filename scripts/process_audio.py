#!/usr/bin/env python3
"""Apply the narration-first clarity chain and steady static BGM bed."""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path


DEFAULT_CONFIG = Path(__file__).resolve().parents[1] / "config" / "defaults.json"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw", required=True, type=Path)
    parser.add_argument("--voice", required=True, type=Path)
    parser.add_argument("--mix", required=True, type=Path)
    parser.add_argument("--prepared-bgm", type=Path)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    return parser.parse_args()


def duration(path: Path) -> float:
    result = subprocess.run([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=nw=1:nk=1", str(path),
    ], check=True, capture_output=True, text=True)
    return float(result.stdout.strip())


def main() -> None:
    args = parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    audio = config["audio"]
    source_bgm = Path(config["resources_dir"]) / config["bgm"]
    args.voice.parent.mkdir(parents=True, exist_ok=True)
    args.mix.parent.mkdir(parents=True, exist_ok=True)

    subprocess.run([
        "ffmpeg", "-y", "-i", str(args.raw), "-af", audio["voice_filter"],
        "-c:a", "pcm_s24le", str(args.voice),
    ], check=True)

    intro_seconds = float(audio.get("intro_seconds", 0.0))
    tail_seconds = float(audio["tail_seconds"])
    fade_seconds = min(float(audio.get("fade_seconds", tail_seconds)), tail_seconds)
    final_duration = intro_seconds + duration(args.voice) + tail_seconds
    bgm = args.prepared_bgm or args.mix.parent / "bgm_prepared.wav"
    if not args.prepared_bgm:
        subprocess.run([
            "python", str(Path(__file__).with_name("prepare_bgm.py")),
            "--input", str(source_bgm), "--output", str(bgm),
            "--duration", f"{final_duration:.3f}",
            "--start", str(audio["bgm_loop_start_seconds"]),
            "--segment-seconds", str(audio["bgm_loop_segment_seconds"]),
            "--crossfade", str(audio["bgm_crossfade_seconds"]),
            "--fade-in", str(audio["bgm_fade_in_seconds"]),
            "--fade-out", str(fade_seconds),
        ], check=True)
    bgm_duration = duration(bgm)
    if bgm_duration + 0.05 < final_duration:
        raise RuntimeError(f"prepared BGM is too short: {bgm_duration:.3f}s < {final_duration:.3f}s")
    bgm_filter = audio.get("bgm_filter", "anull")
    bgm_gain_db = float(audio["bgm_gain_db"])
    limiter_limit = float(audio.get("limiter_limit", 0.944))
    mix_output_gain_db = float(audio.get("mix_output_gain_db", 0.0))
    graph = (
        f"[0:a]pan=stereo|c0=c0|c1=c0,adelay={int(round(intro_seconds * 1000))}|{int(round(intro_seconds * 1000))},"
        f"apad=pad_dur={tail_seconds:.3f},atrim=duration={final_duration:.3f},"
        f"asetpts=PTS-STARTPTS[voice_mix];"
        f"[1:a]atrim=duration={final_duration:.3f},asetpts=PTS-STARTPTS,"
        f"{bgm_filter},volume={bgm_gain_db:.3f}dB,aformat=channel_layouts=stereo[bgm];"
        f"[voice_mix][bgm]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
        f"alimiter=limit={limiter_limit:.3f},volume={mix_output_gain_db:.3f}dB,"
        f"atrim=duration={final_duration:.3f},aresample=48000[out]"
    )
    subprocess.run([
        "ffmpeg", "-y", "-i", str(args.voice), "-i", str(bgm),
        "-filter_complex", graph, "-map", "[out]", "-t", f"{final_duration:.3f}",
        "-c:a", "pcm_s24le", str(args.mix),
    ], check=True)
    print(json.dumps({
        "ok": True,
        "mix": str(args.mix.resolve()),
        "duration": round(final_duration, 3),
        "bgm_fixed_gain_db": bgm_gain_db,
        "mix_output_gain_db": mix_output_gain_db,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
