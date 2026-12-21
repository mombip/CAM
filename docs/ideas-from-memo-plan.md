# Implementation Plan: Ideas from `memo` (Sections 1–4)

This document reconciles two independent evaluations (Neon and Carbon) of
`docs/ideas-from-memo.md` (Sections 1–4; Section 5 on tag-count reduction is
explicitly out of scope) against the CAM codebase.

Goal: ship the smallest set of high-value, stdlib-only, cross-platform
(Linux, macOS, Windows), 100% backward-compatible improvements—each backed by
automated unit tests—while deferring larger schema changes or features that
conflict with CAM's architecture.

---

## 1. Critical Architectural Constraints Identified

Before selecting scope, both analyses independently flagged several places
where `memo`'s design cannot be copied verbatim into CAM:

1. **Do NOT exclude `## Details` from BM25F scoring.** In `memo`, `## Details`
   holds child-note links. In CAM (`templates/cam/note-template.md`,
   `scripts/init_cam.py`, `SKILL.md`), `## Details` holds the primary content
   of standard notes. Only optional `## Links` and `## History` sections are
   safe to exclude from body scoring.
2. **Do NOT use `fcntl.flock` on the vault directory.** `fcntl` does not exist
   on Windows, and Windows cannot byte-range lock directory descriptors via
   `msvcrt.locking`. Cross-platform locking must target a regular lock file
   outside the vault working tree (in `cam_paths.state_dir()`).
3. **Keep flat `<prefix>-<slug>.md` note layout.** Moving note types into
   subfolders (`instructions/`, `fix/`, etc.) would break existing vaults,
   path-traversal guards (`candidate.parent != vault_resolved`), QMD note-ID
   matching, `INDEX.md` sections, and compact `[[prefix-slug]]` references.
4. **Keep inline `[[wikilink]]` traversal and `links:` frontmatter intact.**
   Existing vaults and tests rely on both; `git commit -- <paths>` also still
   requires `git add -- <paths>` first so newly created notes are staged.
5. **Keep CAM strictly stdlib-only with no embedded LLM calls.** Unlike `memo`,
   the calling agent (Claude Code, Antigravity, Codex) is already the LLM.

---

## 2. In Scope for This PR

Every item below preserves existing vaults, note formats, MCP signatures,
hook contracts, and zero-dependency stdlib execution:

