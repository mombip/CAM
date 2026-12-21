#!/usr/bin/env python3
"""Tag hygiene for markdown memory vaults: notes with YAML front matter and a `tags` list. Stdlib only.

Usage:
  python3 tags.py audit   VAULT [--vocab FILE]                  short report of the tags in use
  python3 tags.py plan    VAULT [--vocab FILE] [--cap N] [-o PLAN] which tags each note keeps (JSON plan)
  python3 tags.py apply   VAULT PLAN [--vocab FILE] [--commit]  rewrite the tags (and keywords) entries only
  python3 tags.py suggest VAULT [--vocab FILE] [--file F]       tags for a new note (text on stdin or F), JSON
  python3 tags.py gaps    VAULT [--vocab FILE] [--json]         terms of many notes that no tag covers

Vocabulary: --vocab, else VAULT/_tags.json, else VAULT/tags.json, else vocab-general.json beside this file.
Rules: at most `cap` tags per note and at most `max_per_family` (default 3) of one family (`family-name`); never the note's type or its
aliases, a `drop` entry, an umbrella whose family is present or a bare family word; a tag in fewer than
`family_min_df` notes leaves (entity family members become keywords, the family prefix stripped); over the
cap the tags with the most evidence in the note stay; a note never loses its last tag.
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from contextlib import contextmanager
from itertools import pairwise
from pathlib import Path
from statistics import median

DEFAULTS = {"schema_version": 1, "cap": 6, "max_per_family": 3, "keywords_key": None, "type_from": "prefix",
            "main_text_ends_at": ["References", "Relevant Links"], "exclude_paths": [], "sync_index": False,
            "family_min_df": 2, "type_aliases": {}, "families": {}, "entity_families": [], "tags": {},
            "synonyms": {}, "umbrellas": {}, "drop": []}
WEIGHTS = (("name", 3.0), ("description", 2.0), ("keywords", 1.5), ("main", 1.0))
FAMILY_MAX = 3
THIN_WORDS = 60
_KEY = re.compile(r"([A-Za-z_][\w-]*):(?:[ \t]+(.*))?$")
_YAML_WORDS = {"true", "false", "yes", "no", "on", "off", "null"}
_PLAIN_ITEM = re.compile(r"[A-Za-z][\w.+/-]*", re.A)
_NOISE = re.compile(r"https?://\S+|\S*[/\\]\S*|\S+\.[A-Za-z0-9]{1,5}\b"  # urls, paths, file names
                    r"|\b[A-Za-z]{2,10}-\d+\b"  # ticket keys
                    r"|\bv?\d+(?:[._-]\d+)+\w*")  # versions
STOP = set("""about above after again against also among another anyone anything around because been before being
below between both cannot could does doing done down during each either else even every from further have having
here hers into itself just least less like made make makes many might more most much must need needs never none
only other others ours over same shall should since some such than that their theirs them then there these they
thing things this those though through thus under until upon very want were what when where which while whom
whose will with within without would your yours note notes used uses using use first last next back still well
way ways time times work works new old good best already always often case cases part parts value values
item items line lines file files name names text keep kept show shows given gets open runs""".split())


# --- vocabulary ---------------------------------------------------------------------------------------------------

def kebab(t) -> str:
    return re.sub(r"[\s_]+", "-", str(t).strip().lstrip("#").lower()).strip("-")


def load_vocab(vault: Path, path: str | None = None) -> dict:
    general = Path(__file__).resolve().with_name("vocab-general.json")
    tried = [Path(path)] if path else [vault / "_tags.json", vault / "tags.json", general]
    p = next((x for x in tried if x.is_file()), None)
    if p is None:
        sys.exit(f"no vocabulary file: {', '.join(map(str, tried))}")
    # layered: defaults, then the general vocabulary for the keys a vault file leaves out, then the file itself
    base = json.loads(general.read_text(encoding="utf-8")) if general.is_file() and general != p.resolve() else {}
    v = {**DEFAULTS, **base, **json.loads(p.read_text(encoding="utf-8")), "path": str(p)}
    v["synonyms"] = {kebab(k): kebab(t) for k, t in v["synonyms"].items()}
    v["rev"] = defaultdict(list)  # tag -> its synonyms, for evidence
    for k, t in v["synonyms"].items():
        v["rev"][t].append(k)
    return v


def canon(t, v) -> str:
    k = kebab(t)
    return v["synonyms"].get(k, k)


def canon_list(tags, v) -> list[str]:
    return list(dict.fromkeys(c for t in tags if (c := canon(t, v))))


def family(tag: str, v) -> str | None:
    fam, sep, rest = tag.partition("-")
    return fam if sep and rest and fam in v["families"] else None


def name_part(tag: str, v) -> str:
    return tag.partition("-")[2] if family(tag, v) else tag


def known(tag: str, v) -> bool:
    return tag in v["tags"] or family(tag, v) is not None


# --- words and evidence -------------------------------------------------------------------------------------------

def stem(w: str) -> str:
    for suf, rep in (("ies", "y"), ("ing", ""), ("ed", ""), ("es", ""), ("s", "")):
        if w.endswith(suf) and not w.endswith("ss") and len(w) - len(suf) >= 3:
            w = w[:-len(suf)] + rep
            if suf in ("ing", "ed") and w[-1] == w[-2] and w[-1] not in "ls":  # logging -> log
                w = w[:-1]
            break
    return w[:-1] if len(w) > 4 and w.endswith("e") else w


def words(text: str) -> list[str]:
    return [stem(w) for w in re.findall(r"[a-z0-9]+", str(text).lower())]


def has(seq: list[str], phrase: list[str]) -> bool:
    n = len(phrase)
    return n > 0 and any(seq[i:i + n] == phrase for i in range(len(seq) - n + 1))


def evidence(note: dict, tag: str, v) -> tuple[float, list[str]]:
    """Weighted evidence of a tag in the note's fields: its name part, its synonyms; and the hits."""
    terms = [name_part(tag, v), *v["rev"].get(tag, [])]
    score, hits = 0.0, []
    for field, weight in WEIGHTS:
        if hit := next((t for t in terms if has(note["fields"][field], words(t))), None):
            score += weight
            hits.append(f"{field}: {hit}")
    return score, hits


