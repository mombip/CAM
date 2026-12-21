<!-- CAM:START -->
# Common Agents Memory (CAM) & Live Multi-Agent Coordination

This environment uses **CAM** (`~/.cam/`, overridable via `CAM_VAULT`) for
persistent, cross-project memory and **`agent-desk` (`desk`)** (when installed)
for live cross-agent orchestration across **Claude Code** (`claude`), **Google
Antigravity** (`agy`), **Codex**, and other MCP/skill-compatible agents:

1. **Session Start:** Read `~/.cam/INDEX.md` (<100 lines) and
   `~/.cam/handoff-current.md` (<60 lines) via `cam_get` (or the `SessionStart`
   context) before exploring the workspace. Never dump the full vault directory.
2. **Search Before Scanning:** Call `cam_search` (built-in zero-dependency
   BM25F + project boost + 1-hop `[[note-id]]` graph, automatically blended
   with `@tobilu/qmd` vector search when QMD is online on `localhost:8181`) and
   `cam_get` before broad file searches. If MCP is unavailable, run
   `scripts/cam_recall.py` or `rg`/`grep` over YAML `tags:` and `[[note-id]]`.
3. **Write & Curate:** Record durable cross-project or project findings with
   `cam_save` as atomic `<80`-line notes (`~/.cam/<prefix>-<slug>.md` with
   `arch-`, `dec-`, `con-`, `bug-`, `dom-`, YAML frontmatter including optional
   `project: global|<repo>` and `aliases:`, lowercase kebab-case `tags:`, and
   verified `[[note-id]]` links). Keep `INDEX.md` under 100 lines; `cam_save`
   refreshes `qmd update` automatically if installed.
4. **Session End / Agent Switch:** Call `cam_handoff` to update
   `~/.cam/handoff-current.md` (<60 lines) with `Active Goal`,
   `Recent Changes`, `Verification Status`, `Next Concrete Step`, and
   `Relevant Links ([[note-id]])` so the next agent resumes seamlessly.
5. **Live Multi-Agent Orchestration (`agent-desk` + `CAM`):**
   - **Separation of Concerns:** `desk` handles live task dispatch
     (`desk delegate`), warm worker reuse (`--reuse`), file/glob write leases
     (`desk lease`, preventing concurrent edit collisions), non-stopping error
     recovery (`KIND:ERROR` / `KIND:NEED_DATA`), and the live monitor
     (`desk ui`); **CAM** remains the single source of truth for persistent
     architecture, conventions, module maps, bug root causes, and handoffs.
   - **Token-Minimized Delegation (`<= 40 tokens` / `<= 300 chars`):** Before
     `desk delegate`, check `INDEX.md` or `cam_search` so compact `MSG:` /
     `--ptr` payloads reference exact `PTR:<file#Lstart-end>` slices and
     `[[note-id]]` slugs instead of duplicating context; lease target globs
     before parallel `implement` edits; and after completion, promote durable
     findings into `~/.cam/` via `cam_save` (`qmd update`) and `cam_handoff`.
<!-- CAM:END -->