| # | Area | Change | Files |
| :- | :--- | :--- | :--- |
| **1** | **UI Stop Safety & Parse Cache** (Sec. 1.1) | Verify `/api/health` (`service == "cam-ui"`) and matching `pid` before calling `os.kill(..., SIGTERM)` in `cmd_stop()`; clean up stale state files without risking PID-reuse kills (critical on Windows `TerminateProcess`). Add a thread-safe per-file `(mtime_ns, size)` parse cache in `_parse_note_edges()` while always computing `indexed` and graph degrees fresh. | `scripts/cam_ui.py`, `tests/test_cam.py` |
| **2** | **Scoped Git Commits & Cross-Platform Vault Lock** (Sec. 1.2) | Add a thread-local re-entrant cross-platform `vault_lock(vault)` using `state_dir()/locks/<hash>.lock` (`fcntl.flock` on POSIX, `msvcrt.locking` on Windows) wrapping `create_note()`, `cam_handoff()`, `auto_commit()`, and `cmd_sync()` to prevent `.git/index.lock` and `INDEX.md` write races. Scope `auto_commit(..., paths=...)` strictly with `.as_posix()` paths (`git add --`, scoped `git status --porcelain --`, and `git commit -m ... --`) so unrelated staged/unstaged manual Obsidian edits are never swept in. Fix the `" symbolic-ref"` space typo in `ensure_git_repo()`. | `scripts/cam_git.py`, `scripts/init_cam.py`, `scripts/cam_mcp.py`, `tests/test_cam.py` |
| **3** | **QMD Fast Timeout & Offline Cache** (Sec. 1.3) | Lower QMD TCP pre-check timeout from `0.25s` to `0.15s` and cache offline status per endpoint URL in `state_dir()/qmd_offline.json` (default 60s TTL, configurable via `CAM_QMD_OFFLINE_TTL`, `0` disables). Clear the endpoint entry on successful query or `qmd_sync.py serve`. | `scripts/cam_recall.py`, `scripts/qmd_sync.py`, `tests/test_cam.py` |
| **4** | **Search Quality: `aliases:`, Tag Normalization, BM25F Weights, Filter-Safe Bounded 1-Hop & `--eval`** (Sec. 1.3, 3.1, 3.3, 4.3) | Add optional Obsidian-native `aliases:` frontmatter support across `cam_recall.py`, `init_cam.py`, `cam_mcp.py`, and `cam_ui.py`/`cam_ui_html.py`. Normalize tags to lowercase kebab-case on save. Fix Unicode word boundaries (`[^\W_]`) in `_term_pattern()` for multilingual aliases/queries. Split BM25F weights (`note_id`/`aliases` = 3.0, `title` = 2.0, `source_files`/`project` = 1.5, `body` = 1.0 excluding `## Links`/`## History` only, `tags` = 0.6) and scale `DISTINCT_BONUS` by IDF so ubiquitous tags cannot dominate ranking. Fix 1-hop expansion to respect `--prefix`/`--tags` (`candidate_ids`) and expand neighbors only when `1 <= len(primary) <= 2` (prioritizing frontmatter links before inline links). Add `cam_recall.py --eval <cases.json>` reporting `hit@1` and `hit@3` plus a synthetic multi-project benchmark test. | `scripts/cam_recall.py`, `scripts/init_cam.py`, `scripts/cam_mcp.py`, `scripts/cam_ui.py`, `scripts/cam_ui_html.py`, `tests/test_cam.py` |
| **5** | **Save-Time Link Sanitization & Validation** (Sec. 4.2, 4.4) | Normalize `links` entries in `create_note()` (strip `[[...]]`, quotes, `|alias`, `#heading`, self-links, duplicates) to prevent malformed YAML. In `cam_mcp.py:cam_save`, drop non-existent frontmatter link targets (`drop_missing_links=True`) and report dropped frontmatter links + warn on unresolved inline `[[...]]` targets in the tool response (keeping `drop_missing_links=False` default in `create_note()` for CLI/programmatic backward compatibility). | `scripts/init_cam.py`, `scripts/cam_mcp.py`, `tests/test_cam.py` |
| **6** | **`Stop` Hook Prompt Hardening, Cooldown/Thresholds & Save Telemetry** (Sec. 1.4) | Tighten the `Stop` checkpoint prompt for Claude Code and Antigravity so it asks only for reusable facts, decisions (with rationale), or pitfalls (with root cause) in brief bullets—never session progress reports. Track unique normalized file paths (not just basenames), add a per-session post-nudge cooldown (`CAM_STOP_COOLDOWN_SEC`, default `600`s) plus optional first-nudge gates (`CAM_STOP_MIN_FILES` default `1`, `CAM_STOP_MIN_MINUTES` default `0`), and record fail-safe local counters (`stop_prompts`, `saves_after_stop_prompt`, `saves_spontaneous`) in `state_dir()/hook_stats.json`. | `scripts/cam_hook.py`, `scripts/cam_mcp.py`, `tests/test_cam.py` |
| **7** | **Memory Navigator UI Scalability** (Sec. 2) | **Tag Flow:** cap Notes column to top 60 most-connected notes (always keeping `state.selectedId`), clamp vertical centering (`Math.max(0, ...)`) so notes never overlap the `"NOTES"` title, and dynamically size/ellipsize left Project labels (and right Tag labels) with `<title>` tooltips. **Matrix:** suppress ubiquitous tags (`df / n > 0.30` when `n >= 10`) from cell shading and weight opacity by normalized IDF. **Edge Bundle:** scale radial label font size and dot radius dynamically with note count. | `scripts/cam_ui_html.py`, `tests/test_cam.py` |
| **8** | **Docs & Mirror Sync** | Document new options and conventions (`aliases:`, lowercase kebab-case tags without provenance tags, link verification, `Stop` hook env controls, `--eval`) in `README.md` and `SKILL.md` (keeping all mirrors byte-identical). | `README.md`, `.claude/skills/cam/SKILL.md`, `.agents/skills/cam/SKILL.md`, `antigravity-plugin/skills/cam/SKILL.md` |

---

## 3. Deferred / Out of Scope (and Why)

- **Full 6-type link ontology (`solves`, `causes`, `depends-on`, `supersedes`, `parent`, `related`) + `## Links` rationale + 8-color UI edges (Sec. 2, 4.1, 4.4):** Memo's own 324-note vault telemetry shows 843 edges with only 1 `solves`, 0 `causes`, and 5 `supersedes`. Adding 6 YAML keys + a `## Links` block consumes 10–15 lines of CAM's strict `<80`-line note budget and touches 7 files for minimal proven benefit.
- **Folder-based note types (`instructions/`, `fix/`, ...) (Sec. 3.1, 3.3):** Breaking architectural change for all existing `~/.cam/` vaults, path guards, QMD parsing, and `INDEX.md`.
- **`archive/` retirement workflow & `superseded-by` redirect (Sec. 3.3, 4.3):** Useful once vaults approach `INDEX.md`'s 100-line cap, but independent of the core fixes here and better designed in its own focused PR.
- **Multi-word `"no match"` abstention cutoff (Sec. 1.3):** Uncalibrated score thresholds risk false negatives on small (1–5 note) vaults. Ship `--eval` first so thresholds can be calibrated against real vaults before enabling abstention.
- **Stop-hook Git commit batching as default (Sec. 1.2):** `Stop` runs per turn (not session exit), never runs for Codex/CLI/no-hook clients, slows down `<5 ms` hooks on Windows, and re-introduces sweeping manual edits. Path-scoped commits + vault locking fix the real bugs; `CAM_GIT_AUTOCOMMIT=0` already supports manual/batch commits.
- **Bundling `d3.min.js` (~280 KB) (Sec. 1.1):** CAM already ships `renderOfflineFallbackGraph()` for offline use; vendoring 280 KB of minified third-party JS bloats the repo and every workspace/global plugin install.
- **Advisory validator scanner (`--advise` / `--scan`: near-duplicates, 30-day singleton tags, `family-x` vs `x` checks, `tag-vocab.json`) (Sec. 3.2, 3.3, 4.2):** Time-dependent 30-day singleton checks are noisy on lean `<85`-note CAM vaults and non-deterministic if ever treated as errors; better delivered as a dedicated opt-in maintenance CLI PR.
- **Tag Picker grouping by `family-*` prefix (Sec. 2):** Only helps at 50–300+ `family-name` tags; on typical CAM vaults, group headers crowd the compact tag drawer.
- **LLM-backed `recall --model`, `organize`, `cleanup` (Sec. 1.3, 3.1, 4.2):** Incompatible with CAM's stdlib zero-dependency architecture.
- **Section 5 (fewer tags per note):** Explicitly out of scope for this PR.

