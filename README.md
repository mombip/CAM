# CAM — Common Agents Memory

**CAM** (**Common Agents Memory**) is a general-purpose, project-agnostic,
**global-first** memory plugin that gives multiple AI agents (**Claude Code**,
**Google Antigravity**, **Codex**, and other MCP/skill-compatible agents) a
shared, persistent, low-token memory vault in **`~/.cam/`** (overridable via
`CAM_VAULT`).

Because all projects share one clean `~/.cam/` vault (with optional `project:`
frontmatter tags and gentle project-aware ranking boost), **every project
benefits from standards, decisions, architecture patterns, and bug fixes
learned in your other projects**.

---

## Core Design Principles

1. **Global Shared Memory (`~/.cam/`), Project-Aware Ranking:**
   One Git-backed Markdown vault at `~/.cam/` shared across all repositories and
   agents. Searches span all projects + global standards while gently boosting
   notes tagged for the current repository. (Set `CAM_VAULT` or `--local-vault`
   if you ever want a repo-local `.cam/` vault.)
2. **Zero-Dependency Built-In MCP + Seamless `@tobilu/qmd` Hybrid Fusion:**
   CAM ships an internal, stdlib-only Python MCP server (`scripts/cam_mcp.py`)
   that works out of the box with **zero `npm`/`pip` dependencies** (BM25F +
   1-hop `[[note-id]]` wikilink graph). When `@tobilu/qmd` is running on
   `http://localhost:8181/mcp`, `cam_search` **automatically fuses QMD semantic
   vector hits** over the exact same `~/.cam/` files — zero migration, seamless
   switching anytime.
3. **Small Context Footprint (Progressive Disclosure):**
   Agents never dump `~/.cam/` into context. `SessionStart` hooks inject only
   `INDEX.md` (<100 lines) and `handoff-current.md` (<60 lines) once at session
   startup — without intercepting or slowing down `run_command` / `Bash` calls.
4. **Atomic, Obsidian-Compatible Markdown Notes (<80 Lines Each):**
   Plain Markdown files with YAML frontmatter (Obsidian Properties & Tags) and
   `[[note-id]]` wikilinks (including `[[note-id|Alias]]` and
   `[[note-id#Section]]`) — open `~/.cam` directly as an Obsidian vault, versioned
   in Git (`.obsidian/workspace*.json` is gitignored automatically).

---

## Repository & Plugin Layout

```text
CAM/
├── AGENTS.md                        # Unified entry instructions (canonical)
├── CLAUDE.md                        # Claude Code entry mirror
├── GEMINI.md                        # Gemini / Antigravity entry mirror
├── .mcp.json                        # Built-in zero-dependency hybrid CAM MCP config
├── .claude-plugin/
│   ├── marketplace.json             # Claude Code marketplace manifest (direct GitHub install)
│   └── plugin.json                  # Root Claude Code plugin manifest (skills, hooks, MCP)
├── hooks/
│   └── hooks.json                   # Claude Code SessionStart / SubagentStart / PreToolUse hooks
├── .claude/
│   ├── .claude-plugin/plugin.json   # Workspace Claude Code plugin manifest ("name": "cam")
│   └── skills/cam/SKILL.md          # Canonical CAM skill protocol
├── .agents/
│   └── skills/cam/SKILL.md          # Antigravity & Open Agent Standard (Codex) skill
├── antigravity-plugin/              # Self-contained Antigravity plugin bundle
│   ├── plugin.json
│   ├── hooks.json
│   ├── mcp_config.json
│   ├── rules/AGENTS.md
│   └── skills/cam/SKILL.md
├── templates/                       # Vault & config templates (INDEX.md, handoff, note, tags.json, MCP)
├── scripts/
│   ├── cam_paths.py                 # Shared vault (`~/.cam` / `CAM_VAULT`) & project detection
│   ├── cam_mcp.py                   # Zero-dep stdlib MCP server (`cam_search`, `cam_get`, `cam_save`, `cam_handoff`) + QMD fusion
│   ├── cam_recall.py                # Zero-dep BM25F + 1-hop wikilink + optional QMD hybrid CLI
│   ├── cam_tags.py / .sh            # Zero-dep tag hygiene CLI (`audit`, `plan`, `apply`, `suggest`, `gaps`)
│   ├── vocab-general.json           # Fallback general tag vocabulary (synced with `templates/tags.json`)
│   ├── cam_ui.py / .sh              # Local Memory Navigator web service (Tree + 6 D3 Graph/Group Views + Reader)
│   ├── cam_ui_html.py               # Self-contained frontend for CAM Memory Navigator
│   ├── cam_git.py                   # Automatic vault Git commits & remote backup/sync CLI
│   ├── cam_hook.py                  # Dual-agent lifecycle hook (Claude Code & Antigravity)
│   ├── install_cam.py / .sh         # One-command global/workspace installer & safe `--uninstall`
│   ├── init_cam.py / .sh            # `~/.cam/` vault initializer & atomic note scaffolder
│   ├── qmd_sync.py / .sh            # Optional `@tobilu/qmd` collection, update, embed & HTTP daemon helper
│   └── validate_cam.py              # Vault linter (line limits, frontmatter, index, wikilinks)
└── tests/
    └── test_cam.py                  # Zero-dependency unittest suite
```

