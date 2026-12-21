#!/usr/bin/env python3
"""Initialize the shared `~/.cam/` Common Agents Memory vault (or a custom vault).

Cross-platform (Windows, macOS, Linux) with zero third-party dependencies.
By default initializes the global cross-project vault at `~/.cam/` (overridable
via `CAM_VAULT` or `--vault`), optionally initializing a local Git repository
inside `~/.cam/` for full version history across projects.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd()
REPO_ROOT = SCRIPT_DIR.parent
TEMPLATES_DIR = REPO_ROOT / "templates" / "cam"

if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

try:
    import cam_paths
except ImportError:
    cam_paths = None  # Standalone stdin execution fallback
try:
    import cam_git
except ImportError:
    cam_git = None

VALID_PREFIXES = ("arch-", "dec-", "con-", "bug-", "dom-")
SLUG_RE = re.compile(r"^(arch|dec|con|bug|dom)-[a-z0-9]+(?:-[a-z0-9]+)*$")

FALLBACK_INDEX_MD = """# CAM — Master Index

> Strictly **< 100 lines**. Shared cross-project memory vault (`~/.cam/`).
> One bullet per atomic note: `- [[note-id]] — <1-line summary> [tag1, tag2]`

## Architecture (`arch-`)
<!-- Add arch-* notes here -->

## Decisions (`dec-`)
<!-- Add dec-* notes here -->

## Conventions (`con-`)
<!-- Add con-* notes here -->

## Bugs & Fixes (`bug-`)
<!-- Add bug-* notes here -->

## Domain Logic (`dom-`)
<!-- Add dom-* notes here -->
"""

FALLBACK_HANDOFF_MD = """# Handoff — Current Session State

> Strictly **< 60 lines**. Update before ending a session or switching agents.

## Active Goal
- Not set yet. Define the current task objective and project here.

## Recent Changes
- Initialized `~/.cam/` Common Agents Memory vault.

## Verification Status
- Not yet run.

## Next Concrete Step
- Record durable cross-project standards, architecture, decisions, or bug fixes as atomic `<80`-line notes in `~/.cam/`.