# --- notes --------------------------------------------------------------------------------------------------------

def _scalar(s: str) -> str:
    s = s.strip()
    if s.startswith('"'):
        try:
            return json.JSONDecoder(strict=False).raw_decode(s)[0]
        except ValueError:
            return s
    if s.startswith("'"):
        return s[1:s.rfind("'")].replace("''", "'") if s.count("'") > 1 else s
    return re.split(r"\s#", s, maxsplit=1)[0].rstrip()


def _flow(s: str) -> list[str]:
    """A YAML flow list `[a, "b c", 'd']`."""
    items, i, s = [], 1, s.strip()
    while i < len(s) and s[i] != "]":
        if s[i] in " \t,":
            i += 1
        elif s[i] == '"':
            value, i = json.JSONDecoder(strict=False).raw_decode(s, i)
            items.append(value)
        elif s[i] == "'":
            j = i + 1
            while (k := s.find("'", j)) >= 0 and s[k + 1:k + 2] == "'":
                j = k + 2
            k = k if k >= 0 else len(s)
            items.append(s[i + 1:k].replace("''", "'"))
            i = k + 1
        else:
            m = re.compile(r"[^,\]]*").match(s, i)
            items.append(m.group().strip())
            i = m.end()
    return [x for x in items if x != ""]


def front_matter(text: str) -> dict | None:
    """{"lines": lines with their ends, "end": index of the closing ---, "keys": {key: (start, stop, value)}}."""
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].rstrip() != "---":
        return None
    end = next((j for j in range(1, len(lines)) if lines[j].rstrip() == "---"), None)
    if end is None:
        return None
    keys, i = {}, 1
    while i < end:
        m = _KEY.match(lines[i].rstrip("\r\n"))
        start, i = i, i + 1
        if not m:
            continue
        while i < end and lines[i][:1] in (" ", "\t", "-"):
            i += 1
        raw, block = (m.group(2) or "").strip(), [x.strip() for x in lines[start + 1:i]]
        if block and block[0].startswith("-"):
            value = [_scalar(x[1:]) for x in block if x.startswith("-") and x[1:].strip()]
        elif raw.startswith("["):
            value = _flow(raw)
        else:
            value = _scalar(raw) if raw else ""
        keys[m.group(1)] = (start, i, value)
    return {"lines": lines, "end": end, "keys": keys}


def as_list(value) -> list[str]:
    if isinstance(value, list):
        return [str(x) for x in value]
    return [x.strip() for x in str(value).split(",") if x.strip()]


