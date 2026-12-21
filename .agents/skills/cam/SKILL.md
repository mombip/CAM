---
name: cam
description: >-
  Common Agents Memory (CAM) protocol for persistent, low-token, cross-project
  multi-agent memory inside `~/.cam/` (overridable via `CAM_VAULT`). Use at
  session start, before broad codebase searches, when recording durable
  cross-project standards/architectural/domain/bug findings, and before ending
  a session or handing off to another AI agent.
---

# CAM — Common Agents Memory Protocol

CAM gives multiple AI agents (Claude Code, Google Antigravity, Codex, and other
MCP/skill-compatible agents) a **shared, cross-project**, Git-friendly,
low-token memory vault in **`~/.cam/`** (overridable via `CAM_VAULT`), so every
project benefits from your accumulated standards, patterns, decisions, and fixes.

## Hard Limits (Non-Negotiable)

| File | Max Lines | Purpose |
| :--- | :--- | :--- |
| `~/.cam/INDEX.md` | **< 100 lines** | Compact master table of contents (one bullet per note) |
| `~/.cam/handoff-current.md` | **< 60 lines** | Rolling session state for instant agent handoff |
| `~/.cam/<prefix>-<slug>.md` | **< 80 lines** | One atomic topic per note with YAML frontmatter |

- **Progressive Disclosure Only:** NEVER dump, concatenate, or recursively list
  all files in `~/.cam/`. Read only `INDEX.md`, `handoff-current.md`, and the
  specific notes returned by search or `[[note-id]]` wikilinks.
- **No Secrets or Noise:** Never store API keys, credentials, raw chat logs,
  temporary command outputs, or copied source files in `~/.cam/`.

---

## 1. Session Start

Before exploring the workspace or running broad searches:

1. Check the `SessionStart` injected context (or call `cam_get` on `INDEX.md`
   and `handoff-current.md`).
2. Follow **only** the `[[note-id]]` wikilinks relevant to the current task
   using `cam_get`.

---

## 2. Search Before Scanning

Always query CAM memory before running broad repository-wide searches.

### Primary: Built-In Hybrid `cam` MCP Server (Zero-Dependency + Automatic QMD Fusion)

The bundled `cam` MCP server (`scripts/cam_mcp.py`) runs with zero external
dependencies on `~/.cam/` and **automatically blends `@tobilu/qmd` semantic
vector search** whenever QMD is running at `http://localhost:8181/mcp`
(collection `cam`):

1. **Hybrid Search (`cam_search`):**
   Call `cam_search` with `query` (and optional `terms`, `tags`, `prefix`, or
   `project`). It searches **all projects + global standards**, gently boosts
   notes matching the current project, fuses QMD vector hits when QMD is
   online, and expands 1-hop `[[note-id]]` graph neighbors — returning at most
   6 compact lines.
2. **Targeted Retrieval (`cam_get`):**
   Call `cam_get` with the returned `note_id` (or `[[note-id]]`) to read only
   the 1–3 specific notes you need.
3. *(Optional)* If the standalone `qmd` MCP server is also registered directly,
   `qmd_search`, `qmd_vector_search`, and `qmd_get` operate on the exact same
   `~/.cam/` vault.

### CLI & Zero-Dependency Fallback (When MCP Is Unavailable)

If MCP tools are unavailable in a shell or subagent, fall back immediately:

1. **Built-in Hybrid CLI (`scripts/cam_recall.py`):**
   ```bash
   python scripts/cam_recall.py "<question or keywords>"
   python scripts/cam_recall.py --tags auth,session --prefix dec
   ```
2. **Scan `~/.cam/INDEX.md` first** for matching summaries and `[tags]`.
3. **Search by YAML frontmatter tags:**
   ```bash
   rg -n "^tags:.*\b<tag>\b" ~/.cam/
   # POSIX grep fallback:
   grep -rnE "^tags:.*<tag>" ~/.cam/
   ```
4. **Traverse `[[note-id]]` wikilinks / backlinks:**
   ```bash
   rg -n "\[\[<note-id>\]\]" ~/.cam/
   # POSIX grep fallback:
   grep -rn "\[\[<note-id>\]\]" ~/.cam/
   ```
5. **Search by keyword (matching filenames only first to save tokens):**
   ```bash
   rg -il "<keyword>" ~/.cam/
   # POSIX grep fallback:
   grep -ril "<keyword>" ~/.cam/
   ```
6. Read only the matched `~/.cam/<prefix>-<slug>.md` files (1–3 notes at a time).

---

## 3. Write & Curate Atomic Notes