---

## Quick Start

### Install Directly from GitHub (Recommended — Global Setup Once)

Replace `<owner>` with your GitHub username or organization (e.g., `my-org/CAM`).
Global install initializes `~/.cam/` (with `git init`), bundles the
zero-dependency `cam_mcp.py` + `cam_hook.py` runtime, and wires Claude Code,
Google Antigravity, and Codex / Open Agent Standard in one step:

#### Option 1: One-Command Install (No Permanent Clone)

**macOS / Linux (`bash`):**
```bash
TMP_CAM="$(mktemp -d)" \
  && git clone --depth 1 https://github.com/<owner>/CAM.git "$TMP_CAM" \
  && python3 "$TMP_CAM/scripts/install_cam.py" --global \
  && rm -rf "$TMP_CAM"
```

**Windows (`PowerShell`):**
```powershell
$tmp = Join-Path $env:TEMP ("cam-" + [guid]::NewGuid())
git clone --depth 1 https://github.com/<owner>/CAM.git $tmp
python "$tmp\scripts\install_cam.py" --global
Remove-Item -Recurse -Force $tmp
```

#### Option 2: Clone Once and Keep Updated

```bash
git clone https://github.com/<owner>/CAM.git ~/.cam-plugin
python3 ~/.cam-plugin/scripts/install_cam.py --global

# Later, update CAM anytime:
git -C ~/.cam-plugin pull --ff-only
python3 ~/.cam-plugin/scripts/install_cam.py --global
```

#### Option 3: Native Claude Code Marketplace Install (Direct from GitHub)

```bash
claude plugin marketplace add https://github.com/<owner>/CAM.git
claude plugin install cam@cam
```

> **Tip:** To avoid splitting memories between `~/.cam/` and Claude Code's
> built-in auto-memory, set `"autoMemoryEnabled": false` in
> `~/.claude/settings.json`.

#### Option 4: Install Skill via Open Agent Skills CLI (`npx skills`)

```bash
npx skills add <owner>/CAM
```

#### Option 5: Initialize `~/.cam/` Standalone Without Cloning

```bash
# macOS / Linux
curl -fsSL https://raw.githubusercontent.com/<owner>/CAM/main/scripts/init_cam.py | python3 -
```

```powershell
# Windows PowerShell
irm https://raw.githubusercontent.com/<owner>/CAM/main/scripts/init_cam.py | python -
```

---

### What Global Install Sets Up

Running `python scripts/install_cam.py --global` configures:
- **Shared Cross-Project Vault:** `~/.cam/` (`INDEX.md`, `handoff-current.md`, `tags.json`, `.gitignore`, and local `git init`)
- **Claude Code:** `~/.claude/skills/cam/SKILL.md` and `~/.claude/plugins/cam/` (self-contained `cam_mcp.py`, `cam_hook.py`, `hooks/hooks.json`, `.mcp.json`, and `.claude-plugin/marketplace.json`)
- **Google Antigravity:** `~/.gemini/config/plugins/cam/` (`plugin.json`, `hooks.json`, `mcp_config.json`, `rules/AGENTS.md`, copied `skills/cam/SKILL.md`, and bundled scripts — auto-discovered live)
- **Codex & Open Agent Standard:** `~/.agents/skills/cam/SKILL.md`

To enable the global hooks and `cam` MCP tools in **Claude Code** after running `--global`, register the prepared local bundle once (and run `/reload-plugins` or `/exit` → `claude --resume` in any already-open Claude session):

