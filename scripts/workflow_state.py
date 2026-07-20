#!/usr/bin/env python3
"""Atomic workflow state, visual ownership, and deterministic stage caching."""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def atomic_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def update_progress(run: Path, completed: str = "", current: str = "", **extra: object) -> None:
    notes = run / "notes"
    notes.mkdir(parents=True, exist_ok=True)
    path = notes / "run_progress.json"
    with (notes / "run_progress.lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            payload = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        except (json.JSONDecodeError, OSError):
            payload = {}
        stages = payload.setdefault("completed_stages", [])
        if completed and completed not in stages:
            stages.append(completed)
        if current:
            payload["current_stage"] = current
        payload.update(extra)
        payload["updated_at"] = now()
        if "paused_for_user" not in extra:
            payload["paused_for_user"] = False
        atomic_json(path, payload)


def digest(paths: Iterable[Path], values: Iterable[str] = ()) -> str:
    result = hashlib.sha256()
    for value in values:
        result.update(value.encode())
        result.update(b"\0")
    for path in sorted((Path(p) for p in paths), key=str):
        result.update(str(path).encode())
        if not path.exists():
            result.update(b"<missing>")
        elif path.is_file():
            result.update(path.read_bytes())
        result.update(b"\0")
    return result.hexdigest()


def cache_hit(run: Path, stage: str, inputs: Iterable[Path], outputs: Iterable[Path], values: Iterable[str] = ()) -> bool:
    outputs = list(outputs)
    manifest = run / "notes" / "stage_cache" / f"{stage}.json"
    if not outputs or not all(path.exists() for path in outputs) or not manifest.exists():
        return False
    try:
        saved = json.loads(manifest.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return False
    return saved.get("input_hash") == digest(inputs, values)


def store_cache(run: Path, stage: str, inputs: Iterable[Path], outputs: Iterable[Path], values: Iterable[str] = ()) -> None:
    atomic_json(run / "notes" / "stage_cache" / f"{stage}.json", {
        "stage": stage, "input_hash": digest(inputs, values), "outputs": [str(p) for p in outputs], "completed_at": now()
    })
