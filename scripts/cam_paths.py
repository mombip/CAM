#!/usr/bin/env python3
"""Shared path and environment resolution for CAM (Common Agents Memory).

Default memory vault is the user-wide global `~/.cam/` so every project and AI
agent benefits from shared standards, decisions, architecture, and fixes.
Set `CAM_VAULT` (or pass `--vault`) to override the vault location.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

DEFAULT_VAULT = "~/.cam"
DEFAULT_QMD_URL = "http://localhost:8181/mcp"
DEFAULT_QMD_COLLECTION = "cam"


def vault_dir(explicit: str | Path | None = None) -> Path:
    """Resolve the active CAM vault directory (`--vault` > `CAM_VAULT` > `~/.cam`)."""
    if explicit is not None and str(explicit).strip():
        return Path(explicit).expanduser().resolve()
    raw = os.environ.get("CAM_VAULT") or DEFAULT_VAULT
    return Path(raw).expanduser().resolve()


def resolve_vault_arg(target: str | Path | None = None) -> Path:
    """Resolve a CLI path argument that may be a vault dir itself or a repo containing `.cam/`."""
    if target is None or not str(target).strip():
        return vault_dir()
    p = Path(target).expanduser().resolve()
    if p.name == ".cam" or (p / "INDEX.md").is_file() or (p / "handoff-current.md").is_file():
        return p
    if (p / ".cam").is_dir():
        return (p / ".cam").resolve()
    return p


def qmd_url(explicit: str | None = None) -> str:
    return (explicit or os.environ.get("CAM_QMD_URL") or DEFAULT_QMD_URL).strip()


def qmd_collection(explicit: str | None = None) -> str:
    return (explicit or os.environ.get("CAM_QMD_COLLECTION") or DEFAULT_QMD_COLLECTION).strip()


def state_dir() -> Path:
    return Path(os.environ.get("CAM_STATE_DIR") or "~/.local/state/cam").expanduser().resolve()


def claude_home() -> Path:
    return Path(os.environ.get("CAM_CLAUDE_HOME") or "~/.claude").expanduser().resolve()


def current_project(cwd: str | Path | None = None) -> str:
    """Detect current project name (`CAM_PROJECT` > nearest git repo folder > cwd name)."""
    env_proj = (os.environ.get("CAM_PROJECT") or "").strip()
    if env_proj:
        return env_proj
    try:
        base = Path(cwd or ".").expanduser().resolve()
    except OSError:
        return "global"
    if base.is_file():
        base = base.parent
    for parent in (base, *base.parents):
        if (parent / ".git").exists():
            return parent.name
    return base.name or "global"


def record_hook_stat(event: str, now: float | None = None, window_sec: float = 120.0) -> None:
    """Update local fail-safe counters in `state_dir()/hook_stats.json` (no note content stored).

    Events: `"stop_prompt"` (Stop hook nudged agent) or `"save"` (`cam_save`/`cam_handoff`/vault edit).
    """
    ts = time.time() if now is None else float(now)
    spath = state_dir() / "hook_stats.json"
    data: dict[str, object] = {}
    try:
        raw = json.loads(spath.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            data = raw
    except (OSError, ValueError):
        data = {}

    stop_prompts = int(data.get("stop_prompts") or 0)
    saves_after = int(data.get("saves_after_stop_prompt") or 0)
    saves_spont = int(data.get("saves_spontaneous") or 0)
    last_prompt = float(data.get("last_stop_prompt_ts") or 0.0)

    if event == "stop_prompt":
        stop_prompts += 1
        last_prompt = ts
    elif event == "save":
        if last_prompt > 0.0 and 0.0 <= (ts - last_prompt) <= window_sec:
            saves_after += 1
        else:
            saves_spont += 1
    else:
        return

    payload = {
        "stop_prompts": stop_prompts,
        "saves_after_stop_prompt": saves_after,
        "saves_spontaneous": saves_spont,
        "last_stop_prompt_ts": last_prompt,
    }
    try:
        spath.parent.mkdir(parents=True, exist_ok=True)
        spath.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    except OSError:
        pass
