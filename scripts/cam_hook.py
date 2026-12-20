#!/usr/bin/env python3
"""Dual-agent CAM lifecycle hook for Claude Code and Google Antigravity.

Stdlib only; always exits 0 so a hook failure never breaks a user session.
Uses the shared global `~/.cam/` vault (overridable via `CAM_VAULT`) so every
project and AI agent benefits from common standards, architecture, and fixes.

Supported protocols:
1. Claude Code (snake_case `hook_event_name`):
   - SessionStart / SubagentStart: injects compact CAM rule + `~/.cam/handoff-current.md`
     + `~/.cam/INDEX.md` (capped at MAX_CONTEXT_BYTES) as `additionalContext`,
     plus a heads-up if Claude Code's built-in `autoMemoryEnabled` is still on.
   - PreToolUse (Bash, Glob): denies bulk dumps/recursive directory listings of
     the CAM vault, while allowing named note reads and targeted `rg`/`grep` queries.

2. Google Antigravity (camelCase `hookEventName`):
   - SessionStart: returns `{"injectSteps": [{"systemMessage": {"systemMessage": ...}}]}`.
   - PreToolUse (run_command, find_by_name, list_dir): denies bulk directory dumps
     of the CAM vault with `{"decision": "deny", "reason": ...}`, else `{}`.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import traceback
from pathlib import Path
from typing import Any, IO

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import cam_paths  # noqa: E402

MAX_CONTEXT_BYTES = 8192

BULK_SHELL_RE = re.compile(
    r"(?:^|[;&|(\n])\s*(?:sudo\s+|env\s+)?"
    r"(?:cat|head|tail|more|less|type|Get-Content|gc)\s+[^\n;|&]*(?:\.cam|CAM_VAULT)[/\\]\*"
    r"|(?:^|[;&|(\n])\s*(?:sudo\s+|env\s+)?"
    r"(?:find|tree|fd|fdfind|ls|dir|Get-ChildItem|gci)(?=\s)[^\n;|&]*(?:^|[\s'\"/\\~])\.cam(?:[/\\'\"]|\s|$)",
    re.IGNORECASE,
)

CAM_RULE = (
    "CAM (Common Agents Memory, shared cross-project vault at `~/.cam/`): Progressive disclosure "
    "only — never dump the full vault directory. Query via `cam_search` / `cam_get` MCP tools "
    "(blends local BM25F + 1-hop `[[note-id]]` graph + `@tobilu/qmd` vector search when online) "
    "before broad workspace scans. Record durable cross-project standards, architecture, decisions, "
    "and fixes as atomic `<80`-line notes (`cam_save`), and update `handoff-current.md` (<60 lines) "
    "with `cam_handoff` before ending or switching agents."
)


def active_vault(cwd: str | Path | None = None) -> Path | None:
    """Return the active CAM vault directory (`CAM_VAULT` / `~/.cam`, or local `.cam` if present)."""
    global_vault = cam_paths.vault_dir()
    if global_vault.is_dir():
        return global_vault
    # Graceful fallback: if global ~/.cam isn't initialized yet, check repo-local .cam
    if cwd:
        try:
            current = Path(cwd).expanduser().resolve()
            if current.is_file():
                current = current.parent
            for parent in (current, *current.parents):
                cand = parent / ".cam"
                if cand.is_dir():
                    return cand
        except OSError:
            pass
    return None


def claude_auto_memory_on(claude_home: Path | None = None) -> bool:
    """Return True if Claude Code's built-in auto-memory appears enabled."""
    if os.environ.get("CLAUDE_CODE_DISABLE_AUTO_MEMORY") == "1":
        return False
    home = claude_home or cam_paths.claude_home()
    try:
        settings = json.loads((home / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        settings = {}
    if isinstance(settings, dict) and settings.get("autoMemoryEnabled") is False:
        return False
    return True


def build_session_context(cwd: str | Path, is_claude: bool = True) -> str | None:
    """Build compact SessionStart context from the active vault's INDEX.md and handoff-current.md."""
    vault = active_vault(cwd)
    if vault is None:
        return None

    parts = [CAM_RULE]
    if is_claude and claude_auto_memory_on():
        parts.append(
            "Note: Claude Code built-in auto-memory is enabled (`autoMemoryEnabled` is not false); "
            "prefer writing shared knowledge to CAM (`cam_save` -> `~/.cam/`) so all agents & projects share it."
        )

    for filename, heading in (
        ("handoff-current.md", f"--- {vault / 'handoff-current.md'} ---"),
        ("INDEX.md", f"--- {vault / 'INDEX.md'} ---"),
    ):
        fpath = vault / filename
        if fpath.is_file():
            try:
                content = fpath.read_text(encoding="utf-8").strip()
            except OSError:
                continue
            if content:
                parts.append(f"{heading}\n{content}")

    text = "\n\n".join(parts)
    encoded = text.encode("utf-8")
    if len(encoded) > MAX_CONTEXT_BYTES:
        trimmed = encoded[: MAX_CONTEXT_BYTES - 96].decode("utf-8", errors="ignore").rstrip()
        text = (
            trimmed
            + "\n\n[CAM context truncated at 8 KB; call `cam_search` or `cam_get` on INDEX.md]"
        )
    return text


def _path_is_vault_dir(raw_path: str, vault: Path, cwd: str | Path) -> bool:
    """Return True if raw_path points to the CAM vault directory itself (not one named note)."""
    if not raw_path:
        return False
    if not re.search(r"[*?\[\]]", raw_path) and Path(raw_path).suffix.lower() == ".md":
        return False
    try:
        base = Path(cwd).expanduser().resolve()
        resolved = (base / Path(os.path.expandvars(raw_path)).expanduser()).resolve()
        vault_resolved = vault.resolve()
        return resolved == vault_resolved or vault_resolved in resolved.parents
    except OSError:
        return ".cam" in raw_path


def check_bulk_cam_access(tool: str, args: dict[str, Any], cwd: str | Path) -> str | None:
    """Return a short description if a tool call attempts to bulk-dump/list the CAM vault."""
    vault = active_vault(cwd)
    if vault is None:
        return None

    if tool in ("Bash", "run_command"):
        cmd = str(args.get("command") or args.get("CommandLine") or "")
        vault_str = str(vault)
        if ".cam" not in cmd and vault_str not in cmd and "CAM_VAULT" not in cmd:
            return None
        # Always allow single named .md file operations, git operations, and exclude filters
        if re.search(r"\.md\b", cmd) and "*" not in cmd:
            return None
        if re.search(r"(-Exclude|--exclude|--ignore|-notmatch)\s+['\"]?\\?\.cam", cmd, re.I):
            return None
        if BULK_SHELL_RE.search(cmd) or (
            vault_str in cmd
            and re.search(
                r"(?:^|[;&|(\n])\s*(?:cat|find|tree|fd|fdfind|ls|dir|Get-ChildItem|Get-Content)(?=\s)",
                cmd,
                re.I,
            )
        ):
            return cmd.strip()[:120]
        return None

    if tool in ("Glob", "find_by_name", "list_dir"):
        for key in ("path", "pattern", "DirectoryPath", "SearchDirectory"):
            val = args.get(key)
            if isinstance(val, str) and _path_is_vault_dir(val, vault, cwd):
                return f"{tool}({val})"
    return None


def deny_reason(what: str) -> str:
    return (
        f"CAM progressive-disclosure guard: avoid bulk-listing or dumping the CAM vault ({what}). "
        "Use `cam_search` / `cam_get` MCP tools (or `scripts/cam_recall.py` / `rg` over `tags:` "
        "and `[[note-id]]`), then open only the specific `<note-id>.md` file(s) needed."
    )


def handle_claude(inp: dict[str, Any]) -> dict[str, Any] | None:
    event = inp.get("hook_event_name")
    cwd = str(inp.get("cwd") or ".")

    if event in ("SessionStart", "SubagentStart"):
        ctx = build_session_context(cwd, is_claude=True)
        if not ctx:
            return None
        return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": ctx}}

    if event == "PreToolUse":
        tool = str(inp.get("tool_name") or "")
        tool_input = inp.get("tool_input") or {}
        if isinstance(tool_input, dict):
            what = check_bulk_cam_access(tool, tool_input, cwd)
            if what:
                return {
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "permissionDecision": "deny",
                        "permissionDecisionReason": deny_reason(what),
                    }
                }
    return None


def handle_antigravity(inp: dict[str, Any]) -> dict[str, Any]:
    event = inp.get("hookEventName")
    cwd = str(inp.get("cwd") or ".")

    if event == "SessionStart":
        ctx = build_session_context(cwd, is_claude=False)
        if not ctx:
            return {}
        return {"injectSteps": [{"systemMessage": {"systemMessage": ctx}}]}

    if event == "PreToolUse":
        call = inp.get("toolCall") or {}
        if isinstance(call, dict):
            name = str(call.get("name") or "")
            args = call.get("args") or {}
            if isinstance(args, dict):
                what = check_bulk_cam_access(name, args, cwd)
                if what:
                    return {"decision": "deny", "reason": deny_reason(what)}
    return {}


def _log_error(inp: Any, exc: BaseException) -> None:
    try:
        tb = traceback.extract_tb(exc.__traceback__)
        where = f" ({Path(tb[-1].filename).name}:{tb[-1].lineno})" if tb else ""
        data = inp if isinstance(inp, dict) else {}
        event = data.get("hook_event_name") or data.get("hookEventName") or "?"
        line = f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} {event} {type(exc).__name__}: {exc}{where}"
        sdir = cam_paths.state_dir()
        sdir.mkdir(parents=True, exist_ok=True)
        with (sdir / "hook-errors.log").open("a", encoding="utf-8") as fh:
            fh.write(line.replace("\n", " ")[:1000] + "\n")
    except Exception:
        pass


def main(stdin: IO[str] | None = None, stdout: IO[str] | None = None) -> int:
    inp: Any = {}
    try:
        raw = (stdin or sys.stdin).read()
        if not raw.strip():
            return 0
        inp = json.loads(raw)
        if not isinstance(inp, dict):
            return 0
        out_stream = stdout or sys.stdout
        if "hookEventName" in inp:
            out_stream.write(json.dumps(handle_antigravity(inp)))
        elif "hook_event_name" in inp:
            res = handle_claude(inp)
            if res:
                out_stream.write(json.dumps(res))
    except Exception as exc:
        _log_error(inp, exc)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
