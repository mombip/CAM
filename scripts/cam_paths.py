#!/usr/bin/env python3
"""Shared path and environment resolution for CAM (Common Agents Memory).

Default memory vault is the user-wide global `~/.cam/` so every project and AI
agent benefits from shared standards, decisions, architecture, and fixes.
Set `CAM_VAULT` (or pass `--vault`) to override the vault location.
"""

from __future__ import annotations

import copy
import json
import os
import time
from pathlib import Path
from typing import Any

DEFAULT_VAULT = "~/.cam"
DEFAULT_QMD_URL = "http://localhost:8181/mcp"
DEFAULT_QMD_COLLECTION = "cam"

DEFAULT_TAG_VOCAB: dict[str, Any] = {
    "schema_version": 1,
    "cap": 6,
    "max_per_family": 3,
    "keywords_key": None,
    "exclude_paths": ["INDEX.md", "handoff-current.md"],
    "main_text_ends_at": ["References", "Relevant Links"],
    "type_from": "prefix",
    "type_aliases": {
        "arch": ["arch", "architecture", "design"],
        "dec": ["dec", "decision", "decisions", "adr"],
        "con": ["con", "convention", "conventions", "standard", "guideline"],
        "bug": ["bug", "bugs", "bugfix", "fix", "fixes", "gotcha"],
        "dom": ["dom", "domain", "domain-logic", "business-logic"],
    },
    "families": {
        "tool": "CLI tool, library, or framework (e.g. tool-git, tool-pytest, tool-uv)",
        "service": "External service or cloud platform (e.g. service-s3, service-kubernetes)",
        "module": "Internal module, package, or repository (e.g. module-auth, module-billing)",
        "app": "Internal application or UI (e.g. app-dashboard, app-admin-cli)",
        "coding": "Code technique, pattern, or style (e.g. coding-error-handling, coding-typing)",
        "skill": "Agent skill, MCP server, or slash command (e.g. skill-code-review)",
        "pitfall": "Kind of pitfall or failure mode (e.g. pitfall-environment, pitfall-data, pitfall-tool)",
        "method": "Algorithm, model, or analytical method (e.g. method-bm25, method-svd)",
        "idea": "Unimplemented idea or proposal (e.g. idea-tag-pruning)",
        "practise": "Good practice or way of working (e.g. practise-tdd, practise-small-commits)",
        "constraint": "Hard constraint to uphold (e.g. constraint-offline, constraint-read-only)",
        "rule": "Standing rule or user preference (e.g. rule-commit-style, rule-no-coauthor-trailer)",
        "git": "Git workflow: commits, branching, history (e.g. git-commits, git-branching)",
    },
    "entity_families": ["tool", "service", "module", "app", "skill", "method"],
    "tags": {
        "api": "HTTP/RPC/GraphQL interfaces, schemas, and contracts",
        "auth": "Authentication, authorization, tokens, and identity",
        "build": "Build systems, packaging, and dependency resolution",
        "caching": "Caching layers, invalidation, and TTL strategies",
        "ci-cd": "Continuous integration, pipelines, and release automation",
        "cli": "Command-line interfaces, flags, and shell tooling",
        "concurrency": "Async, locking, threads, queues, and race conditions",
        "config": "Configuration files, environment variables, and feature flags",
        "data": "Data pipelines, serialization, schemas, and ETL",
        "database": "SQL/NoSQL engines, indexing, and query tuning",
        "dependencies": "Third-party dependencies, versions, and pinning",
        "deployment": "Rollouts, containers, runtime environments, and ops",
        "docs": "Documentation, specs, and Markdown conventions",
        "errors": "Error handling, retries, and fault recovery",
        "frontend": "Web UI, styling, state management, and browser behavior",
        "i18n": "Internationalization, localization, and translations",
        "logging": "Structured logs, audit trails, and log levels",
        "migrations": "Schema, data, and upgrade migrations",
        "networking": "HTTP, DNS, TLS, proxies, sockets, and ports",
        "observability": "Metrics, tracing, profiling, and monitoring",
        "performance": "Latency, memory, throughput, and optimization",
        "search": "Full-text, vector, and query ranking or indexing",
        "security": "Secrets, permissions, sandboxing, and hardening",
        "storage": "Filesystems, object stores, and persistence formats",
        "testing": "Unit, integration, and end-to-end tests, mocks, and fixtures",
        "workflow": "Multi-agent orchestration, hooks, and developer workflows",
    },
    "synonyms": {
        "tests": "testing",
        "test": "testing",
        "unit-tests": "testing",
        "ci": "ci-cd",
        "cd": "ci-cd",
        "cicd": "ci-cd",
        "sql": "database",
        "perf": "performance",
        "sec": "security",
        "authn": "auth",
        "authz": "auth",
        "authentication": "auth",
        "authorization": "auth",
        "deploy": "deployment",
        "doc": "docs",
        "documentation": "docs",
        "web-ui": "frontend",
        "async": "concurrency",
        "locks": "concurrency",
        "threading": "concurrency",
        "retries": "errors",
        "error": "errors",
        "error-handling": "errors",
        "cache": "caching",
        "log": "logging",
        "logs": "logging",
        "configuration": "config",
        "settings": "config",
        "localization": "i18n",
        "l10n": "i18n",
        "migration": "migrations",
        "network": "networking",
        "monitoring": "observability",
        "metrics": "observability",
        "deps": "dependencies",
    },
    "umbrellas": {
        "tools": "tool-",
        "services": "service-",
        "modules": "module-",
        "apps": "app-",
        "skills": "skill-",
        "pitfalls": "pitfall-",
        "methods": "method-",
        "ideas": "idea-",
        "practices": "practise-",
        "practises": "practise-",
        "constraints": "constraint-",
        "rules": "rule-",
    },
    "drop": [
        "claude-import",
        "memorygraph-import",
        "way-of-working",
        "implementation",
        "misc",
        "general",
        "notes",
    ],
    "family_min_df": 2,
    "sync_index": True,
}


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