def split_main(body: str, ends: list[str]) -> tuple[str, list[str]]:
    """(main text, titles of the ## sections from the first one in `ends` on), fenced code respected."""
    main, tail, fence = [], [], False
    for line in body.split("\n"):
        if line.lstrip().startswith("```"):
            fence = not fence
        elif not fence and line.startswith("## ") and (tail or line[3:].strip() in ends):
            tail.append(line[3:].strip())
        if not tail:
            main.append(line)
    return "\n".join(main), tail


def make_note(text: str, rel: str, v, bare: bool = False) -> dict | None:
    """The note's facts for the rules; None without front matter (unless `bare`: then the text is the body)."""
    fm = front_matter(text)
    if fm is None and not bare:
        return None
    meta = {k: val for k, (_, _, val) in fm["keys"].items()} if fm else {}
    body = "".join(fm["lines"][fm["end"] + 1:]) if fm else text
    stem_ = Path(rel).stem
    parts = rel.split("/")
    typ = (parts[0] if len(parts) > 1 else None) if v["type_from"] == "folder" else stem_.partition("-")[0] or None
    main, tail = split_main(body, v["main_text_ends_at"])
    desc = meta.get("description")
    if not isinstance(desc, str) or not desc:
        h1 = re.search(r"^# (.+)", body, re.M)
        summ = re.search(r"^## Summary[ \t]*\r?\n(?:[ \t]*\r?\n)*[ \t]*(?:[-*][ \t]+)?(.+)", body, re.M)
        desc = " ".join(m.group(1).strip() for m in (h1, summ) if m)
    kws = as_list(meta.get(v["keywords_key"], [])) if v["keywords_key"] else []
    parent = re.sub(r"^\[\[|\]\]$", "", str(meta.get("parent") or "").strip()).split("|")[0].strip()
    name = str(meta.get("name") or meta.get("id") or stem_)
    return {"rel": rel, "name": name, "type": typ, "tags": as_list(meta.get("tags", [])), "has_tags": "tags" in meta,
            "keywords": kws, "project": str(meta.get("project") or ""), "parent": parent,
            "main_words": len(re.findall(r"\w+", main)), "details_tail": "Details" in tail,
            "fields": {"name": words(name), "description": words(desc), "keywords": words(" ".join(kws)),
                       "main": words(main)}, "desc": desc, "main": main}


def load_notes(vault: Path, v) -> list[dict]:
    """Every *.md below the vault with front matter, except top-level . and _ entries and `exclude_paths`."""
    paths = []
    for e in sorted(vault.iterdir()):
        if e.name[0] not in "._":
            paths += sorted(e.rglob("*.md")) if e.is_dir() else [e] if e.suffix == ".md" else []
    out = []
    for p in paths:
        rel = p.relative_to(vault).as_posix()
        if not p.is_file() or any(rel.startswith(x) for x in v["exclude_paths"]):
            continue
        try:
            note = make_note(p.read_bytes().decode("utf-8"), rel, v)
        except (OSError, ValueError):  # unreadable, not UTF-8 or a broken quoted list: not a note for this tool
            continue
        if note:
            out.append(note)
    children = Counter(n["parent"] for n in out if n["parent"])
    for n in out:
        n["thin"] = n["main_words"] < THIN_WORDS and (children[n["name"]] > 0 or n["details_tail"])
    return out


def echoes(note: dict, v) -> set[str]:
    t = note["type"]
    return {kebab(t), *map(kebab, v["type_aliases"].get(t, []))} if t else set()


def all_echoes(notes: list[dict], v) -> set[str]:
    return {t for n in notes for t in echoes(n, v)}


# --- plan ---------------------------------------------------------------------------------------------------------

