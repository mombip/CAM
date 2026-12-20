#!/usr/bin/env python3
"""Shared path and environment resolution for CAM (Common Agents Memory).

Default memory vault is the user-wide global `~/.cam/` so every project and AI
agent benefits from shared standards, decisions, architecture, and fixes.
Set `CAM_VAULT` (or pass `--vault`) to override the vault location.
"""

from __future__ import annotations

import os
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