---

## 4. Disagreements Between Neon and Carbon — and How They Were Resolved

1. **Typed links (Sec. 4.1, 2.6):**
   - *Neon* initially proposed implementing optional typed frontmatter keys, `## Links` rationale lines, `superseded-by` following in `cam_get`, and typed edge styling in the UI.
   - *Carbon* argued against it, pointing to `memo`'s own edge distribution (`solves: 1`, `causes: 0` out of 843 edges) and CAM's strict `<80`-line note limit.
   - *Resolution:* **Adopted Carbon's view.** Deferred the 6-type link ontology and 8-color UI edges to keep the PR minimal, focused, and aligned with CAM's `<80L` budget. Kept the high-value link hygiene wins (sanitizing/dropping non-existent frontmatter links in `cam_save` and fixing/bounding 1-hop expansion in `cam_recall.py`).
2. **`Stop` hook gating (Sec. 1.4):**
   - *Neon* proposed raising the default first-nudge threshold to `N=3` files or `M=5` minutes.
   - *Carbon* pointed out that raising the first-nudge threshold drops single-file bugfix reminders (often the highest-value `bug-*` notes), leaves stale dirty markers across turns, and breaks existing single-file hook tests; Carbon preferred prompt hardening + telemetry now and deferring cooldown.
   - *Resolution:* **Hybrid.** Kept default first-nudge at `1` file (preserving single-file bugfix capture and backward compatibility), added a default `600s` per-session post-nudge cooldown (`CAM_STOP_COOLDOWN_SEC`) so multi-turn sessions aren't nagged repeatedly, exposed opt-in `CAM_STOP_MIN_FILES` / `CAM_STOP_MIN_MINUTES` env vars for users who want delayed first nudges, tightened the prompt, and added local save-source telemetry (`hook_stats.json`).
3. **Save-time dangling links (Sec. 4.2, 4.4):**
   - *Neon* preferred warning without dropping so two-step mutual links could be created.
   - *Carbon* argued for sanitizing `[[...]]` in `create_note()` and dropping non-existent frontmatter `links` in `cam_save` (`dropped missing links: ...`) so `cam_save` never commits an invalid vault (especially since CAM traverses backlinks bidirectionally).
   - *Resolution:* **Adopted Carbon's view.** Sanitize `links` in `create_note()`, drop missing frontmatter links when `drop_missing_links=True` (enabled in `cam_save`, default `False` in `create_note()`), and also warn on unresolved inline `[[...]]` references in `body`.
4. **`cam_ui.py` `(mtime_ns, size)` parse cache (Sec. 1.1):**
   - *Neon* included it; *Carbon* deferred it as low urgency for `<85`-note vaults.
   - *Resolution:* **Included in `cam_ui.py` only** (~25 lines, thread-safe, zero risk, directly addresses Sec. 1.1 without touching `cam_recall.py`'s `NoteDoc` mutation).
5. **Retrieval `--eval` harness vs `"no match"` abstention (Sec. 1.3):**
   - *Neon* included both `--eval` and conservative multi-word abstention; *Carbon* deferred both, warning that uncalibrated abstention breaks small vaults.
   - *Resolution:* **Included `--eval` + synthetic benchmark test; deferred `"no match"` abstention** so thresholds can be calibrated against real vaults before activation.
6. **Lock file placement (Sec. 1.2):**
   - *Neon* suggested `.git/cam.lock`; *Carbon* suggested `state_dir()` so locking also protects non-git vaults and `INDEX.md` read-modify-writes (plus works with git worktrees where `.git` is a file).
   - *Resolution:* **Adopted Carbon's `state_dir()` lock** with thread-local re-entrancy across `create_note()`, `cam_handoff()`, `auto_commit()`, and `cmd_sync()`.
7. **Advisory tag-hygiene linter (`validate_cam.py`) & Tag Picker family grouping (Sec. 2, 3.2, 3.3):**
   - *Neon* included both; *Carbon* deferred both (pointing out 30-day singleton checks are time-dependent/noisy on lean vaults and family headers crowd small tag drawers).
   - *Resolution:* **Adopted Carbon's view.** Kept lowercase kebab-case tag normalization on save + provenance guidance in `SKILL.md`, and deferred `--advise` / `--scan` and Tag Picker family headers.