def prune(note: dict, tags: list[str], df: Counter, total: int, v, cap: int) -> tuple[list[str], dict, list]:
    """One pass of the rules over one note's canonical tags: (new tags, {tag: (term, kind)} demoted, reasons)."""
    reasons, demoted, spare, keep = [], {}, [], []
    echo = echoes(note, v)

    def demote(t: str, why: str) -> None:
        reasons.append(f"{t}: {why}")
        spare.append(t)
        if family(t, v) in v["entity_families"]:
            term = name_part(t, v)
            if not any(has(f, words(term)) for f in note["fields"].values()):
                demoted[t] = (term, "keywords" if v["keywords_key"] else "missing_from_body")

    for t in tags:
        if t in v["drop"]:
            reasons.append(f"{t}: in the drop list")
        elif t in echo:
            reasons.append(f"{t}: echoes the type {note['type']}")
        elif t in v["umbrellas"] and any(x != t and x.startswith(v["umbrellas"][t]) for x in tags):
            reasons.append(f"{t}: umbrella of {v['umbrellas'][t]}* present")
        elif t in v["families"] and t not in v["tags"]:
            reasons.append(f"{t}: bare family word")
        elif t not in v["tags"] and df[t] < v["family_min_df"]:
            demote(t, f"in {df[t]} notes < {v['family_min_df']}")
        else:
            keep.append(t)
    ranked = []
    for t in keep:
        e = evidence(note, t, v)[0]
        ranked.append((e + (1.0 if 3 <= df[t] <= 0.15 * total else 0.0), e, t))
    max_fam = max(1, int(v.get("max_per_family") or FAMILY_MAX))
    new, per_family = [], Counter()
    for score, e, t in sorted(ranked, key=lambda x: (-x[0], keep.index(x[2]))):
        fam = family(t, v)
        if note["thin"] and e == 0:
            demote(t, "no evidence in a short main text")
        elif len(new) >= cap:
            demote(t, f"over the cap of {cap} (score {score:g})")
        elif fam and per_family[fam] >= max_fam:
            demote(t, f"more than {max_fam} {fam}- tags")
        else:
            new.append(t)
            per_family[fam] += 1
    if tags and not new and spare:  # never empty, but drop/echo/umbrella tags never come back
        best = max(spare, key=lambda t: (evidence(note, t, v)[0], -spare.index(t)))
        new, _ = [best], demoted.pop(best, None)
        reasons.append(f"{best}: kept, the note keeps one tag")
    return [t for t in tags if t in new], demoted, reasons


def make_plan(notes: list[dict], v, cap: int) -> dict:
    """Prune to a fixed point (df falls as tags leave), so a fresh plan right after apply is empty."""
    cur = {n["rel"]: canon_list(n["tags"], v) for n in notes}
    acc = {n["rel"]: ({}, []) for n in notes}
    df0 = Counter(t for ts in cur.values() for t in ts)
    while True:
        df = Counter(t for ts in cur.values() for t in ts)
        changed = False
        for n in notes:
            new, demoted, reasons = prune(n, cur[n["rel"]], df, len(notes), v, cap)
            if new != cur[n["rel"]]:
                cur[n["rel"]], changed = new, True
                acc[n["rel"]][0].update(demoted)
                acc[n["rel"]][1].extend(reasons)
        if not changed:
            break
    entries = []
    for n in notes:
        new, (demoted, reasons) = cur[n["rel"]], acc[n["rel"]]
        if not n["has_tags"] or new == n["tags"]:
            continue
        have = {k.lower() for k in n["keywords"]}
        to_kw = [x for x, kind in demoted.values() if kind == "keywords" and x.lower() not in have]
        warnings = [f"missing_from_body: {x}" for x, kind in demoted.values() if kind == "missing_from_body"]
        warnings += [f"{k}_echo: {t}" for t in new for k in ("project", "parent") if n[k] and t == kebab(n[k])]
        entries.append({"path": n["rel"], "old": n["tags"], "new": new, "to_keywords": list(dict.fromkeys(to_kw)),
                        "warnings": warnings, "reasons": reasons})
    candidates = [{"tag": t, "df": d, "examples": [n["rel"] for n in notes if t in canon_list(n["tags"], v)][:3]}
                  for t, d in df0.most_common()
                  if d >= 3 and not known(t, v) and t not in v["drop"] and t not in all_echoes(notes, v)]
    return {"vocab": v["path"], "cap": cap, "notes": entries, "candidates": candidates}


def plan_summary(notes: list[dict], plan: dict) -> str:
    new = {e["path"]: e["new"] for e in plan["notes"]}
    before = [len(n["tags"]) for n in notes if n["tags"]]
    after = [len(new.get(n["rel"], n["tags"])) for n in notes if n["tags"]]
    return (f"notes changed: {len(plan['notes'])} of {len(notes)}\n"
            f"assignments: {sum(before)} -> {sum(after)}\n"
            f"median tags per tagged note: {median(before or [0]):g} -> {median(after or [0]):g}\n"
            f"moved to keywords: {sum(len(e['to_keywords']) for e in plan['notes'])}\n"
            f"vocabulary candidates (unknown, df >= 3): {len(plan['candidates'])}")


