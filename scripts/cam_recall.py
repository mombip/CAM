#!/usr/bin/env python3
"""Zero-dependency BM25F + 1-hop wikilink + optional QMD hybrid recall for `~/.cam/`.

Reads the shared cross-project vault (`~/.cam/` by default, or `$CAM_VAULT` / `--vault`).
Ranks notes across ALL projects so every project benefits from global standards
and prior work, while giving a gentle boost to notes tagged with the current project.
When `@tobilu/qmd` is listening on `http://localhost:8181/mcp`, automatically
blends QMD semantic vector hits into the results (zero error when QMD is offline).

Returns at most 6 compact lines by default:
    <note-id> | <prefix> | <project> | <1-line summary> | why: <matched terms / qmd / link>
"""

from __future__ import annotations

import argparse
import http.client
import json
import math
import os
import re
import socket
import sys
import time
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import cam_paths  # noqa: E402

STOPWORDS = frozenset(
    "a an the and or but if then than so of to in on at by for from with without "
    "into onto over under about as is are was were be been being do does did done "
    "have has had can could may might must shall should will would it its this that "
    "these those there here what which who whom whose why how when where not no yes "
    "i we you he she they me us them my our your their any some all each every one "
    "get got make made use used using via vs also just only very more most much many".split()
)

CODE_SPAN_RE = re.compile(r"```.*?```|`[^`\n]*`", re.S)
WIKILINK_RE = re.compile(r"\[\[([a-z0-9][a-z0-9_-]*)(?:[|#][^\]]*)?\]\]")
NOTE_ID_RE = re.compile(r"\b((?:arch|dec|con|bug|dom)-[a-z0-9]+(?:-[a-z0-9]+)*)\b")
VALID_PREFIXES = ("arch", "dec", "con", "bug", "dom")

W_STRONG = 3.0  # id, tags, source_files, project
W_TITLE = 2.0  # H1 / summary line
W_BODY = 1.0
K1 = 1.2
B = 0.75
DISTINCT_BONUS = 1.0
PROJECT_BOOST = 0.75
SUMMARY_CHARS = 110
QMD_CONNECT_TIMEOUT = 0.15
DEFAULT_QMD_OFFLINE_TTL = 60.0


@dataclass
class NoteDoc:
    note_id: str
    path: Path
    prefix: str
    project: str
    tags: list[str]
    links: set[str]
    source_files: list[str]
    updated: str
    title: str
    summary: str
    strong_text: str
    body_text: str
    score: float = 0.0
    matched_terms: list[str] = field(default_factory=list)


