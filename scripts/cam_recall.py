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

W_NAME = 3.0  # note_id, aliases
W_TITLE = 2.0  # H1 heading
W_META = 1.5  # source_files, project
W_BODY = 1.0  # body prose (excluding ## Links / ## History)
W_TAGS = 0.6  # YAML frontmatter tags (kept lower so broad tags don't dominate)
NON_SCORED_HEADINGS = frozenset({"links", "history"})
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
    aliases: list[str]
    links: set[str]
    fm_links: set[str]
    inline_links: set[str]
    source_files: list[str]
    updated: str
    title: str
    summary: str
    name_text: str
    meta_text: str
    tags_text: str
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
        flow_match = re.match(r"^(\[[^\]]*\])\s*(?:#.*)?$", raw)
        if flow_match:
            inner = flow_match.group(1)[1:-1].strip()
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


def _strip_non_scored_sections(body: str) -> str:
    """Exclude `## Links` and `## History` from BM25F scoring while keeping `## Details`."""
    out: list[str] = []
    skip = False
    for line in body.splitlines():
        m = re.match(r"^(#{1,6})\s+(.+?)\s*$", line)
        if m:
            level = len(m.group(1))
            heading = m.group(2).strip().lower()
            if level == 2 and heading in NON_SCORED_HEADINGS:
                skip = True
                continue
            if level <= 2:
                skip = False
        if not skip:
            out.append(line)
    return "\n".join(out)


def _tag_search_text(tags: list[str], families: set[str]) -> str:
    """Index family tags by name part only (`tool-git` -> `git`) so family prefixes don't flood search."""
    parts: list[str] = []
    for raw in tags:
        low = raw.strip().lower()
        if not low:
            continue
        if "-" in low:
            fam, rest = low.split("-", 1)
            if fam in families and rest:
                parts.append(rest)
                continue
        parts.append(low)
    return " ".join(parts)


