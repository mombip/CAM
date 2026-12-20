<!-- CAM:START -->
# Common Agents Memory (CAM) Instructions

This environment uses **CAM** (`~/.cam/`, overridable via `CAM_VAULT`) as a
shared, persistent, low-token, **cross-project** memory vault across AI agents
(Claude Code, Google Antigravity, Codex, and other MCP/skill-compatible agents)
so every project benefits from shared standards, decisions, architecture, and
fixes. Follow the `cam` skill protocol and these four rules in every session:

1. **Session Start:** Read `~/.cam/INDEX.md` (<100 lines) and
   `~/.cam/handoff-current.md` (<60 lines) via `cam_get` (or the SessionStart
   context) before exploring the workspace. Never dump the full vault directory.
2. **Search Before Scanning:** Call `cam_search` (built-in zero-dependency
   BM25F + project boost + 1-hop `[[note-id]]` graph, automatically blended
   with `@tobilu/qmd` vector search when QMD is online on `localhost:8181`) and
   `cam_get` before broad file searches. If MCP is unavailable, run
   `scripts/cam_recall.py` or `rg`/`grep` over YAML `tags:` and `[[note-id]]`.
3. **Write & Curate:** Record durable cross-project or project findings with
   `cam_save` as atomic `<80`-line notes (`~/.cam/<prefix>-<slug>.md` with
   `arch-`, `dec-`, `con-`, `bug-`, `dom-`, YAML frontmatter including optional
   `project: global|<repo>`, and inline `[[note-id]]` links). Keep `INDEX.md`
   under 100 lines; `cam_save` refreshes `qmd update` automatically if installed.
4. **Session End / Agent Switch:** Call `cam_handoff` to update
   `~/.cam/handoff-current.md` (<60 lines) with `Active Goal`,
   `Recent Changes`, `Verification Status`, `Next Concrete Step`, and
   `Relevant Links ([[note-id]])` so the next agent resumes seamlessly.
<!-- CAM:END -->