```bash
claude plugin marketplace add ~/.claude/plugins/cam
claude plugin install cam@cam
```

Every installed plugin directory carries a `.cam-install.json` ownership marker
so re-installs and uninstalls never clobber third-party directories (and
`--uninstall` **never deletes your `~/.cam/` memory notes**):

```bash
# Preview or select targets
python scripts/install_cam.py --global --targets claude,antigravity --dry-run

# Cleanly uninstall global plugin files (preserves ~/.cam/ notes)
python scripts/install_cam.py --global --uninstall
```

### Optional: Wire Into a Specific Workspace

```bash
# Share the global ~/.cam/ vault from a repo (adds AGENTS.md, CLAUDE.md, GEMINI.md, .mcp.json)
python scripts/install_cam.py --workspace /path/to/your-repo

# Or bind a dedicated repo-local .cam/ vault instead of global ~/.cam/
python scripts/install_cam.py --workspace /path/to/your-repo --local-vault
```

---

## Built-In Hybrid Search: Zero-Dependency BM25F + Optional `@tobilu/qmd`

Both engines read the **exact same Markdown files in `~/.cam/`** — you can turn
QMD on or off anytime with zero migration:

| Layer | Requirements | Capabilities |
| :--- | :--- | :--- |
| **Built-in `cam` MCP (`scripts/cam_mcp.py`)** | Python 3 stdlib only (zero installs) | `cam_search` (BM25F + project boost + 1-hop `[[note-id]]` graph), `cam_get`, `cam_save`, `cam_handoff` |
| **Optional `@tobilu/qmd` (`http://localhost:8181/mcp`)** | Node.js + `npm install -g @tobilu/qmd` | Local neural vector embeddings & semantic search (`qmd_vector_search`), **automatically fused into `cam_search`** whenever QMD is running |

### Adding `@tobilu/qmd` Semantic Vector Search (Optional Upgrade)

```bash
# 1. Install QMD globally
npm install -g @tobilu/qmd

# 2. Index the shared ~/.cam/ vault under collection `cam`
python scripts/qmd_sync.py sync
# Equivalent raw CLI:
# qmd collection add ~/.cam --name cam && qmd update && qmd embed

# 3. Start the shared local QMD HTTP MCP server on port 8181
python scripts/qmd_sync.py serve --daemon
# Equivalent raw CLI:
# qmd mcp --http --port 8181

# 4. Check QMD status
python scripts/qmd_sync.py status
```

Once QMD is listening on port `8181`, `cam_search` and `scripts/cam_recall.py`
automatically blend QMD semantic vector matches with local BM25F + 1-hop
wikilink graph results — and `cam_save` automatically triggers `qmd update` in
the background after writing a note. If QMD is stopped or not installed, CAM
fails fast (150 ms connect cap + 60 s per-URL negative cache, configurable via
`CAM_QMD_OFFLINE_TTL`) and continues seamlessly on local BM25F with zero errors.

Pass `--with-qmd-mcp` to `install_cam.py` if you also want standalone `qmd` MCP
tools (`qmd_search`, `qmd_vector_search`, `qmd_get`) exposed directly alongside
`cam`.

### CLI Usage & Validation

```bash
# Hybrid local search from any terminal
python scripts/cam_recall.py "authentication token rotation"
python scripts/cam_recall.py --tags errors --prefix con

# Measure hit@1 / hit@3 on a JSON set of {query, expected} benchmark cases
python scripts/cam_recall.py --no-qmd --eval queries.json

# Scaffold a new atomic note in ~/.cam/
python scripts/init_cam.py --new-note con-error-handling \
  --project global \
  --title "Error Handling Standard" \
  --aliases "typed errors,error enum" \
  --tags "errors,coding-error-handling" \
  --summary "Always return typed domain errors at module boundaries."

# Validate ~/.cam/ invariants (hard errors + advisory tag hygiene warnings; --strict-tags to fail on tag warnings)
python scripts/validate_cam.py
```

---

## Visual Memory Structure & Graph Navigator (`scripts/cam_ui.py`)

CAM includes a zero-dependency local web service (`http://127.0.0.1:8788`) for
browsing your `~/.cam/` knowledge vault visually in **Split**, **Graph**, or
**Note** layout (with an inline **`? Guide`** and contextual **`How to use`**
hints on every diagram):