# --- audit --------------------------------------------------------------------------------------------------------

def audit(notes: list[dict], v) -> str:
    cap, tagged = v["cap"], [n for n in notes if n["tags"]]
    canon_of = {n["rel"]: canon_list(n["tags"], v) for n in notes}
    df = Counter(t for ts in canon_of.values() for t in ts)
    counts = [len(n["tags"]) for n in tagged] or [0]
    buckets = Counter(next(b for b, hi in (("1", 1), ("2", 2), ("3-5", 5), ("6-15", 15), ("16-50", 50),
                                           (">50", 10 ** 9)) if d <= hi) for d in df.values())
    syn = Counter(kebab(t) for n in notes for t in n["tags"] if kebab(t) in v["synonyms"])
    unknown = [(t, d) for t, d in df.most_common() if not known(t, v) and t not in all_echoes(notes, v)]
    singles = [t for t, d in df.items() if d == 1]
    type_echo = Counter(t for n in notes for t in canon_of[n["rel"]] if t in echoes(n, v))
    umbrella = sum(1 for ts in canon_of.values()
                   if any(t in v["umbrellas"] and any(x != t and x.startswith(v["umbrellas"][t]) for x in ts)
                          for t in ts))
    proj = Counter(t for n in notes for t in canon_of[n["rel"]] if n["project"] and t == kebab(n["project"]))
    par = Counter(t for n in notes for t in canon_of[n["rel"]] if n["parent"] and t == kebab(n["parent"]))
    over = [n for n in notes if len(canon_of[n["rel"]]) > cap]
    worst = sorted(tagged, key=lambda n: (-len(n["tags"]), n["rel"]))[:10]

    def top(c, k=8):
        return ", ".join(f"{t} ({d})" for t, d in (c.most_common(k) if isinstance(c, Counter) else c[:k])) or "-"

    return "\n".join([
        f"vocabulary: {v['path']} (cap {cap})",
        (f"notes: {len(notes)}, with tags: {len(tagged)}, assignments: {sum(len(n['tags']) for n in notes)}, "
         f"distinct tags: {len(df)}"),
        f"tags per tagged note: median {median(counts):g}, max {max(counts)}",
        "df buckets: " + ", ".join(f"{b}: {buckets[b]}" for b in ("1", "2", "3-5", "6-15", "16-50", ">50")),
        f"singletons: {len(singles)} ({', '.join(sorted(singles)[:10]) or '-'})",
        f"unknown tags: {len(unknown)}: {top(unknown)}",
        f"synonyms used: {sum(syn.values())}: {top(syn)}",
        f"type echoes: {sum(type_echo.values())}: {top(type_echo)}",
        f"notes with an umbrella and its family: {umbrella}",
        f"project echoes (report only): {sum(proj.values())}: {top(proj)}",
        f"parent echoes (report only): {sum(par.values())}: {top(par)}",
        f"notes over the cap: {len(over)}",
        "top offenders:", *[f"  {len(n['tags']):3d}  {n['rel']}" for n in worst]])


# --- apply --------------------------------------------------------------------------------------------------------

def flow(items: list[str]) -> str:
    """A flow list with memo's quoting: plain when safe, else a JSON string."""
    return "[" + ", ".join(x if _PLAIN_ITEM.fullmatch(x) and x.lower() not in _YAML_WORDS
                           else json.dumps(x, ensure_ascii=False) for x in items) + "]"


def rewrite(text: str, new: list[str], to_kw: list[str], kw_key: str | None) -> str:
    """The text with only the tags entry (and the keywords entry) replaced."""
    fm = front_matter(text)
    lines, keys = fm["lines"], fm["keys"]
    s, e, _ = keys["tags"]
    nl = "\r\n" if lines[e - 1].endswith("\r\n") else "\n"
    repl = {s: (e, [f"tags: {flow(new)}{nl}"])}
    if kw_key and to_kw:
        if kw_key in keys:
            ks, ke, old = keys[kw_key]
            old = as_list(old)
            have = {x.lower() for x in old}
            repl[ks] = (ke, [f"{kw_key}: {flow(old + [x for x in to_kw if x.lower() not in have])}{nl}"])
        else:
            repl[s][1].append(f"{kw_key}: {flow(to_kw)}{nl}")
    for start in sorted(repl, reverse=True):
        stop, block = repl[start]
        lines[start:stop] = block
    return "".join(lines)


