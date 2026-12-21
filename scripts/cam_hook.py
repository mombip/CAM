#!/usr/bin/env python3
"""Fast, non-blocking dual-agent CAM lifecycle hook for Claude Code and Google Antigravity.

Stdlib only; always exits 0 so a hook failure never breaks a user session.
Designed to feel as fast and automatic as built-in native auto-memory while
sharing one cross-project vault (`~/.cam/`, overridable via `CAM_VAULT`):

1. `SessionStart` (+ `SubagentStart` in Claude Code):
   - Loads `~/.cam/handoff-current.md` (<60 lines) and `~/.cam/INDEX.md` (<100 lines)
     into context once at session startup (capped at 8 KB).
2. `PostToolUse` (ONLY on file-mutation tools: `Edit|Write|MultiEdit|NotebookEdit`
   in Claude Code; `write_file|edit_file` in Antigravity — never on `run_command`/`Bash`):
   - Non-blocking (<5 ms): records a tiny per-session dirty marker when project
     files are modified so Q&A/read-only turns never pay any Stop-hook cost.
3. `Stop`:
   - Loop-safe & fast (<5 ms): immediately allows stopping on Q&A/read-only turns,
     whenever `cam_save` / `cam_handoff` already ran during the turn, or when a
     Stop continuation is already active (`stop_hook_active` / `continuationActive`).
   - Only when project files were edited without a memory update, triggers ONE
     concise auto-memory checkpoint prompting the agent to persist any durable
     architectural/convention/bug insight via `cam_save` / `cam_handoff`.
4. `PreToolUse` (opt-in only via `--with-pretool-guard`, off by default):
   - Denies explicit whole-folder dumps of `~/.cam/` (`cat ~/.cam/*`, `ls ~/.cam`).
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
DEFAULT_STOP_COOLDOWN_SEC = 600.0
WRITE_TOOLS = frozenset(
    {"Edit", "Write", "MultiEdit", "NotebookEdit", "write_file", "edit_file"}
)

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


# ---------------------------------------------------------------------------
# Fast Non-Blocking Write Tracker (`PostToolUse`) + Smart `Stop` Checkpoint
# ---------------------------------------------------------------------------


def _safe_session_key(raw_id: str | None) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]", "_", (raw_id or "default").strip())
    return cleaned[:80] or "default"


def _dirty_path(session_id: str | None) -> Path:
    return cam_paths.state_dir() / "dirty" / f"{_safe_session_key(session_id)}.json"


def _prompted_path(session_id: str | None) -> Path:
    return cam_paths.state_dir() / "prompted" / f"{_safe_session_key(session_id)}.json"


def _last_prompt_ts(session_id: str | None) -> float:
    try:
        data = json.loads(_prompted_path(session_id).read_text(encoding="utf-8"))
        return float(data.get("ts") or 0.0)
    except (OSError, ValueError, TypeError):
        return 0.0


def _record_prompt_ts(session_id: str | None, now: float) -> None:
    try:
        ppath = _prompted_path(session_id)
        ppath.parent.mkdir(parents=True, exist_ok=True)
        ppath.write_text(json.dumps({"ts": now}) + "\n", encoding="utf-8")
    except OSError:
        pass


def _stop_thresholds() -> tuple[int, float, float]:
    """Return `(min_files, min_minutes, cooldown_sec)` parsed from environment variables."""
    raw_files = os.environ.get("CAM_STOP_MIN_FILES")
    raw_mins = os.environ.get("CAM_STOP_MIN_MINUTES")
    raw_cd = os.environ.get("CAM_STOP_COOLDOWN_SEC")

    min_minutes = 0.0
    if raw_mins is not None and raw_mins.strip():
        try:
            min_minutes = max(0.0, float(raw_mins.strip()))
        except ValueError:
            min_minutes = 0.0

    if raw_files is not None and raw_files.strip():
        try:
            min_files = max(0, int(raw_files.strip()))
        except ValueError:
            min_files = 1
    else:
        # If only CAM_STOP_MIN_MINUTES is configured, gate strictly by elapsed minutes
        min_files = 0 if min_minutes > 0.0 else 1

    cooldown_sec = DEFAULT_STOP_COOLDOWN_SEC
    if raw_cd is not None and raw_cd.strip():
        try:
            cooldown_sec = max(0.0, float(raw_cd.strip()))
        except ValueError:
            cooldown_sec = DEFAULT_STOP_COOLDOWN_SEC

    return min_files, min_minutes, cooldown_sec


def _last_save_ts() -> float:
    try:
        data = json.loads((cam_paths.state_dir() / "last_save.json").read_text(encoding="utf-8"))
        return float(data.get("ts") or 0.0)
    except (OSError, ValueError, TypeError):
        return 0.0


def _record_memory_write_ts() -> None:
    now = time.time()
    try:
        sdir = cam_paths.state_dir()
        sdir.mkdir(parents=True, exist_ok=True)
        (sdir / "last_save.json").write_text(
            json.dumps({"ts": now}) + "\n", encoding="utf-8"
        )
    except OSError:
        pass
    cam_paths.record_hook_stat("save", now=now)


def _extract_edited_path(args: dict[str, Any]) -> str | None:
    for key in ("Path", "file_path", "notebook_path", "TargetFile", "path"):
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return None


def record_post_tool_write(
    session_id: str | None,
    tool_name: str,
    args: dict[str, Any],
    cwd: str | Path,
    had_error: bool = False,
) -> None:
    """Record a fast per-session dirty marker when a project file is created/edited."""
    if had_error or tool_name not in WRITE_TOOLS:
        return
    raw_path = _extract_edited_path(args)
    if not raw_path:
        return

    vault = active_vault(cwd)
    try:
        base = Path(cwd).expanduser().resolve()
        resolved = (base / Path(os.path.expandvars(raw_path)).expanduser()).resolve()
    except OSError:
        resolved = Path(raw_path)

    # Direct edits inside ~/.cam/ count as a memory save rather than pending work!
    if vault is not None:
        try:
            v_res = vault.resolve()
            if resolved == v_res or v_res in resolved.parents:
                _record_memory_write_ts()
                clear_dirty(session_id)
                return
        except OSError:
            pass

    # Ignore internal scratch/artifact state files
    resolved_str = str(resolved).replace("\\", "/")
    if "/.gemini/antigravity/brain/" in resolved_str or "/.local/state/cam/" in resolved_str:
        return

    dpath = _dirty_path(session_id)
    now = time.time()
    existing: dict[str, Any] = {}
    if dpath.is_file():
        try:
            existing = json.loads(dpath.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            existing = {}

    files: list[str] = list(existing.get("files") or [])
    paths: list[str] = list(existing.get("paths") or [])
    norm_path = resolved_str
    if norm_path and norm_path not in paths and len(paths) < 24:
        paths.append(norm_path)
    label = resolved.name or Path(raw_path).name
    if label and label not in files and len(files) < 12:
        files.append(label)

    payload = {
        "first_dirty_ts": float(existing.get("first_dirty_ts") or now),
        "updated_ts": now,
        "files": files,
        "paths": paths,
    }
    try:
        dpath.parent.mkdir(parents=True, exist_ok=True)
        dpath.write_text(json.dumps(payload) + "\n", encoding="utf-8")
    except OSError:
        pass


def clear_dirty(session_id: str | None) -> None:
    dpath = _dirty_path(session_id)
    try:
        if dpath.exists():
            dpath.unlink()
    except OSError:
        pass


def consume_stop_checkpoint(session_id: str | None, is_claude: bool) -> str | None:
    """If project files were modified without a CAM save and thresholds pass, consume marker & prompt."""
    dpath = _dirty_path(session_id)
    if not dpath.is_file():
        return None
    try:
        data = json.loads(dpath.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        clear_dirty(session_id)
        return None

    now = time.time()
    first_dirty = float(data.get("first_dirty_ts") or 0.0)
    if _last_save_ts() >= first_dirty > 0.0:
        # Agent already called cam_save or cam_handoff during this turn!
        clear_dirty(session_id)
        return None

    min_files, min_minutes, cooldown_sec = _stop_thresholds()
    if min_files <= 0 and min_minutes <= 0.0:
        clear_dirty(session_id)
        return None

    if cooldown_sec > 0.0:
        last_prompt = _last_prompt_ts(session_id)
        if last_prompt > 0.0 and (now - last_prompt) < cooldown_sec:
            clear_dirty(session_id)
            return None

    files = [str(f) for f in (data.get("files") or []) if str(f).strip()]
    paths = [str(p) for p in (data.get("paths") or []) if str(p).strip()]
    unique_count = max(len(paths), len(files))
    elapsed_sec = max(0.0, now - first_dirty) if first_dirty > 0.0 else 0.0

    files_ok = min_files > 0 and unique_count >= min_files
    time_ok = min_minutes > 0.0 and elapsed_sec >= (min_minutes * 60.0)
    if not (files_ok or time_ok):
        # Preserve dirty marker so subsequent edit turns can reach the configured threshold
        return None

    # Always consume immediately so a continuation can NEVER loop twice on the same edits
    clear_dirty(session_id)
    _record_prompt_ts(session_id, now)
    cam_paths.record_hook_stat("stop_prompt", now=now)

    file_summary = ", ".join(files[:5]) if files else "project files"

    if is_claude:
        return (
            f"CAM checkpoint: edited [{file_summary}] without updating `~/.cam/`. "
            "If you discovered a reusable fact, decision (with trade-off), or pitfall/bug "
            "(symptom + root cause + fix), save it concisely via `cam_save` (brief bullets, "
            "never a progress report; use `cam_handoff` only for milestone/session handoffs; "
            "do NOT write to built-in auto-memory). If edits were routine, finish directly "
            "without adding an explanation."
        )
    return (
        f"CAM checkpoint: edited [{file_summary}] without updating `~/.cam/`. "
        "If you discovered a reusable fact, decision (with trade-off), or pitfall/bug "
        "(symptom + root cause + fix), save it concisely via `cam_save` (brief bullets, "
        "never a progress report; use `cam_handoff` only for milestone/session handoffs). "
        "If edits were routine, finish directly without calling tools or explaining."
    )


# ---------------------------------------------------------------------------
# Optional `PreToolUse` Bulk-Dump Guard (opt-in only via --with-pretool-guard)
# ---------------------------------------------------------------------------


def _path_is_vault_dir(raw_path: str, vault: Path, cwd: str | Path) -> bool:
    if not raw_path:
        return False
    if not re.search(r"[*?\[\]]", raw_path) and (
        Path(raw_path).suffix.lower() == ".md" or Path(raw_path).name == "tags.json"
    ):
        return False
    try:
        base = Path(cwd).expanduser().resolve()
        resolved = (base / Path(os.path.expandvars(raw_path)).expanduser()).resolve()
        vault_resolved = vault.resolve()
        return resolved == vault_resolved or vault_resolved in resolved.parents
    except OSError:
        return ".cam" in raw_path


def check_bulk_cam_access(tool: str, args: dict[str, Any], cwd: str | Path) -> str | None:
    vault = active_vault(cwd)
    if vault is None:
        return None

    if tool in ("Bash", "run_command"):
        cmd = str(args.get("command") or args.get("CommandLine") or "")
        vault_str = str(vault)
        if ".cam" not in cmd and vault_str not in cmd and "CAM_VAULT" not in cmd:
            return None
        if re.search(r"(?:\.md|tags\.json)\b", cmd) and "*" not in cmd:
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


# ---------------------------------------------------------------------------
# Protocol Dispatchers
# ---------------------------------------------------------------------------


def handle_claude(inp: dict[str, Any]) -> dict[str, Any] | None:
    event = inp.get("hook_event_name")
    cwd = str(inp.get("cwd") or ".")
    sid = str(inp.get("session_id") or "default")

    if event in ("SessionStart", "SubagentStart"):
        ctx = build_session_context(cwd, is_claude=True)
        if not ctx:
            return None
        return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": ctx}}

    if event == "PostToolUse":
        tool = str(inp.get("tool_name") or "")
        tool_input = inp.get("tool_input") or {}
        tool_resp = inp.get("tool_response")
        had_error = isinstance(tool_resp, dict) and bool(tool_resp.get("is_error"))
        if isinstance(tool_input, dict):
            record_post_tool_write(sid, tool, tool_input, cwd, had_error=had_error)
        return None

    if event == "Stop":
        if inp.get("stop_hook_active"):
            clear_dirty(sid)
            return None
        reason = consume_stop_checkpoint(sid, is_claude=True)
        if reason:
            return {"decision": "block", "reason": reason}
        return None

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
    sid = str(inp.get("conversationId") or "default")

    if event == "SessionStart":
        ctx = build_session_context(cwd, is_claude=False)
        if not ctx:
            return {}
        return {"injectSteps": [{"systemMessage": {"systemMessage": ctx}}]}

    if event == "PostToolUse":
        call = inp.get("toolCall") or {}
        had_error = bool(inp.get("error"))
        if isinstance(call, dict):
            name = str(call.get("name") or "")
            args = call.get("args") or {}
            if isinstance(args, dict):
                record_post_tool_write(sid, name, args, cwd, had_error=had_error)
        return {}

    if event == "Stop":
        if inp.get("continuationActive") or inp.get("terminationReason") != "NO_TOOL_CALL":
            clear_dirty(sid)
            return {}
        reason = consume_stop_checkpoint(sid, is_claude=False)
        if reason:
            return {"decision": "continue", "reason": reason}
        return {}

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
    if stdin is None and hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    if stdout is None and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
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
            out_stream.write(json.dumps(handle_antigravity(inp), ensure_ascii=False))
        elif "hook_event_name" in inp:
            res = handle_claude(inp)
            if res:
                out_stream.write(json.dumps(res, ensure_ascii=False))
    except Exception as exc:
        _log_error(inp, exc)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