- **Self-Explanatory `Filter Notes` vs `Group List By` Sidebar:** Separate
  labeled **Filter Notes** controls (`Category`, full-width `Project`, and
  multi-tag `AND` `Tags` with type-ahead `+ Add tag` picker) decoupled from
  **Group List By** (`[Category | Project | Tag]`), with pinned `Vault Core`
  (`handoff-current.md` <60L and `INDEX.md` <100L) and instant BM25F search.
- **6 Switchable D3.js Relation, Tag & Group Visualizations** (with grouped
  radio-switch capsules vs `☑` overlay toggles):
  1. **Force (`Force` — Curved Arcs & Group Separation):** *Curved directed arcs*
     (*Mobile Patent Suits*) distinguish YAML `links:` (solid), inline
     `[[note-id]]` wikilinks (dashed), dual links (highlighted), and optional
     shared-tag edges, while `forceGroupCluster` pulls active groups
     (**Category**, **Project**, or **Tag**) together, separates distinct groups,
     keeps cross-group relational attractions softer, and renders draggable
     **Convex Cluster Outlines** (`d3.polygonHull`).
  2. **Disjoint Force (`Disjoint` — Observable `@d3/disjoint-force-directed-graph/2`):**
     Straight directed `<line>` edges, classic white-stroked circles, and
     `d3.forceX` + `d3.forceY` positioning forces that keep detached connected
     subgraphs (**Islands**) and standalone isolated notes framed in the
     viewport, supporting the same group cohesion/separation rules across
     **Islands**, **Category**, **Project**, or **Tag**.
  3. **Hierarchical Edge Bundling (`Edge Bundle`):** Radial `d3.cluster` ring
     grouped by **Project** or **Category** (`d3.arc` outer segments) with
     `d3.curveBundle.beta(0.85)` B-spline splines color-coded by direction
     (`→` outgoing cyan, `←` incoming backlink green, `↔` bidirectional gold).
  4. **Zoomable Circle Packing (`Circle Pack`):** Nested `d3.pack` bubbles with
     smooth `d3.interpolateZoom` drill-down across `Project → Category`,
     `Category → Project`, or `#Tag Clusters`, sized by link degree or line
     count, plus cross-cluster link arcs overlaid on hover/selection.
  5. **Alluvial Tag & Group Flow (`Tag Flow`):** 3-column Sankey/Alluvial ribbon
     diagram (`Projects ⇄ Notes ⇄ #Tags`) tracing how projects fan into atomic
     notes and shared `#tags`, with full pathway hover highlighting and
     click-to-filter.
  6. **Adjacency & Shared-Tag Matrix (`Matrix`):** *Les Misérables*-style `N × N`
     co-occurrence grid reorderable by **Category**, **Project**, or **Links**,
     revealing dense link blocks alongside shared `#tag` overlap.
- **Markdown Content Reader, Project Switcher & Backlinks Inspector:** Header
  project selector (`+ New project…`, plus drag-and-drop between project folders
  when grouped by **Project**) that updates YAML frontmatter, `INDEX.md`, and
  scoped Git history in one click; line-budget gauge (`lines / 80`); clickable
  `#tag` chips and inline `[[note-id]]` wikilinks; Raw/Rendered toggle; and
  bidirectional **← Incoming Backlinks** / **→ Outgoing Links** cards.

```bash
# Start in the background and open http://127.0.0.1:8788 in your browser
python scripts/cam_ui.py --daemon

# Check status or stop the background UI service
python scripts/cam_ui.py status
python scripts/cam_ui.py stop
```

---

## Git-Backed `~/.cam/` Memory Vault & Private Remote Sync

Your global `~/.cam/` vault is initialized as its own self-contained Git
repository (`main` branch, LF-normalized `.gitattributes`, and `.gitignore`
excluding `.obsidian/workspace*.json` and `.qmd/`):

- **Automatic Path-Scoped Local Git Commits:** Every `cam_save` and `cam_handoff`
  call takes a cross-platform vault lock (serializing concurrent agents) and
  creates a path-scoped local commit (`cam: save <note-id> (<project>)` or
  `cam: update handoff-current`) covering only the written file(s) so manual
  Obsidian edits are never swept in. *(Set `CAM_GIT_AUTOCOMMIT=0` to disable.)*