def default_tag_vocab_template_path() -> Path:
    return Path(__file__).resolve().parent.parent / "templates" / "tags.json"


def _default_tag_vocab_candidates() -> tuple[Path, Path]:
    return (
        default_tag_vocab_template_path(),
        Path(__file__).resolve().with_name("vocab-general.json"),
    )


def default_tag_vocab_text() -> str:
    """Return canonical default `tags.json` content (`templates/tags.json`, `vocab-general.json`, or built-in)."""
    for candidate in _default_tag_vocab_candidates():
        if candidate.is_file():
            try:
                raw = candidate.read_text(encoding="utf-8")
                if isinstance(json.loads(raw), dict):
                    return raw
            except (OSError, ValueError):
                pass
    return json.dumps(DEFAULT_TAG_VOCAB, indent=2) + "\n"


def load_tag_vocab(vault: Path | None = None) -> dict[str, Any]:
    """Load `<vault>/tags.json` if present and valid JSON, else fall back to default vocabulary.

    Missing keys in a custom vault vocabulary fall back to `DEFAULT_TAG_VOCAB` defaults so
    partial user files still behave predictably.
    """
    base: dict[str, Any] = copy.deepcopy(DEFAULT_TAG_VOCAB)
    for candidate in _default_tag_vocab_candidates():
        if candidate.is_file():
            try:
                loaded_tpl = json.loads(candidate.read_text(encoding="utf-8"))
                if isinstance(loaded_tpl, dict):
                    base.update(loaded_tpl)
                    break
            except (OSError, ValueError):
                pass

    if vault is not None:
        vfile = Path(vault) / "tags.json"
        if vfile.is_file():
            try:
                user_vocab = json.loads(vfile.read_text(encoding="utf-8"))
                if isinstance(user_vocab, dict):
                    base.update(user_vocab)
            except (OSError, ValueError):
                pass
    return base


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