def write_atomic(path: Path, text: str) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.stem}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(text.encode("utf-8"))
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


@contextmanager
def vault_lock(vault: Path):
    """Exclusive lock: flock on the vault folder (memo's lock) on POSIX; a temp lock file on Windows."""
    if os.name == "nt":
        import msvcrt
        key = hashlib.sha1(str(vault.resolve()).lower().encode()).hexdigest()[:16]
        with open(Path(tempfile.gettempdir()) / f"vault-tags-{key}.lock", "a+b") as f:
            for tries in range(60):  # LK_LOCK itself retries for ~10 s: about 10 minutes in all
                try:
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
                    break
                except OSError:
                    if tries == 59:
                        raise
            try:
                yield
            finally:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fd = os.open(vault, os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)


def sync_index(path: Path, done: list[dict], v) -> bool:
    """Replace the trailing `[tags]` of each changed note's INDEX line; other items there (a project) stay."""
    text = original = path.read_bytes().decode("utf-8")
    for e in done:
        rx = re.compile(rf"^(- \[\[{re.escape(Path(e['path']).stem)}\]\].*?)(?: \[([^\[\]]*)\])?([ \t]*\r?)$", re.M)
        if m := rx.search(text):
            old = {*e["old"], *canon_list(e["old"], v), *e["new"]} - {e.get("project", "")}  # CAM appends the project
            items = e["new"] + [x.strip() for x in (m.group(2) or "").split(",") if x.strip() and x.strip() not in old]
            line = m.group(1) + (f" [{', '.join(items)}]" if items else "") + m.group(3)
            text = text[:m.start()] + line + text[m.end():]
    if text != original:
        write_atomic(path, text)
    return text != original