Record durable discoveries that will help future sessions **across all your
projects**: cross-project standards, reusable architecture patterns,
non-obvious decisions, tricky bug root causes, or core domain rules.

### Naming Prefixes

Every topic note lives at `~/.cam/<prefix>-<slug>.md` (lowercase kebab-case):

- `arch-` — System design, reusable patterns, data flows, module boundaries.
- `dec-` — Architectural decisions, trade-offs, rejected alternatives.
- `con-` — Cross-project or repo conventions, standards, workflow rules.
- `bug-` — Root causes, subtle regressions, environment quirks, verified fixes.
- `dom-` — Core domain logic, business rules, state machines, edge cases.

### Required Note Schema (< 80 Lines)

```markdown
---
id: <prefix>-<slug>
project: global
aliases: [optional-synonym, alternate-language-term]
tags: [tag-one, tag-two]
links: [related-note-id]
source_files: [optional/path/to/file]
updated: YYYY-MM-DD
---

# <Concise Topic Title>

<Tight, high-signal facts, constraints, and rationale. Prefer bullets over prose.>

## Details
- Reference related notes inline using `[[related-note-id]]`.
- Point to authoritative files rather than pasting large code blocks.
```

Set `project: global` for reusable cross-project standards/lessons, or
`project: <repo-name>` for repo-specific facts (still searchable from any
project!). `aliases:` is optional and boosts zero-dependency BM25F recall for
synonyms, acronyms, and non-English query terms (omitted when empty).

### Tags

Follow the vault vocabulary in `~/.cam/tags.json` (initialized from
`templates/tags.json` when missing):

- **Budget & Content Grounding:** At most **6 tags** (`cap` in `tags.json`,
  typically 2–4) per note, and at most **3 tags from the same family**
  (`max_per_family`). Every tag **must** reflect actual subject matter in the
  note's content — pick only areas, kinds, or entities discussed in the file
  that an agent filters by (`--tags` / `tags:`).
- **Names:** Lowercase kebab-case — either a bare area tag from `tags.json`
  (e.g. `auth`, `testing`, `security`) or `<family>-<name>` using one of the 13
  families (plus any domain families declared in `tags.json`):
  - *Entity families* (when pruned by `cam_tags.py`, reported as
    `missing_from_body` warnings in the plan if absent from the note text so
    you can fold useful terms into the body): `tool-`, `service-`, `module-`,
    `app-`, `skill-`, `method-`.
  - *Kind families* (dropped when pruned, never moved to body): `coding-`,
    `pitfall-`, `idea-`, `practise-`, `constraint-`, `rule-`, `git-`.
  - Always name a specific thing (`rule-commit-style`, `tool-pytest`), **never**
    the bare family word (`rule`, `tool`, `pitfall`).
- **Never a tag:**
  - The note's prefix/type or a synonym of it (`type_aliases`: e.g.
    `architecture` on `arch-`, `decision`/`adr` on `dec-`, `convention` on
    `con-`, `bug`/`fix`/`gotcha` on `bug-`, `domain` on `dom-`).
  - Provenance (imports or tool runs — Git history records provenance, never
    tags).
  - Relations between notes (use `links:` / `[[note-id]]`) or one-off exact
    terms, IDs, or versions (keep them in the note body or `aliases:`).
- **Search behavior:** `cam_search` / `cam_recall.py` indexes family tags by
  their name part only (`tool-git` → `git`) so generic family prefixes do not
  flood search, while `--tags` / `tags:` filtering remains exact on full tags.
- **New tags:** Only add a new tag to `~/.cam/tags.json` when no existing tag
  fits **and** it applies to at least 2–3 notes (preferring reusable cross-note
  topics over one-off terms); give it a one-line meaning and propose it to the
  user before adding.
- **Tag hygiene CLI (`cam_tags.py`, Python 3.10+):** Zero-dependency tool with
  `audit`, `plan`, `apply`, `suggest`, and `gaps` (bundled at
  `scripts/cam_tags.py`, `~/.claude/plugins/cam/scripts/cam_tags.py`,
  `~/.gemini/config/plugins/cam/scripts/cam_tags.py`, or
  `.claude/cam/scripts/cam_tags.py`; takes `<vault>` positionally and reads
  `<vault>/tags.json`, falling back to `vocab-general.json` beside the script):
  - *Clean an existing vault:* run `python <cam_tags.py> audit ~/.cam`, then
    `python <cam_tags.py> plan ~/.cam -o /tmp/cam-tag-plan.json` (or a scratch
    path outside your repo), review a sample of planned changes and any
    `missing_from_body` warnings (editing `new` lists where judgment differs),
    confirm the plan summary with the user, then run
    `python <cam_tags.py> apply ~/.cam /tmp/cam-tag-plan.json --commit`
    (creates a checkpoint commit first for any uncommitted edits in changed
    files, then one commit for the tag pruning and `INDEX.md` sync; undo with
    `git -C ~/.cam revert <commit>`).
  - *Suggest & discover gaps:* run
    `python <cam_tags.py> suggest ~/.cam --file <note.md>` (or stdin) for
    evidence-ranked tags, and `python <cam_tags.py> gaps ~/.cam` to surface
    frequent uncovered terms — propose new tags (family or bare area + one-line
    meaning) to the user before adding them to `~/.cam/tags.json`.