- **Optional Private GitHub Backup & Multi-Machine Sync (`scripts/cam_git.py`):**
  Connect `~/.cam/` to a private Git repository to back up or sync memories
  across machines (including manual edits made in Obsidian):

```bash
# 1. Create a private vault repo on GitHub (via gh CLI) and wire origin
gh repo create cam-vault --private
python scripts/cam_git.py remote https://github.com/<owner>/cam-vault.git

# 2. Commit any manual Obsidian edits, pull --rebase, and push to origin
python scripts/cam_git.py sync

# 3. Inspect vault Git status & recent memory commits anytime
python scripts/cam_git.py status
```

*(Optional: set `CAM_GIT_AUTOPUSH=1` to automatically push in the background on
every `cam_save` / `cam_handoff` once `origin` is configured.)*

---

## Vault Structure & Schemas (`~/.cam/`)

### `~/.cam/INDEX.md` (Strictly < 100 Lines)
```markdown
- [[con-error-handling]] — Always return typed domain errors at module boundaries. [errors, coding-error-handling]
- [[dec-storage-engine]] — Chose embedded SQLite over external DB [storage, database, web-api]
```

### `~/.cam/handoff-current.md` (Strictly < 60 Lines)
Standardized sections: `## Active Goal`, `## Recent Changes`,
`## Verification Status`, `## Next Concrete Step`, `## Relevant Links ([[note-id]])`.

### Atomic Topic Notes (`~/.cam/<prefix>-<slug>.md`, Strictly < 80 Lines)

| Prefix | Category |
| :--- | :--- |
| `arch-` | System design, reusable patterns, data flows |
| `dec-` | Architectural decisions and trade-offs |
| `con-` | Cross-project or repo conventions & standards |
| `bug-` | Root causes, environment quirks, verified fixes |
| `dom-` | Domain logic, business rules, edge cases |

```yaml
---
id: dec-storage-engine
project: global
aliases: [embedded db, sqlite storage]  # optional: synonyms / second-language terms
tags: [storage, database]
links: [arch-core-pipeline]
source_files: [src/storage/engine.ts]
updated: 2026-12-20
---
```