## Relevant Links ([[note-id]])
- None yet. Add `[[note-id]]` references as notes are created.
"""

VAULT_GITIGNORE = """.obsidian/workspace*.json
.qmd/
*.sqlite
*.sqlite-wal
*.sqlite-shm
.DS_Store
Thumbs.db
"""
VAULT_GITATTRIBUTES = "* text=auto\n*.md text eol=lf\n"


def _vault_lock(cam_dir: Path):
    if cam_git is not None and hasattr(cam_git, "vault_lock"):
        return cam_git.vault_lock(cam_dir)
    return contextlib.nullcontext()


def _default_vault_path() -> Path:
    if cam_paths is not None:
        return cam_paths.vault_dir()
    return Path("~/.cam").expanduser().resolve()


def _load_default_tags_json() -> str | None:
    if cam_paths is not None and hasattr(cam_paths, "default_tag_vocab_text"):
        return cam_paths.default_tag_vocab_text()
    tpl = REPO_ROOT / "templates" / "tags.json"
    if tpl.is_file():
        return tpl.read_text(encoding="utf-8")
    return None


def _load_template(filename: str, fallback: str) -> str:
    candidate = TEMPLATES_DIR / filename
    if candidate.is_file():
        return candidate.read_text(encoding="utf-8")
    return fallback


def init_vault(
    vault_path: Path | None = None,
    force: bool = False,
    git_init: bool = False,
) -> tuple[Path, list[str]]:
    """Create `INDEX.md` and `handoff-current.md` inside `vault_path` (default: `~/.cam/`)."""
    cam_dir = (vault_path or _default_vault_path()).expanduser().resolve()
    cam_dir.mkdir(parents=True, exist_ok=True)

    actions: list[str] = []
    written_paths: list[Path] = []
    files = {
        "INDEX.md": _load_template("INDEX.md", FALLBACK_INDEX_MD),
        "handoff-current.md": _load_template("handoff-current.md", FALLBACK_HANDOFF_MD),
    }

    for name, content in files.items():
        dest = cam_dir / name
        if dest.exists() and not force:
            actions.append(f"kept existing {dest}")
            continue
        dest.write_text(content, encoding="utf-8", newline="\n")
        written_paths.append(dest)
        actions.append(f"wrote {dest}")

    gitignore_path = cam_dir / ".gitignore"
    if not gitignore_path.exists():
        gitignore_path.write_text(VAULT_GITIGNORE, encoding="utf-8", newline="\n")
        written_paths.append(gitignore_path)
        actions.append(f"wrote {gitignore_path}")

    gitattr_path = cam_dir / ".gitattributes"
    if not gitattr_path.exists():
        gitattr_path.write_text(VAULT_GITATTRIBUTES, encoding="utf-8", newline="\n")
        written_paths.append(gitattr_path)
        actions.append(f"wrote {gitattr_path}")

    tags_vocab_path = cam_dir / "tags.json"
    if not tags_vocab_path.exists():
        default_tags_text = _load_default_tags_json()
        if default_tags_text is not None:
            tags_vocab_path.write_text(default_tags_text, encoding="utf-8", newline="\n")
            written_paths.append(tags_vocab_path)
            actions.append(f"wrote {tags_vocab_path}")

    if git_init:
        if cam_git is not None:
            ok, msg = cam_git.ensure_git_repo(cam_dir)
            newly_inited = ok and "initialized" in msg
            if newly_inited:
                actions.append(msg)
            commit_paths = None if newly_inited else written_paths
            if commit_paths is None or commit_paths:
                committed, _ = cam_git.auto_commit(
                    cam_dir, "cam: initialize memory vault", paths=commit_paths
                )
                if committed:
                    actions.append(f"committed initial vault snapshot in {cam_dir}")
        elif not (cam_dir / ".git").exists():
            git_bin = shutil.which("git")
            if git_bin:
                git_kw = (
                    {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
                    if os.name == "nt"
                    else {}
                )
                res = subprocess.run(
                    [git_bin, "init", "-b", "main"],
                    cwd=str(cam_dir),
                    capture_output=True,
                    text=True,
                    check=False,
                    **git_kw,
                )
                if res.returncode == 0:
                    actions.append(f"initialized git repository in {cam_dir}")

    return cam_dir, actions


PLACEHOLDER_LINKS = frozenset({"note-id", "related-note-id"})


DEFAULT_TAG_CAP = 4
DEFAULT_MAX_PER_FAMILY = 2


def _load_vocab(cam_dir: Path | None) -> dict:
    if cam_paths is not None and hasattr(cam_paths, "load_tag_vocab"):
        return cam_paths.load_tag_vocab(cam_dir)
    import json  # noqa: PLC0415

    merged: dict = {}
    tpl = REPO_ROOT / "templates" / "tags.json"
    if tpl.is_file():
        try:
            data = json.loads(tpl.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                merged.update(data)
        except (OSError, ValueError):
            pass
    if cam_dir is not None:
        vfile = Path(cam_dir) / "tags.json"
        if vfile.is_file():
            try:
                user_data = json.loads(vfile.read_text(encoding="utf-8"))
                if isinstance(user_data, dict):
                    merged.update(user_data)
            except (OSError, ValueError):
                pass
    return merged


def _clean_tags(tags: list[str] | None) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in tags or []:
        for chunk in str(raw).split(","):
            val = chunk.strip().strip("[]'\"`").strip().lstrip("#").strip().lower()
            val = re.sub(r"[\s_/:]+", "-", val)
            val = re.sub(r"[^a-z0-9-]+", "-", val)
            val = re.sub(r"-{2,}", "-", val).strip("-")
            if val and val not in seen:
                seen.add(val)
                out.append(val)
    return out


def _apply_tag_hygiene(
    tags: list[str] | None,
    note_id: str,
    vocab: dict,
) -> tuple[list[str], list[str]]:
    """Normalize, canonicalize, drop forbidden/echo/umbrella tags, and cap per family & total."""
    raw_clean = _clean_tags(tags)
    if not raw_clean:
        return [], []

    prefix = note_id.split("-", 1)[0].lower() if "-" in note_id else ""
    try:
        cap = max(1, int(vocab.get("cap") or DEFAULT_TAG_CAP))
    except (TypeError, ValueError):
        cap = DEFAULT_TAG_CAP
    try:
        max_per_family = max(1, int(vocab.get("max_per_family") or DEFAULT_MAX_PER_FAMILY))
    except (TypeError, ValueError):
        max_per_family = DEFAULT_MAX_PER_FAMILY

    raw_families = vocab.get("families")
    families = (
        {str(k).strip().lower() for k in raw_families if str(k).strip()}
        if isinstance(raw_families, dict)
        else set()
    )
    raw_synonyms = vocab.get("synonyms")
    synonyms = (
        {
            str(k).strip().lower(): str(v).strip().lower()
            for k, v in raw_synonyms.items()
            if str(k).strip() and str(v).strip()
        }
        if isinstance(raw_synonyms, dict)
        else {}
    )
    raw_drop = vocab.get("drop")
    drop_set = (
        {str(x).strip().lower() for x in raw_drop if str(x).strip()}
        if isinstance(raw_drop, list)
        else set()
    )
    raw_type_aliases = vocab.get("type_aliases")
    alias_entries = raw_type_aliases.get(prefix) if isinstance(raw_type_aliases, dict) else None
    type_echoes = (
        {str(x).strip().lower() for x in alias_entries if str(x).strip()}
        if isinstance(alias_entries, list)
        else set()
    )
    if prefix:
        type_echoes.add(prefix)
    raw_umbrellas = vocab.get("umbrellas")
    umbrellas: dict[str, str] = {}
    if isinstance(raw_umbrellas, dict):
        for k, v in raw_umbrellas.items():
            kk = str(k).strip().lower()
            vv = str(v).strip().lower()
            if kk and vv:
                umbrellas[kk] = vv if vv.endswith("-") else f"{vv}-"

    # 1. Canonicalize via synonyms and deduplicate preserving order
    canonical: list[str] = []
    seen: set[str] = set()
    for t in raw_clean:
        mapped = synonyms.get(t, t)
        if mapped and mapped not in seen:
            seen.add(mapped)
            canonical.append(mapped)

    # 2. Drop disallowed tags, prefix type echoes, and bare family words
    dropped_disallowed: list[str] = []
    dropped_echoes: list[str] = []
    dropped_bare_family: list[str] = []
    surviving: list[str] = []
    for t in canonical:
        if t in drop_set:
            dropped_disallowed.append(t)
        elif t in type_echoes:
            dropped_echoes.append(t)
        elif t in families:
            dropped_bare_family.append(t)
        else:
            surviving.append(t)

    # 3. Drop umbrellas when a specific member of that family is present
    dropped_umbrellas: list[str] = []
    after_umbrellas: list[str] = []
    for t in surviving:
        fam_prefix = umbrellas.get(t)
        if fam_prefix and any(
            other != t and other.startswith(fam_prefix) and len(other) > len(fam_prefix)
            for other in surviving
        ):
            dropped_umbrellas.append(t)
        else:
            after_umbrellas.append(t)

    # 4. Enforce max per family (default 2) and total CAP (default 4)
    kept: list[str] = []
    fam_counts: dict[str, int] = {}
    dropped_fam_cap: list[str] = []
    dropped_cap: list[str] = []
    for t in after_umbrellas:
        fam: str | None = None
        if "-" in t:
            cand_fam, rest = t.split("-", 1)
            if cand_fam in families and rest:
                fam = cand_fam
        if fam is not None and fam_counts.get(fam, 0) >= max_per_family:
            dropped_fam_cap.append(t)
            continue
        if len(kept) >= cap:
            dropped_cap.append(t)
            continue
        kept.append(t)
        if fam is not None:
            fam_counts[fam] = fam_counts.get(fam, 0) + 1

    warnings: list[str] = []
    if dropped_echoes:
        warnings.append(f"dropped type-echo tag(s) for '{prefix}-': {', '.join(dropped_echoes)}")
    if dropped_bare_family:
        warnings.append(
            f"dropped bare family tag(s) (use '<family>-<name>'): {', '.join(dropped_bare_family)}"
        )
    if dropped_disallowed:
        warnings.append(f"dropped disallowed tag(s): {', '.join(dropped_disallowed)}")
    if dropped_umbrellas:
        warnings.append(f"dropped redundant umbrella tag(s): {', '.join(dropped_umbrellas)}")
    if dropped_fam_cap:
        warnings.append(
            f"dropped tag(s) exceeding max {max_per_family} per family: {', '.join(dropped_fam_cap)}"
        )
    if dropped_cap:
        warnings.append(f"capped tags to {cap} (dropped: {', '.join(dropped_cap)})")

    return kept, warnings


def _clean_link_target(raw: str) -> str:
    s = str(raw).strip().strip("'\"")
    if s.startswith("[[") and s.endswith("]]"):
        s = s[2:-2].strip()
    s = s.split("|", 1)[0].split("#", 1)[0].strip()
    if s.endswith(".md"):
        s = s[:-3]
    return s


def _clean_links(
    links: list[str] | None,
    note_id: str,
    existing_ids: set[str] | None = None,
) -> tuple[list[str], list[str]]:
    kept: list[str] = []
    dropped: list[str] = []
    seen: set[str] = set()
    for raw in links or []:
        target = _clean_link_target(raw)
        if not target or target == note_id or target in PLACEHOLDER_LINKS or target in seen:
            continue
        seen.add(target)
        if existing_ids is not None and target not in existing_ids:
            dropped.append(target)
        else:
            kept.append(target)
    return kept, dropped


def _clean_aliases(aliases: list[str] | None) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in aliases or []:
        val = str(raw).strip().strip("'\"").replace("[", "").replace("]", "").replace(",", " ").strip()
        val = re.sub(r"\s+", " ", val)
        key = val.lower()
        if val and key not in seen:
            seen.add(key)
            out.append(val)
    return out


def create_note(
    vault_path: Path | None,
    note_id: str,
    title: str | None = None,
    tags: list[str] | None = None,
    aliases: list[str] | None = None,
    links: list[str] | None = None,
    source_files: list[str] | None = None,
    project: str = "global",
    summary: str | None = None,
    body_text: str | None = None,
    force: bool = False,
    drop_missing_links: bool = False,
    dropped_links_out: list[str] | None = None,
    tag_warnings_out: list[str] | None = None,
) -> Path:
    """Create or update an atomic `<prefix>-<slug>.md` note (<80 lines) and register in INDEX.md."""
    if not SLUG_RE.match(note_id):
        raise ValueError(
            f"Invalid note id '{note_id}'. Must match <prefix>-<kebab-slug> "
            f"with prefix in {VALID_PREFIXES}."
        )

    cam_dir = (vault_path or _default_vault_path()).expanduser().resolve()
    if not (cam_dir / "INDEX.md").is_file():
        init_vault(cam_dir, force=False)

    note_path = cam_dir / f"{note_id}.md"
    if note_path.exists() and not force:
        raise FileExistsError(f"Note already exists: {note_path} (use --force to overwrite)")

    today = dt.date.today().isoformat()
    vocab = _load_vocab(cam_dir)
    clean_tags, tag_warnings = _apply_tag_hygiene(tags, note_id=note_id, vocab=vocab)
    if tag_warnings_out is not None and tag_warnings:
        tag_warnings_out.extend(tag_warnings)
    clean_aliases = _clean_aliases(aliases)
    existing_ids: set[str] | None = None
    if drop_missing_links:
        existing_ids = {
            p.stem
            for p in cam_dir.glob("*.md")
            if p.name not in ("INDEX.md", "handoff-current.md")
        }
    clean_links, dropped_links = _clean_links(links, note_id=note_id, existing_ids=existing_ids)
    if dropped_links_out is not None and dropped_links:
        dropped_links_out.extend(dropped_links)
    clean_sources = [s.strip() for s in (source_files or []) if s.strip()]
    clean_project = (project or "global").strip() or "global"
    display_title = title or note_id.split("-", 1)[1].replace("-", " ").title()
    summary_text = summary or f"Notes on {display_title.lower()}."

    if body_text and body_text.strip():
        stripped_body = body_text.strip()
        if title and not stripped_body.startswith("# "):
            rendered_body = f"# {display_title}\n\n{stripped_body}\n"
        else:
            rendered_body = stripped_body + "\n"
    else:
        rendered_body = (
            f"# {display_title}\n\n"
            "## Summary\n"
            f"- {summary_text}\n\n"
            "## Details\n"
            "- Add concise, high-signal facts here (keep total file strictly < 80 lines).\n"
        )

    fm_lines = [
        "---",
        f"id: {note_id}",
        f"project: {clean_project}",
    ]
    if clean_aliases:
        fm_lines.append(f"aliases: [{', '.join(clean_aliases)}]")
    fm_lines.extend(
        [
            f"tags: [{', '.join(clean_tags)}]",
            f"links: [{', '.join(clean_links)}]",
            f"source_files: [{', '.join(clean_sources)}]",
            f"updated: {today}",
            "---",
        ]
    )
    note_content = "\n".join(fm_lines) + f"\n\n{rendered_body}"

    line_count = len(note_content.splitlines())
    if line_count >= 80:
        raise ValueError(
            f"Note '{note_id}' has {line_count} lines (must be strictly < 80 lines; split into two linked notes)."
        )

    with _vault_lock(cam_dir):
        note_path.write_text(note_content, encoding="utf-8", newline="\n")
        _upsert_index_entry(cam_dir / "INDEX.md", note_id, summary_text, clean_tags, clean_project)
        if cam_git is not None:
            cam_git.auto_commit(
                cam_dir,
                f"cam: save {note_id} ({clean_project})",
                paths=[note_path, cam_dir / "INDEX.md"],
            )
    return note_path


def _upsert_index_entry(
    index_path: Path,
    note_id: str,
    summary_text: str,
    tags: list[str],
    project: str = "global",
) -> None:
    if not index_path.is_file():
        return
    index_text = index_path.read_text(encoding="utf-8")
    display_tags = list(tags)
    if project and project != "global" and project not in display_tags:
        display_tags.append(project)
    tag_suffix = f" [{', '.join(display_tags)}]" if display_tags else ""
    bullet = f"- [[{note_id}]] — {summary_text}{tag_suffix}"

    existing_re = re.compile(rf"^- \[\[{re.escape(note_id)}\]\].*$", re.MULTILINE)
    if existing_re.search(index_text):
        updated = existing_re.sub(bullet, index_text, count=1)
        index_path.write_text(updated, encoding="utf-8", newline="\n")
        return

    prefix_marker = {
        "arch-": "<!-- Add arch-* notes here -->",
        "dec-": "<!-- Add dec-* notes here -->",
        "con-": "<!-- Add con-* notes here -->",
        "bug-": "<!-- Add bug-* notes here -->",
        "dom-": "<!-- Add dom-* notes here -->",
    }
    prefix = note_id.split("-", 1)[0] + "-"
    marker = prefix_marker[prefix]
    if marker in index_text:
        updated = index_text.replace(marker, f"{bullet}\n{marker}", 1)
    else:
        updated = index_text.rstrip("\n") + "\n" + bullet + "\n"
    index_path.write_text(updated, encoding="utf-8", newline="\n")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Initialize the shared ~/.cam/ Common Agents Memory vault (or a custom vault path)."
    )
    parser.add_argument(
        "--vault",
        metavar="DIR",
        help="Vault directory path (default: $CAM_VAULT or ~/.cam).",
    )
    parser.add_argument(
        "--local",
        metavar="REPO_DIR",
        help="Optional: initialize a repo-local <REPO_DIR>/.cam vault instead of global ~/.cam.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite existing INDEX.md and handoff-current.md (or existing --new-note).",
    )
    parser.add_argument(
        "--no-git",
        action="store_true",
        help="Do not run `git init` inside the global ~/.cam vault.",
    )
    parser.add_argument(
        "--with-qmd",
        action="store_true",
        help="Also register and index the vault with @tobilu/qmd if installed.",
    )
    parser.add_argument(
        "--collection",
        default="cam",
        help="QMD collection name when used with --with-qmd (default: cam).",
    )
    parser.add_argument(
        "--new-note",
        metavar="NOTE_ID",
        help="Optional: scaffold a new atomic note (e.g. con-code-style) and register it in INDEX.md.",
    )
    parser.add_argument("--title", help="Title for --new-note.")
    parser.add_argument(
        "--project",
        default="global",
        help="Project scope tag for --new-note (default: global).",
    )
    parser.add_argument("--tags", default="", help="Comma-separated tags for --new-note.")
    parser.add_argument(
        "--aliases",
        default="",
        help="Comma-separated synonyms or alternate-language terms for --new-note.",
    )
    parser.add_argument("--links", default="", help="Comma-separated related note IDs for --new-note.")
    parser.add_argument(
        "--source-files", default="", help="Comma-separated source file paths for --new-note."
    )
    parser.add_argument("--summary", help="One-line summary for --new-note and INDEX.md.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.local:
        vault_path = Path(args.local).expanduser().resolve() / ".cam"
        run_git = False
    elif args.vault:
        vault_path = Path(args.vault).expanduser().resolve()
        run_git = not args.no_git
    else:
        vault_path = _default_vault_path()
        run_git = not args.no_git

    cam_dir, actions = init_vault(vault_path, force=args.force, git_init=run_git)
    for action in actions:
        print(f"[cam:init] {action}")

    if args.new_note:
        try:
            tag_warnings: list[str] = []
            note_path = create_note(
                vault_path=cam_dir,
                note_id=args.new_note,
                title=args.title,
                tags=[t for t in args.tags.split(",") if t.strip()],
                aliases=[a for a in args.aliases.split(",") if a.strip()],
                links=[l for l in args.links.split(",") if l.strip()],
                source_files=[s for s in args.source_files.split(",") if s.strip()],
                project=args.project,
                summary=args.summary,
                force=args.force,
                tag_warnings_out=tag_warnings,
            )
            for warn in tag_warnings:
                print(f"[cam:init] warning: {warn}", file=sys.stderr)
            print(f"[cam:init] created note {note_path}")
        except (ValueError, FileExistsError) as exc:
            print(f"[cam:init] error: {exc}", file=sys.stderr)
            return 1

    if args.with_qmd:
        qmd_script = SCRIPT_DIR / "qmd_sync.py"
        if qmd_script.is_file():
            proc = subprocess.run(
                [
                    sys.executable,
                    str(qmd_script),
                    "sync",
                    "--vault",
                    str(cam_dir),
                    "--collection",
                    args.collection,
                ],
                check=False,
            )
            if proc.returncode != 0:
                print(
                    "[cam:init] warning: QMD sync did not complete; zero-dependency BM25F search still works.",
                    file=sys.stderr,
                )

    print(f"[cam:init] vault ready at {cam_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