def load_notes(cam_dir: Path) -> list[NoteDoc]:
    if not cam_dir.is_dir():
        return []
    vocab = cam_paths.load_tag_vocab(cam_dir)
    raw_families = vocab.get("families")
    families = (
        {str(k).strip().lower() for k in raw_families if str(k).strip()}
        if isinstance(raw_families, dict)
        else set()
    )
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
        aliases = _as_list(meta.get("aliases"))
        sources = _as_list(meta.get("source_files"))
        ignored = {note_id, "note-id", "related-note-id"}
        fm_links = (
            {_clean_link_id(x) for x in _as_list(meta.get("links")) if _clean_link_id(x)} - ignored
        )
        stripped_body = CODE_SPAN_RE.sub(" ", body)
        inline_links = set(WIKILINK_RE.findall(stripped_body)) - ignored
        links = fm_links | inline_links
        updated = str(meta.get("updated") or "")
        title, summary = _extract_title_and_summary(body, note_id)
        name_text = " ".join([note_id, *aliases]).lower()
        meta_text = " ".join([project, *sources]).lower()
        tags_text = _tag_search_text(tags, families)
        scored_body = _strip_non_scored_sections(body).lower()
        docs.append(
            NoteDoc(
                note_id=note_id,
                path=path,
                prefix=prefix,
                project=project,
                tags=[t.lower() for t in tags],
                aliases=aliases,
                links=links,
                fm_links=fm_links,
                inline_links=inline_links,
                source_files=sources,
                updated=updated,
                title=title,
                summary=summary,
                name_text=name_text,
                meta_text=meta_text,
                tags_text=tags_text,
                body_text=scored_body,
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
    return re.compile(rf"(?<![^\W_]){core}(?![^\W_])")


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

    patterns = [(t, t.strip().lower(), _term_pattern(t)) for t in search_terms]
    n_docs = max(len(candidates), 1)
    avg_len = sum(max(len(d.body_text.split()), 1) for d in candidates) / n_docs
    tags_sets = {d.note_id: set(d.tags) for d in candidates}

    dfs: list[int] = []
    for _, term_low, pat in patterns:
        df = sum(
            1
            for d in candidates
            if pat.search(d.name_text)
            or pat.search(d.title.lower())
            or pat.search(d.meta_text)
            or pat.search(d.tags_text)
            or term_low in tags_sets[d.note_id]
            or pat.search(d.body_text)
        )
        dfs.append(df)

    scored_map: dict[str, tuple[NoteDoc, float, list[str]]] = {}
    for d in candidates:
        doc_len = max(len(d.body_text.split()), 1)
        norm = 1.0 - B + B * (doc_len / avg_len)
        total = 0.0
        distinct_total = 0.0
        matched: list[str] = []
        title_low = d.title.lower()
        d_tags_set = tags_sets[d.note_id]

        for (term, term_low, pat), df in zip(patterns, dfs):
            if df == 0:
                continue
            c_name = len(pat.findall(d.name_text))
            c_title = len(pat.findall(title_low))
            c_meta = len(pat.findall(d.meta_text))
            c_tags = max(len(pat.findall(d.tags_text)), 1 if term_low in d_tags_set else 0)
            c_body = len(pat.findall(d.body_text))
            tf = (
                W_NAME * c_name
                + W_TITLE * c_title
                + W_META * c_meta
                + W_TAGS * c_tags
                + W_BODY * (c_body / norm)
            )
            if tf <= 0:
                continue
            idf = math.log((n_docs - df + 0.5) / (df + 0.5) + 1.0) + 0.25
            total += idf * ((tf * (K1 + 1.0)) / (tf + K1))
            if not (n_docs >= 6 and df > 0.5 * n_docs):
                distinct_total += DISTINCT_BONUS * min(1.0, idf / 1.5)
            matched.append(term)

        if matched:
            bonus = PROJECT_BOOST if active_project and d.project.lower() == active_project else 0.0
            score_val = total + distinct_total + bonus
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

    # Bounded, filter-respecting 1-hop wikilink expansion (only when <= 2 direct hits)
    if limit is not None and len(results) < limit and 1 <= len(primary) <= 2:
        inbound_fm: dict[str, list[str]] = {}
        inbound_inline: dict[str, list[str]] = {}
        for d in all_docs:
            for target_id in d.fm_links:
                inbound_fm.setdefault(target_id, []).append(d.note_id)
            for target_id in d.inline_links - d.fm_links:
                inbound_inline.setdefault(target_id, []).append(d.note_id)

        for hit, _, _ in primary:
            if len(results) >= limit:
                break
            outbound_ordered = [*sorted(hit.fm_links), *sorted(hit.inline_links - hit.fm_links)]
            for neighbor_id in outbound_ordered:
                if len(results) >= limit:
                    break
                if neighbor_id in candidate_ids and neighbor_id not in picked_ids:
                    picked_ids.add(neighbor_id)
                    results.append((by_id[neighbor_id], f"linked from [[{hit.note_id}]]"))
            inbound_ordered = [
                *sorted(inbound_fm.get(hit.note_id, [])),
                *sorted(inbound_inline.get(hit.note_id, [])),
            ]
            for back_id in inbound_ordered:
                if len(results) >= limit:
                    break
                if back_id in candidate_ids and back_id not in picked_ids:
                    picked_ids.add(back_id)
                    results.append((by_id[back_id], f"links to [[{hit.note_id}]]"))

    return results


def evaluate_recall(
    cam_dir: Path,
    cases: list[dict[str, Any]],
    use_qmd: bool = False,
    limit: int = 6,
    qmd_endpoint: str | None = None,
) -> dict[str, Any]:
    """Evaluate hit@1, hit@3, and MRR against a list of `{query, expected, ...}` test cases."""
    total = 0
    hit1 = 0
    hit3 = 0
    mrr_sum = 0.0
    misses: list[dict[str, Any]] = []

    for case in cases:
        query = str(case.get("query") or "")
        raw_exp = case.get("expected")
        if isinstance(raw_exp, str):
            expected = [raw_exp]
        elif isinstance(raw_exp, list):
            expected = [str(x) for x in raw_exp if str(x).strip()]
        else:
            expected = []
        if not expected:
            continue
        total += 1
        hits = recall(
            cam_dir=cam_dir,
            query=query,
            terms=[str(x) for x in (case.get("terms") or []) if str(x).strip()] or None,
            tags=[str(x) for x in (case.get("tags") or []) if str(x).strip()] or None,
            prefix=str(case["prefix"]) if case.get("prefix") else None,
            project=str(case["project"]) if case.get("project") else None,
            limit=limit,
            use_qmd=use_qmd,
            qmd_endpoint=qmd_endpoint,
        )
        got_ids = [d.note_id for d, _ in hits]
        exp_set = set(expected)
        first_rank = next((idx + 1 for idx, nid in enumerate(got_ids) if nid in exp_set), None)
        if first_rank is not None:
            mrr_sum += 1.0 / first_rank
            if first_rank == 1:
                hit1 += 1
            if first_rank <= 3:
                hit3 += 1
        if first_rank is None or first_rank > 3:
            misses.append({"query": query, "expected": expected, "got": got_ids[:3]})

    return {
        "total": total,
        "hit_at_1": hit1,
        "hit_at_3": hit3,
        "mrr": round(mrr_sum / total, 4) if total else 0.0,
        "misses": misses,
    }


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
    parser.add_argument(
        "--eval",
        dest="eval_file",
        metavar="JSON",
        help="Evaluate hit@1 and hit@3 against a JSON file of {query, expected} benchmark cases.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    cam_dir = cam_paths.resolve_vault_arg(args.vault)
    if args.eval_file:
        eval_path = Path(args.eval_file).expanduser()
        try:
            raw = json.loads(eval_path.read_text(encoding="utf-8"))
            cases = raw.get("cases", []) if isinstance(raw, dict) else raw
            if not isinstance(cases, list):
                raise ValueError("expected JSON list of cases or {\"cases\": [...]}")
        except (OSError, ValueError) as exc:
            print(f"[cam:recall] failed to read eval file '{eval_path}': {exc}", file=sys.stderr)
            return 1
        report = evaluate_recall(
            cam_dir=cam_dir,
            cases=cases,
            use_qmd=not args.no_qmd,
            limit=args.limit,
        )
        total = report["total"]
        p1 = (100.0 * report["hit_at_1"] / total) if total else 0.0
        p3 = (100.0 * report["hit_at_3"] / total) if total else 0.0
        print(
            f"[cam:recall] eval ({total} queries): "
            f"hit@1={report['hit_at_1']}/{total} ({p1:.1f}%) | "
            f"hit@3={report['hit_at_3']}/{total} ({p3:.1f}%) | "
            f"MRR={report['mrr']:.3f}"
        )
        for miss in report["misses"]:
            print(f"  miss: {miss['query']!r} -> expected {miss['expected']}, got {miss['got']}")
        return 0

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