### Tag Hygiene (`~/.cam/tags.json` & `scripts/cam_tags.py`)
`init_cam.py` seeds `~/.cam/tags.json` from `templates/tags.json` only when
missing (never overwriting a user's vocabulary). By default, notes carry at
most **6** content-grounded lowercase kebab-case tags (**max 3 per family**,
`family_min_df: 2`), drawn from bare area tags or `<family>-<name>` members
(`tool-`, `service-`, `module-`, `app-`, `coding-`, `skill-`, `pitfall-`,
`method-`, `idea-`, `practise-`, `constraint-`, `rule-`, `git-`), without
repeating note prefixes (`arch-`/`dec-`/`con-`/`bug-`/`dom-`), bare family
words, or provenance. `cam_save` normalizes and caps tags with non-fatal
warnings, `validate_cam.py` emits tag warnings by default (`--strict-tags` to
fail), and `cam_recall.py` indexes family tags by their name part (`tool-git`
→ `git`) while keeping `--tags` filtering exact.

To clean existing vaults or discover new tag contexts, use the zero-dependency
`scripts/cam_tags.py` CLI (Python 3.10+, or `scripts/cam_tags.sh`). Unlike
`cam_recall.py` and `validate_cam.py`, `cam_tags.py` takes the vault path
positionally (e.g. `"${CAM_VAULT:-$HOME/.cam}"`), reads `<vault>/tags.json`,
and falls back to `scripts/vocab-general.json`:

```bash
# 1. Inspect current tag health (counts, echoes, singletons, worst offenders)
python scripts/cam_tags.py audit "${CAM_VAULT:-$HOME/.cam}"

# 2. Generate a deterministic pruning plan (nothing written) & review a sample
python scripts/cam_tags.py plan "${CAM_VAULT:-$HOME/.cam}" -o /tmp/cam-tag-plan.json

# 3. Apply the reviewed plan (only tags + INDEX.md change; one git commit,
#    preceded by a checkpoint commit if planned files have uncommitted edits;
#    undo with: git -C ~/.cam revert <commit>)
python scripts/cam_tags.py apply "${CAM_VAULT:-$HOME/.cam}" /tmp/cam-tag-plan.json --commit

# Suggest evidence-ranked tags for a draft note (stdin or --file)
python scripts/cam_tags.py suggest "${CAM_VAULT:-$HOME/.cam}" --file draft.md

# Find frequent uncovered terms across notes (propose new tags to the user before adding)
python scripts/cam_tags.py gaps "${CAM_VAULT:-$HOME/.cam}"
```

---

## Automatic Lifecycle Hooks (Fast, Native-Style Auto-Memory)

`scripts/cam_hook.py` works like built-in native auto-memory across both Claude
Code and Google Antigravity — **without ever attaching `PreToolUse` to
`run_command` / `Bash`**:

1. **`SessionStart` (+ `SubagentStart` in Claude Code):**
   Loads `~/.cam/handoff-current.md` (<60 lines) and `~/.cam/INDEX.md`
   (<100 lines) once at session startup (capped at 8 KB).
2. **`PostToolUse` (File-Write Tools Only — Non-Blocking, <5 ms):**
   Fires **only** after file-editing tools (`Edit|Write|MultiEdit|NotebookEdit`
   in Claude Code; `write_file|edit_file` in Antigravity) to mark the turn as
   having code edits. Read-only tools and `run_command`/`Bash` pay **zero hook
   overhead** and can never be blocked.
3. **`Stop` (Smart, Loop-Safe Auto-Memory Checkpoint):**
   - **Q&A / Read-Only Turns:** Exits immediately in <5 ms with **0 extra LLM calls**.
   - **Already Saved:** If `cam_save` or `cam_handoff` already ran during the
     turn, exits immediately with **0 extra LLM calls**.
   - **Unsaved Code Edits:** Consumes the dirty marker (preventing loops, in
     addition to honoring `stop_hook_active` / `continuationActive`) and prompts
     the agent once to save only reusable facts, decisions (with trade-offs), or
     pitfalls (with root cause) via `cam_save` / `cam_handoff` — with a default
     10-minute per-session cooldown (`CAM_STOP_COOLDOWN_SEC`), optional initial
     thresholds (`CAM_STOP_MIN_FILES`, `CAM_STOP_MIN_MINUTES`; set
     `CAM_STOP_MIN_FILES=0` to disable), and local save counters in
     `~/.local/state/cam/hook_stats.json`.
4. **Fail-Safe:** Logs unexpected errors to `~/.local/state/cam/hook-errors.log`
   and always exits `0`. (Optional strict `PreToolUse` bulk-dump blocking remains
   available via `--with-pretool-guard`.)

---

## Live Multi-Agent Orchestration with `agent-desk` (`desk`)

CAM pairs cleanly with **[`agent-desk`](https://github.com/mombip/agent-desk)**
in **CLI-first mode** (`0` baseline MCP schema tokens, `0` idle hook tokens) for
real-time cross-model coordination between **Claude Code** (`claude`) and
**Google Antigravity** (`agy`):

- **Clear Separation of Concerns:**
  - **`agent-desk` (`desk`):** Live task dispatch (`desk delegate`), warm worker
    context reuse (`desk workers` → `--reuse`), exclusive file/glob write-lease
    fencing (`desk lease` + `desk hook-guard`), non-stopping worker error
    recovery (`KIND:ERROR` / `KIND:NEED_DATA`), and the live monitor (`desk ui`).
  - **`CAM` (`~/.cam/` + `cam` MCP / `qmd`):** Persistent single source of truth
    for architecture (`arch-`), decisions (`dec-`), conventions (`con-`), bug
    root causes (`bug-`), domain rules (`dom-`), and session handoffs.
- **Zero Hook Conflicts:**
  - `CAM` runs `SessionStart`, `PostToolUse` (write-dirty marker), and `Stop`
    (auto-memory checkpoint only on unsaved code edits).
  - `agent-desk` runs `PreInvocation` / `UserPromptSubmit` (`desk hook-check`,
    `0` tokens when inbox is empty), `PreToolUse` (`desk hook-guard` on file
    edits only for active write-lease fencing), and `Stop` (`desk hook-check`).
- **Token-Minimized Delegation (`<= 40 tokens` / `<= 300 chars`):** Query
  `cam_search` / `INDEX.md` before `desk delegate` so compact `MSG:` payloads
  pass `PTR:<file#L1-40>` and `[[note-id]]` slugs instead of duplicating
  context, then promote durable findings back into `~/.cam/` via `cam_save`.

---

## Running CAM's Test Suite

```bash
python -m unittest discover -s tests -v
```
