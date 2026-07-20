"""Best-effort integration with the ReadingProject book catalog."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


def refresh_catalog(workspace: Path) -> bool:
    script = workspace / "scripts" / "refresh_project_catalog.py"
    if not script.is_file():
        return False
    try:
        result = subprocess.run(
            [sys.executable, str(script)],
            cwd=workspace,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


def refresh_catalog_for_run(run: Path) -> bool:
    config_path = run / "notes" / "effective_config.json"
    if config_path.is_file():
        try:
            config = json.loads(config_path.read_text(encoding="utf-8"))
            workspace = Path(config["workspace"])
        except (OSError, KeyError, TypeError, json.JSONDecodeError):
            workspace = run.parent.parent
    else:
        workspace = run.parent.parent
    return refresh_catalog(workspace)

