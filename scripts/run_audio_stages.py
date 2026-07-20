#!/usr/bin/env python3
"""Run cached narration, static-bed mixing, and body-caption alignment."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import subprocess
from pathlib import Path

SKILL_SCRIPTS = Path(__file__).resolve().parent


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, default=Path.cwd())
    return parser.parse_args()


def execute(command: list[str], cwd: Path) -> None:
    subprocess.run(command, cwd=cwd, check=True)


def digest_files(paths: list[Path], extra: object = None) -> str:
    value = hashlib.sha256()
    for path in paths:
        value.update(str(path).encode())
        value.update(path.read_bytes())
    if extra is not None:
        value.update(json.dumps(extra, ensure_ascii=False, sort_keys=True).encode())
    return value.hexdigest()


def cache_hit(cache: dict, stage: str, signature: str, outputs: list[Path]) -> bool:
    return cache.get(stage) == signature and all(path.exists() and path.stat().st_size > 0 for path in outputs)


def save_cache(path: Path, cache: dict) -> None:
    """Persist each completed expensive stage so recovery never repeats it."""
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(cache, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def update_progress(run: Path, completed: str, current: str, detail: str) -> None:
    path = run / "notes" / "run_progress.json"
    with (run / "notes" / "run_progress.lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        payload = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        stages = payload.setdefault("completed_stages", [])
        if completed and completed not in stages:
            stages.append(completed)
        payload.setdefault("branches", {})["audio"] = {"status": "completed" if current == "completed" else "in_progress", "stage": current, "detail": detail}
        payload["paused_for_user"] = False
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    run = parse_args().run_dir.resolve()
    audio_lock = (run / "notes" / "audio.lock").open("a+")
    try:
        fcntl.flock(audio_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print(json.dumps({"ok": True, "state": "audio-already-running"}, ensure_ascii=False))
        return
    body = run / "narration_approved.txt"
    manifest_path = run / "notes" / "run_manifest.json"
    config_path = run / "notes" / "effective_config.json"
    if not body.exists():
        raise FileNotFoundError(body)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    config = json.loads(config_path.read_text(encoding="utf-8"))
    captions = config["captions"]
    python = config["subtitle_python"]
    voxcpm_python = config["voxcpm_python"]
    cache_path = run / "notes" / "stage_cache.json"
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}

    full = run / "narration_full.txt"
    intro = config["content"]["spoken_intro_template"].format(title=manifest["book"]["title"])
    full.write_text(intro + body.read_text(encoding="utf-8").strip() + "\n", encoding="utf-8")

    chunks = run / "captions" / "subtitle_chunks.txt"
    chunk_sig = digest_files(
        [body, SKILL_SCRIPTS / "align_subtitles.py"],
        {"safe_width": captions["safe_width"], "font_size": captions["font_size"]},
    )
    if not cache_hit(cache, "caption_chunks", chunk_sig, [chunks]):
        update_progress(run, "", "caption-preparation", "正在生成字幕分块")
        execute([python, str(SKILL_SCRIPTS / "align_subtitles.py"), "--text", str(body), "--chunks", str(chunks), "--prepare-only", "--max-width", str(captions["safe_width"]), "--font-size", str(captions["font_size"])], run)
        cache["caption_chunks"] = chunk_sig
        save_cache(cache_path, cache)

    raw = run / "audio" / "narration_raw_full_once.wav"
    reference = Path(config["resources_dir"]) / config["reference_wav"]
    prompt = Path(config["resources_dir"]) / config["prompt_wav"]
    narration_sig = digest_files(
        [full, reference, prompt, SKILL_SCRIPTS / "generate_narration.py"],
        {
            "model": config["voxcpm_model"],
            "voxcpm": config["voxcpm"],
            "prompt_text": config["prompt_text"],
        },
    )
    if cache_hit(cache, "narration", narration_sig, [raw]):
        update_progress(run, "one-pass-narration", "audio-post", "旁白输入未变化，复用已生成音频")
    else:
        update_progress(run, "caption-preparation", "narration", "正在合成完整旁白")
        execute([voxcpm_python, str(SKILL_SCRIPTS / "generate_narration.py"), "--text", str(full), "--output", str(raw), "--config", str(config_path)], run)
        cache["narration"] = narration_sig
        save_cache(cache_path, cache)

    voice = run / "audio" / "narration_voice_final.wav"
    mix = run / "audio" / "final_mix_bgm_up.wav"
    bgm = Path(config["resources_dir"]) / config["bgm"]
    mix_sig = digest_files([raw, bgm, SKILL_SCRIPTS / "process_audio.py"], config["audio"])
    if cache_hit(cache, "audio_mix", mix_sig, [voice, mix]):
        update_progress(run, "audio-mix", "caption-alignment", "混音输入未变化，复用静态音床混音")
    else:
        update_progress(run, "one-pass-narration", "audio-post", "正在平滑循环背景音乐并进行静态音床混音")
        execute([python, str(SKILL_SCRIPTS / "process_audio.py"), "--raw", str(raw), "--voice", str(voice), "--mix", str(mix), "--config", str(config_path)], run)
        cache["audio_mix"] = mix_sig
        save_cache(cache_path, cache)

    aligned = run / "captions" / "subtitle_aligned.json"
    srt = run / "captions" / "subtitle_aligned.srt"
    whisper_raw = run / "captions" / "subtitle_whisper_raw.json"
    align_sig = digest_files(
        [mix, body, chunks, SKILL_SCRIPTS / "align_subtitles.py"],
        {"model": config["whisper_model"], "captions": captions},
    )
    if cache_hit(cache, "caption_alignment", align_sig, [aligned, srt, whisper_raw]):
        update_progress(run, "caption-alignment", "completed", "字幕输入未变化，复用现有时间轴")
    else:
        update_progress(run, "audio-mix", "caption-alignment", "正在对齐双语字幕时间")
        execute([python, str(SKILL_SCRIPTS / "align_subtitles.py"), "--audio", str(mix), "--text", str(body), "--chunks", str(chunks), "--model", config["whisper_model"], "--aligned-json", str(aligned), "--raw-json", str(whisper_raw), "--srt", str(srt), "--max-width", str(captions["safe_width"]), "--font-size", str(captions["font_size"])], run)
        cache["caption_alignment"] = align_sig
        save_cache(cache_path, cache)
        update_progress(run, "caption-alignment", "completed", "音频、混音与字幕对齐已完成")

    save_cache(cache_path, cache)
    print(json.dumps({"ok": True, "run_dir": str(run), "pipeline": "audio", "cache": cache}, ensure_ascii=False))


if __name__ == "__main__":
    main()