### Curation Rules

1. **Use `cam_save` MCP tool** (preferred): validates the `<80`-line limit,
   normalizes and caps `tags:` per `~/.cam/tags.json` (dropping type echoes,
   bare family words, and overflow with a warning), normalizes `links:` and
   drops non-existent frontmatter targets (always verify target IDs in
   `INDEX.md` or via `cam_search` before linking), updates `~/.cam/INDEX.md`
   automatically, and triggers `qmd update` if QMD is installed.
2. **Stay Atomic (< 80 lines):** If a note grows past ~70 lines, split it into
   two focused notes linked with `[[note-id]]`.
3. **Update Existing Notes First:** Prefer editing an existing note and bumping
   its `updated: YYYY-MM-DD` date over creating near-duplicate notes.
4. **Keep `~/.cam/INDEX.md` in Sync (< 100 lines):**
   One bullet per note: `- [[note-id]] — <1-line summary> [tag1, tag2]`.
   If `INDEX.md` approaches 95 lines, merge or prune obsolete notes.

---

## 4. Session End / Agent Switch

Before ending a session or handing off to another agent, call **`cam_handoff`**
(or update `~/.cam/handoff-current.md`, strictly **< 60 lines**) using these
exact 5 sections:

```markdown
# Handoff — Current Session State

## Active Goal
- <1–2 lines stating the concrete objective and project in progress>

## Recent Changes
- <Bulleted summary of files modified or decisions made>

## Verification Status
- <Tests/builds/checks run and their pass/fail status, or "Not yet run">

## Next Concrete Step
- <The single most actionable next step for the resuming agent>

## Relevant Links ([[note-id]])
- [[note-id]] — <why it matters for the next step>
```

Keep handoffs factual, concise, and self-contained so the next agent can resume
without reading prior chat transcripts.

---

## 5. Live Multi-Agent Orchestration with `agent-desk` (`desk`)

When coordinating parallel sessions or cross-model tasks between **Claude Code**
(`claude`), **Google Antigravity** (`agy`), or **Codex** via `agent-desk`:

### Clear Separation of Concerns
- **`agent-desk` (`desk`, CLI-first, 0 baseline context tokens):** Owns live
  ephemeral coordination — task dispatch (`desk delegate`), warm worker reuse
  (`desk workers` → `--reuse`), exclusive file/glob write leases (`desk lease`
  + `PreToolUse` `desk hook-guard` preventing concurrent edit collisions on
  shared manifests or source globs), non-stopping worker recovery
  (`KIND:ERROR` / `KIND:NEED_DATA`), and the live monitor UI (`desk ui`).
- **`CAM` (`~/.cam/` + `cam` MCP / `qmd`):** Owns durable knowledge — system
  architecture, cross-project & repo conventions, module maps, verified bug
  root causes, and rolling session handoffs (`INDEX.md` + `handoff-current.md`).

### Token-Minimized Delegation Protocol (`<= 40 tokens` / `<= 300 chars`)
1. **Recall Before Dispatch:** Before calling `desk delegate`, check
   `~/.cam/INDEX.md` or `cam_search` so your compact delegation references
   exact `PTR:<path#Lstart-end>` code slices and `[[note-id]]` memory slugs
   rather than pasting background prose into `--title` / `--msg`.
2. **Lease Before Parallel Edits:** Claim explicit file/glob write leases
   (`desk lease "<glob>" --task <T-id>`) before parallel `implement` work, and
   delegate cross-model `code_review`, `hole_hunt`, `critique`, or isolated
   module `implement` tasks between `claude` and `agy`.
3. **Promote Durable Findings After Verdict:** When a delegated task returns a
   verdict or uncovers a root cause/architectural constraint, promote the
   distilled lesson into `~/.cam/<prefix>-<slug>.md` via `cam_save` (<80 lines;
   updates `INDEX.md` and triggers `qmd update` when QMD is installed) and
   refresh `~/.cam/handoff-current.md` via `cam_handoff`.
