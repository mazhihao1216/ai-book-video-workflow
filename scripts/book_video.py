#!/usr/bin/env python3
"""Single public command surface for the fixed book-video state machine."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path


SCRIPTS = Path(__file__).resolve().parent


def invoke(script: str, *arguments: str, capture: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPTS / script), *arguments],
        check=True,
        text=True,
        capture_output=capture,
    )


def parse_last_json(stdout: str) -> dict:
    for line in reversed(stdout.splitlines()):
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    raise ValueError("script returned no JSON result")


def research_failure_payload(error: subprocess.CalledProcessError, run: Path) -> dict:
    raw = error.stderr or error.stdout or str(error)
    try:
        child = parse_last_json(raw)
    except ValueError:
        child = {}
    payload = {
        "ok": False,
        "state": child.get("state", "research-failed"),
        "run_dir": str(run),
        "error": child.get("error", raw.strip()[-1000:]),
    }
    for key in ("retryable", "next_action"):
        if key in child:
            payload[key] = child[key]
    return payload


def run_arg(run: Path) -> tuple[str, str]:
    return "--run-dir", str(run.resolve())


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)

    start = sub.add_parser("start")
    start.add_argument("--book", required=True)
    start.add_argument("--author", default="")

    for name in ("research", "status", "advance", "audio"):
        command = sub.add_parser(name)
        command.add_argument("--run-dir", type=Path, required=True)

    translations = sub.add_parser("translations")
    translations.add_argument("--run-dir", type=Path, required=True)
    translations.add_argument("--input", type=Path, required=True)

    assets = sub.add_parser("assets")
    assets.add_argument("--run-dir", type=Path, required=True)
    assets.add_argument("--input-dir", type=Path)
    assets.add_argument("--input", type=Path, action="append")

    args = parser.parse_args()
    if args.command == "start":
        boot = invoke("bootstrap_run.py", "--book", args.book, "--author", args.author, capture=True)
        run = Path(parse_last_json(boot.stdout)["run_dir"])
        try:
            research = invoke("research_weread.py", *run_arg(run), capture=True)
        except subprocess.CalledProcessError as error:
            print(json.dumps(research_failure_payload(error, run), ensure_ascii=False))
            raise SystemExit(error.returncode)
        result = parse_last_json(research.stdout)
        print(json.dumps({"ok": True, "state": "content-creation", "run_dir": str(run), "research": {"highlights": result["highlights"], "reviews": result["reviews"]}}, ensure_ascii=False))
        return

    run = args.run_dir.resolve()
    if args.command == "advance":
        research_path = run / "research" / "research.json"
        if not research_path.exists():
            invoke("research_weread.py", *run_arg(run))
        if not (run / "narration_approved.txt").exists():
            package_path = run / "content_package.json"
            package = json.loads(package_path.read_text(encoding="utf-8")) if package_path.exists() else {}
            creative_ready = all(package.get(key) for key in ("angle", "review_themes", "narration_body", "scenes", "publish_copy", "cover_hook"))
            if not creative_ready:
                print(json.dumps({"ok": True, "state": "awaiting-content", "input": str(package_path)}, ensure_ascii=False))
                return
            invoke("materialize_content.py", *run_arg(run), capture=True)
        chunks_path = run / "captions" / "subtitle_chunks.txt"
        if not chunks_path.exists():
            invoke("caption_translations.py", *run_arg(run), "prepare", capture=True)
        brief = json.loads((run / "storyboard" / "creative_brief.json").read_text(encoding="utf-8"))
        audio_ready = all((run / path).exists() for path in (
            "audio/final_mix_bgm_up.wav", "captions/subtitle_aligned.json",
        ))
        visuals_ready = (run / "notes" / "visual_validation.json").exists()
        translations_ready = (run / "captions" / "caption_translations.json").exists()
        if not (audio_ready and visuals_ready and translations_ready):
            chunks = [line.strip() for line in chunks_path.read_text(encoding="utf-8").splitlines() if line.strip()]
            print(json.dumps({
                "ok": True,
                "state": "parallel-preparation",
                "narration": (run / "narration_approved.txt").read_text(encoding="utf-8").strip(),
                "image_prompts": [{"scene": item["order"], "meaning": item["meaning"], "prompt": item["image_prompt"]} for item in brief["scenes"]],
                "caption_chunks": chunks,
                "branches": {
                    "audio": {"ready": audio_ready, "command": f"book_video.py audio --run-dir {run}"},
                    "visuals": {"ready": visuals_ready, "input_dir": str(run / "assets" / "user")},
                    "translations": {"ready": translations_ready, "input": str(run / "captions" / "translation_lines.txt")},
                },
            }, ensure_ascii=False))
            return
        invoke("run_end_to_end.py", *run_arg(run))
    elif args.command == "research":
        invoke("research_weread.py", *run_arg(run))
    elif args.command == "translations":
        source = args.input if args.input.is_absolute() else run / args.input
        invoke("caption_translations.py", *run_arg(run), "save", "--input", str(source))
    elif args.command == "audio":
        invoke("run_audio_stages.py", *run_arg(run))
    elif args.command == "assets":
        command = [*run_arg(run)]
        if args.input_dir:
            command += ["--input-dir", str(args.input_dir)]
        for source in args.input or []:
            command += ["--input", str(source)]
        invoke("import_user_assets.py", *command)
        if (run / "captions" / "subtitle_chunks.txt").exists():
            invoke("validate_visual_stages.py", *run_arg(run))
    elif args.command == "status":
        invoke("workflow_status.py", *run_arg(run))


if __name__ == "__main__":
    main()
