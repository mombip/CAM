#!/usr/bin/env python3
"""Local HTTP service for CAM Memory Navigator (Tree + Disjoint Directed Force Graph + Reader).

Zero third-party dependencies (Python 3 stdlib only).
Serves `~/.cam/` (or `--vault` / `$CAM_VAULT`) on `http://127.0.0.1:8788` by default.

Usage:
  python scripts/cam_ui.py                 # Start (or reuse) server & open browser
  python scripts/cam_ui.py --daemon        # Start detached background service (no console flash)
  python scripts/cam_ui.py --no-open       # Start foreground server without opening browser
  python scripts/cam_ui.py status          # Check running service URL & PID
  python scripts/cam_ui.py stop            # Stop running background service
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import webbrowser
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import cam_git  # noqa: E402
import cam_paths  # noqa: E402
import cam_recall  # noqa: E402
from cam_ui_html import FAVICON_SVG, render_navigator_html  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

DEFAULT_BASE_PORT = 8788
CODE_SPAN_RE = re.compile(r"```.*?```|`[^`\n]*`", re.S)
WIKILINK_RE = re.compile(r"\[\[([a-z0-9][a-z0-9_-]*)(?:[|#][^\]]*)?\]\]")
PROJECT_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
PLACEHOLDER_IDS = {"note-id", "related-note-id"}

_PARSE_CACHE_LOCK = threading.Lock()
_NOTE_PARSE_CACHE: dict[str, dict[str, tuple[int, int, dict[str, Any]]]] = {}


def _clean_link_id(raw: str) -> str:
    s = raw.strip().strip("'\"")
    if s.startswith("[[") and s.endswith("]]"):
        s = s[2:-2].strip()
    return s.split("|", 1)[0].split("#", 1)[0].strip()


def _service_file() -> Path:
    return cam_paths.state_dir() / "ui_service.json"


def read_ui_service_info() -> dict[str, Any] | None:
    sf = _service_file()
    if not sf.is_file():
        return None
    try:
        data = json.loads(sf.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def probe_ui_health(host: str, port: int, timeout: float = 0.45) -> dict[str, Any] | None:
    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        conn.request("GET", "/api/health")
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8", errors="replace")
        if resp.status == 200:
            data = json.loads(raw)
            if isinstance(data, dict) and data.get("service") == "cam-ui":
                return data
    except Exception:
        return None
    finally:
        conn.close()
    return None


def _git_summary(vault: Path) -> dict[str, Any]:
    if not (vault / ".git").exists() or not shutil_has_git():
        return {"active": False, "branch": "", "dirty": False}
    try:
        branch = cam_git._run_git(vault, ["rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip() or "main"
        dirty = bool(cam_git._run_git(vault, ["status", "--porcelain"]).stdout.strip())
        return {"active": True, "branch": branch, "dirty": dirty}
    except Exception:
        return {"active": False, "branch": "", "dirty": False}


def shutil_has_git() -> bool:
    return cam_git._git_bin() is not None


def _parse_single_note_file(path: Path) -> dict[str, Any]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    meta, body = cam_recall._parse_frontmatter(raw)
    note_id = str(meta.get("id") or path.stem).strip()
    prefix = note_id.split("-", 1)[0] if "-" in note_id else "note"
    project = str(meta.get("project") or "global").strip() or "global"
    tags = tuple(t.lower() for t in cam_recall._as_list(meta.get("tags")))
    aliases = tuple(cam_recall._as_list(meta.get("aliases")))
    sources = tuple(cam_recall._as_list(meta.get("source_files")))
    updated = str(meta.get("updated") or "")
    title, summary = cam_recall._extract_title_and_summary(body, note_id)

    fm_targets = frozenset(
        {
            _clean_link_id(x)
            for x in cam_recall._as_list(meta.get("links"))
            if _clean_link_id(x)
        }
        - PLACEHOLDER_IDS
        - {note_id}
    )

    clean_body = CODE_SPAN_RE.sub(" ", body)
    wiki_targets = frozenset(set(WIKILINK_RE.findall(clean_body)) - PLACEHOLDER_IDS - {note_id})

    return {
        "id": note_id,
        "filename": path.name,
        "title": title,
        "summary": summary,
        "prefix": prefix,
        "project": project,
        "tags": tags,
        "aliases": aliases,
        "source_files": sources,
        "updated": updated,
        "lines": len(raw.splitlines()),
        "fm_targets": fm_targets,
        "wiki_targets": wiki_targets,
    }


def _parse_note_edges(vault: Path) -> tuple[dict[str, dict[str, Any]], list[dict[str, str]]]:
    """Parse all topic notes and extract directed edges (`frontmatter`, `wikilink`, or `both`)."""
    index_text = ""
    index_path = vault / "INDEX.md"
    if index_path.is_file():
        index_text = index_path.read_text(encoding="utf-8", errors="replace")

    notes: dict[str, dict[str, Any]] = {}
    raw_edges: dict[str, tuple[frozenset[str], frozenset[str]]] = {}

    if not vault.is_dir():
        return notes, []

    vault_key = str(vault.resolve())
    md_paths = [
        p
        for p in sorted(vault.glob("*.md"))
        if p.name not in ("INDEX.md", "handoff-current.md")
    ]
    seen_names: set[str] = set()

    with _PARSE_CACHE_LOCK:
        prev_cache = dict(_NOTE_PARSE_CACHE.get(vault_key) or {})

    new_cache: dict[str, tuple[int, int, dict[str, Any]]] = {}
    for path in md_paths:
        try:
            st = path.stat()
        except OSError:
            continue
        fname = path.name
        seen_names.add(fname)
        cached = prev_cache.get(fname)
        if cached is not None and cached[0] == st.st_mtime_ns and cached[1] == st.st_size:
            entry = cached[2]
        else:
            try:
                entry = _parse_single_note_file(path)
            except OSError:
                continue
        new_cache[fname] = (st.st_mtime_ns, st.st_size, entry)

        note_id = entry["id"]
        raw_edges[note_id] = (entry["fm_targets"], entry["wiki_targets"])
        notes[note_id] = {
            "id": note_id,
            "filename": entry["filename"],
            "title": entry["title"],
            "summary": entry["summary"],
            "prefix": entry["prefix"],
            "project": entry["project"],
            "tags": list(entry["tags"]),
            "aliases": list(entry["aliases"]),
            "source_files": list(entry["source_files"]),
            "updated": entry["updated"],
            "lines": entry["lines"],
            "max_lines": 80,
            "indexed": f"[[{note_id}]]" in index_text,
            "in_degree": 0,
            "out_degree": 0,
        }

    with _PARSE_CACHE_LOCK:
        _NOTE_PARSE_CACHE[vault_key] = {
            k: v for k, v in new_cache.items() if k in seen_names
        }

    links: list[dict[str, str]] = []
    for src_id, (fm_set, wiki_set) in raw_edges.items():
        combined = sorted(fm_set | wiki_set)
        for dst_id in combined:
            if dst_id not in notes:
                continue
            in_fm = dst_id in fm_set
            in_wiki = dst_id in wiki_set
            kind = "both" if (in_fm and in_wiki) else ("frontmatter" if in_fm else "wikilink")
            links.append({"source": src_id, "target": dst_id, "kind": kind})
            notes[src_id]["out_degree"] += 1
            notes[dst_id]["in_degree"] += 1

    return notes, links


def build_vault_payload(vault: Path) -> dict[str, Any]:
    """Assemble full Tree + Disjoint Directed Graph metadata payload for `/api/vault`."""
    notes_map, links = _parse_note_edges(vault)
    nodes = list(notes_map.values())

    special: list[dict[str, Any]] = []
    for fname, max_l, desc in (
        ("handoff-current.md", 60, "Rolling session handoff state"),
        ("INDEX.md", 100, "Master compact table of contents"),
    ):
        fpath = vault / fname
        if fpath.is_file():
            txt = fpath.read_text(encoding="utf-8", errors="replace")
            _, summary = cam_recall._extract_title_and_summary(txt, fname)
            special.append(
                {
                    "id": fname,
                    "filename": fname,
                    "summary": summary or desc,
                    "lines": len(txt.splitlines()),
                    "max_lines": max_l,
                }
            )

    proj_counter = Counter(n["project"] for n in nodes)
    projects = [
        {"name": name, "count": count}
        for name, count in sorted(proj_counter.items(), key=lambda kv: (-kv[1], kv[0]))
    ]

    tag_counter: Counter[str] = Counter()
    for n in nodes:
        for t in n["tags"]:
            tag_counter[t] += 1
    tags = [
        {"name": name, "count": count}
        for name, count in sorted(tag_counter.items(), key=lambda kv: (-kv[1], kv[0]))
    ]

    return {
        "ok": True,
        "vault_path": str(vault),
        "git": _git_summary(vault),
        "special": special,
        "nodes": nodes,
        "links": links,
        "projects": projects,
        "tags": tags,
    }


def _resolve_safe_note(vault: Path, raw_id: str) -> tuple[Path | None, int]:
    cleaned = raw_id.strip()
    if cleaned.startswith("[[") and cleaned.endswith("]]"):
        cleaned = cleaned[2:-2].strip()
    cleaned = cleaned.split("|", 1)[0].split("#", 1)[0].strip()
    if not cleaned:
        return None, 80
    if cleaned in ("INDEX", "INDEX.md"):
        fname, max_l = "INDEX.md", 100
    elif cleaned in ("handoff-current", "handoff-current.md"):
        fname, max_l = "handoff-current.md", 60
    else:
        stem = cleaned[:-3] if cleaned.endswith(".md") else cleaned
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", stem):
            return None, 80
        fname, max_l = f"{stem}.md", 80
    cand = (vault / fname).resolve()
    if cand.parent != vault.resolve():
        return None, max_l
    return cand, max_l


def build_note_payload(vault: Path, raw_id: str) -> dict[str, Any]:
    """Read one note with parsed properties, outgoing links, and incoming backlinks."""
    path, max_lines = _resolve_safe_note(vault, raw_id)
    if path is None or not path.is_file():
        return {"ok": False, "error": f"Note '{raw_id}' not found in {vault}"}

    raw = path.read_text(encoding="utf-8", errors="replace")
    is_special = path.name in ("INDEX.md", "handoff-current.md")
    notes_map, links = _parse_note_edges(vault)

    if is_special:
        clean_body = CODE_SPAN_RE.sub(" ", raw)
        refs = sorted(set(WIKILINK_RE.findall(clean_body)) - PLACEHOLDER_IDS)
        outgoing = [
            {
                "id": r,
                "prefix": notes_map[r]["prefix"] if r in notes_map else r.split("-", 1)[0],
                "summary": notes_map[r]["summary"] if r in notes_map else "",
                "kind": "wikilink",
                "exists": r in notes_map,
            }
            for r in refs
        ]
        return {
            "ok": True,
            "id": path.name,
            "filename": path.name,
            "prefix": "core",
            "project": "vault",
            "tags": [],
            "aliases": [],
            "source_files": [],
            "updated": "",
            "lines": len(raw.splitlines()),
            "max_lines": max_lines,
            "raw": raw,
            "body": raw,
            "outgoing": outgoing,
            "backlinks": [],
        }

    meta, body = cam_recall._parse_frontmatter(raw)
    note_id = str(meta.get("id") or path.stem).strip()
    info = notes_map.get(note_id) or {}

    # Include both resolved and unresolved outgoing targets so missing links are visible in UI
    fm_targets = {
        _clean_link_id(x)
        for x in cam_recall._as_list(meta.get("links"))
        if _clean_link_id(x)
    } - PLACEHOLDER_IDS - {note_id}
    wiki_targets = set(WIKILINK_RE.findall(CODE_SPAN_RE.sub(" ", body))) - PLACEHOLDER_IDS - {note_id}

    outgoing = []
    for dst in sorted(fm_targets | wiki_targets):
        in_fm, in_wiki = dst in fm_targets, dst in wiki_targets
        kind = "both" if (in_fm and in_wiki) else ("frontmatter" if in_fm else "wikilink")
        target_meta = notes_map.get(dst)
        outgoing.append(
            {
                "id": dst,
                "prefix": target_meta["prefix"] if target_meta else dst.split("-", 1)[0],
                "summary": target_meta["summary"] if target_meta else "",
                "kind": kind,
                "exists": target_meta is not None,
            }
        )

    backlinks = []
    for edge in links:
        if edge["target"] == note_id and edge["source"] in notes_map:
            src_meta = notes_map[edge["source"]]
            backlinks.append(
                {
                    "id": src_meta["id"],
                    "prefix": src_meta["prefix"],
                    "summary": src_meta["summary"],
                    "kind": edge["kind"],
                }
            )

    return {
        "ok": True,
        "id": note_id,
        "filename": path.name,
        "prefix": info.get("prefix") or note_id.split("-", 1)[0],
        "project": info.get("project") or str(meta.get("project") or "global"),
        "tags": info.get("tags") or cam_recall._as_list(meta.get("tags")),
        "aliases": info.get("aliases") or cam_recall._as_list(meta.get("aliases")),
        "source_files": info.get("source_files") or cam_recall._as_list(meta.get("source_files")),
        "updated": info.get("updated") or str(meta.get("updated") or ""),
        "lines": len(raw.splitlines()),
        "max_lines": max_lines,
        "raw": raw,
        "body": body.strip(),
        "outgoing": outgoing,
        "backlinks": backlinks,
    }


def _write_text_atomic(path: Path, content: str) -> None:
    fd, tmp_str = tempfile.mkstemp(dir=path.parent, prefix=f".{path.stem}.", suffix=".tmp")
    tmp_path = Path(tmp_str)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(content.encode("utf-8"))
        os.replace(tmp_path, path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def move_note_project(
    vault: Path,
    raw_id: str,
    raw_project: str,
) -> tuple[dict[str, Any], int]:
    """Move an atomic note in `vault` to `raw_project`, updating frontmatter, INDEX.md, and Git."""
    new_project = str(raw_project or "").strip()
    if (
        not new_project
        or not PROJECT_NAME_RE.fullmatch(new_project)
        or new_project.lower() == "vault"
    ):
        return (
            {
                "ok": False,
                "error": (
                    "Invalid project name (use 1-64 letters, digits, '-', '_', or '.'; "
                    "e.g. 'global' or a repo name)."
                ),
            },
            400,
        )

    path, max_lines = _resolve_safe_note(vault, raw_id)
    if path is None or not path.is_file():
        return {"ok": False, "error": f"Note '{raw_id}' not found in {vault}"}, 404
    if path.name in ("INDEX.md", "handoff-current.md"):
        return (
            {
                "ok": False,
                "error": f"Core vault file '{path.name}' cannot be assigned to a project.",
            },
            400,
        )

    with cam_git.vault_lock(vault):
        raw = path.read_text(encoding="utf-8", errors="replace")
        lines = raw.splitlines()
        end_idx = None
        if lines and lines[0].strip() == "---":
            for idx in range(1, len(lines)):
                if lines[idx].strip() == "---":
                    end_idx = idx
                    break
        if end_idx is None:
            return (
                {"ok": False, "error": f"Note '{path.name}' is missing valid YAML frontmatter."},
                400,
            )

        meta, _ = cam_recall._parse_frontmatter(raw)
        note_id = str(meta.get("id") or path.stem).strip()
        old_project = str(meta.get("project") or "global").strip() or "global"
        tags = [t.strip() for t in cam_recall._as_list(meta.get("tags")) if t.strip()]

        changed = old_project != new_project
        if changed:
            proj_idx = None
            id_idx = None
            for idx in range(1, end_idx):
                key = lines[idx].split(":", 1)[0].strip() if ":" in lines[idx] else ""
                if key == "id" and id_idx is None:
                    id_idx = idx
                elif key == "project" and proj_idx is None:
                    proj_idx = idx

            new_lines = list(lines)
            if proj_idx is not None:
                new_lines[proj_idx] = f"project: {new_project}"
            else:
                insert_at = (id_idx + 1) if id_idx is not None else 1
                new_lines.insert(insert_at, f"project: {new_project}")
                if len(new_lines) >= max_lines:
                    return (
                        {
                            "ok": False,
                            "error": (
                                f"Cannot add 'project:' line: '{path.name}' would reach "
                                f"{len(new_lines)} lines (limit < {max_lines})."
                            ),
                        },
                        400,
                    )

            _write_text_atomic(path, "\n".join(new_lines) + "\n")

            index_path = vault / "INDEX.md"
            commit_paths = [path]
            if index_path.is_file():
                idx_raw = index_path.read_text(encoding="utf-8", errors="replace")
                bullet_re = re.compile(
                    rf"^(- \[\[{re.escape(note_id)}\]\] — (.*?))(?: \[([^\[\]]*)\])?[ \t]*$",
                    re.MULTILINE,
                )
                m = bullet_re.search(idx_raw)
                if m:
                    display_tags = list(tags)
                    if new_project != "global" and new_project not in display_tags:
                        display_tags.append(new_project)
                    tag_suffix = f" [{', '.join(display_tags)}]" if display_tags else ""
                    new_bullet = f"{m.group(1)}{tag_suffix}"
                    updated_idx = idx_raw[: m.start()] + new_bullet + idx_raw[m.end() :]
                    if updated_idx != idx_raw:
                        _write_text_atomic(index_path, updated_idx)
                        commit_paths.append(index_path)

            vault_key = str(vault.resolve())
            with _PARSE_CACHE_LOCK:
                vcache = _NOTE_PARSE_CACHE.get(vault_key)
                if vcache is not None:
                    vcache.pop(path.name, None)

            cam_git.auto_commit(
                vault,
                f"cam: move {note_id} to project {new_project}",
                paths=commit_paths,
            )

    return (
        {
            "ok": True,
            "changed": changed,
            "id": note_id,
            "old_project": old_project,
            "project": new_project,
            "note": build_note_payload(vault, note_id),
            "vault": build_vault_payload(vault),
        },
        200,
    )


def make_handler(vault: Path):
    class CamUiHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _send(self, body: bytes, content_type: str, status: int = 200) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, payload: dict[str, Any], status: int = 200) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self._send(raw, "application/json; charset=utf-8", status=status)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            route = parsed.path
            qs = urllib.parse.parse_qs(parsed.query)

            if route == "/":
                self._send(render_navigator_html().encode("utf-8"), "text/html; charset=utf-8")
                return
            if route == "/favicon.svg":
                self._send(FAVICON_SVG.encode("utf-8"), "image/svg+xml; charset=utf-8")
                return
            if route == "/api/health":
                self._send_json(
                    {"ok": True, "service": "cam-ui", "pid": os.getpid(), "vault": str(vault)}
                )
                return
            if route == "/api/vault":
                self._send_json(build_vault_payload(vault))
                return
            if route == "/api/note":
                note_id = (qs.get("id") or [""])[0]
                payload = build_note_payload(vault, note_id)
                self._send_json(payload, status=200 if payload.get("ok") else 404)
                return
            if route == "/api/search":
                query = (qs.get("q") or [""])[0]
                prefix = (qs.get("prefix") or [""])[0] or None
                project = (qs.get("project") or [""])[0] or None
                hits = cam_recall.recall(
                    cam_dir=vault,
                    query=query,
                    prefix=prefix,
                    project=project,
                    limit=20,
                    use_qmd=False,
                )
                self._send_json(
                    {
                        "ok": True,
                        "hits": [
                            {"id": doc.note_id, "summary": doc.summary, "why": why}
                            for doc, why in hits
                        ],
                    }
                )
                return

            self._send_json({"ok": False, "error": f"Not found: {route}"}, status=404)

        def _is_allowed_local_origin(self) -> bool:
            origin = (self.headers.get("Origin") or "").strip()
            if not origin:
                return True
            try:
                parsed_origin = urllib.parse.urlparse(origin)
            except ValueError:
                return False
            return parsed_origin.hostname in ("127.0.0.1", "localhost", "::1")

        def do_POST(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            route = parsed.path

            if not self._is_allowed_local_origin():
                self._send_json(
                    {"ok": False, "error": "Forbidden cross-origin request"}, status=403
                )
                return

            if route == "/api/note/project":
                try:
                    raw_len = int(self.headers.get("Content-Length") or "0")
                except ValueError:
                    raw_len = -1
                if raw_len < 0 or raw_len > 16384:
                    self._send_json(
                        {"ok": False, "error": "Invalid request payload size"}, status=400
                    )
                    return
                body_bytes = self.rfile.read(raw_len) if raw_len > 0 else b"{}"
                try:
                    body_json = json.loads(body_bytes.decode("utf-8"))
                except (UnicodeDecodeError, ValueError):
                    self._send_json({"ok": False, "error": "Invalid JSON body"}, status=400)
                    return
                if not isinstance(body_json, dict):
                    self._send_json(
                        {"ok": False, "error": "JSON body must be an object"}, status=400
                    )
                    return
                note_id = str(body_json.get("id") or "")
                target_project = str(body_json.get("project") or "")
                payload, status = move_note_project(vault, note_id, target_project)
                self._send_json(payload, status=status)
                return

            self._send_json({"ok": False, "error": f"Not found: {route}"}, status=404)

    return CamUiHandler


def _bind_server(host: str, preferred_port: int, handler_cls) -> tuple[ThreadingHTTPServer, int]:
    candidates = list(range(preferred_port, preferred_port + 30)) + [0] if preferred_port > 0 else [0]
    last_err: OSError | None = None
    for port in candidates:
        try:
            httpd = ThreadingHTTPServer((host, port), handler_cls)
            httpd.daemon_threads = True
            return httpd, int(httpd.server_address[1])
        except OSError as exc:
            last_err = exc
    raise RuntimeError(f"Could not bind local port starting at {preferred_port}: {last_err}")


def serve_foreground(vault: Path, host: str, port: int, open_browser: bool) -> int:
    httpd, actual_port = _bind_server(host, port, make_handler(vault))
    url = f"http://{host}:{actual_port}"
    sf = _service_file()
    sf.parent.mkdir(parents=True, exist_ok=True)
    sf.write_text(
        json.dumps(
            {
                "pid": os.getpid(),
                "host": host,
                "port": actual_port,
                "url": url,
                "vault": str(vault),
                "started_at": time.time(),
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"[cam:ui] Memory Navigator listening at {url} (vault: {vault})")
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
        try:
            info = read_ui_service_info()
            if info and info.get("pid") == os.getpid() and sf.exists():
                sf.unlink()
        except OSError:
            pass
    return 0


def start_daemon(vault: Path, host: str, port: int, open_browser: bool) -> int:
    existing = read_ui_service_info()
    if existing and existing.get("port"):
        health = probe_ui_health(str(existing.get("host") or host), int(existing["port"]))
        if health and Path(str(health.get("vault") or "")).resolve() == vault.resolve():
            url = str(existing["url"])
            print(f"[cam:ui] Memory Navigator already running at {url} (pid {health.get('pid')})")
            if open_browser:
                try:
                    webbrowser.open(url)
                except Exception:
                    pass
            return 0

    log_path = cam_paths.state_dir() / "ui_daemon.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable,
        str(Path(__file__).resolve()),
        "serve",
        "--vault",
        str(vault),
        "--host",
        host,
        "--port",
        str(port),
        "--no-open",
    ]
    kwargs: dict[str, Any] = {"stdin": subprocess.DEVNULL}
    if os.name == "nt":
        kwargs["creationflags"] = (
            getattr(subprocess, "CREATE_NO_WINDOW", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        )
    else:
        kwargs["start_new_session"] = True

    with log_path.open("a", encoding="utf-8") as lf:
        proc = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT, **kwargs)
        proc.returncode = 0

    deadline = time.time() + 4.5
    while time.time() < deadline:
        info = read_ui_service_info()
        if info and info.get("port") and probe_ui_health(host, int(info["port"])):
            url = str(info["url"])
            print(f"[cam:ui] started background Memory Navigator at {url} (pid {info.get('pid')})")
            if open_browser:
                try:
                    webbrowser.open(url)
                except Exception:
                    pass
            return 0
        time.sleep(0.06)

    print(f"[cam:ui] daemon failed to become healthy; check {log_path}", file=sys.stderr)
    return 1


def cmd_status() -> int:
    info = read_ui_service_info()
    if not info or not info.get("port"):
        print("[cam:ui] Memory Navigator is OFFLINE (start with: python scripts/cam_ui.py --daemon)")
        return 1
    health = probe_ui_health(str(info.get("host") or "127.0.0.1"), int(info["port"]))
    if not health:
        print("[cam:ui] Memory Navigator is OFFLINE (stale state file)")
        return 1
    print(f"[cam:ui] ONLINE at {info['url']} (pid {health.get('pid')}, vault: {health.get('vault')})")
    return 0


def cmd_stop() -> int:
    info = read_ui_service_info()
    if not info or not info.get("pid"):
        print("[cam:ui] not running")
        return 0
    try:
        pid = int(info["pid"])
    except (TypeError, ValueError):
        pid = -1
    host = str(info.get("host") or "127.0.0.1")
    port = info.get("port")
    health = probe_ui_health(host, int(port), timeout=0.8) if port else None
    sf = _service_file()

    if not health:
        try:
            if sf.exists():
                sf.unlink()
        except OSError:
            pass
        print(f"[cam:ui] not running (removed stale state for pid {pid})")
        return 0

    try:
        health_pid = int(health.get("pid"))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        health_pid = -1

    if pid <= 0 or health_pid != pid:
        try:
            if sf.exists():
                sf.unlink()
        except OSError:
            pass
        print(
            f"[cam:ui] refused to stop pid {pid}: live service reports pid {health_pid} "
            "(removed stale state)"
        )
        return 0

    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        pass
    try:
        if sf.exists():
            sf.unlink()
    except OSError:
        pass
    print(f"[cam:ui] stopped pid {pid}")
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description="Launch or manage the local CAM Memory Navigator (Tree + Disjoint Force Graph)."
    )
    ap.add_argument(
        "action",
        nargs="?",
        default="serve",
        choices=("serve", "status", "stop"),
        help="Action: serve (default), status, or stop.",
    )
    ap.add_argument("--vault", default=None, help="CAM vault path (default: $CAM_VAULT or ~/.cam).")
    ap.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1).")
    ap.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("CAM_UI_PORT") or DEFAULT_BASE_PORT),
        help=f"Preferred port (default: {DEFAULT_BASE_PORT}).",
    )
    ap.add_argument(
        "--daemon",
        action="store_true",
        help="Run as a detached background service (no console window flash on Windows).",
    )
    ap.add_argument(
        "--no-open",
        action="store_true",
        help="Do not automatically open the web browser.",
    )
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.action == "status":
        return cmd_status()
    if args.action == "stop":
        return cmd_stop()

    vault = cam_paths.resolve_vault_arg(args.vault)
    open_browser = not args.no_open
    if args.daemon:
        return start_daemon(vault, host=args.host, port=args.port, open_browser=open_browser)
    return serve_foreground(vault, host=args.host, port=args.port, open_browser=open_browser)


if __name__ == "__main__":
    raise SystemExit(main())
