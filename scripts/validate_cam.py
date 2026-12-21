#!/usr/bin/env python3
"""Validate a CAM vault (`~/.cam/` by default, or `--vault <dir>`) against all invariants.

Checks:
- `INDEX.md` exists and is strictly < 100 lines.
- `handoff-current.md` exists, is strictly < 60 lines, and has all 5 required sections.
- All atomic topic notes use valid prefixes (`arch-`, `dec-`, `con-`, `bug-`, `dom-`),
  stay strictly < 80 lines, include required YAML frontmatter (`id`, `tags`, `links`,
  `source_files`, `updated`; optional `project`), are indexed in `INDEX.md`, and have
  valid `[[note-id]]` links outside code blocks/spans.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import cam_paths  # noqa: E402

INDEX_MAX_LINES = 99
HANDOFF_MAX_LINES = 59
NOTE_MAX_LINES = 79
DEFAULT_TAG_CAP = 4
DEFAULT_MAX_PER_FAMILY = 2

VALID_PREFIXES = ("arch-", "dec-", "con-", "bug-", "dom-")
NOTE_ID_RE = re.compile(r"^(arch|dec|con|bug|dom)-[a-z0-9]+(?:-[a-z0-9]+)*$")
TAG_KEBAB_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CODE_SPAN_RE = re.compile(r"```.*?```|`[^`\n]*`", re.S)
WIKILINK_RE = re.compile(r"\[\[([a-z0-9][a-z0-9_-]*)(?:[|#][^\]]*)?\]\]")
REQUIRED_FRONTMATTER_KEYS = ("id", "tags", "links", "source_files", "updated")
REQUIRED_HANDOFF_SECTIONS = (
    "Active Goal",
    "Recent Changes",
    "Verification Status",
    "Next Concrete Step",
    "Relevant Links",
)
PLACEHOLDER_LINKS = {"note-id", "related-note-id"}


def _count_lines(text: str) -> int:
    return len(text.splitlines())


def _parse_frontmatter(text: str) -> tuple[dict[str, str | list[str]] | None, str]:
    """Parse flat YAML frontmatter supporting inline `[a, b]` and block `- item` lists."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, text
    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        return None, text

    meta: dict[str, str | list[str]] = {}
    i = 1
    while i < end_idx:
        line = lines[i]
        i += 1
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or ":" not in stripped:
            continue
        key, value = stripped.split(":", 1)
        key = key.strip()
        value = value.strip()
        if value:
            meta[key] = value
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


def _clean_link_target(raw: str) -> str:
    s = raw.strip().strip("'\"")
    if s.startswith("[[") and s.endswith("]]"):
        s = s[2:-2].strip()
    return s.split("|", 1)[0].split("#", 1)[0].strip()


def _parse_inline_list(raw: str | list[str]) -> list[str]:
    if isinstance(raw, list):
        return [_clean_link_target(item) for item in raw if _clean_link_target(item)]
    cleaned = raw.strip()
    if cleaned.startswith("[") and cleaned.endswith("]"):
        inner = cleaned[1:-1].strip()
        if not inner:
            return []
        return [_clean_link_target(item) for item in inner.split(",") if _clean_link_target(item)]
    val = _clean_link_target(cleaned)
    return [val] if val else []


def _parse_tag_list(raw: str | list[str]) -> list[str]:
    if isinstance(raw, list):
        return [str(item).strip().strip("'\"") for item in raw if str(item).strip().strip("'\"")]
    cleaned = raw.strip()
    if cleaned.startswith("[") and cleaned.endswith("]"):
        inner = cleaned[1:-1].strip()
        if not inner:
            return []
        return [
            item.strip().strip("'\"")
            for item in inner.split(",")
            if item.strip().strip("'\"")
        ]
    val = cleaned.strip("'\"")
    return [val] if val else []