def git(vault: Path, *args: str) -> subprocess.CompletedProcess:
    kw = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if os.name == "nt" else {}
    try:
        return subprocess.run(["git", "-C", str(vault), *args], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", check=False, **kw)
    except FileNotFoundError:  # no git: nothing to commit
        return subprocess.CompletedProcess(args, 1, "", "git not found")


def apply(vault: Path, plan: dict, v, commit: bool) -> str:
    done, skipped, files = [], [], []
    if not plan["notes"]:
        return "notes rewritten: 0 (empty plan)"
    with vault_lock(vault):
        top = git(vault, "rev-parse", "--show-toplevel").stdout.strip() if commit else ""
        is_git = bool(top) and Path(top).resolve() == vault.resolve()  # never commit into an enclosing repo
        planned = [e["path"] for e in plan["notes"]] + ["INDEX.md"] * bool(v["sync_index"] and (vault / "INDEX.md").is_file())
        if is_git and (dirty := git(vault, "status", "--porcelain", "--", *planned).stdout.strip()):
            # uncommitted edits in these files (memo's save never commits) get their own commit first, so that
            # reverting the tag commit undoes only the tags
            msg = f"vault: checkpoint before tag pruning ({len(dirty.splitlines())} files)"
            for args in (("add", "--", *planned), ("commit", "-q", "-m", msg, "--", *planned)):
                if (r := git(vault, *args)).returncode:
                    sys.exit(f"git {args[0]} failed: {r.stderr.strip()}")
        for e in plan["notes"]:
            p = vault / e["path"]
            try:
                text = p.read_bytes().decode("utf-8")
            except (OSError, UnicodeDecodeError):
                skipped.append(f"{e['path']}: cannot read")
                continue
            fm = front_matter(text)
            if not fm or "tags" not in fm["keys"] or as_list(fm["keys"]["tags"][2]) != e["old"]:
                skipped.append(f"{e['path']}: changed since planning")
                continue
            new_text = rewrite(text, e["new"], e["to_keywords"], v["keywords_key"])
            if new_text != text:
                write_atomic(p, new_text)
                done.append({**e, "project": str((fm["keys"].get("project") or (0, 0, ""))[2])})
                files.append(e["path"])
        if done and v["sync_index"] and (vault / "INDEX.md").is_file() and sync_index(vault / "INDEX.md", done, v):
            files.append("INDEX.md")
        out = [f"notes rewritten: {len(done)}", *[f"skipped {x}" for x in skipped]]
        if commit and files:
            if not is_git:
                out.append("the vault is not the top of a git work tree: nothing committed")
            else:
                msg = f"tags: prune to {plan['cap']} per note ({len(done)} notes)"
                for args in (("add", "--", *files), ("commit", "-q", "-m", msg, "--", *files)):
                    if (r := git(vault, *args)).returncode:
                        sys.exit(f"git {args[0]} failed: {r.stderr.strip()}")
                out.append(f"committed: {msg}")
    return "\n".join(out)


# --- new contexts: suggest and gaps -------------------------------------------------------------------------------

def terms(text: str, name: str = "", exclude=frozenset()) -> dict[str, str]:
    """Salient terms {stemmed key: kebab surface}: hyphen or underscore compounds of the text (names of things),
    unigrams of >= 4 letters, and pairs of adjacent parts of a note name (multi-word names); ticket keys,
    versions, paths, file names, stopwords and `exclude` filtered."""
    out = {}
    clean = _NOISE.sub(" ", text).lower()
    for w in re.findall(r"(?<![\w-])[a-z][a-z0-9]*(?:[-_][a-z][a-z0-9]*)+(?![\w-])", clean):  # named things:
        parts = re.split(r"[-_]", w)  # pixel-utils, siemens_pure, io-client
        if len(parts) <= 3 and not any(x in exclude for x in (w, w.replace("_", "-"))):
            out.setdefault(" ".join(map(stem, parts)), w.replace("_", "-"))
    for w in re.findall(r"[a-z][a-z0-9]*", clean):
        if len(w) >= 4 and w.isalpha() and w not in STOP and w not in exclude:
            out.setdefault(stem(w), w)
    parts = re.findall(r"[a-z0-9]+", _NOISE.sub(" ", name).lower())
    for a, b in pairwise(parts):
        if all(x.isalpha() and len(x) >= 3 and x not in STOP and x not in exclude for x in (a, b)):
            out.setdefault(f"{stem(a)} {stem(b)}", f"{a}-{b}")
    return out


def covered_words(notes: list[dict], v) -> set[str]:
    tags = set(v["tags"]) | set(v["synonyms"]) | set(v["families"]) | set(v["drop"]) | all_echoes(notes, v)
    tags |= {t for n in notes for t in canon_list(n["tags"], v)}
    return {w for t in tags for w in words(name_part(t, v))}


def covered_names(notes: list[dict], v) -> set[str]:
    """Whole tags and their name parts (`tool-git` -> also `git`), for compounds such as `io-client`."""
    tags = set(v["tags"]) | set(v["synonyms"]) | set(v["drop"]) | {t for n in notes for t in canon_list(n["tags"], v)}
    return tags | {name_part(t, v) for t in tags}


def is_covered(key: str, surface: str, words_: set[str], names: set[str]) -> bool:
    """A compound is covered only as a whole; a single word when a tag holds it."""
    return surface in names if "-" in surface else all(w in words_ for w in key.split())


def project_words(notes: list[dict]) -> set[str]:
    return {w for n in notes if n["project"] for w in [kebab(n["project"]), *re.split(r"[-_. ]+", n["project"].lower())]}


def note_terms(n: dict, exclude) -> dict[str, str]:
    name = n["name"]
    if n["type"] and name.startswith(n["type"] + "-"):  # CAM: the id prefix is the type, not a term
        name = name[len(n["type"]) + 1:]
    return terms(" ".join([name.replace("-", " "), n["desc"], *n["keywords"]]), name, exclude)


def skip_context(n: dict) -> bool:
    """Archived notes and skill registries say nothing about new contexts."""
    return n["rel"].startswith("archive/") or n["name"].startswith("skills-registry")


def suggest(notes: list[dict], v, text: str) -> dict:
    draft = make_note(text, "", v, bare=True)
    others = [n for n in notes if n["name"] != draft["name"] and not skip_context(n)]
    pool = {t for t in v["tags"] if t not in v["drop"]}
    pool |= {t for n in notes for t in canon_list(n["tags"], v) if family(t, v)}
    ranked = sorted(((*evidence(draft, t, v), t) for t in pool), key=lambda x: (-x[0], x[2]))
    max_fam = max(1, int(v.get("max_per_family") or FAMILY_MAX))
    picked, per_family = [], Counter()
    for score, hits, t in ranked:
        fam = family(t, v)
        if score > 0 and len(picked) < v["cap"] and not (fam and per_family[fam] >= max_fam):
            picked.append({"tag": t, "score": score, "evidence": hits})
            per_family[fam] += 1
    uncovered = []
    if len(picked) < 2:
        exclude, cover, names = project_words(notes), covered_words(notes, v), covered_names(notes, v)
        mine = terms(" ".join([draft["desc"], *draft["keywords"], draft["main"]]), draft["name"], exclude)
        seen = {n["rel"]: note_terms(n, exclude) for n in others}
        for key, surface in mine.items():
            if is_covered(key, surface, cover, names):
                continue
            hits = [rel for rel, ts in seen.items() if key in ts]
            if len(hits) >= 2:
                uncovered.append({"term": surface, "suggested": surface, "df": len(hits), "examples": hits[:3]})
        uncovered = sorted(uncovered, key=lambda x: (-x["df"], x["term"]))[:5]
    return {"tags": picked, "uncovered": uncovered}


def gaps(notes: list[dict], v, top: int = 20) -> list[dict]:
    exclude, cover, names = project_words(notes), covered_words(notes, v), covered_names(notes, v)
    by_term, surface = defaultdict(list), {}
    for n in notes:
        if skip_context(n):
            continue
        for key, s in note_terms(n, exclude).items():
            if not is_covered(key, s, cover, names):
                by_term[key].append(n)
                surface.setdefault(key, s)
    out = []
    for key, ns in by_term.items():
        parents = {n["parent"] for n in ns if n["parent"]}
        projects = {n["project"] for n in ns if n["project"]}
        if len(ns) >= 3 and (len(parents) >= 2 or len(projects) >= 2):
            out.append({"term": surface[key], "df": len(ns), "groups": max(len(parents), len(projects)),
                        "examples": [n["rel"] for n in ns[:3]]})
    # names of things (compounds) first: a frequent plain word is more often prose than a new context
    return sorted(out, key=lambda x: ("-" not in x["term"], -x["df"], -x["groups"], x["term"]))[:top]


# --- command line -------------------------------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # JSON and reports keep non-ASCII text, also on Windows pipes
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("audit", "plan", "apply", "suggest", "gaps"):
        p = sub.add_parser(name)
        p.add_argument("vault", type=Path)
        if name == "apply":
            p.add_argument("plan", type=Path)
            p.add_argument("--commit", action="store_true", help="one git commit of the changed files")
        p.add_argument("--vocab", help="the vocabulary JSON (default: see the lookup above)")
        if name == "plan":
            p.add_argument("--cap", type=int, help="tags per note (default: the vocabulary's cap)")
            p.add_argument("-o", "--out", type=Path, help="write the plan here (default: stdout, summary on stderr)")
        if name == "suggest":
            p.add_argument("--file", type=Path, help="the note text (default: stdin)")
        if name == "gaps":
            p.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    vault = a.vault.expanduser().resolve()
    if not vault.is_dir():
        sys.exit(f"not a folder: {vault}")
    if a.cmd == "apply":
        plan = json.loads(a.plan.read_text(encoding="utf-8"))
        vocab = a.vocab or (plan.get("vocab") if Path(plan.get("vocab") or "").is_file() else None)
        print(apply(vault, plan, load_vocab(vault, vocab), a.commit))
        return 0
    v = load_vocab(vault, a.vocab)
    notes = load_notes(vault, v)
    if a.cmd == "audit":
        print(audit(notes, v))
    elif a.cmd == "plan":
        plan = make_plan(notes, v, a.cap or v["cap"])
        text = json.dumps(plan, indent=1, ensure_ascii=False) + "\n"
        if a.out:
            a.out.write_text(text, encoding="utf-8")
            print(plan_summary(notes, plan))
        else:
            sys.stdout.write(text)
            print(plan_summary(notes, plan), file=sys.stderr)
    elif a.cmd == "suggest":
        text = a.file.read_text(encoding="utf-8") if a.file else sys.stdin.read()
        print(json.dumps(suggest(notes, v, text), indent=1, ensure_ascii=False))
    else:
        found = gaps(notes, v)
        print(json.dumps(found, indent=1, ensure_ascii=False) if a.json else "\n".join(
            f"{g['df']:4d}  {g['term']:<28} {', '.join(g['examples'])}" for g in found) or "no gaps")
    return 0


if __name__ == "__main__":
    sys.exit(main())
