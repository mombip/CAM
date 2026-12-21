#!/usr/bin/env python3
"""Internal zero-dependency MCP server for CAM (`~/.cam/`), with seamless QMD hybrid fusion.

Stdlib-only JSON-RPC 2.0 over stdio — works out of the box in Claude Code,
Google Antigravity, Codex, and any MCP client with ZERO external packages.

Tools exposed:
- `cam_search`  — Hybrid search across `~/.cam/`: blends local BM25F + project
                  boost + 1-hop `[[note-id]]` wikilinks + `@tobilu/qmd` vector
                  results automatically when QMD is listening on localhost:8181.
- `cam_get`     — Read one specific note (`arch-foo`, `[[arch-foo]]`, `INDEX.md`,
                  or `handoff-current.md`) from the vault safely.
- `cam_save`    — Create or update an atomic `<80`-line note in `~/.cam/`, update
                  `INDEX.md`, and refresh `qmd update` automatically if installed.
- `cam_handoff` — Update `~/.cam/handoff-current.md` (<60 lines) with the 5
                  standardized sections for seamless agent switching.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, IO

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import cam_git  # noqa: E402
import cam_paths  # noqa: E402
import cam_recall  # noqa: E402
import init_cam  # noqa: E402

SERVER_INFO = {"name": "cam", "version": "1.2.0"}
DEFAULT_PROTOCOL = "2025-06-18"

TOOLS: list[dict[str, Any]] = [
    {
        "name": "cam_search",
        "description": (
            "Search the shared cross-project CAM memory vault (~/.cam/). Combines "
            "zero-dependency BM25F + project boost + 1-hop [[note-id]] wikilink graph "
            "with @tobilu/qmd vector search automatically when QMD is online. Returns "
            "at most 6 compact lines; call cam_get on only the specific note(s) needed."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Natural-language question or keywords."},
                "terms": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional exact terms, identifiers, or error codes.",
                },
                "tags": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional YAML frontmatter tags to filter by.",
                },
                "prefix": {
                    "type": "string",
                    "enum": ["arch", "dec", "con", "bug", "dom"],
                    "description": "Optional note category prefix filter.",
                },
                "project": {
                    "type": "string",
                    "description": "Optional project name for ranking boost (still searches all projects).",
                },
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 20,
                    "default": 6,
                    "description": "Max compact result lines to return (default 6).",
                },
                "use_qmd": {
                    "type": "boolean",
                    "default": True,
                    "description": "Blend @tobilu/qmd semantic hits when QMD HTTP server is online.",
                },
            },
        },
    },
    {
        "name": "cam_get",
        "description": (
            "Read one specific note or vault file from the CAM vault (~/.cam/) by note ID "
            "(e.g. 'arch-auth-flow', '[[arch-auth-flow]]', 'INDEX.md', 'handoff-current.md', or 'tags.json')."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "note_id": {
                    "type": "string",
                    "description": "Note ID, [[note-id]], 'INDEX.md', 'handoff-current.md', or 'tags.json'.",
                }
            },
            "required": ["note_id"],
        },
    },
    {
        "name": "cam_save",
        "description": (
            "Create or update an atomic <80-line Markdown note in ~/.cam/<prefix>-<slug>.md, "
            "keep ~/.cam/INDEX.md synchronized, and trigger `qmd update` if QMD is installed."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "note_id": {
                    "type": "string",
                    "description": "Kebab-case ID with prefix in {arch-, dec-, con-, bug-, dom-}.",
                },
                "summary": {
                    "type": "string",
                    "description": "One-line summary placed in INDEX.md.",
                },
                "body": {
                    "type": "string",
                    "description": "Markdown note body (total note with frontmatter must stay < 80 lines).",
                },
                "title": {"type": "string", "description": "Optional note title."},
                "project": {
                    "type": "string",
                    "default": "global",
                    "description": "Project name or 'global' for cross-project standards.",
                },
                "tags": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": (
                        "At most 4 lowercase kebab-case tags from tags.json "
                        "(bare area or <family>-<name>; max 2 per family; no prefix echoes or provenance)."
                    ),
                },
                "aliases": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional synonyms, acronyms, or alternate-language terms for BM25F recall and Obsidian.",
                },
                "links": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Related note IDs (without brackets).",
                },
                "source_files": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional repo-relative or descriptive file paths.",
                },
            },
            "required": ["note_id", "summary", "body"],
        },
    },
    {
        "name": "cam_handoff",
        "description": (
            "Update ~/.cam/handoff-current.md (strictly < 60 lines) with the 5 standardized "
            "sections so the next session or agent resumes seamlessly."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "active_goal": {"type": "string", "description": "Current concrete objective (and project)."},
                "recent_changes": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Bulleted summary of changes/decisions made.",
                },
                "verification_status": {
                    "type": "string",
                    "description": "Tests/checks run and pass/fail status, or 'Not yet run'.",
                },
                "next_step": {
                    "type": "string",
                    "description": "Single most actionable next step for the resuming agent.",
                },
                "relevant_links": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Related [[note-id]] entries (e.g. '[[arch-core]] — why it matters').",
                },
            },
            "required": [
                "active_goal",
                "recent_changes",
                "verification_status",
                "next_step",
                "relevant_links",
            ],
        },
    },
]


def _resolve_note_path(vault: Path, raw_id: str) -> Path | None:
    cleaned = raw_id.strip()
    if cleaned.startswith("[[") and cleaned.endswith("]]"):
        cleaned = cleaned[2:-2].strip()
    cleaned = cleaned.split("|", 1)[0].split("#", 1)[0].strip()
    if not cleaned:
        return None
    if cleaned in ("INDEX", "INDEX.md"):
        name = "INDEX.md"
    elif cleaned in ("handoff-current", "handoff-current.md"):
        name = "handoff-current.md"
    elif cleaned in ("tags", "tags.json"):
        name = "tags.json"
    else:
        stem = cleaned[:-3] if cleaned.endswith(".md") else cleaned
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", stem):
            return None
        name = f"{stem}.md"
    candidate = (vault / name).resolve()
    vault_resolved = vault.resolve()
    if candidate.parent != vault_resolved:
        return None
    return candidate


def _refresh_qmd_async() -> bool:
    """Best-effort fast `qmd update` after saving a note (never blocks or raises)."""
    qmd = shutil.which("qmd")
    if not qmd:
        return False
    try:
        kwargs: dict[str, Any] = {
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
        }
        if os.name == "nt":
            kwargs["creationflags"] = (
                getattr(subprocess, "CREATE_NO_WINDOW", 0)
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            )
        else:
            kwargs["start_new_session"] = True
        subprocess.Popen([qmd, "update"], **kwargs)
        return True
    except OSError:
        return False


def record_memory_write() -> None:
    """Record timestamp of last cam_save / cam_handoff so Stop hook skips redundant turns."""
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


def _tool_result(text: str, is_error: bool = False) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    vault = cam_paths.vault_dir()

    if name == "cam_search":
        if not vault.is_dir():
            return _tool_result("no match (vault not initialized yet)")
        hits = cam_recall.recall(
            cam_dir=vault,
            query=str(args.get("query") or ""),
            terms=[str(x) for x in (args.get("terms") or []) if str(x).strip()],
            tags=[str(x) for x in (args.get("tags") or []) if str(x).strip()],
            prefix=str(args["prefix"]) if args.get("prefix") else None,
            project=str(args["project"]) if args.get("project") else cam_paths.current_project(),
            limit=int(args.get("limit") or 6),
            use_qmd=bool(args.get("use_qmd", True)),
        )
        return _tool_result(cam_recall.format_results(hits))

    if name == "cam_get":
        raw_id = str(args.get("note_id") or "")
        path = _resolve_note_path(vault, raw_id)
        if path is None or not path.is_file():
            return _tool_result(f"no note '{raw_id}' in {vault}", is_error=True)
        return _tool_result(path.read_text(encoding="utf-8"))

    if name == "cam_save":
        note_id = str(args.get("note_id") or "").strip()
        summary = str(args.get("summary") or "").strip()
        body = str(args.get("body") or "").strip()
        if not note_id or not summary or not body:
            return _tool_result("note_id, summary, and body are required", is_error=True)
        dropped_links: list[str] = []
        tag_warnings: list[str] = []
        try:
            saved_path = init_cam.create_note(
                vault_path=vault,
                note_id=note_id,
                title=str(args["title"]) if args.get("title") else None,
                tags=[str(x) for x in (args.get("tags") or [])],
                aliases=[str(x) for x in (args.get("aliases") or [])],
                links=[str(x) for x in (args.get("links") or [])],
                source_files=[str(x) for x in (args.get("source_files") or [])],
                project=str(args.get("project") or "global"),
                summary=summary,
                body_text=body,
                force=True,
                drop_missing_links=True,
                dropped_links_out=dropped_links,
                tag_warnings_out=tag_warnings,
            )
        except ValueError as exc:
            return _tool_result(str(exc), is_error=True)
        existing_ids = {
            p.stem
            for p in vault.glob("*.md")
            if p.name not in ("INDEX.md", "handoff-current.md")
        }
        clean_body = cam_recall.CODE_SPAN_RE.sub(" ", body)
        inline_missing = sorted(
            {
                ref
                for ref in cam_recall.WIKILINK_RE.findall(clean_body)
                if ref not in existing_ids
                and ref not in ("note-id", "related-note-id")
            }
        )
        record_memory_write()
        qmd_refreshed = _refresh_qmd_async()
        notes_parts: list[str] = []
        if tag_warnings:
            notes_parts.extend(f"warning: {w}" for w in tag_warnings)
        if dropped_links:
            notes_parts.append(f"dropped missing links: {', '.join(dropped_links)}")
        if inline_missing:
            notes_parts.append(
                f"warning: unresolved inline wikilinks: {', '.join(f'[[{x}]]' for x in inline_missing)}"
            )
        if qmd_refreshed:
            notes_parts.append("triggered qmd update")
        suffix = f" ({'; '.join(notes_parts)})" if notes_parts else ""
        return _tool_result(f"saved {saved_path}{suffix}")

    if name == "cam_handoff":
        if not vault.is_dir():
            init_cam.init_vault(vault, force=False)
        changes = [str(x).strip() for x in (args.get("recent_changes") or []) if str(x).strip()]
        links = [str(x).strip() for x in (args.get("relevant_links") or []) if str(x).strip()]
        change_lines = "\n".join(f"- {c.lstrip('- ')}" for c in (changes or ["None recorded."]))
        link_lines = "\n".join(f"- {l.lstrip('- ')}" for l in (links or ["None yet."]))
        content = (
            "# Handoff — Current Session State\n\n"
            "## Active Goal\n"
            f"- {str(args.get('active_goal') or '').strip()}\n\n"
            "## Recent Changes\n"
            f"{change_lines}\n\n"
            "## Verification Status\n"
            f"- {str(args.get('verification_status') or 'Not yet run.').strip()}\n\n"
            "## Next Concrete Step\n"
            f"- {str(args.get('next_step') or '').strip()}\n\n"
            "## Relevant Links ([[note-id]])\n"
            f"{link_lines}\n"
        )
        if len(content.splitlines()) >= 60:
            return _tool_result(
                f"handoff-current.md has {len(content.splitlines())} lines (must be strictly < 60)",
                is_error=True,
            )
        dest = vault / "handoff-current.md"
        with cam_git.vault_lock(vault):
            dest.write_text(content, encoding="utf-8", newline="\n")
            cam_git.auto_commit(vault, "cam: update handoff-current", paths=[dest])
        record_memory_write()
        return _tool_result(f"updated {dest}")

    raise KeyError(name)


def handle_message(msg: dict[str, Any]) -> dict[str, Any] | None:
    """Process one JSON-RPC 2.0 request and return a response dict (or None for notifications)."""
    method = msg.get("method")
    msg_id = msg.get("id")
    params = msg.get("params") or {}

    # Notifications have no id and require no reply
    if msg_id is None:
        return None

    if method == "initialize":
        proto = str(params.get("protocolVersion") or DEFAULT_PROTOCOL)
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": proto,
                "capabilities": {"tools": {}},
                "serverInfo": SERVER_INFO,
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        tool_name = str(params.get("name") or "")
        tool_args = params.get("arguments") or {}
        if not isinstance(tool_args, dict):
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32602, "message": "tool arguments must be an object"},
            }
        try:
            res = call_tool(tool_name, tool_args)
            return {"jsonrpc": "2.0", "id": msg_id, "result": res}
        except KeyError:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32602, "message": f"unknown tool: {tool_name}"},
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": _tool_result(f"internal error: {exc}", is_error=True),
            }

    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": -32601, "message": f"method not found: {method}"},
    }


def serve(stdin: IO[str] | None = None, stdout: IO[str] | None = None) -> int:
    if stdin is None and hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    if stdout is None and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    in_stream = stdin or sys.stdin
    out_stream = stdout or sys.stdout
    for raw_line in in_stream:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        if not isinstance(msg, dict):
            continue
        reply = handle_message(msg)
        if reply is not None:
            out_stream.write(json.dumps(reply, ensure_ascii=False) + "\n")
            out_stream.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(serve())