def _parse_frontmatter(text: str) -> tuple[dict[str, object], str]:
    """Parse flat YAML frontmatter supporting both inline `[a, b]` and `- item` lists."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        return {}, text

    meta: dict[str, object] = {}
    i = 1
    while i < end_idx:
        line = lines[i]
        i += 1
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or ":" not in stripped:
            continue
        key, raw = stripped.split(":", 1)
        key = key.strip()
        raw = raw.strip()
        if raw.startswith("[") and raw.endswith("]"):
            inner = raw[1:-1].strip()
            meta[key] = (
                [x.strip().strip("'\"") for x in inner.split(",") if x.strip()] if inner else []
            )
        elif raw:
            meta[key] = raw.strip("'\"")
        else:
            items: list[str] = []
            while i < end_idx and (lines[i].startswith((" ", "\t")) or lines[i].lstrip().startswith("-")):
                sub = lines[i].strip()
                if sub.startswith("- "):
                    items.append(sub[2:].strip().strip("'\""))
                i += 1
            meta[key] = items

    body = "\n".join(lines[end_idx + 1 :])
    return meta, body


def _as_list(val: object) -> list[str]:
    if isinstance(val, list):
        return [str(x).strip() for x in val if str(x).strip()]
    if isinstance(val, str) and val.strip():
        return [val.strip()]
    return []


def _extract_title_and_summary(body: str, fallback_id: str) -> tuple[str, str]:
    title = fallback_id
    summary = ""
    for line in body.splitlines():
        s = line.strip()
        if not s or s.startswith("<!--"):
            continue
        if s.startswith("# ") and title == fallback_id:
            title = s[2:].strip()
            continue
        if s.startswith("#"):
            continue
        clean = s.lstrip("-* ").strip()
        if clean:
            summary = clean
            break
    chosen = summary or title
    chosen = re.sub(r"\s+", " ", chosen).replace("|", "/")
    if len(chosen) > SUMMARY_CHARS:
        chosen = chosen[: SUMMARY_CHARS - 3] + "..."
    return title, chosen


def _clean_link_id(raw: str) -> str:
    s = raw.strip().strip("'\"")
    if s.startswith("[[") and s.endswith("]]"):
        s = s[2:-2].strip()
    return s.split("|", 1)[0].split("#", 1)[0].strip()


def load_notes(cam_dir: Path) -> list[NoteDoc]:
    if not cam_dir.is_dir():
        return []
    docs: list[NoteDoc] = []
    for path in sorted(cam_dir.glob("*.md")):
        if path.name in ("INDEX.md", "handoff-current.md"):
            continue
        text = path.read_text(encoding="utf-8")
        meta, body = _parse_frontmatter(text)
        note_id = str(meta.get("id") or path.stem)
        prefix = note_id.split("-", 1)[0] if "-" in note_id else "note"
        project = str(meta.get("project") or "global").strip() or "global"
        tags = _as_list(meta.get("tags"))
        sources = _as_list(meta.get("source_files"))
        fm_links = {_clean_link_id(x) for x in _as_list(meta.get("links")) if _clean_link_id(x)}
        stripped_body = CODE_SPAN_RE.sub(" ", body)
        inline_links = set(WIKILINK_RE.findall(stripped_body))
        links = (fm_links | inline_links) - {note_id, "note-id", "related-note-id"}
        updated = str(meta.get("updated") or "")
        title, summary = _extract_title_and_summary(body, note_id)
        strong_text = " ".join([note_id, project, *tags, *sources]).lower()
        docs.append(
            NoteDoc(
                note_id=note_id,
                path=path,
                prefix=prefix,
                project=project,
                tags=[t.lower() for t in tags],
                links=links,
                source_files=sources,
                updated=updated,
                title=title,
                summary=summary,
                strong_text=strong_text,
                body_text=body.lower(),
            )
        )
    return docs


def extract_terms(query: str) -> list[str]:
    terms: list[str] = []
    seen: set[str] = set()
    for quoted, word in re.findall(r'"([^"]+)"|(\S+)', query):
        raw = quoted or word.strip(".,;:!?()[]{}'\"`")
        low = raw.lower()
        if len(low) >= 2 and low not in STOPWORDS and low not in seen:
            seen.add(low)
            terms.append(raw)
    return terms


def _term_pattern(term: str) -> re.Pattern[str]:
    low = term.strip().lower()
    if re.fullmatch(r"[a-z]+", low) and len(low) >= 5:
        stem = re.sub(r"(ing|ed|es|s)$", "", low)
        core = re.escape(stem) + r"[a-z]{0,4}"
    else:
        parts = re.split(r"[\s_-]+", low)
        core = r"[\s_-]+".join(map(re.escape, parts))
    return re.compile(rf"(?<![a-z0-9]){core}(?![a-z0-9])")


def _parse_mcp_http_body(raw: str) -> dict[str, Any] | None:
    """Parse either plain JSON or Streamable HTTP SSE (`data: {...}`) response."""
    text = raw.strip()
    if not text:
        return None
    if text.startswith("{"):
        try:
            obj = json.loads(text)
            return obj if isinstance(obj, dict) else None
        except ValueError:
            return None
    # SSE fallback: grab the last JSON data frame
    last: dict[str, Any] | None = None
    for line in text.splitlines():
        if line.startswith("data:"):
            payload = line[5:].strip()
            if payload.startswith("{"):
                try:
                    parsed = json.loads(payload)
                    if isinstance(parsed, dict):
                        last = parsed
                except ValueError:
                    continue
    return last


def _qmd_offline_ttl() -> float:
    raw = os.environ.get("CAM_QMD_OFFLINE_TTL")
    if raw is None or not raw.strip():
        return DEFAULT_QMD_OFFLINE_TTL
    try:
        return max(0.0, float(raw.strip()))
    except ValueError:
        return DEFAULT_QMD_OFFLINE_TTL


def _qmd_offline_cache_path() -> Path:
    return cam_paths.state_dir() / "qmd_offline.json"


def _is_qmd_cached_offline(url: str) -> bool:
    if _qmd_offline_ttl() <= 0.0:
        return False
    cpath = _qmd_offline_cache_path()
    try:
        data = json.loads(cpath.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return False
        down_until = float(data.get(url) or 0.0)
        return down_until > time.time()
    except (OSError, ValueError, TypeError):
        return False


def _mark_qmd_offline(url: str) -> None:
    ttl = _qmd_offline_ttl()
    if ttl <= 0.0:
        return
    cpath = _qmd_offline_cache_path()
    now = time.time()
    data: dict[str, float] = {}
    try:
        raw = json.loads(cpath.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            for k, v in raw.items():
                try:
                    ts = float(v)
                except (TypeError, ValueError):
                    continue
                if ts > now:
                    data[str(k)] = ts
    except (OSError, ValueError):
        data = {}
    data[url] = now + ttl
    try:
        cpath.parent.mkdir(parents=True, exist_ok=True)
        cpath.write_text(json.dumps(data) + "\n", encoding="utf-8")
    except OSError:
        pass


def clear_qmd_offline_cache(url: str | None = None) -> None:
    """Clear cached offline status for one QMD URL (or all URLs when `url is None`)."""
    cpath = _qmd_offline_cache_path()
    try:
        if not cpath.is_file():
            return
        if url is None:
            cpath.unlink()
            return
        raw = json.loads(cpath.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and url in raw:
            raw.pop(url, None)
            if raw:
                cpath.write_text(json.dumps(raw) + "\n", encoding="utf-8")
            else:
                cpath.unlink()
    except (OSError, ValueError):
        pass


def query_qmd_http(
    query: str,
    qmd_endpoint: str | None = None,
    collection: str | None = None,
    limit: int = 6,
    timeout: float = 1.5,
) -> list[str]:
    """Best-effort query to a running `@tobilu/qmd` Streamable HTTP MCP server.

    Returns ordered CAM note IDs found by QMD vector search, or `[]` when QMD
    is offline, unreachable, or returns no matches (never raises).
    """
    if not query.strip():
        return []
    url = cam_paths.qmd_url(qmd_endpoint)
    if _is_qmd_cached_offline(url):
        return []
    coll = cam_paths.qmd_collection(collection)

    parsed = urllib.parse.urlparse(url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    path = parsed.path or "/mcp"
    if parsed.query:
        path = f"{path}?{parsed.query}"

    # Fast TCP pre-check (150ms cap) + 60s negative cache when QMD is offline
    try:
        with socket.create_connection((host, port), timeout=min(timeout, QMD_CONNECT_TIMEOUT)):
            pass
    except OSError:
        _mark_qmd_offline(url)
        return []

    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }

    def _post(
        body: dict[str, Any], session_id: str | None = None
    ) -> tuple[dict[str, Any] | None, str | None]:
        req_headers = dict(headers)
        if session_id:
            req_headers["Mcp-Session-Id"] = session_id
        conn: http.client.HTTPConnection
        if parsed.scheme == "https":
            conn = http.client.HTTPSConnection(host, port, timeout=timeout)
        else:
            conn = http.client.HTTPConnection(host, port, timeout=timeout)
        try:
            conn.request("POST", path, body=json.dumps(body).encode("utf-8"), headers=req_headers)
            resp = conn.getresponse()
            sid = resp.getheader("Mcp-Session-Id") or session_id
            raw = resp.read().decode("utf-8", errors="ignore")
            return _parse_mcp_http_body(raw), sid
        finally:
            conn.close()

    try:
        _, sid = _post(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "cam-recall", "version": "1.2.0"},
                },
            }
        )
        res, _ = _post(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "qmd_vector_search",
                    "arguments": {"query": query, "collection": coll, "limit": limit},
                },
            },
            session_id=sid,
        )
    except (OSError, http.client.HTTPException, ValueError):
        _mark_qmd_offline(url)
        return []

    if not res:
        return []
    result_text = json.dumps(res.get("result") or "")
    seen: set[str] = set()
    ordered_ids: list[str] = []
    for match in NOTE_ID_RE.findall(result_text):
        if match not in seen:
            seen.add(match)
            ordered_ids.append(match)
    return ordered_ids


def recall(
    cam_dir: Path,
    query: str = "",
    terms: list[str] | None = None,
    tags: list[str] | None = None,
    prefix: str | None = None,
    project: str | None = None,
    limit: int | None = 6,
    use_qmd: bool = True,
    qmd_endpoint: str | None = None,
) -> list[tuple[NoteDoc, str]]:
    """Hybrid recall: merges local BM25F + project boost + optional QMD vector hits + 1-hop links."""
    all_docs = load_notes(cam_dir)
    if not all_docs:
        return []

    by_id = {d.note_id: d for d in all_docs}
    filter_tags = {t.strip().lower() for t in (tags or []) if t.strip()}
    active_project = (project or "").strip().lower()
    candidates = [
        d
        for d in all_docs
        if (not prefix or d.prefix == prefix)
        and (not filter_tags or filter_tags.issubset(set(d.tags)))
    ]
    candidate_ids = {d.note_id for d in candidates}

    search_terms = list(terms or [])
    if query:
        for t in extract_terms(query):
            if t.lower() not in {x.lower() for x in search_terms}:
                search_terms.append(t)

    # Pure tag/prefix filter when no text terms are provided
    if not search_terms and not query.strip():
        if not filter_tags and not prefix:
            return []
        ordered = sorted(
            candidates,
            key=lambda d: (
                1 if active_project and d.project.lower() == active_project else 0,
                d.updated,
                d.note_id,
            ),
            reverse=True,
        )
        sliced = ordered if limit is None else ordered[:limit]
        why = ", ".join(sorted(filter_tags)) or f"prefix:{prefix}"
        return [(d, why) for d in sliced]

    patterns = [(t, _term_pattern(t)) for t in search_terms]
    n_docs = max(len(candidates), 1)
    avg_len = sum(max(len(d.body_text.split()), 1) for d in candidates) / n_docs

    dfs: list[int] = []
    for _, pat in patterns:
        df = sum(
            1
            for d in candidates
            if pat.search(d.strong_text) or pat.search(d.title.lower()) or pat.search(d.body_text)
        )
        dfs.append(df)

    scored_map: dict[str, tuple[NoteDoc, float, list[str]]] = {}
    for d in candidates:
        doc_len = max(len(d.body_text.split()), 1)
        norm = 1.0 - B + B * (doc_len / avg_len)
        total = 0.0
        matched: list[str] = []
        title_low = d.title.lower()

        for (term, pat), df in zip(patterns, dfs):
            if df == 0:
                continue
            c_strong = len(pat.findall(d.strong_text))
            c_title = len(pat.findall(title_low))
            c_body = len(pat.findall(d.body_text))
            tf = W_STRONG * c_strong + W_TITLE * c_title + W_BODY * (c_body / norm)
            if tf <= 0:
                continue
            idf = math.log((n_docs - df + 0.5) / (df + 0.5) + 1.0) + 0.25
            total += idf * ((tf * (K1 + 1.0)) / (tf + K1))
            matched.append(term)

        if matched:
            bonus = PROJECT_BOOST if active_project and d.project.lower() == active_project else 0.0
            score_val = total + DISTINCT_BONUS * len(matched) + bonus
            d.score = score_val
            d.matched_terms = matched
            scored_map[d.note_id] = (d, score_val, matched)

    # Seamless QMD hybrid fusion (when QMD HTTP server is online)
    if use_qmd and query.strip():
        qmd_ids = query_qmd_http(
            query=query,
            qmd_endpoint=qmd_endpoint,
            limit=limit or 6,
        )
        for rank, nid in enumerate(qmd_ids):
            if nid not in candidate_ids:
                continue
            doc = by_id[nid]
            rrf_boost = 3.0 / (rank + 2.0)
            if nid in scored_map:
                existing_doc, existing_score, reasons = scored_map[nid]
                scored_map[nid] = (existing_doc, existing_score + rrf_boost, [*reasons, "qmd-vector"])
            else:
                bonus = PROJECT_BOOST if active_project and doc.project.lower() == active_project else 0.0
                doc.score = rrf_boost + bonus
                scored_map[nid] = (doc, doc.score, ["qmd-vector"])

    ranked = sorted(
        scored_map.values(),
        key=lambda item: (item[1], item[0].updated, item[0].note_id),
        reverse=True,
    )
    primary = ranked if limit is None else ranked[:limit]
    results: list[tuple[NoteDoc, str]] = [
        (doc, ", ".join(reasons[:4])) for doc, _, reasons in primary
    ]
    picked_ids = {d.note_id for d, _ in results}

    # 1-hop wikilink expansion (outbound & inbound backlinks) across the shared vault
    if limit is not None and len(results) < limit and primary:
        inbound: dict[str, list[str]] = {}
        for d in all_docs:
            for target_id in d.links:
                inbound.setdefault(target_id, []).append(d.note_id)

        for hit, _, _ in primary:
            if len(results) >= limit:
                break
            for neighbor_id in sorted(hit.links):
                if len(results) >= limit:
                    break
                if neighbor_id in by_id and neighbor_id not in picked_ids:
                    picked_ids.add(neighbor_id)
                    results.append((by_id[neighbor_id], f"linked from [[{hit.note_id}]]"))
            for back_id in sorted(inbound.get(hit.note_id, [])):
                if len(results) >= limit:
                    break
                if back_id in by_id and back_id not in picked_ids:
                    picked_ids.add(back_id)
                    results.append((by_id[back_id], f"links to [[{hit.note_id}]]"))

    return results


def format_results(hits: list[tuple[NoteDoc, str]]) -> str:
    if not hits:
        return "no match"
    lines = [
        f"{doc.note_id} | {doc.prefix} | {doc.project} | {doc.summary} | why: {why}"
        for doc, why in hits
    ]
    return "\n".join(lines)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Hybrid BM25F + optional QMD + 1-hop wikilink recall over ~/.cam/."
    )
    parser.add_argument("query", nargs="?", default="", help="Question or keywords to search for.")
    parser.add_argument("--terms", nargs="+", default=[], help="Exact terms to match.")
    parser.add_argument("--tags", default="", help="Comma-separated YAML tags to filter by.")
    parser.add_argument(
        "--prefix",
        choices=VALID_PREFIXES,
        help="Filter notes by prefix (arch, dec, con, bug, dom).",
    )
    parser.add_argument(
        "--project",
        default=None,
        help="Project name for gentle ranking boost (default: detected from git repo / cwd).",
    )
    parser.add_argument(
        "--vault",
        default=None,
        help="CAM vault directory (default: $CAM_VAULT or ~/.cam).",
    )
    parser.add_argument("--no-qmd", action="store_true", help="Skip querying QMD HTTP MCP.")
    parser.add_argument("--limit", type=int, default=6, help="Max results (default: 6).")
    parser.add_argument("--all", action="store_true", help="Return all matches without line cap.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    cam_dir = cam_paths.resolve_vault_arg(args.vault)
    if not cam_dir.is_dir():
        print("no match")
        return 0

    tags = [t.strip() for t in args.tags.split(",") if t.strip()]
    project = args.project if args.project is not None else cam_paths.current_project()
    limit = None if args.all else args.limit
    hits = recall(
        cam_dir=cam_dir,
        query=args.query,
        terms=args.terms,
        tags=tags,
        prefix=args.prefix,
        project=project,
        limit=limit,
        use_qmd=not args.no_qmd,
    )
    print(format_results(hits))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
