#!/usr/bin/env python3
"""Prepare caption chunks and materialize one plain-line translation pass."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from align_subtitles import TextMeasurer, prepare_chunks
from workflow_state import atomic_json, update_progress


def paths(run: Path) -> tuple[Path, Path, Path]:
    return (
        run / "narration_approved.txt",
        run / "captions" / "subtitle_chunks.txt",
        run / "captions" / "caption_translations.json",
    )


def prepare(run: Path) -> None:
    body, chunks_path, _ = paths(run)
    config = json.loads((run / "notes" / "effective_config.json").read_text(encoding="utf-8"))
    captions = config["captions"]
    chunks = prepare_chunks(
        body.read_text(encoding="utf-8").strip(),
        TextMeasurer(captions["font_size"], config["fixed_chinese_font"]),
        captions["safe_width"],
    )
    chunks_path.parent.mkdir(parents=True, exist_ok=True)
    chunks_path.write_text("\n".join(chunks) + "\n", encoding="utf-8")
    update_progress(run, completed="caption-preparation", current="caption-translation", error=None)
    print(json.dumps({"count": len(chunks), "chunks": chunks}, ensure_ascii=False))


def save(run: Path, source: Path) -> None:
    _, chunks_path, output = paths(run)
    chunks = [line.strip() for line in chunks_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    translations = [line.strip() for line in source.read_text(encoding="utf-8").splitlines() if line.strip()]
    if len(translations) != len(chunks):
        raise ValueError(f"translation line count {len(translations)} does not match caption count {len(chunks)}")
    atomic_json(output, translations)
    update_progress(run, completed="caption-translation", current="ready-to-run", error=None)
    print(json.dumps({"ok": True, "count": len(translations), "output": str(output)}, ensure_ascii=False))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, default=Path.cwd())
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("prepare")
    save_parser = sub.add_parser("save")
    save_parser.add_argument("--input", type=Path, required=True)
    args = parser.parse_args()
    run = args.run_dir.resolve()
    if args.command == "prepare":
        prepare(run)
    else:
        source = args.input if args.input.is_absolute() else run / args.input
        save(run, source)


if __name__ == "__main__":
    main()