def collect_tag_warnings(vault_or_repo: Path | None = None) -> list[str]:
    """Check tag hygiene rules from `tags.json` and return advisory warning messages."""
    cam_dir = cam_paths.resolve_vault_arg(vault_or_repo)
    if not cam_dir.is_dir():
        return []

    vocab = cam_paths.load_tag_vocab(cam_dir)
    try:
        cap = max(1, int(vocab.get("cap") or DEFAULT_TAG_CAP))
    except (TypeError, ValueError):
        cap = DEFAULT_TAG_CAP
    try:
        max_per_family = max(1, int(vocab.get("max_per_family") or DEFAULT_MAX_PER_FAMILY))
    except (TypeError, ValueError):
        max_per_family = DEFAULT_MAX_PER_FAMILY

    exclude_names = {"INDEX.md", "handoff-current.md"} | {
        Path(str(p)).name for p in (vocab.get("exclude_paths") or []) if str(p).strip()
    }
    families = {str(k).strip().lower() for k in (vocab.get("families") or {}) if str(k).strip()}
    known_tags = {str(k).strip().lower() for k in (vocab.get("tags") or {}) if str(k).strip()}
    type_aliases_map = vocab.get("type_aliases") or {}
    synonyms = {
        str(k).strip().lower(): str(v).strip().lower()
        for k, v in (vocab.get("synonyms") or {}).items()
        if str(k).strip() and str(v).strip()
    }
    drop_set = {str(x).strip().lower() for x in (vocab.get("drop") or []) if str(x).strip()}
    umbrellas = {
        str(k).strip().lower(): str(v).strip().lower()
        for k, v in (vocab.get("umbrellas") or {}).items()
        if str(k).strip() and str(v).strip()
    }

    warnings: list[str] = []
    for note_path in sorted(cam_dir.glob("*.md")):
        if note_path.name in exclude_names:
            continue
        rel = note_path.name
        stem = note_path.stem
        prefix = stem.split("-", 1)[0].lower() if "-" in stem else ""
        meta, _ = _parse_frontmatter(note_path.read_text(encoding="utf-8"))
        if not meta or "tags" not in meta:
            continue

        tags = _parse_tag_list(meta["tags"])
        if len(tags) > cap:
            warnings.append(f"{rel}: {len(tags)} tags exceeds cap of {cap}")

        type_echoes = {
            str(x).strip().lower()
            for x in (type_aliases_map.get(prefix) or [])
            if str(x).strip()
        }
        if prefix:
            type_echoes.add(prefix)

        low_tags = [t.lower() for t in tags]
        fam_counts: dict[str, int] = {}

        for raw_tag in tags:
            low = raw_tag.lower()
            if not TAG_KEBAB_RE.match(raw_tag):
                warnings.append(f"{rel}: tag '{raw_tag}' should be lowercase kebab-case")

            if low in type_echoes:
                warnings.append(f"{rel}: tag '{raw_tag}' echoes note prefix '{prefix}-'")
            elif low in families:
                warnings.append(f"{rel}: bare family tag '{raw_tag}' (use '{low}-<name>')")
            elif low in drop_set:
                warnings.append(f"{rel}: disallowed tag '{raw_tag}' (in tags.json drop list)")
            elif low in synonyms:
                warnings.append(f"{rel}: tag '{raw_tag}' is a synonym for '{synonyms[low]}'")
            else:
                fam_matched = False
                if "-" in low:
                    cand_fam, rest = low.split("-", 1)
                    if cand_fam in families and rest:
                        fam_counts[cand_fam] = fam_counts.get(cand_fam, 0) + 1
                        fam_matched = True
                if not fam_matched and low not in known_tags:
                    umb_prefix = umbrellas.get(low)
                    if umb_prefix and any(
                        other != low and other.startswith(umb_prefix) and len(other) > len(umb_prefix)
                        for other in low_tags
                    ):
                        warnings.append(
                            f"{rel}: redundant umbrella tag '{raw_tag}' (family '{umb_prefix}*' present)"
                        )
                    else:
                        warnings.append(f"{rel}: unknown tag '{raw_tag}' (not in tags.json vocabulary)")

        for fam, cnt in sorted(fam_counts.items()):
            if cnt > max_per_family:
                warnings.append(f"{rel}: {cnt} tags in family '{fam}-' (max {max_per_family})")

    return warnings


def validate_vault(vault_or_repo: Path | None = None, allow_dangling_links: bool = False) -> list[str]:
    """Return a list of validation error messages (empty list means valid)."""
    errors: list[str] = []
    cam_dir = cam_paths.resolve_vault_arg(vault_or_repo)

    if not cam_dir.is_dir():
        return [f"Missing CAM vault directory at {cam_dir}"]

    index_path = cam_dir / "INDEX.md"
    handoff_path = cam_dir / "handoff-current.md"

    index_text = ""
    if not index_path.is_file():
        errors.append(f"Missing required file: {index_path}")
    else:
        index_text = index_path.read_text(encoding="utf-8")
        index_lines = _count_lines(index_text)
        if index_lines > INDEX_MAX_LINES:
            errors.append(
                f"INDEX.md has {index_lines} lines (must be strictly < {INDEX_MAX_LINES + 1})"
            )

    if not handoff_path.is_file():
        errors.append(f"Missing required file: {handoff_path}")
    else:
        handoff_text = handoff_path.read_text(encoding="utf-8")
        handoff_lines = _count_lines(handoff_text)
        if handoff_lines > HANDOFF_MAX_LINES:
            errors.append(
                f"handoff-current.md has {handoff_lines} lines "
                f"(must be strictly < {HANDOFF_MAX_LINES + 1})"
            )
        for section in REQUIRED_HANDOFF_SECTIONS:
            pattern = re.compile(rf"^##\s+{re.escape(section)}\b", re.MULTILINE)
            if not pattern.search(handoff_text):
                errors.append(f"handoff-current.md missing required section '## {section}'")

    md_files = sorted(cam_dir.glob("*.md"))
    topic_files = [p for p in md_files if p.name not in ("INDEX.md", "handoff-current.md")]
    existing_ids = {p.stem for p in topic_files}

    if not allow_dangling_links:
        for special_name, special_path in (
            ("INDEX.md", index_path),
            ("handoff-current.md", handoff_path),
        ):
            if special_path.is_file():
                content = CODE_SPAN_RE.sub(" ", special_path.read_text(encoding="utf-8"))
                for ref in WIKILINK_RE.findall(content):
                    if ref in PLACEHOLDER_LINKS:
                        continue
                    if ref not in existing_ids:
                        errors.append(f"{special_name} references missing note [[{ref}]]")

    for note_path in topic_files:
        stem = note_path.stem
        rel = note_path.name
        if not NOTE_ID_RE.match(stem):
            errors.append(
                f"{rel}: filename must match <prefix>-<kebab-slug>.md "
                f"with prefix in {VALID_PREFIXES}"
            )

        text = note_path.read_text(encoding="utf-8")
        line_count = _count_lines(text)
        if line_count > NOTE_MAX_LINES:
            errors.append(
                f"{rel}: {line_count} lines (atomic notes must be strictly < {NOTE_MAX_LINES + 1})"
            )

        meta, body = _parse_frontmatter(text)
        if meta is None:
            errors.append(f"{rel}: missing valid YAML frontmatter block (--- ... ---)")
        else:
            for key in REQUIRED_FRONTMATTER_KEYS:
                if key not in meta:
                    errors.append(f"{rel}: missing required frontmatter key '{key}'")
            if "id" in meta and meta["id"] != stem:
                errors.append(f"{rel}: frontmatter id '{meta['id']}' does not match filename '{stem}'")
            if "updated" in meta and (
                not isinstance(meta["updated"], str) or not DATE_RE.match(meta["updated"])
            ):
                errors.append(
                    f"{rel}: frontmatter updated '{meta['updated']}' must use YYYY-MM-DD format"
                )
            if not allow_dangling_links and "links" in meta:
                for linked_id in _parse_inline_list(meta["links"]):
                    if linked_id in PLACEHOLDER_LINKS:
                        continue
                    if linked_id not in existing_ids:
                        errors.append(f"{rel}: frontmatter links references missing note '{linked_id}'")

        if not allow_dangling_links:
            clean_body = CODE_SPAN_RE.sub(" ", body)
            for ref in WIKILINK_RE.findall(clean_body):
                if ref in PLACEHOLDER_LINKS:
                    continue
                if ref not in existing_ids:
                    errors.append(f"{rel}: broken inline wikilink [[{ref}]]")

        if index_text and f"[[{stem}]]" not in index_text:
            errors.append(f"{rel}: not listed in INDEX.md as [[{stem}]]")

    return errors


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate a CAM vault (default: $CAM_VAULT or ~/.cam)."
    )
    parser.add_argument(
        "target",
        nargs="?",
        default=None,
        help="Vault directory (e.g. ~/.cam) or repo containing .cam/ (default: ~/.cam).",
    )
    parser.add_argument(
        "--vault",
        dest="vault_flag",
        help="Explicit vault directory path.",
    )
    parser.add_argument(
        "--allow-dangling-links",
        action="store_true",
        help="Do not fail on wikilinks or frontmatter links pointing to non-existent notes.",
    )
    parser.add_argument(
        "--strict-tags",
        action="store_true",
        help="Exit non-zero when tag hygiene warnings are found (default: warnings only).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    vault_arg = args.vault_flag or args.target
    resolved = cam_paths.resolve_vault_arg(vault_arg)
    errors = validate_vault(resolved, allow_dangling_links=args.allow_dangling_links)
    warnings = collect_tag_warnings(resolved)
    if warnings:
        print(f"[cam:validate] {len(warnings)} tag warning(s) in {resolved}:", file=sys.stderr)
        for warn in warnings:
            print(f"  - warning: {warn}", file=sys.stderr)
    if errors:
        print(f"[cam:validate] FAILED ({len(errors)} issue(s)) in {resolved}:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1
    if args.strict_tags and warnings:
        print(
            f"[cam:validate] FAILED (--strict-tags: {len(warnings)} tag warning(s)) in {resolved}",
            file=sys.stderr,
        )
        return 1
    if warnings:
        print(
            f"[cam:validate] OK (with {len(warnings)} tag warning(s)): "
            f"{resolved} satisfies all CAM invariants."
        )
        return 0
    print(f"[cam:validate] OK: {resolved} satisfies all CAM invariants.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
