"""Automated unit and integration tests for CAM (Common Agents Memory)."""

from __future__ import annotations

import http.server
import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import cam_git  # noqa: E402
import cam_hook  # noqa: E402
import cam_mcp  # noqa: E402
import cam_paths  # noqa: E402
import cam_recall  # noqa: E402
import cam_tags  # noqa: E402
import cam_ui  # noqa: E402
import init_cam  # noqa: E402
import install_cam  # noqa: E402
import validate_cam  # noqa: E402


class TestRepoManifestsAndSync(unittest.TestCase):
    def test_claude_plugin_and_marketplace_json_valid(self) -> None:
        ws_plugin = json.loads(
            (REPO_ROOT / ".claude" / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8")
        )
        self.assertEqual(ws_plugin["name"], "cam")
        self.assertEqual(ws_plugin["description"], "Common Agents Memory for multi-agent workflows")

        root_plugin = json.loads(
            (REPO_ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8")
        )
        self.assertEqual(root_plugin["name"], "cam")
        self.assertEqual(root_plugin["hooks"], "./hooks/hooks.json")

        mkt = json.loads(
            (REPO_ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8")
        )
        self.assertEqual(mkt["name"], "cam")
        self.assertEqual(mkt["plugins"][0]["name"], "cam")

        hooks = json.loads((REPO_ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))
        self.assertIn("SessionStart", hooks["hooks"])
        self.assertIn("SubagentStart", hooks["hooks"])
        self.assertIn("PostToolUse", hooks["hooks"])
        self.assertIn("Stop", hooks["hooks"])
        self.assertNotIn("PreToolUse", hooks["hooks"])

    def test_antigravity_plugin_json_and_hooks_valid(self) -> None:
        path = REPO_ROOT / "antigravity-plugin" / "plugin.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        allowed_keys = {
            "name",
            "displayName",
            "description",
            "logo",
            "suggestedPrompts",
            "version",
            "author",
            "homepage",
            "repository",
            "disabled",
        }
        self.assertEqual(data["name"], "cam")
        self.assertTrue(set(data.keys()).issubset(allowed_keys))
        self.assertLessEqual(len(data.get("suggestedPrompts", [])), 3)

        ag_hooks = json.loads(
            (REPO_ROOT / "antigravity-plugin" / "hooks.json").read_text(encoding="utf-8")
        )
        self.assertIn("SessionStart", ag_hooks["cam"])
        self.assertIn("PostToolUse", ag_hooks["cam"])
        self.assertIn("Stop", ag_hooks["cam"])
        self.assertNotIn("PreToolUse", ag_hooks["cam"])

    def test_mcp_configs_valid(self) -> None:
        claude_mcp = json.loads((REPO_ROOT / ".mcp.json").read_text(encoding="utf-8"))
        self.assertIn("cam", claude_mcp["mcpServers"])
        self.assertIn("cam_mcp.py", " ".join(claude_mcp["mcpServers"]["cam"]["args"]))
        self.assertEqual(
            claude_mcp["mcpServers"]["cam"]["env"]["CAM_QMD_URL"], "http://localhost:8181/mcp"
        )

        ag_mcp = json.loads(
            (REPO_ROOT / "antigravity-plugin" / "mcp_config.json").read_text(encoding="utf-8")
        )
        self.assertIn("cam", ag_mcp["mcpServers"])
        self.assertIn("cam_mcp.py", " ".join(ag_mcp["mcpServers"]["cam"]["args"]))

    def test_skill_mirrors_in_sync(self) -> None:
        canonical = (REPO_ROOT / ".claude" / "skills" / "cam" / "SKILL.md").read_text(
            encoding="utf-8"
        )
        agents_skill = (REPO_ROOT / ".agents" / "skills" / "cam" / "SKILL.md").read_text(
            encoding="utf-8"
        )
        ag_plugin_skill = (
            REPO_ROOT / "antigravity-plugin" / "skills" / "cam" / "SKILL.md"
        ).read_text(encoding="utf-8")
        self.assertEqual(canonical, agents_skill)
        self.assertEqual(canonical, ag_plugin_skill)
        for required_term in (
            "cam_search",
            "cam_get",
            "cam_save",
            "cam_handoff",
            "qmd_vector_search",
            "cam_recall.py",
            "cam_tags.py",
            "### Tags",
            "tags.json",
            "practise-",
            "rg -n",
            "grep -rn",
        ):
            self.assertIn(required_term, canonical)

    def test_instruction_mirrors_in_sync(self) -> None:
        agents_md = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")
        claude_md = (REPO_ROOT / "CLAUDE.md").read_text(encoding="utf-8")
        gemini_md = (REPO_ROOT / "GEMINI.md").read_text(encoding="utf-8")
        template_md = (REPO_ROOT / "templates" / "AGENTS.md").read_text(encoding="utf-8")
        ag_rules_md = (REPO_ROOT / "antigravity-plugin" / "rules" / "AGENTS.md").read_text(
            encoding="utf-8"
        )
        self.assertEqual(agents_md, claude_md)
        self.assertEqual(agents_md, gemini_md)
        self.assertEqual(agents_md, template_md)
        self.assertEqual(agents_md, ag_rules_md)

    def test_default_tags_vocab_template_schema_and_fallback_parity(self) -> None:
        tpl_path = REPO_ROOT / "templates" / "tags.json"
        self.assertTrue(tpl_path.is_file())
        vocab = json.loads(tpl_path.read_text(encoding="utf-8"))
        expected_keys = {
            "schema_version",
            "cap",
            "max_per_family",
            "keywords_key",
            "exclude_paths",
            "main_text_ends_at",
            "type_from",
            "type_aliases",
            "families",
            "entity_families",
            "tags",
            "synonyms",
            "umbrellas",
            "drop",
            "family_min_df",
            "sync_index",
        }
        self.assertEqual(set(vocab.keys()), expected_keys)
        self.assertEqual(vocab["cap"], 6)
        self.assertEqual(vocab["max_per_family"], 3)
        self.assertIsNone(vocab["keywords_key"])
        self.assertEqual(vocab["exclude_paths"], ["INDEX.md", "handoff-current.md"])
        self.assertEqual(vocab["main_text_ends_at"], ["References", "Relevant Links"])
        self.assertEqual(vocab["type_from"], "prefix")
        self.assertEqual(vocab["family_min_df"], 2)
        self.assertTrue(vocab["sync_index"])
        self.assertNotIn("db", vocab["synonyms"])
        self.assertNotIn("ui", vocab["synonyms"])
        expected_families = {
            "tool",
            "service",
            "module",
            "app",
            "coding",
            "skill",
            "pitfall",
            "method",
            "idea",
            "practise",
            "constraint",
            "rule",
            "git",
        }
        self.assertEqual(set(vocab["families"].keys()), expected_families)
        self.assertEqual(
            set(vocab["entity_families"]),
            {"tool", "service", "module", "app", "skill", "method"},
        )
        self.assertEqual(set(vocab["type_aliases"].keys()), {"arch", "dec", "con", "bug", "dom"})
        self.assertGreaterEqual(len(vocab["tags"]), 24)
        self.assertEqual(vocab, cam_paths.DEFAULT_TAG_VOCAB)

        # Fallback vocab shipped beside cam_tags.py stays byte-identical to templates/tags.json
        script_vocab_path = SCRIPTS_DIR / "vocab-general.json"
        self.assertTrue(script_vocab_path.is_file())
        self.assertEqual(
            script_vocab_path.read_bytes(),
            tpl_path.read_bytes(),
        )
        self.assertTrue((SCRIPTS_DIR / "cam_tags.py").is_file())
        self.assertTrue((SCRIPTS_DIR / "cam_tags.sh").is_file())
        self.assertIn("cam_tags.py", install_cam.RUNTIME_SCRIPTS)
        self.assertIn("vocab-general.json", install_cam.RUNTIME_SCRIPTS)

        # cam_paths fallback chain: missing/corrupt templates/tags.json -> vocab-general.json -> DEFAULT_TAG_VOCAB
        with tempfile.TemporaryDirectory() as tmp:
            corrupt = Path(tmp) / "corrupt.json"
            corrupt.write_text("{not-json", encoding="utf-8", newline="\n")
            missing = Path(tmp) / "missing.json"
            with mock.patch.object(
                cam_paths, "_default_tag_vocab_candidates", return_value=(corrupt, script_vocab_path)
            ):
                self.assertEqual(
                    cam_paths.default_tag_vocab_text(),
                    script_vocab_path.read_text(encoding="utf-8"),
                )
                self.assertEqual(cam_paths.load_tag_vocab(None), vocab)
            with mock.patch.object(
                cam_paths, "_default_tag_vocab_candidates", return_value=(corrupt, missing)
            ):
                self.assertEqual(json.loads(cam_paths.default_tag_vocab_text()), cam_paths.DEFAULT_TAG_VOCAB)
                self.assertEqual(cam_paths.load_tag_vocab(None), cam_paths.DEFAULT_TAG_VOCAB)


class TestInitAndValidateVault(unittest.TestCase):
    def test_init_creates_valid_vault(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / ".cam"
            cam_dir, _ = init_cam.init_vault(vault, git_init=False)
            self.assertTrue((cam_dir / "INDEX.md").is_file())
            self.assertTrue((cam_dir / "handoff-current.md").is_file())
            self.assertTrue((cam_dir / ".gitignore").is_file())
            self.assertTrue((cam_dir / "tags.json").is_file())
            self.assertEqual(validate_cam.validate_vault(cam_dir), [])

            # Re-running init_vault (even with force=True) must never overwrite user's tags.json
            custom = '{"cap": 3, "tags": {"custom-area": "user defined"}}\n'
            (cam_dir / "tags.json").write_text(custom, encoding="utf-8")
            init_cam.init_vault(vault, force=True, git_init=False)
            self.assertEqual((cam_dir / "tags.json").read_text(encoding="utf-8"), custom)

            # Standalone mode (cam_paths=None, no repo templates) must never write stub '{}'
            standalone_vault = Path(tmp) / "standalone-cam"
            with (
                mock.patch.object(init_cam, "cam_paths", None),
                mock.patch.object(init_cam, "REPO_ROOT", Path(tmp) / "no-repo"),
            ):
                init_cam.init_vault(standalone_vault, git_init=False)
                self.assertFalse((standalone_vault / "tags.json").exists())
                # Yet _load_vocab still reads an existing <vault>/tags.json when cam_paths is None
                (standalone_vault / "tags.json").write_text(
                    json.dumps({"cap": 2, "tags": {"custom": "test"}}), encoding="utf-8"
                )
                self.assertEqual(init_cam._load_vocab(standalone_vault).get("cap"), 2)

    def test_init_vault_upgrade_commits_only_new_bootstrap_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / ".cam"
            state = Path(tmp) / "state"
            old_state = os.environ.get("CAM_STATE_DIR")
            os.environ["CAM_STATE_DIR"] = str(state)
            try:
                init_cam.init_vault(vault, git_init=True)
                # Simulate an older vault that lacked tags.json and has a manual Obsidian draft
                (vault / "tags.json").unlink()
                subprocess.run(
                    ["git", "-C", str(vault), "rm", "-q", "tags.json"],
                    check=True,
                    capture_output=True,
                )
                subprocess.run(
                    [
                        "git",
                        "-C",
                        str(vault),
                        "-c",
                        "user.name=Test",
                        "-c",
                        "user.email=test@localhost",
                        "commit",
                        "-q",
                        "-m",
                        "remove tags.json",
                    ],
                    check=True,
                    capture_output=True,
                )
                (vault / "manual-draft.md").write_text("# Uncommitted draft\n", encoding="utf-8")

                init_cam.init_vault(vault, git_init=True)
                self.assertTrue((vault / "tags.json").is_file())
                committed = set(
                    subprocess.run(
                        ["git", "-C", str(vault), "show", "--name-only", "--pretty=format:", "HEAD"],
                        check=True,
                        capture_output=True,
                        text=True,
                    ).stdout.splitlines()
                ) - {""}
                self.assertEqual(committed, {"tags.json"})
                status = subprocess.run(
                    ["git", "-C", str(vault), "status", "--porcelain"],
                    check=True,
                    capture_output=True,
                    text=True,
                ).stdout
                self.assertIn("?? manual-draft.md", status)
            finally:
                if old_state is None:
                    os.environ.pop("CAM_STATE_DIR", None)
                else:
                    os.environ["CAM_STATE_DIR"] = old_state

    def test_create_note_and_cross_links_validate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / ".cam"
            init_cam.init_vault(vault, git_init=False)
            init_cam.create_note(
                vault,
                note_id="arch-core-pipeline",
                title="Core Pipeline",
                project="global",
                tags=["architecture", "pipeline"],
                summary="Describes the modular processing pipeline.",
            )
            init_cam.create_note(
                vault,
                note_id="dec-json-config",
                title="JSON Configuration",
                project="web-api",
                tags=["decision", "config"],
                links=["arch-core-pipeline"],
                source_files=["src/config.py"],
                summary="Explains why JSON was chosen for config storage.",
            )
            self.assertEqual(validate_cam.validate_vault(vault), [])

    def test_create_note_with_body_inserts_title_unless_h1_already_present(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / ".cam"
            init_cam.init_vault(vault, git_init=False)
            p1 = init_cam.create_note(
                vault,
                note_id="con-auto-heading",
                title="Auto Heading Inserted",
                body_text="- Body without H1 heading.",
                summary="Inserts H1 when body omits it.",
            )
            txt1 = p1.read_text(encoding="utf-8")
            self.assertEqual(txt1.count("# Auto Heading Inserted"), 1)

            p2 = init_cam.create_note(
                vault,
                note_id="con-existing-heading",
                title="Existing Heading",
                body_text="# Existing Heading\n\n- Body already has H1.",
                summary="Skips duplicate H1 when body already starts with #.",
            )
            txt2 = p2.read_text(encoding="utf-8")
            self.assertEqual(txt2.count("# Existing Heading"), 1)
            self.assertEqual(validate_cam.validate_vault(vault), [])

    def test_git_autocommit_and_bare_remote_sync(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / ".cam"
            state = Path(tmp) / "state"
            old_state = os.environ.get("CAM_STATE_DIR")
            os.environ["CAM_STATE_DIR"] = str(state)
            try:
                # 1. Initialize git-backed vault and create a note (triggers real git auto-commit)
                init_cam.init_vault(vault, git_init=True)
                init_cam.create_note(
                    vault,
                    note_id="dec-git-vault",
                    title="Git-Backed Vault",
                    project="global",
                    tags=["git", "backup"],
                    summary="Every memory save creates an atomic Git commit.",
                )

                log = subprocess.run(
                    ["git", "-C", str(vault), "log", "--oneline"],
                    check=True,
                    capture_output=True,
                    text=True,
                ).stdout
                self.assertIn("cam: initialize memory vault", log)
                self.assertIn("cam: save dec-git-vault (global)", log)

                # 2. Untracked manual Obsidian edit is committed cleanly via cmd_sync (without remote)
                (vault / "INDEX.md").write_text(
                    (vault / "INDEX.md").read_text(encoding="utf-8") + "<!-- manual edit -->\n",
                    encoding="utf-8",
                )
                self.assertEqual(cam_git.cmd_sync(vault, message="cam: sync manual obsidian edit"), 0)

                log_after = subprocess.run(
                    ["git", "-C", str(vault), "log", "--oneline"],
                    check=True,
                    capture_output=True,
                    text=True,
                ).stdout
                self.assertIn("cam: sync manual obsidian edit", log_after)

                # 3. CAM_GIT_AUTOCOMMIT=0 skips auto-commit while still writing the file
                old_env = os.environ.get("CAM_GIT_AUTOCOMMIT")
                os.environ["CAM_GIT_AUTOCOMMIT"] = "0"
                try:
                    init_cam.create_note(
                        vault,
                        note_id="con-no-autocommit",
                        title="Opt Out Auto Commit",
                        summary="File written without auto-committing.",
                    )
                finally:
                    if old_env is None:
                        os.environ.pop("CAM_GIT_AUTOCOMMIT", None)
                    else:
                        os.environ["CAM_GIT_AUTOCOMMIT"] = old_env

                dirty = subprocess.run(
                    ["git", "-C", str(vault), "status", "--porcelain"],
                    check=True,
                    capture_output=True,
                    text=True,
                ).stdout
                self.assertIn("con-no-autocommit.md", dirty)

                # 4. Wiring and updating remote origin works cleanly
                self.assertEqual(cam_git.cmd_remote(vault, "https://example.invalid/cam-vault.git"), 0)
                self.assertEqual(cam_git.has_origin(vault), "https://example.invalid/cam-vault.git")
            finally:
                if old_state is None:
                    os.environ.pop("CAM_STATE_DIR", None)
                else:
                    os.environ["CAM_STATE_DIR"] = old_state

    def test_git_autocommit_scoped_paths_do_not_sweep_manual_edits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / ".cam"
            state = Path(tmp) / "state"
            old_state = os.environ.get("CAM_STATE_DIR")
            os.environ["CAM_STATE_DIR"] = str(state)
            try:
                init_cam.init_vault(vault, git_init=True)
                # Manual unstaged file + manually pre-staged file (e.g. edited in Obsidian)
                (vault / "manual-unstaged.md").write_text("# Unstaged\n", encoding="utf-8")
                (vault / "manual-staged.md").write_text("# Pre-staged\n", encoding="utf-8")
                subprocess.run(
                    ["git", "-C", str(vault), "add", "manual-staged.md"],
                    check=True,
                    capture_output=True,
                )

                saved = init_cam.create_note(
                    vault,
                    note_id="con-scoped-commit",
                    title="Scoped Commit",
                    project="global",
                    tags=["git"],
                    summary="Commits only the saved note and INDEX.md.",
                )

                committed_files = set(
                    subprocess.run(
                        ["git", "-C", str(vault), "show", "--name-only", "--pretty=format:", "HEAD"],
                        check=True,
                        capture_output=True,
                        text=True,
                    ).stdout.splitlines()
                ) - {""}
                self.assertEqual(committed_files, {"con-scoped-commit.md", "INDEX.md"})

                status = subprocess.run(
                    ["git", "-C", str(vault), "status", "--porcelain"],
                    check=True,
                    capture_output=True,
                    text=True,
                ).stdout
                self.assertIn("A  manual-staged.md", status)
                self.assertIn("?? manual-unstaged.md", status)

                # Unchanged target path returns clean even when unrelated files are dirty
                ok, reason = cam_git.auto_commit(vault, "noop", paths=[saved])
                self.assertFalse(ok)
                self.assertEqual(reason, "clean")
            finally:
                if old_state is None:
                    os.environ.pop("CAM_STATE_DIR", None)
                else:
                    os.environ["CAM_STATE_DIR"] = old_state

    def test_vault_lock_serializes_concurrent_saves_and_git_commits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / ".cam"
            state = Path(tmp) / "state"
            old_state = os.environ.get("CAM_STATE_DIR")
            os.environ["CAM_STATE_DIR"] = str(state)
            try:
                init_cam.init_vault(vault, git_init=True)
                errors: list[Exception] = []

                def _worker(idx: int) -> None:
                    try:
                        init_cam.create_note(
                            vault,
                            note_id=f"con-parallel-{idx}",
                            title=f"Parallel Note {idx}",
                            project="global",
                            tags=["concurrency"],
                            summary=f"Concurrent save #{idx}.",
                        )
                    except Exception as exc:  # noqa: BLE001
                        errors.append(exc)

                threads = [threading.Thread(target=_worker, args=(i,)) for i in range(6)]
                for t in threads:
                    t.start()
                for t in threads:
                    t.join(timeout=20)

                self.assertEqual(errors, [])
                self.assertEqual(validate_cam.validate_vault(vault), [])
                # No lock files ever created inside the vault itself
                self.assertEqual(list(vault.glob("*.lock")), [])

                log = subprocess.run(
                    ["git", "-C", str(vault), "log", "--oneline"],
                    check=True,
                    capture_output=True,
                    text=True,
                ).stdout
                for i in range(6):
                    self.assertIn(f"cam: save con-parallel-{i} (global)", log)

                dirty = subprocess.run(
                    ["git", "-C", str(vault), "status", "--porcelain"],
                    check=True,
                    capture_output=True,
                    text=True,
                ).stdout.strip()
                self.assertEqual(dirty, "")
            finally:
                if old_state is None:
                    os.environ.pop("CAM_STATE_DIR", None)
                else:
                    os.environ["CAM_STATE_DIR"] = old_state

    def test_obsidian_wikilink_aliases_headings_and_property_links(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / ".cam"
            init_cam.init_vault(vault, git_init=False)
            init_cam.create_note(
                vault,
                note_id="arch-event-bus",
                title="Event Bus",
                tags=["architecture"],
                summary="Pub/sub message broker topology.",
            )
            obsidian_note = vault / "dec-retry-queue.md"
            obsidian_note.write_text(
                "---\n"
                "id: dec-retry-queue\n"
                "project: global\n"
                "tags: [decision, obsidian]\n"
                'links: ["[[arch-event-bus]]"]\n'
                "source_files: []\n"
                "updated: 2026-12-20\n"
                "---\n\n"
                "# Retry Queue\n\n"
                "Uses [[arch-event-bus|Event Bus Architecture]] and [[arch-event-bus#Summary]].\n",
                encoding="utf-8",
            )
            idx = vault / "INDEX.md"
            idx.write_text(
                idx.read_text(encoding="utf-8")
                + "\n- [[dec-retry-queue]] — Dead-letter retry queue [decision]\n",
                encoding="utf-8",
            )
            self.assertEqual(validate_cam.validate_vault(vault), [])
            hits = cam_recall.recall(vault, query="message broker", limit=6, use_qmd=False)
            self.assertEqual([d.note_id for d, _ in hits], ["arch-event-bus", "dec-retry-queue"])

    def test_validator_supports_multiline_yaml_and_ignores_code_spans(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / ".cam"
            init_cam.init_vault(vault, git_init=False)
            note = vault / "con-linking.md"
            note.write_text(
                "---\n"
                "id: con-linking\n"
                "tags:\n"
                "  - conventions\n"
                "  - markdown\n"
                "links:\n"
                "source_files:\n"
                "  - docs/guide.md\n"
                "updated: 2026-12-20\n"
                "---\n\n"
                "# Linking Convention\n\n"
                "Inline code example `[[nonexistent-example]]` should be ignored.\n"
                "```markdown\n[[also-ignored-in-fence]]\n```\n",
                encoding="utf-8",
            )
            idx = vault / "INDEX.md"
            idx.write_text(
                idx.read_text(encoding="utf-8") + "\n- [[con-linking]] — Linking syntax [conventions]\n",
                encoding="utf-8",
            )
            self.assertEqual(validate_cam.validate_vault(vault), [])

    def test_validator_catches_line_limits_and_broken_links(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / ".cam"
            init_cam.init_vault(vault, git_init=False)

            bad_note = vault / "bug-race-condition.md"
            body_lines = "\n".join(f"- line {i}" for i in range(80))
            bad_note.write_text(
                "---\n"
                "id: bug-race-condition\n"
                "tags: [bug]\n"
                "links: [arch-does-not-exist]\n"
                "source_files: []\n"
                "updated: 2026-12-20\n"
                "---\n\n"
                "See [[dec-missing-note]].\n"
                f"{body_lines}\n",
                encoding="utf-8",
            )

            errors = validate_cam.validate_vault(vault)
            joined = "\n".join(errors)
            self.assertIn("must be strictly < 80", joined)
            self.assertIn("missing note 'arch-does-not-exist'", joined)
            self.assertIn("broken inline wikilink [[dec-missing-note]]", joined)
            self.assertIn("not listed in INDEX.md", joined)

    def test_validator_catches_invalid_prefix_and_missing_frontmatter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / ".cam"
            init_cam.init_vault(vault, git_init=False)
            (vault / "misc-notes.md").write_text("# No frontmatter\n", encoding="utf-8")
            errors = validate_cam.validate_vault(vault)
            joined = "\n".join(errors)
            self.assertIn("filename must match <prefix>-<kebab-slug>.md", joined)
            self.assertIn("missing valid YAML frontmatter", joined)

    def test_validator_catches_handoff_limit_and_missing_section(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / ".cam"
            init_cam.init_vault(vault, git_init=False)
            (vault / "handoff-current.md").write_text(
                "# Handoff\n" + "\n".join(f"line {i}" for i in range(62)) + "\n",
                encoding="utf-8",
            )
            errors = validate_cam.validate_vault(vault)
            joined = "\n".join(errors)
            self.assertIn("must be strictly < 60", joined)
            self.assertIn("missing required section '## Active Goal'", joined)

    def test_validator_tag_hygiene_warnings_by_default_and_strict_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / ".cam"
            init_cam.init_vault(vault, git_init=False)

            # Hand-crafted note with over-cap (>6), type echo, bare family word, unknown tag, and >3 in family
            note = vault / "dec-tag-audit.md"
            note.write_text(
                "---\n"
                "id: dec-tag-audit\n"
                "project: global\n"
                "tags: [decision, pitfall, mystery-tag, tool-git, tool-uv, tool-pytest, tool-ruff]\n"
                "links: []\n"
                "source_files: []\n"
                "updated: 2026-12-21\n"
                "---\n\n"
                "# Tag Audit Test\n\n"
                "- Exercises tag hygiene warning checks.\n",
                encoding="utf-8",
            )
            idx = vault / "INDEX.md"
            idx.write_text(
                idx.read_text(encoding="utf-8") + "\n- [[dec-tag-audit]] — Tag audit test [testing]\n",
                encoding="utf-8",
            )

            # Hard invariants still pass (backward compatible with existing vaults!)
            self.assertEqual(validate_cam.validate_vault(vault), [])

            warnings = validate_cam.collect_tag_warnings(vault)
            joined = "\n".join(warnings)
            self.assertIn("exceeds cap of 6", joined)
            self.assertIn("echoes note prefix 'dec-'", joined)
            self.assertIn("bare family tag 'pitfall'", joined)
            self.assertIn("unknown tag 'mystery-tag'", joined)
            self.assertIn("4 tags in family 'tool-' (max 3)", joined)

            # Default CLI exits 0 while printing warnings to stderr
            proc_default = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "validate_cam.py"), "--vault", str(vault)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc_default.returncode, 0)
            self.assertIn("warning:", proc_default.stderr)
            self.assertIn("OK (with", proc_default.stdout)

            # --strict-tags exits 1 on tag warnings
            proc_strict = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "validate_cam.py"),
                    "--vault",
                    str(vault),
                    "--strict-tags",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc_strict.returncode, 1)

            # Clean note using valid vocabulary + custom domain family emits zero warnings
            vocab = json.loads((vault / "tags.json").read_text(encoding="utf-8"))
            vocab["families"]["imaging"] = "Medical imaging modality or step"
            (vault / "tags.json").write_text(json.dumps(vocab, indent=2) + "\n", encoding="utf-8")
            note.write_text(
                "---\n"
                "id: dec-tag-audit\n"
                "project: global\n"
                "tags: [tool-pytest, practise-tdd, imaging-ct, testing]\n"
                "links: []\n"
                "source_files: []\n"
                "updated: 2026-12-21\n"
                "---\n\n"
                "# Tag Audit Test\n\n"
                "- Clean tags.\n",
                encoding="utf-8",
            )
            self.assertEqual(validate_cam.collect_tag_warnings(vault), [])

            # Test block-list tags, uppercase, duplicates, drop-list, synonym, umbrella, project echo, and inline comments
            vocab["tags"]["tools"] = "Allowed standalone umbrella"
            vocab["umbrellas"]["git-stuff"] = "git"  # missing trailing '-' must still normalize to 'git-'
            (vault / "tags.json").write_text(json.dumps(vocab, indent=2) + "\n", encoding="utf-8")
            edge_note = vault / "con-edge-tags.md"
            edge_note.write_text(
                "---\n"
                "id: con-edge-tags\n"
                "project: billing\n"
                "tags:\n"
                "  - Testing\n"
                "  - testing\n"
                "  - claude-import\n"
                "  - tests\n"
                "  - tools\n"
                "  - tool-git\n"
                "  - git-stuff\n"
                "  - github\n"
                "  - billing\n"
                "links: []\n"
                "source_files: []\n"
                "updated: 2026-12-21\n"
                "---\n\n"
                "# Edge Tags\n",
                encoding="utf-8",
            )
            edge_warns = "\n".join(validate_cam.collect_tag_warnings(vault))
            self.assertIn("lowercase kebab-case", edge_warns)
            self.assertIn("duplicate tag 'testing'", edge_warns)
            self.assertIn("disallowed tag 'claude-import'", edge_warns)
            self.assertIn("synonym for 'testing'", edge_warns)
            self.assertIn("redundant umbrella tag 'tools'", edge_warns)
            self.assertNotIn("redundant umbrella tag 'git-stuff'", edge_warns)
            self.assertIn("echoes note project 'billing'", edge_warns)

            # Inline '# comment' after YAML flow list parses cleanly in both validate_cam and cam_recall
            comment_note = vault / "con-inline-comment.md"
            comment_note.write_text(
                "---\n"
                "id: con-inline-comment\n"
                "project: global\n"
                "tags: [storage, database]  # inline comment\n"
                "links: []\n"
                "source_files: []\n"
                "updated: 2026-12-21\n"
                "---\n\n"
                "# Inline Comment\n",
                encoding="utf-8",
            )
            edge_note.unlink()
            self.assertEqual(validate_cam.collect_tag_warnings(vault), [])
            loaded_docs = {d.note_id: d for d in cam_recall.load_notes(vault)}
            self.assertEqual(loaded_docs["con-inline-comment"].tags, ["storage", "database"])

            # Invalid JSON or wrong container types in tags.json warn cleanly without crashing
            (vault / "tags.json").write_text("{bad json", encoding="utf-8")
            bad_json_warns = "\n".join(validate_cam.collect_tag_warnings(vault))
            self.assertIn("invalid JSON", bad_json_warns)

            (vault / "tags.json").write_text(
                json.dumps({"synonyms": ["tests"], "type_aliases": {"con": "convention"}}),
                encoding="utf-8",
            )
            bad_type_warns = "\n".join(validate_cam.collect_tag_warnings(vault))
            self.assertIn("'synonyms' must be a JSON object", bad_type_warns)


class TestRecallAndQmdHybridFusion(unittest.TestCase):
    def test_cross_project_bm25_project_boost_and_one_hop_links(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / ".cam"
            init_cam.init_vault(vault, git_init=False)
            init_cam.create_note(
                vault,
                note_id="con-retry-policy",
                title="Retry Policy Standard",
                project="global",
                tags=["http", "retries"],
                summary="Exponential backoff with jitter for idempotent HTTP requests.",
            )
            init_cam.create_note(
                vault,
                note_id="arch-auth-flow",
                title="Authentication Flow",
                project="alpha",
                tags=["auth", "jwt"],
                summary="Stateless JWT token rotation and cookie verification.",
            )
            init_cam.create_note(
                vault,
                note_id="dec-refresh-ttl",
                title="Refresh Token TTL",
                project="beta",
                tags=["security"],
                links=["arch-auth-flow"],
                summary="Chose 14-day sliding refresh window for mobile clients.",
            )

            # Searching from project beta still finds alpha + linked beta + global notes
            hits = cam_recall.recall(
                vault, query="JWT token rotation", project="alpha", limit=6, use_qmd=False
            )
            ids = [doc.note_id for doc, _ in hits]
            self.assertEqual(ids[0], "arch-auth-flow")
            self.assertIn("dec-refresh-ttl", ids)
            self.assertNotIn("con-retry-policy", ids)

            # Global standard searchable from any project
            global_hits = cam_recall.recall(
                vault, query="exponential backoff", project="beta", limit=6, use_qmd=False
            )
            self.assertEqual([doc.note_id for doc, _ in global_hits], ["con-retry-policy"])

    def test_qmd_http_vector_fusion_when_qmd_online(self) -> None:
        """Start a local mock QMD Streamable HTTP server and verify hybrid fusion with BM25F."""
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / ".cam"
            init_cam.init_vault(vault, git_init=False)
            init_cam.create_note(
                vault,
                note_id="dom-billing-proration",
                title="Subscription Proration",
                project="billing",
                tags=["finance"],
                summary="Calculates mid-cycle invoice adjustments on tier upgrades.",
            )
            init_cam.create_note(
                vault,
                note_id="con-logging-format",
                title="Structured Logging",
                project="global",
                tags=["observability"],
                summary="Emit JSON structured logs with trace_id.",
            )

            class MockQmdHandler(http.server.BaseHTTPRequestHandler):
                def do_POST(self) -> None:  # noqa: N802
                    length = int(self.headers.get("Content-Length", "0"))
                    req = json.loads(self.rfile.read(length).decode("utf-8"))
                    method = req.get("method")
                    if method == "initialize":
                        body = {"jsonrpc": "2.0", "id": req["id"], "result": {"serverInfo": {"name": "qmd"}}}
                    else:
                        # Semantic match where query words ("charging upgrades") don't literally match note
                        body = {
                            "jsonrpc": "2.0",
                            "id": req["id"],
                            "result": {
                                "content": [
                                    {
                                        "type": "text",
                                        "text": "1. cam/dom-billing-proration.md (score 0.91)",
                                    }
                                ]
                            },
                        }
                    encoded = json.dumps(body).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(encoded)))
                    self.end_headers()
                    self.wfile.write(encoded)

                def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                    pass

            server = http.server.HTTPServer(("127.0.0.1", 0), MockQmdHandler)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                hits = cam_recall.recall(
                    vault,
                    query="how do we handle charging customers on plan switches",
                    limit=6,
                    use_qmd=True,
                    qmd_endpoint=f"http://127.0.0.1:{port}/mcp",
                )
                self.assertTrue(hits)
                self.assertEqual(hits[0][0].note_id, "dom-billing-proration")
                self.assertIn("qmd-vector", hits[0][1])
            finally:
                server.shutdown()
                server.server_close()

    def test_qmd_offline_cache_skips_repeat_connects_and_is_keyed_by_url(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state"
            old_state = os.environ.get("CAM_STATE_DIR")
            old_ttl = os.environ.get("CAM_QMD_OFFLINE_TTL")
            os.environ["CAM_STATE_DIR"] = str(state)
            os.environ.pop("CAM_QMD_OFFLINE_TTL", None)
            try:
                offline_url = "http://127.0.0.1:1/mcp"
                other_url = "http://127.0.0.1:2/mcp"

                with mock.patch(
                    "socket.create_connection", side_effect=OSError("connection refused")
                ) as m_conn:
                    self.assertEqual(
                        cam_recall.query_qmd_http("test query", qmd_endpoint=offline_url), []
                    )
                    self.assertEqual(m_conn.call_count, 1)
                    _, kwargs = m_conn.call_args
                    self.assertLessEqual(kwargs["timeout"], 0.15)

                    # Second call to the same URL hits negative cache (0 socket calls)
                    self.assertEqual(
                        cam_recall.query_qmd_http("another query", qmd_endpoint=offline_url), []
                    )
                    self.assertEqual(m_conn.call_count, 1)

                    # Different endpoint URL is NOT blocked by offline_url's cache entry
                    self.assertEqual(
                        cam_recall.query_qmd_http("other query", qmd_endpoint=other_url), []
                    )
                    self.assertEqual(m_conn.call_count, 2)

                    # Clearing the entry allows probing offline_url again
                    cam_recall.clear_qmd_offline_cache(offline_url)
                    self.assertEqual(
                        cam_recall.query_qmd_http("retry query", qmd_endpoint=offline_url), []
                    )
                    self.assertEqual(m_conn.call_count, 3)

                    # Setting CAM_QMD_OFFLINE_TTL=0 bypasses negative cache
                    os.environ["CAM_QMD_OFFLINE_TTL"] = "0"
                    self.assertEqual(
                        cam_recall.query_qmd_http("no cache", qmd_endpoint=offline_url), []
                    )
                    self.assertEqual(m_conn.call_count, 4)
            finally:
                if old_state is None:
                    os.environ.pop("CAM_STATE_DIR", None)
                else:
                    os.environ["CAM_STATE_DIR"] = old_state
                if old_ttl is None:
                    os.environ.pop("CAM_QMD_OFFLINE_TTL", None)
                else:
                    os.environ["CAM_QMD_OFFLINE_TTL"] = old_ttl

    def test_aliases_bilingual_weights_sections_and_filter_safe_bounded_one_hop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / ".cam"
            init_cam.init_vault(vault, git_init=False)

            # Create 8 notes sharing a ubiquitous broad tag ("common-tag") to verify IDF/tag dampening
            init_cam.create_note(
                vault,
                note_id="arch-oauth-flow",
                title="OAuth Session Flow",
                project="api",
                aliases=["uwierzytelnianie", "sso login"],
                tags=["common-tag", "security"],
                body_text=(
                    "# OAuth Session Flow\n\n"
                    "## Details\n"
                    "- PKCE handshake stores encrypted cookies.\n\n"
                    "## Links\n"
                    "- Mentions [[bug-cache-stampede]] only in Links section.\n\n"
                    "## History\n"
                    "- Old legacy kerberos note text should not score.\n"
                ),
                summary="OAuth PKCE session handling.",
            )
            init_cam.create_note(
                vault,
                note_id="bug-cache-stampede",
                title="Cache Stampede Fix",
                project="api",
                aliases=["błąd pamięci podręcznej"],
                tags=["common-tag", "redis"],
                links=["arch-oauth-flow"],
                body_text="# Cache Stampede Fix\n\n## Details\n- Singleflight coalescing prevents thundering herd.\n",
                summary="Uses singleflight lock for hot keys.",
            )
            init_cam.create_note(
                vault,
                note_id="dec-queue-engine",
                title="Queue Engine Choice",
                project="worker",
                tags=["common-tag", "queues"],
                links=["bug-cache-stampede"],
                body_text="# Queue Engine Choice\n\n## Details\n- Selected Redis Streams for consumer groups.\n",
                summary="Selected Redis Streams over RabbitMQ.",
            )
            for idx in range(5):
                extra = " mentioning singleflight" if idx < 2 else ""
                init_cam.create_note(
                    vault,
                    note_id=f"con-broad-{idx}",
                    title=f"Broad Note {idx}",
                    project="global",
                    tags=["common-tag", "security"],
                    body_text=f"# Broad Note {idx}\n\n## Details\n- Generic rule {idx}{extra}.\n",
                    summary=f"Generic note {idx}.",
                )

            self.assertEqual(validate_cam.validate_vault(vault), [])

            # 1. Bilingual Polish alias with diacritics finds the exact note at rank 1
            pl_hits = cam_recall.recall(vault, query="uwierzytelnianie", limit=6, use_qmd=False)
            self.assertEqual(pl_hits[0][0].note_id, "arch-oauth-flow")
            pl_bug = cam_recall.recall(vault, query="błąd pamięci", limit=6, use_qmd=False)
            self.assertEqual(pl_bug[0][0].note_id, "bug-cache-stampede")

            # 2. ## Details IS scored; ## Links and ## History are NOT scored
            details_hits = cam_recall.recall(vault, query="PKCE handshake", limit=6, use_qmd=False)
            self.assertEqual(details_hits[0][0].note_id, "arch-oauth-flow")
            history_hits = cam_recall.recall(vault, query="kerberos", limit=6, use_qmd=False)
            self.assertEqual(history_hits, [])
            links_only_hits = cam_recall.recall(vault, query="stampede", limit=6, use_qmd=False)
            self.assertEqual(links_only_hits[0][0].note_id, "bug-cache-stampede")

            # 3. Title/body match beats ubiquitous tag-only matches
            spec_hits = cam_recall.recall(
                vault, query="common-tag thundering herd", limit=6, use_qmd=False
            )
            self.assertEqual(spec_hits[0][0].note_id, "bug-cache-stampede")

            # 4. 1-hop expansion MUST respect --prefix filter (no cross-prefix leak)
            pref_hits = cam_recall.recall(
                vault, query="Redis Streams", prefix="dec", limit=6, use_qmd=False
            )
            self.assertEqual([d.note_id for d, _ in pref_hits], ["dec-queue-engine"])

            # 5. Bounded 1-hop: 3 primary hits (< limit=6) must NOT pad slots 4..6 with 1-hop neighbors
            multi_hits = cam_recall.recall(vault, query="singleflight", limit=6, use_qmd=False)
            multi_ids = [d.note_id for d, _ in multi_hits]
            self.assertEqual(len(multi_ids), 3)
            self.assertIn("bug-cache-stampede", multi_ids)
            self.assertNotIn("arch-oauth-flow", multi_ids)
            self.assertNotIn("dec-queue-engine", multi_ids)

    def test_recall_eval_benchmark_cli_and_metrics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / ".cam"
            init_cam.init_vault(vault, git_init=False)

            notes_spec = [
                ("arch-event-bus", "Event Bus Topology", "core", ["broker", "pubsub"], ["messaging"], "Async fanout broker."),
                ("dec-sqlite-wal", "SQLite WAL Mode", "storage", ["write ahead log"], ["sqlite", "db"], "Enables WAL for concurrent readers."),
                ("con-error-codes", "Typed Error Codes", "global", ["kody błędów"], ["errors"], "Return structured error enums."),
                ("bug-utf8-bom", "UTF-8 BOM Parser Crash", "cli", ["bom bug"], ["encoding"], "Strip UTF-8 BOM before JSON parse."),
                ("dom-invoice-tax", "VAT Tax Rounding", "billing", ["zaokrąglanie vat"], ["tax"], "Round VAT half-up per line item."),
                ("con-ci-lint", "CI Lint Standard", "global", [], ["ci"], "Run ruff and unittest on every PR."),
            ]
            for nid, title, proj, aliases, tags, summ in notes_spec:
                init_cam.create_note(
                    vault,
                    note_id=nid,
                    title=title,
                    project=proj,
                    aliases=aliases,
                    tags=tags,
                    summary=summ,
                )

            cases = [
                {"query": "pubsub broker", "expected": "arch-event-bus"},
                {"query": "write ahead log concurrent readers", "expected": ["dec-sqlite-wal"]},
                {"query": "kody błędów", "expected": "con-error-codes"},
                {"query": "UTF-8 BOM JSON parse", "expected": "bug-utf8-bom"},
                {"query": "zaokrąglanie vat", "expected": "dom-invoice-tax", "project": "billing"},
                {"query": "unittest ruff PR", "expected": "con-ci-lint"},
            ]
            report = cam_recall.evaluate_recall(vault, cases, use_qmd=False)
            self.assertEqual(report["total"], 6)
            self.assertEqual(report["hit_at_1"], 6)
            self.assertEqual(report["hit_at_3"], 6)
            self.assertEqual(report["misses"], [])

            eval_json = Path(tmp) / "eval.json"
            eval_json.write_text(json.dumps({"cases": cases}), encoding="utf-8")
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "cam_recall.py"),
                    "--vault",
                    str(vault),
                    "--no-qmd",
                    "--eval",
                    str(eval_json),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=True,
            )
            self.assertIn("hit@1=6/6 (100.0%)", proc.stdout)
            self.assertIn("hit@3=6/6 (100.0%)", proc.stdout)

    def test_family_tags_indexed_by_name_part_only_while_tag_filter_stays_exact(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / ".cam"
            init_cam.init_vault(vault, git_init=False)

            # Add a custom domain family in <vault>/tags.json as well
            vocab = json.loads((vault / "tags.json").read_text(encoding="utf-8"))
            vocab["families"]["imaging"] = "Imaging pipeline step"
            (vault / "tags.json").write_text(json.dumps(vocab, indent=2) + "\n", encoding="utf-8")

            init_cam.create_note(
                vault,
                note_id="con-commit-hooks",
                title="Commit Hooks",
                project="global",
                tags=["tool-pytest", "service-s3", "pitfall-environment", "imaging-voronoi"],
                body_text="# Commit Hooks\n\n## Details\n- Keep checks fast and reproducible.\n",
                summary="Keep checks fast and reproducible.",
            )
            init_cam.create_note(
                vault,
                note_id="con-release-flow",
                title="Release Flow",
                project="global",
                tags=["ci-cd", "practise-small-commits"],
                body_text="# Release Flow\n\n## Details\n- Ship incremental releases.\n",
                summary="Ship incremental releases.",
            )

            # Generic family prefixes must NOT match notes solely via family tags
            for fam_word in ("tool", "service", "pitfall", "practise", "imaging"):
                self.assertEqual(
                    cam_recall.recall(vault, query=fam_word, limit=6, use_qmd=False),
                    [],
                    msg=f"Family prefix '{fam_word}' unexpectedly matched via tag text",
                )

            # Specific name parts of family tags (and bare hyphenated area tags) DO match
            self.assertEqual(
                [d.note_id for d, _ in cam_recall.recall(vault, query="pytest", limit=6, use_qmd=False)],
                ["con-commit-hooks"],
            )
            self.assertEqual(
                [d.note_id for d, _ in cam_recall.recall(vault, query="voronoi", limit=6, use_qmd=False)],
                ["con-commit-hooks"],
            )
            self.assertEqual(
                [d.note_id for d, _ in cam_recall.recall(vault, query="ci-cd", limit=6, use_qmd=False)],
                ["con-release-flow"],
            )
            # Atomic full family-tag queries and exact terms also match cleanly
            self.assertEqual(
                [d.note_id for d, _ in cam_recall.recall(vault, query="tool-pytest", limit=6, use_qmd=False)],
                ["con-commit-hooks"],
            )
            self.assertEqual(
                [
                    d.note_id
                    for d, _ in cam_recall.recall(
                        vault, terms=["practise-small-commits"], limit=6, use_qmd=False
                    )
                ],
                ["con-release-flow"],
            )

            # Exact --tags filtering matches ONLY full tag strings
            self.assertEqual(
                [d.note_id for d, _ in cam_recall.recall(vault, tags=["tool-pytest"], use_qmd=False)],
                ["con-commit-hooks"],
            )
            self.assertEqual(
                cam_recall.recall(vault, tags=["pytest"], use_qmd=False),
                [],
            )


class TestCamMcpServer(unittest.TestCase):
    def test_mcp_stdio_save_search_get_handoff_and_guards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / ".cam"
            state = Path(tmp) / "state"
            env = dict(os.environ)
            env["CAM_VAULT"] = str(vault)
            env["CAM_STATE_DIR"] = str(state)
            env["CAM_QMD_URL"] = "http://127.0.0.1:1/mcp"  # offline port -> instant local BM25F fallback

            messages = [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "cam_save",
                        "arguments": {
                            "note_id": "con-postgres-migrations",
                            "project": "global",
                            "summary": "Always use zero-downtime expand-and-contract migrations.",
                            "tags": ["postgres", "migrations"],
                            "body": "# Postgres Migrations\n\n- Never drop a column in the same release as code reads it.\n",
                        },
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {
                        "name": "cam_search",
                        "arguments": {"query": "zero downtime postgres migration"},
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "id": 5,
                    "method": "tools/call",
                    "params": {
                        "name": "cam_get",
                        "arguments": {"note_id": "[[con-postgres-migrations]]"},
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "id": 6,
                    "method": "tools/call",
                    "params": {
                        "name": "cam_get",
                        "arguments": {"note_id": "../secret"},
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "id": 7,
                    "method": "tools/call",
                    "params": {
                        "name": "cam_handoff",
                        "arguments": {
                            "active_goal": "Standardize DB migrations across services",
                            "recent_changes": ["Added con-postgres-migrations to shared vault"],
                            "verification_status": "All unit tests pass",
                            "next_step": "Apply standard to billing service",
                            "relevant_links": ["[[con-postgres-migrations]] — migration rule"],
                        },
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "id": 8,
                    "method": "tools/call",
                    "params": {"name": "unknown_tool", "arguments": {}},
                },
            ]

            payload = "".join(json.dumps(m) + "\n" for m in messages)
            proc = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "cam_mcp.py")],
                input=payload,
                capture_output=True,
                text=True,
                encoding="utf-8",
                env=env,
                check=True,
                timeout=30,
            )
            replies = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
            self.assertEqual(len(replies), 8)  # notification yields no response

            init_r, list_r, save_r, search_r, get_r, bad_get_r, handoff_r, bad_tool_r = replies
            self.assertEqual(init_r["result"]["serverInfo"]["name"], "cam")
            self.assertEqual(
                [t["name"] for t in list_r["result"]["tools"]],
                ["cam_search", "cam_get", "cam_save", "cam_handoff"],
            )
            self.assertFalse(save_r["result"]["isError"])
            self.assertIn("con-postgres-migrations", search_r["result"]["content"][0]["text"])
            self.assertIn("expand-and-contract", (vault / "INDEX.md").read_text(encoding="utf-8"))
            self.assertIn("Never drop a column", get_r["result"]["content"][0]["text"])
            self.assertTrue(bad_get_r["result"]["isError"])
            self.assertFalse(handoff_r["result"]["isError"])
            self.assertEqual(bad_tool_r["error"]["code"], -32602)

            # Resulting vault satisfies every CAM invariant
            self.assertEqual(validate_cam.validate_vault(vault), [])

    def test_cam_save_normalizes_tags_links_and_drops_missing_targets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / ".cam"
            state = Path(tmp) / "state"
            init_cam.init_vault(vault, git_init=False)
            init_cam.create_note(
                vault,
                note_id="arch-core-bus",
                title="Core Bus",
                tags=["#Core_Arch", "Core Arch", "BUS"],
                summary="Existing target note.",
            )

            old_vault = os.environ.get("CAM_VAULT")
            old_state = os.environ.get("CAM_STATE_DIR")
            os.environ["CAM_VAULT"] = str(vault)
            os.environ["CAM_STATE_DIR"] = str(state)
            try:
                res = cam_mcp.call_tool(
                    "cam_save",
                    {
                        "note_id": "dec-retry-worker",
                        "summary": "Worker retries failed messages.",
                        "tags": ["Worker_Queue", "#worker queue", "HTTP"],
                        "aliases": ["ponawianie", "Retry Worker"],
                        "links": [
                            "[[arch-core-bus|Core Bus]]",
                            "arch-hallucinated-note",
                            "dec-retry-worker",
                        ],
                        "body": (
                            "# Retry Worker\n\n"
                            "- Uses [[arch-core-bus]] and mentions [[dec-not-created-yet]].\n"
                        ),
                    },
                )
                self.assertFalse(res["isError"])
                reply = res["content"][0]["text"]
                self.assertIn("dropped missing links: arch-hallucinated-note", reply)
                self.assertIn("unresolved inline wikilinks: [[dec-not-created-yet]]", reply)

                saved_txt = (vault / "dec-retry-worker.md").read_text(encoding="utf-8")
                self.assertIn("tags: [worker-queue, http]", saved_txt)
                self.assertIn("links: [arch-core-bus]", saved_txt)
                self.assertNotIn("arch-hallucinated-note", saved_txt)
                self.assertIn("aliases: [ponawianie, Retry Worker]", saved_txt)

                core_txt = (vault / "arch-core-bus.md").read_text(encoding="utf-8")
                self.assertIn("tags: [core-arch, bus]", core_txt)

                # Frontmatter links validate cleanly (ignoring the explicit dangling inline link)
                errors = validate_cam.validate_vault(vault)
                self.assertEqual(len(errors), 1)
                self.assertIn("broken inline wikilink [[dec-not-created-yet]]", errors[0])
            finally:
                if old_vault is None:
                    os.environ.pop("CAM_VAULT", None)
                else:
                    os.environ["CAM_VAULT"] = old_vault
                if old_state is None:
                    os.environ.pop("CAM_STATE_DIR", None)
                else:
                    os.environ["CAM_STATE_DIR"] = old_state

    def test_cam_save_enforces_tag_cap_family_limit_and_type_echo_with_warnings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / ".cam"
            state = Path(tmp) / "state"
            init_cam.init_vault(vault, git_init=False)

            # Pre-existing legacy note must remain completely untouched
            legacy = vault / "bug-legacy-note.md"
            legacy_content = (
                "---\n"
                "id: bug-legacy-note\n"
                "project: global\n"
                "tags: [bug, pitfall, a, b, c, d]\n"
                "links: []\n"
                "source_files: []\n"
                "updated: 2026-12-20\n"
                "---\n\n"
                "# Legacy Note\n\n"
                "- Untouched old note.\n"
            )
            legacy.write_text(legacy_content, encoding="utf-8")

            old_vault = os.environ.get("CAM_VAULT")
            old_state = os.environ.get("CAM_STATE_DIR")
            os.environ["CAM_VAULT"] = str(vault)
            os.environ["CAM_STATE_DIR"] = str(state)
            try:
                res = cam_mcp.call_tool(
                    "cam_save",
                    {
                        "note_id": "dec-tag-hygiene",
                        "summary": "Enforces tag budget and rules on save.",
                        "tags": [
                            "decision",          # type echo for dec- -> dropped
                            "adr",               # type echo for dec- -> dropped
                            "tool",              # bare family word -> dropped
                            "claude-import",     # drop list -> dropped
                            "tools",             # umbrella with tool-* present -> dropped
                            "tool-git",          # tool #1 (kept)
                            "tool-pytest",       # tool #2 (kept)
                            "tool-uv",           # tool #3 (kept)
                            "tool-ruff",         # tool #4 -> over max 3/family (dropped)
                            "tests",             # synonym -> testing (kept, #4)
                            "security",          # kept (#5)
                            "caching",           # kept (#6)
                            "performance",       # over CAP=6 -> dropped
                        ],
                        "body": "# Tag Hygiene\n\n- Keep tags crisp.\n",
                    },
                )
                self.assertFalse(res["isError"])
                reply = res["content"][0]["text"]
                self.assertIn("type-echo", reply)
                self.assertIn("bare family", reply)
                self.assertIn("max 3 per family", reply)
                self.assertIn("capped tags to 6", reply)

                saved_txt = (vault / "dec-tag-hygiene.md").read_text(encoding="utf-8")
                self.assertIn("tags: [tool-git, tool-pytest, tool-uv, testing, security, caching]", saved_txt)
                # Legacy note untouched
                self.assertEqual(legacy.read_text(encoding="utf-8"), legacy_content)

                # Custom cap in <vault>/tags.json is respected
                vocab = json.loads((vault / "tags.json").read_text(encoding="utf-8"))
                vocab["cap"] = 2
                (vault / "tags.json").write_text(json.dumps(vocab, indent=2) + "\n", encoding="utf-8")
                warns: list[str] = []
                p_custom = init_cam.create_note(
                    vault,
                    note_id="con-custom-cap",
                    title="Custom Cap",
                    tags=["practise-tdd", "testing", "security"],
                    summary="Respects vault tags.json cap.",
                    tag_warnings_out=warns,
                )
                self.assertIn("tags: [practise-tdd, testing]", p_custom.read_text(encoding="utf-8"))
                self.assertTrue(any("capped tags to 2" in w for w in warns))

                # Comma-joined, quoted, bracketed, and slash-separated tags normalize safely before rules
                res_messy = cam_mcp.call_tool(
                    "cam_save",
                    {
                        "note_id": "dec-messy-tags",
                        "summary": "Handles messy LLM tag strings.",
                        "tags": ['"decision"', "ci/cd, [tool_git], security"],
                        "body": "# Messy Tags\n\n- Normalized cleanly.\n",
                    },
                )
                self.assertFalse(res_messy["isError"])
                messy_txt = (vault / "dec-messy-tags.md").read_text(encoding="utf-8")
                self.assertIn("tags: [ci-cd, tool-git]", messy_txt)
                self.assertIn("type-echo", res_messy["content"][0]["text"])
                self.assertIn("capped tags to 2", res_messy["content"][0]["text"])

                # cam_get can read tags.json directly
                get_vocab = cam_mcp.call_tool("cam_get", {"note_id": "tags.json"})
                self.assertFalse(get_vocab["isError"])
                self.assertIn('"cap": 2', get_vocab["content"][0]["text"])
            finally:
                if old_vault is None:
                    os.environ.pop("CAM_VAULT", None)
                else:
                    os.environ["CAM_VAULT"] = old_vault
                if old_state is None:
                    os.environ.pop("CAM_STATE_DIR", None)
                else:
                    os.environ["CAM_STATE_DIR"] = old_state


class TestDualAgentHooks(unittest.TestCase):
    def _run_hook(self, payload: dict) -> dict | None:
        out = io.StringIO()
        code = cam_hook.main(io.StringIO(json.dumps(payload)), out)
        self.assertEqual(code, 0)
        raw = out.getvalue().strip()
        return json.loads(raw) if raw else None

    def test_claude_and_antigravity_hooks_use_global_vault(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / "global-cam"
            other_repo = Path(tmp) / "some-project"
            other_repo.mkdir()
            init_cam.init_vault(vault, git_init=False)

            old_vault = os.environ.get("CAM_VAULT")
            os.environ["CAM_VAULT"] = str(vault)
            try:
                # SessionStart from an arbitrary repo injects the shared global vault
                claude_resp = self._run_hook({"hook_event_name": "SessionStart", "cwd": str(other_repo)})
                assert claude_resp is not None
                ctx = claude_resp["hookSpecificOutput"]["additionalContext"]
                self.assertIn("INDEX.md", ctx)
                self.assertIn("handoff-current.md", ctx)

                # Bulk dump denied
                deny = self._run_hook(
                    {
                        "hook_event_name": "PreToolUse",
                        "cwd": str(other_repo),
                        "tool_name": "Bash",
                        "tool_input": {"command": f"ls {vault}"},
                    }
                )
                assert deny is not None
                self.assertEqual(deny["hookSpecificOutput"]["permissionDecision"], "deny")

                # Targeted rg, named .md ls, exclude flags, and variable assignments must NOT false-positive
                for safe_cmd in (
                    f'rg -n "^tags:.*auth" {vault}',
                    f"ls -la {vault}/INDEX.md",
                    f"cat {vault}/tags.json",
                    "Get-ChildItem -Recurse -Exclude .cam",
                    'dir="~/.cam"',
                ):
                    self.assertIsNone(
                        self._run_hook(
                            {
                                "hook_event_name": "PreToolUse",
                                "cwd": str(other_repo),
                                "tool_name": "Bash",
                                "tool_input": {"command": safe_cmd},
                            }
                        ),
                        msg=f"Unexpected deny for safe command: {safe_cmd}",
                    )

                # Antigravity SessionStart & PreToolUse
                ag_resp = self._run_hook(
                    {"hookEventName": "SessionStart", "conversationId": "c1", "cwd": str(other_repo)}
                )
                assert ag_resp is not None
                msg = ag_resp["injectSteps"][0]["systemMessage"]["systemMessage"]
                self.assertIn("INDEX.md", msg)

                ag_deny = self._run_hook(
                    {
                        "hookEventName": "PreToolUse",
                        "cwd": str(other_repo),
                        "toolCall": {"name": "list_dir", "args": {"DirectoryPath": str(vault)}},
                    }
                )
                assert ag_deny is not None
                self.assertEqual(ag_deny["decision"], "deny")

                ag_allow = self._run_hook(
                    {
                        "hookEventName": "PreToolUse",
                        "cwd": str(other_repo),
                        "toolCall": {"name": "list_dir", "args": {"DirectoryPath": str(other_repo)}},
                    }
                )
                self.assertEqual(ag_allow, {})
            finally:
                if old_vault is None:
                    os.environ.pop("CAM_VAULT", None)
                else:
                    os.environ["CAM_VAULT"] = old_vault

    def test_post_tool_write_tracker_and_loop_safe_stop_checkpoint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / "global-cam"
            repo = Path(tmp) / "app"
            state = Path(tmp) / "state"
            repo.mkdir()
            init_cam.init_vault(vault, git_init=False)

            old_vault = os.environ.get("CAM_VAULT")
            old_state = os.environ.get("CAM_STATE_DIR")
            os.environ["CAM_VAULT"] = str(vault)
            os.environ["CAM_STATE_DIR"] = str(state)
            try:
                # 1. Pure Q&A turn (no edits) -> Stop returns immediately with zero checkpoint
                self.assertIsNone(
                    self._run_hook({"hook_event_name": "Stop", "session_id": "s1", "cwd": str(repo)})
                )
                self.assertEqual(
                    self._run_hook(
                        {
                            "hookEventName": "Stop",
                            "conversationId": "c1",
                            "cwd": str(repo),
                            "terminationReason": "NO_TOOL_CALL",
                            "continuationActive": False,
                        }
                    ),
                    {},
                )

                # 2. Claude Code edits a file -> PostToolUse returns None (non-blocking), Stop blocks once
                self.assertIsNone(
                    self._run_hook(
                        {
                            "hook_event_name": "PostToolUse",
                            "session_id": "s1",
                            "cwd": str(repo),
                            "tool_name": "Edit",
                            "tool_input": {"file_path": str(repo / "auth.py")},
                        }
                    )
                )
                stop1 = self._run_hook(
                    {"hook_event_name": "Stop", "session_id": "s1", "cwd": str(repo)}
                )
                assert stop1 is not None
                self.assertEqual(stop1["decision"], "block")
                self.assertIn("cam_save", stop1["reason"])
                self.assertIn("auth.py", stop1["reason"])
                # Second Stop (or stop_hook_active=True) never loops
                self.assertIsNone(
                    self._run_hook({"hook_event_name": "Stop", "session_id": "s1", "cwd": str(repo)})
                )

                # 3. Antigravity edits a file -> Stop triggers continue once, never loops
                self.assertEqual(
                    self._run_hook(
                        {
                            "hookEventName": "PostToolUse",
                            "conversationId": "c1",
                            "cwd": str(repo),
                            "toolCall": {
                                "name": "write_file",
                                "args": {"Path": str(repo / "service.ts")},
                            },
                        }
                    ),
                    {},
                )
                ag_stop1 = self._run_hook(
                    {
                        "hookEventName": "Stop",
                        "conversationId": "c1",
                        "cwd": str(repo),
                        "terminationReason": "NO_TOOL_CALL",
                        "continuationActive": False,
                    }
                )
                assert ag_stop1 is not None
                self.assertEqual(ag_stop1["decision"], "continue")
                self.assertIn("cam_save", ag_stop1["reason"])
                self.assertIn("service.ts", ag_stop1["reason"])
                # Subsequent Stop allows finishing
                self.assertEqual(
                    self._run_hook(
                        {
                            "hookEventName": "Stop",
                            "conversationId": "c1",
                            "cwd": str(repo),
                            "terminationReason": "NO_TOOL_CALL",
                            "continuationActive": True,
                        }
                    ),
                    {},
                )

                # 4. If agent already ran cam_save after editing, Stop skips redundant checkpoint!
                self._run_hook(
                    {
                        "hookEventName": "PostToolUse",
                        "conversationId": "c2",
                        "cwd": str(repo),
                        "toolCall": {
                            "name": "edit_file",
                            "args": {"Path": str(repo / "router.ts")},
                        },
                    }
                )
                cam_mcp.record_memory_write()
                self.assertEqual(
                    self._run_hook(
                        {
                            "hookEventName": "Stop",
                            "conversationId": "c2",
                            "cwd": str(repo),
                            "terminationReason": "NO_TOOL_CALL",
                            "continuationActive": False,
                        }
                    ),
                    {},
                )
            finally:
                if old_vault is None:
                    os.environ.pop("CAM_VAULT", None)
                else:
                    os.environ["CAM_VAULT"] = old_vault
                if old_state is None:
                    os.environ.pop("CAM_STATE_DIR", None)
                else:
                    os.environ["CAM_STATE_DIR"] = old_state

    def test_hook_never_crashes_on_malformed_input(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old = os.environ.get("CAM_STATE_DIR")
            os.environ["CAM_STATE_DIR"] = tmp
            try:
                out = io.StringIO()
                code = cam_hook.main(io.StringIO("{not-json"), out)
                self.assertEqual(code, 0)
                self.assertEqual(out.getvalue(), "")
            finally:
                if old is None:
                    os.environ.pop("CAM_STATE_DIR", None)
                else:
                    os.environ["CAM_STATE_DIR"] = old

    def test_stop_hook_cooldown_thresholds_unique_paths_and_save_stats(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / "global-cam"
            repo = Path(tmp) / "app"
            state = Path(tmp) / "state"
            (repo / "pkg_a").mkdir(parents=True)
            (repo / "pkg_b").mkdir(parents=True)
            init_cam.init_vault(vault, git_init=False)

            saved_env = {
                k: os.environ.get(k)
                for k in (
                    "CAM_VAULT",
                    "CAM_STATE_DIR",
                    "CAM_STOP_COOLDOWN_SEC",
                    "CAM_STOP_MIN_FILES",
                    "CAM_STOP_MIN_MINUTES",
                )
            }
            os.environ["CAM_VAULT"] = str(vault)
            os.environ["CAM_STATE_DIR"] = str(state)
            os.environ.pop("CAM_STOP_MIN_FILES", None)
            os.environ.pop("CAM_STOP_MIN_MINUTES", None)
            os.environ.pop("CAM_STOP_COOLDOWN_SEC", None)
            try:
                # 1. Spontaneous save before any Stop prompt increments saves_spontaneous
                cam_mcp.record_memory_write()
                stats = json.loads((state / "hook_stats.json").read_text(encoding="utf-8"))
                self.assertEqual(stats["saves_spontaneous"], 1)
                self.assertEqual(stats["saves_after_stop_prompt"], 0)
                self.assertEqual(stats["stop_prompts"], 0)

                # 2. First edit triggers concise Stop prompt; immediate follow-up edit suppressed by cooldown
                self._run_hook(
                    {
                        "hook_event_name": "PostToolUse",
                        "session_id": "cool-1",
                        "cwd": str(repo),
                        "tool_name": "Edit",
                        "tool_input": {"file_path": str(repo / "pkg_a" / "mod.py")},
                    }
                )
                stop1 = self._run_hook({"hook_event_name": "Stop", "session_id": "cool-1", "cwd": str(repo)})
                assert stop1 is not None
                self.assertIn("root cause", stop1["reason"])
                self.assertIn("never a progress report", stop1["reason"])

                # Save right after Stop prompt increments saves_after_stop_prompt
                cam_mcp.record_memory_write()
                stats2 = json.loads((state / "hook_stats.json").read_text(encoding="utf-8"))
                self.assertEqual(stats2["stop_prompts"], 1)
                self.assertEqual(stats2["saves_after_stop_prompt"], 1)

                # Another edit in same session during 600s cooldown is silenced
                self._run_hook(
                    {
                        "hook_event_name": "PostToolUse",
                        "session_id": "cool-1",
                        "cwd": str(repo),
                        "tool_name": "Edit",
                        "tool_input": {"file_path": str(repo / "pkg_b" / "mod.py")},
                    }
                )
                self.assertIsNone(
                    self._run_hook({"hook_event_name": "Stop", "session_id": "cool-1", "cwd": str(repo)})
                )

                # 3. CAM_STOP_MIN_FILES=2 accumulates across turns & counts distinct full paths with same basename
                os.environ["CAM_STOP_MIN_FILES"] = "2"
                os.environ["CAM_STOP_COOLDOWN_SEC"] = "0"
                self._run_hook(
                    {
                        "hook_event_name": "PostToolUse",
                        "session_id": "thresh-1",
                        "cwd": str(repo),
                        "tool_name": "Edit",
                        "tool_input": {"file_path": str(repo / "pkg_a" / "__init__.py")},
                    }
                )
                # Below threshold -> silent, dirty marker preserved
                self.assertIsNone(
                    self._run_hook({"hook_event_name": "Stop", "session_id": "thresh-1", "cwd": str(repo)})
                )
                self._run_hook(
                    {
                        "hook_event_name": "PostToolUse",
                        "session_id": "thresh-1",
                        "cwd": str(repo),
                        "tool_name": "Edit",
                        "tool_input": {"file_path": str(repo / "pkg_b" / "__init__.py")},
                    }
                )
                stop_thresh = self._run_hook(
                    {"hook_event_name": "Stop", "session_id": "thresh-1", "cwd": str(repo)}
                )
                assert stop_thresh is not None
                self.assertEqual(stop_thresh["decision"], "block")

                # 4. CAM_STOP_MIN_MINUTES=5 (with MIN_FILES unset) gates by elapsed time
                os.environ.pop("CAM_STOP_MIN_FILES", None)
                os.environ["CAM_STOP_MIN_MINUTES"] = "5"
                self._run_hook(
                    {
                        "hook_event_name": "PostToolUse",
                        "session_id": "time-1",
                        "cwd": str(repo),
                        "tool_name": "Edit",
                        "tool_input": {"file_path": str(repo / "pkg_a" / "slow.py")},
                    }
                )
                self.assertIsNone(
                    self._run_hook({"hook_event_name": "Stop", "session_id": "time-1", "cwd": str(repo)})
                )
                with mock.patch("time.time", return_value=time.time() + 360.0):
                    stop_time = self._run_hook(
                        {"hook_event_name": "Stop", "session_id": "time-1", "cwd": str(repo)}
                    )
                assert stop_time is not None
                self.assertEqual(stop_time["decision"], "block")

                # 5. CAM_STOP_MIN_FILES=0 disables Stop checkpoint
                os.environ["CAM_STOP_MIN_FILES"] = "0"
                os.environ.pop("CAM_STOP_MIN_MINUTES", None)
                self._run_hook(
                    {
                        "hook_event_name": "PostToolUse",
                        "session_id": "off-1",
                        "cwd": str(repo),
                        "tool_name": "Edit",
                        "tool_input": {"file_path": str(repo / "pkg_a" / "off.py")},
                    }
                )
                self.assertIsNone(
                    self._run_hook({"hook_event_name": "Stop", "session_id": "off-1", "cwd": str(repo)})
                )
            finally:
                for k, v in saved_env.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v


class TestInstallCam(unittest.TestCase):
    def test_global_install_creates_global_vault_bundles_mcp_and_safe_uninstall(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "home"
            fake_home.mkdir()

            install_cam.install_global(
                home_dir=fake_home,
                targets={"claude", "antigravity", "agents"},
                with_qmd_mcp=True,
                init_vault=True,
                link_mode="auto",
            )

            # Shared global vault initialized at <home>/.cam
            global_vault = fake_home / ".cam"
            self.assertTrue((global_vault / "INDEX.md").is_file())
            self.assertTrue((global_vault / "handoff-current.md").is_file())
            self.assertTrue((global_vault / "tags.json").is_file())
            self.assertEqual(validate_cam.validate_vault(global_vault), [])

            ag_dir = fake_home / ".gemini" / "config" / "plugins" / "cam"
            claude_dir = fake_home / ".claude" / "plugins" / "cam"

            # Bundled runtime scripts + MCP configs wired to cam_mcp.py
            for plugin_dir in (ag_dir, claude_dir):
                for script in install_cam.RUNTIME_SCRIPTS:
                    self.assertTrue((plugin_dir / "scripts" / script).is_file())
                self.assertTrue((plugin_dir / install_cam.INSTALL_MARKER).is_file())

            ag_mcp = json.loads((ag_dir / "mcp_config.json").read_text(encoding="utf-8"))
            self.assertIn("cam", ag_mcp["mcpServers"])
            self.assertIn("cam-qmd", ag_mcp["mcpServers"])
            self.assertFalse((ag_dir / "skills" / "cam" / "SKILL.md").is_symlink())

            claude_mcp = json.loads((claude_dir / ".mcp.json").read_text(encoding="utf-8"))
            self.assertIn("cam", claude_mcp["mcpServers"])
            self.assertIn("qmd", claude_mcp["mcpServers"])

            # Never touches ~/.gemini/config/config.json
            self.assertFalse((fake_home / ".gemini" / "config" / "config.json").exists())

            # Uninstall removes owned plugin directories while preserving ~/.cam/ memory vault
            install_cam.uninstall_global(fake_home, {"claude", "antigravity", "agents"})
            self.assertFalse(ag_dir.exists())
            self.assertFalse(claude_dir.exists())
            self.assertFalse((fake_home / ".agents" / "skills" / "cam").exists())
            self.assertTrue((global_vault / "INDEX.md").is_file())

            # Refuses to overwrite or uninstall an unowned directory
            ag_dir.mkdir(parents=True)
            with self.assertRaises(ValueError):
                install_cam.install_global(fake_home, {"antigravity"}, init_vault=False)
            actions = install_cam.uninstall_global(fake_home, {"antigravity"})
            self.assertTrue(any("skipped" in a for a in actions))
            self.assertTrue(ag_dir.exists())

    def test_workspace_install_preserves_existing_and_supports_local_vault(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "sample-project"
            ws.mkdir()

            (ws / ".mcp.json").write_text(
                json.dumps({"mcpServers": {"existing": {"command": "echo"}}}, indent=2) + "\n",
                encoding="utf-8",
            )
            (ws / "AGENTS.md").write_text("# Existing Project Rules\n- Be neat.\n", encoding="utf-8")

            install_cam.install_workspace(
                ws, link_mode="auto", local_vault=True, with_antigravity_plugin=True
            )

            merged_mcp = json.loads((ws / ".mcp.json").read_text(encoding="utf-8"))
            self.assertIn("existing", merged_mcp["mcpServers"])
            self.assertIn("cam", merged_mcp["mcpServers"])
            self.assertEqual(merged_mcp["mcpServers"]["cam"]["env"]["CAM_VAULT"], str(ws / ".cam"))
            self.assertTrue((ws / ".claude" / "cam" / "scripts" / "cam_tags.py").is_file())
            self.assertTrue((ws / ".claude" / "cam" / "scripts" / "vocab-general.json").is_file())
            self.assertEqual(validate_cam.validate_vault(ws / ".cam"), [])

            # Re-run is idempotent
            install_cam.install_workspace(ws, link_mode="auto", local_vault=True)
            agents_text = (ws / "AGENTS.md").read_text(encoding="utf-8")
            self.assertEqual(agents_text.count("<!-- CAM:START -->"), 1)


class TestCamUiNavigatorService(unittest.TestCase):
    def test_ui_html_vault_graph_note_backlinks_and_search_endpoints(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / ".cam"
            init_cam.init_vault(vault, git_init=False)
            init_cam.create_note(
                vault,
                note_id="arch-graph-store",
                title="Graph Store",
                project="CAM",
                tags=["graph", "ui"],
                summary="Stores atomic Markdown nodes and wikilink edges.",
            )
            init_cam.create_note(
                vault,
                note_id="dec-disjoint-force",
                title="Disjoint Force Layout",
                project="CAM",
                tags=["d3", "graph"],
                links=["arch-graph-store"],
                body_text="# Disjoint Force Layout\n\n Connects to [[arch-graph-store]] with curved arcs.",
                summary="Uses forceX/forceY so disconnected islands stay centered.",
            )
            # Disjoint standalone island note
            init_cam.create_note(
                vault,
                note_id="con-standalone-rule",
                title="Standalone Rule",
                project="global",
                tags=["conventions"],
                summary="Isolated note with zero edges.",
            )

            httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), cam_ui.make_handler(vault))
            port = httpd.server_address[1]
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                def _get(path: str) -> tuple[int, str]:
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
                    try:
                        conn.request("GET", path)
                        resp = conn.getresponse()
                        return resp.status, resp.read().decode("utf-8")
                    finally:
                        conn.close()

                st_html, html = _get("/")
                self.assertEqual(st_html, 200)
                self.assertIn("CAM Memory Navigator", html)
                for marker in (
                    "forceX",
                    "linkArc",
                    "polygonHull",
                    "buildForceGraph",
                    "buildDisjointForceGraph",
                    "computeConnectedComponents",
                    "radioSectionHtml",
                    "forceGroupCluster",
                    "assignForceGroups",
                    "buildEdgeBundling",
                    "curveBundle",
                    "buildCirclePacking",
                    "applyPackLabelVisibility",
                    "updatePackLabels",
                    "d3.pack",
                    "buildAlluvialTagFlow",
                    "ALLUVIAL_MAX_NOTES",
                    "truncWithCount",
                    "buildAdjacencyMatrix",
                    "MATRIX_MAX_TAG_FREQ",
                    "sharedIdf",
                    "bundleFontPx",
                    "filterSection",
                    "leftSelectedTags",
                    "rightFilterStrip",
                    "helpPopover",
                    "searchSeq",
                    "collapsedGroups",
                    "onFiltersChanged",
                    "toggleTagFilter",
                    "selectedTags",
                    "moveNoteToProject",
                    "noteProjectSelect",
                    "wireProjectTreeDragDrop",
                ):
                    self.assertIn(marker, html)

                st_fav, fav_svg = _get("/favicon.svg")
                self.assertEqual(st_fav, 200)
                self.assertIn("camMemGrad", fav_svg)

                st_v, raw_v = _get("/api/vault")
                self.assertEqual(st_v, 200)
                v_data = json.loads(raw_v)
                self.assertEqual(len(v_data["nodes"]), 3)
                self.assertEqual(len(v_data["links"]), 1)
                edge = v_data["links"][0]
                self.assertEqual(edge["source"], "dec-disjoint-force")
                self.assertEqual(edge["target"], "arch-graph-store")
                self.assertEqual(edge["kind"], "both")

                # Backlink inspection on target node
                st_n, raw_n = _get("/api/note?id=arch-graph-store")
                self.assertEqual(st_n, 200)
                n_data = json.loads(raw_n)
                self.assertEqual([b["id"] for b in n_data["backlinks"]], ["dec-disjoint-force"])

                # Path traversal blocked
                st_bad, _ = _get("/api/note?id=../secret")
                self.assertEqual(st_bad, 404)

                # Live BM25F search endpoint
                st_s, raw_s = _get("/api/search?q=curved+arcs")
                self.assertEqual(st_s, 200)
                s_data = json.loads(raw_s)
                self.assertEqual(s_data["hits"][0]["id"], "dec-disjoint-force")
            finally:
                httpd.shutdown()
                httpd.server_close()

    def test_ui_stop_verifies_health_service_and_pid_before_kill(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / ".cam"
            state = Path(tmp) / "state"
            init_cam.init_vault(vault, git_init=False)

            old_state = os.environ.get("CAM_STATE_DIR")
            os.environ["CAM_STATE_DIR"] = str(state)
            try:
                sf = cam_ui._service_file()
                sf.parent.mkdir(parents=True, exist_ok=True)

                # 1. Non-CAM service on /api/health must NOT trigger os.kill
                class OtherHealthHandler(http.server.BaseHTTPRequestHandler):
                    def do_GET(self) -> None:  # noqa: N802
                        body = json.dumps({"ok": True, "service": "other-app", "pid": 99999}).encode("utf-8")
                        self.send_response(200)
                        self.send_header("Content-Type", "application/json")
                        self.send_header("Content-Length", str(len(body)))
                        self.end_headers()
                        self.wfile.write(body)

                    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                        pass

                other_srv = http.server.HTTPServer(("127.0.0.1", 0), OtherHealthHandler)
                other_port = other_srv.server_address[1]
                other_thr = threading.Thread(target=other_srv.serve_forever, daemon=True)
                other_thr.start()
                try:
                    sf.write_text(
                        json.dumps({"pid": 99999, "host": "127.0.0.1", "port": other_port}),
                        encoding="utf-8",
                    )
                    with mock.patch("os.kill") as m_kill:
                        self.assertEqual(cam_ui.cmd_stop(), 0)
                        m_kill.assert_not_called()
                    self.assertFalse(sf.exists())
                finally:
                    other_srv.shutdown()
                    other_srv.server_close()

                # 2. Live cam-ui with mismatched PID must NOT trigger os.kill
                cam_srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), cam_ui.make_handler(vault))
                cam_port = cam_srv.server_address[1]
                cam_thr = threading.Thread(target=cam_srv.serve_forever, daemon=True)
                cam_thr.start()
                try:
                    wrong_pid = os.getpid() + 12345
                    sf.write_text(
                        json.dumps({"pid": wrong_pid, "host": "127.0.0.1", "port": cam_port}),
                        encoding="utf-8",
                    )
                    with mock.patch("os.kill") as m_kill:
                        self.assertEqual(cam_ui.cmd_stop(), 0)
                        m_kill.assert_not_called()
                    self.assertFalse(sf.exists())

                    # 3. Live cam-ui with matching PID sends SIGTERM and clears state file
                    sf.write_text(
                        json.dumps({"pid": os.getpid(), "host": "127.0.0.1", "port": cam_port}),
                        encoding="utf-8",
                    )
                    with mock.patch("os.kill") as m_kill:
                        self.assertEqual(cam_ui.cmd_stop(), 0)
                        m_kill.assert_called_once_with(os.getpid(), signal.SIGTERM)
                    self.assertFalse(sf.exists())
                finally:
                    cam_srv.shutdown()
                    cam_srv.server_close()
            finally:
                if old_state is None:
                    os.environ.pop("CAM_STATE_DIR", None)
                else:
                    os.environ["CAM_STATE_DIR"] = old_state

    def test_ui_parse_cache_reuses_unchanged_notes_and_invalidates_on_edit_or_delete(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / ".cam"
            init_cam.init_vault(vault, git_init=False)
            p1 = init_cam.create_note(
                vault,
                note_id="arch-cache-one",
                title="Cache One",
                tags=["cache"],
                summary="First note.",
            )
            p2 = init_cam.create_note(
                vault,
                note_id="con-cache-two",
                title="Cache Two",
                tags=["cache"],
                links=["arch-cache-one"],
                summary="Second note.",
            )

            with mock.patch(
                "cam_ui._parse_single_note_file", wraps=cam_ui._parse_single_note_file
            ) as spy:
                notes1, links1 = cam_ui._parse_note_edges(vault)
                self.assertEqual(spy.call_count, 2)
                self.assertEqual(len(notes1), 2)
                self.assertEqual(len(links1), 1)
                self.assertTrue(notes1["arch-cache-one"]["indexed"])

                # Second call without changes hits cache (0 re-parses)
                notes2, _ = cam_ui._parse_note_edges(vault)
                self.assertEqual(spy.call_count, 2)
                self.assertEqual(notes2["arch-cache-one"]["in_degree"], 1)

                # Mutating INDEX.md updates `indexed` without re-parsing note files
                (vault / "INDEX.md").write_text("# Empty Index\n", encoding="utf-8")
                notes3, _ = cam_ui._parse_note_edges(vault)
                self.assertEqual(spy.call_count, 2)
                self.assertFalse(notes3["arch-cache-one"]["indexed"])

                # Editing one note re-parses only that file
                p1.write_text(
                    p1.read_text(encoding="utf-8") + "\n- Extra updated line to change size.\n",
                    encoding="utf-8",
                )
                notes4, _ = cam_ui._parse_note_edges(vault)
                self.assertEqual(spy.call_count, 3)
                self.assertGreater(notes4["arch-cache-one"]["lines"], notes1["arch-cache-one"]["lines"])

                # Deleting a note prunes it cleanly
                p2.unlink()
                notes5, links5 = cam_ui._parse_note_edges(vault)
                self.assertEqual(list(notes5.keys()), ["arch-cache-one"])
                self.assertEqual(links5, [])

    def test_ui_move_note_project_updates_frontmatter_index_cache_git_and_guards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = Path(tmp) / ".cam"
            init_cam.init_vault(vault, git_init=True)
            subprocess.run(
                ["git", "-C", str(vault), "config", "user.email", "test@example.com"],
                check=True,
                capture_output=True,
            )
            subprocess.run(
                ["git", "-C", str(vault), "config", "user.name", "Test"],
                check=True,
                capture_output=True,
            )
            p_target = init_cam.create_note(
                vault,
                note_id="arch-capture-pipeline",
                title="Capture Pipeline",
                project="alpha01",
                tags=["data", "api"],
                aliases=["signal capture"],
                summary="Audio/data capture runner.",
            )
            p_other = init_cam.create_note(
                vault,
                note_id="con-unrelated-draft",
                title="Unrelated Draft",
                project="global",
                tags=["docs"],
                summary="Manual draft.",
            )
            # Leave an uncommitted manual edit on p_other so scoped Git auto-commit is verified
            p_other.write_text(
                p_other.read_text(encoding="utf-8") + "\n- Unsaved manual Obsidian line.\n",
                encoding="utf-8",
            )

            httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), cam_ui.make_handler(vault))
            port = httpd.server_address[1]
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                def _post(
                    route: str,
                    payload: dict,
                    origin: str | None = None,
                ) -> tuple[int, dict]:
                    raw_body = json.dumps(payload).encode("utf-8")
                    headers = {
                        "Content-Type": "application/json",
                        "Content-Length": str(len(raw_body)),
                    }
                    if origin is not None:
                        headers["Origin"] = origin
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
                    try:
                        conn.request("POST", route, body=raw_body, headers=headers)
                        resp = conn.getresponse()
                        return resp.status, json.loads(resp.read().decode("utf-8"))
                    finally:
                        conn.close()

                # Warm parse cache before moving
                cam_ui.build_vault_payload(vault)

                # 1. Cross-origin request is rejected (403)
                st_csrf, res_csrf = _post(
                    "/api/note/project",
                    {"id": "arch-capture-pipeline", "project": "bravo02"},
                    origin="https://evil.example",
                )
                self.assertEqual(st_csrf, 403)
                self.assertFalse(res_csrf["ok"])

                # 2. Core files, missing notes, and invalid project names are rejected cleanly
                st_core, _ = _post(
                    "/api/note/project",
                    {"id": "INDEX.md", "project": "bravo02"},
                )
                self.assertEqual(st_core, 400)
                st_missing, _ = _post(
                    "/api/note/project",
                    {"id": "arch-does-not-exist", "project": "bravo02"},
                )
                self.assertEqual(st_missing, 404)
                for bad_proj in ("", "vault", "../escape", "bad/slash", "space name"):
                    st_bad, _ = _post(
                        "/api/note/project",
                        {"id": "arch-capture-pipeline", "project": bad_proj},
                    )
                    self.assertEqual(st_bad, 400, msg=f"Accepted invalid project {bad_proj!r}")

                # 3. Move to same-byte-length project ('alpha01' -> 'bravo02') with localhost Origin
                st_mv, res_mv = _post(
                    "/api/note/project",
                    {"id": "arch-capture-pipeline", "project": "bravo02"},
                    origin=f"http://127.0.0.1:{port}",
                )
                self.assertEqual(st_mv, 200)
                self.assertTrue(res_mv["ok"])
                self.assertTrue(res_mv["changed"])
                self.assertEqual(res_mv["old_project"], "alpha01")
                self.assertEqual(res_mv["project"], "bravo02")
                self.assertEqual(res_mv["note"]["project"], "bravo02")
                self.assertEqual(res_mv["note"]["aliases"], ["signal capture"])

                # Frontmatter and INDEX.md updated; parse cache invalidated immediately
                note_txt = p_target.read_text(encoding="utf-8")
                self.assertIn("project: bravo02\n", note_txt)
                self.assertIn("aliases: [signal capture]\n", note_txt)
                idx_txt = (vault / "INDEX.md").read_text(encoding="utf-8")
                self.assertIn(
                    "- [[arch-capture-pipeline]] — Audio/data capture runner. [data, api, bravo02]",
                    idx_txt,
                )
                self.assertNotIn("alpha01", idx_txt)
                moved_node = next(
                    n for n in res_mv["vault"]["nodes"] if n["id"] == "arch-capture-pipeline"
                )
                self.assertEqual(moved_node["project"], "bravo02")

                # Unrelated dirty edit on p_other was NOT swept into the Git commit
                git_status = subprocess.run(
                    ["git", "-C", str(vault), "status", "--porcelain"],
                    capture_output=True,
                    text=True,
                    check=True,
                ).stdout
                self.assertIn("con-unrelated-draft.md", git_status)
                self.assertNotIn("arch-capture-pipeline.md", git_status)

                # 4. Moving to 'global' drops trailing project badge from INDEX.md
                st_gl, res_gl = _post(
                    "/api/note/project",
                    {"id": "arch-capture-pipeline", "project": "global"},
                )
                self.assertEqual(st_gl, 200)
                self.assertTrue(res_gl["changed"])
                idx_gl = (vault / "INDEX.md").read_text(encoding="utf-8")
                self.assertIn(
                    "- [[arch-capture-pipeline]] — Audio/data capture runner. [data, api]\n",
                    idx_gl,
                )

                # 5. Moving to already-current project is a clean no-op
                st_noop, res_noop = _post(
                    "/api/note/project",
                    {"id": "arch-capture-pipeline", "project": "global"},
                )
                self.assertEqual(st_noop, 200)
                self.assertFalse(res_noop["changed"])
                self.assertEqual(validate_cam.validate_vault(vault), [])
            finally:
                httpd.shutdown()
                httpd.server_close()


class TestCamTagsTool(unittest.TestCase):
    def _write_cam_note(
        self,
        vault: Path,
        note_id: str,
        tags: list[str],
        *,
        title: str = "Title",
        summary: str = "Summary.",
        project: str = "global",
        details: str = "- More details.",
        references: str = "- testing caching",
        block_list: bool = True,
    ) -> Path:
        p = vault / f"{note_id}.md"
        if block_list:
            tags_yaml = "tags:\n" + "".join(f"  - {t}\n" for t in tags)
        else:
            tags_yaml = f"tags: {cam_tags.flow(tags)}\n"
        p.write_text(
            f"---\n"
            f"id: {note_id}\n"
            f"project: {project}\n"
            f"{tags_yaml}"
            f"links: []\n"
            f"source_files: []\n"
            f"updated: 2026-01-02\n"
            f"---\n\n"
            f"# {title}\n\n"
            f"## Summary\n"
            f"- {summary}\n\n"
            f"## Details\n"
            f"{details}\n\n"
            f"## References\n"
            f"{references}\n",
            encoding="utf-8",
            newline="\n",
        )
        return p

    def _make_cam_vault(self, root: Path, *, with_vocab: bool = False) -> Path:
        v = root / "cam"
        v.mkdir()
        if with_vocab:
            (v / "tags.json").write_bytes((REPO_ROOT / "templates" / "tags.json").read_bytes())
        for i in range(3):
            self._write_cam_note(
                v,
                f"con-style-{i}",
                ["testing", "caching", "module-alpha", "module-beta"],
                title=f"Style {i}",
                summary="Lint and cache checks.",
                block_list=False,
            )
            self._write_cam_note(
                v,
                f"arch-flow-{i}",
                ["module-gamma", "pitfall-retries", "tool-ruff", "shop"],
                title=f"Flow {i}",
                summary="Module flow with ruff.",
                project="shop",
                block_list=False,
            )
        self._write_cam_note(
            v,
            "dec-use-queue",
            ["decision", "adr", "tool-zebra", "concurrency", "tests"],
            title="Use a queue",
            summary="Workers share one queue.",
            project="shop",
            block_list=True,
        )
        (v / "INDEX.md").write_text(
            "# Index\n\n"
            "## Decisions (`dec-`)\n"
            "- [[dec-use-queue]] — Workers share one queue. [decision, adr, tool-zebra, concurrency, tests, shop]\n"
            "- [[con-style-0]] — Lint and cache checks. [testing, caching, module-alpha, module-beta]\n",
            encoding="utf-8",
            newline="\n",
        )
        (v / "handoff-current.md").write_text(
            "---\ntags: [x]\n---\n# Handoff\n", encoding="utf-8", newline="\n"
        )
        return v

    def _plan_of(self, vault: Path, cap: int | None = None) -> dict:
        v = cam_tags.load_vocab(vault)
        return cam_tags.make_plan(cam_tags.load_notes(vault, v), v, cap or v["cap"])

    def _entry(self, plan: dict, rel: str) -> dict | None:
        return next((e for e in plan["notes"] if e["path"] == rel), None)

    def _run_cli(self, argv: list[str], *, stdin_text: str | None = None) -> tuple[str, str]:
        buf = io.StringIO()
        err = io.StringIO()
        with mock.patch("sys.stdout", buf), mock.patch("sys.stderr", err):
            if stdin_text is not None:
                with mock.patch("sys.stdin", io.StringIO(stdin_text)):
                    rc = cam_tags.main(argv)
            else:
                rc = cam_tags.main(argv)
        self.assertEqual(rc, 0)
        return buf.getvalue(), err.getvalue()

    def test_plan_fallback_vocab_rules_cap_family_limit_and_warnings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vault = self._make_cam_vault(Path(tmp), with_vocab=False)
            # Exercises FAMILY_MAX=3 (4 module-* tags before cap is reached) AND project_echo kept & reported
            for idx_d in range(2):
                self._write_cam_note(
                    vault,
                    f"con-delta-{idx_d}",
                    ["module-delta"],
                    title=f"Delta {idx_d}",
                    summary="Delta module setup.",
                    block_list=False,
                )
            self._write_cam_note(
                vault,
                "arch-family-and-echo",
                ["testing", "module-alpha", "module-beta", "module-delta", "module-gamma", "shop"],
                title="Family And Echo",
                summary="Testing alpha, beta, delta, and gamma modules.",
                project="shop",
                block_list=False,
            )
            # Exercises total CAP=6 drop + missing_from_body on demoted entity tag
            self._write_cam_note(
                vault,
                "arch-over-cap",
                ["testing", "caching", "security", "api", "cli", "build", "module-gamma"],
                title="Over Cap",
                summary="Testing caching, security, api, cli, and build endpoints.",
                block_list=False,
            )
            # Type echo, bare family word, umbrella, drop list, synonym, entity vs kind min_df
            self._write_cam_note(
                vault,
                "bug-retry-loop",
                [
                    "bug",
                    "Bugfix",
                    "rule",
                    "pitfalls",
                    "pitfall-retries",
                    "claude-import",
                    "coding-quirk",
                    "tool-yak",
                    "Tests",
                ],
                title="Retry Loop",
                summary="The yak tool loops on retries.",
                block_list=False,
            )
            # Never-empty keeps best spare (df=1 singleton), never resurrects drop/echo
            self._write_cam_note(
                vault,
                "bug-lonely",
                ["bug", "tool-lemur"],
                title="Lonely",
                summary="Single spare tag.",
                block_list=False,
            )
            self._write_cam_note(
                vault,
                "bug-hollow",
                ["bug", "claude-import"],
                title="Hollow",
                summary="Only disallowed tags.",
                block_list=False,
            )

            plan = self._plan_of(vault)
            self.assertTrue(plan["vocab"].endswith("vocab-general.json"))
            # Excluded vault files never enter plan
            self.assertIsNone(self._entry(plan, "INDEX.md"))
            self.assertIsNone(self._entry(plan, "handoff-current.md"))
            # Compliant filler notes omitted from plan
            self.assertIsNone(self._entry(plan, "con-style-0.md"))

            # dec-use-queue: block list parsed, type echoes dropped, synonym mapped, entity missing from body warned
            e_q = self._entry(plan, "dec-use-queue.md")
            self.assertIsNotNone(e_q)
            self.assertEqual(e_q["old"], ["decision", "adr", "tool-zebra", "concurrency", "tests"])
            self.assertEqual(e_q["new"], ["concurrency", "testing"])
            self.assertEqual(e_q["to_keywords"], [])
            self.assertEqual(e_q["warnings"], ["missing_from_body: zebra"])

            # arch-family-and-echo: FAMILY_MAX=3 rejects 4th module-* while shop stays and warns project_echo
            e_fam = self._entry(plan, "arch-family-and-echo.md")
            self.assertIsNotNone(e_fam)
            self.assertEqual(len(e_fam["new"]), 5)
            self.assertEqual(sum(t.startswith("module-") for t in e_fam["new"]), 3)
            self.assertNotIn("module-gamma", e_fam["new"])
            self.assertIn("shop", e_fam["new"])
            self.assertIn("project_echo: shop", e_fam["warnings"])
            self.assertTrue(any("more than 3 module- tags" in r for r in e_fam["reasons"]))

            # arch-over-cap: total cap=6 drops 7th tag & warns missing_from_body on demoted entity
            e_cap = self._entry(plan, "arch-over-cap.md")
            self.assertIsNotNone(e_cap)
            self.assertEqual(e_cap["new"], ["testing", "caching", "security", "api", "cli", "build"])
            self.assertIn("missing_from_body: gamma", e_cap["warnings"])
            self.assertTrue(any("over the cap of 6" in r for r in e_cap["reasons"]))

            # bug-retry-loop: echoes, bare family, umbrella, drop, kind<min_df dropped; yak already in summary (no warning)
            e_retry = self._entry(plan, "bug-retry-loop.md")
            self.assertIsNotNone(e_retry)
            self.assertEqual(e_retry["new"], ["pitfall-retries", "testing"])
            self.assertEqual(e_retry["warnings"], [])
            why = " ".join(e_retry["reasons"])
            self.assertIn("echoes the type bug", why)
            self.assertIn("bare family word", why)
            self.assertIn("umbrella", why)
            self.assertIn("drop list", why)

            # Never-empty vs no resurrection
            e_lonely = self._entry(plan, "bug-lonely.md")
            e_hollow = self._entry(plan, "bug-hollow.md")
            self.assertIsNotNone(e_lonely)
            self.assertIsNotNone(e_hollow)
            self.assertEqual(e_lonely["new"], ["tool-lemur"])
            self.assertEqual(e_lonely["warnings"], [])
            self.assertEqual(e_hollow["new"], [])

    def test_apply_rewrites_tags_only_syncs_index_idempotent_and_skips_stale(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vault = self._make_cam_vault(root, with_vocab=True)
            note = vault / "dec-use-queue.md"
            before = note.read_text(encoding="utf-8")

            plan_file = root / "plan.json"
            self._run_cli(["plan", str(vault), "-o", str(plan_file)])
            plan = json.loads(plan_file.read_text(encoding="utf-8"))
            self.assertTrue(plan["vocab"].endswith("tags.json"))

            out, _ = self._run_cli(["apply", str(vault), str(plan_file)])
            self.assertIn("notes rewritten: 1", out)

            after = note.read_text(encoding="utf-8")
            self.assertEqual(
                after,
                before.replace(
                    "tags:\n  - decision\n  - adr\n  - tool-zebra\n  - concurrency\n  - tests\n",
                    "tags: [concurrency, testing]\n",
                ),
            )
            index = (vault / "INDEX.md").read_text(encoding="utf-8")
            self.assertIn(
                "- [[dec-use-queue]] — Workers share one queue. [concurrency, testing, shop]\n",
                index,
            )
            self.assertIn(
                "- [[con-style-0]] — Lint and cache checks. [testing, caching, module-alpha, module-beta]\n",
                index,
            )
            # Idempotent: fresh plan immediately after apply has zero changed notes
            self.assertEqual(self._plan_of(vault)["notes"], [])

            # Stale note check: modifying tags after planning skips the note cleanly
            stale = self._write_cam_note(
                vault,
                "con-stale",
                ["testing", "tool-zebra"],
                title="Stale",
                summary="Will change before apply.",
                block_list=False,
            )
            stale_plan = root / "stale-plan.json"
            self._run_cli(["plan", str(vault), "-o", str(stale_plan)])
            stale.write_text(
                stale.read_text(encoding="utf-8").replace(
                    "tags: [testing, tool-zebra]", "tags: [testing, security]"
                ),
                encoding="utf-8",
                newline="\n",
            )
            out_stale, _ = self._run_cli(["apply", str(vault), str(stale_plan)])
            self.assertIn("skipped con-stale.md: changed since planning", out_stale)
            self.assertIn("tags: [testing, security]", stale.read_text(encoding="utf-8"))

    def test_init_cam_vault_validates_after_apply_and_excludes_tail_sections(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vault = root / ".cam"
            init_cam.init_vault(vault, git_init=False)
            for i in range(3):
                init_cam.create_note(
                    vault,
                    note_id=f"con-base-{i}",
                    title=f"Base {i}",
                    project="global",
                    tags=["testing", "tool-ruff"],
                    summary="Base convention with ruff.",
                )
            # Write a legacy over-tagged note whose entity/tag terms appear ONLY under References/Relevant Links
            legacy = vault / "dec-tail-sections.md"
            legacy.write_text(
                "---\n"
                "id: dec-tail-sections\n"
                "project: billing\n"
                "tags: [decision, tool-zebra, caching, testing, security]\n"
                "links: [con-base-0]\n"
                "source_files: []\n"
                "updated: 2026-01-02\n"
                "---\n\n"
                "# Tail Sections\n\n"
                "## Summary\n"
                "- Core policy on security.\n\n"
                "## References\n"
                "- Mentions zebra and caching only in References.\n\n"
                "## Relevant Links\n"
                "- Mentions [[con-base-0]] and testing only in Relevant Links.\n",
                encoding="utf-8",
                newline="\n",
            )
            idx = vault / "INDEX.md"
            idx.write_text(
                idx.read_text(encoding="utf-8")
                + "- [[dec-tail-sections]] — Core policy on security. [decision, tool-zebra, caching, testing, security, billing]\n",
                encoding="utf-8",
                newline="\n",
            )

            # Exercise plan stdout JSON + stderr summary mode (without -o)
            stdout_plan, stderr_summary = self._run_cli(["plan", str(vault)])
            plan = json.loads(stdout_plan)
            self.assertIn("notes changed: 1", stderr_summary)
            entry = self._entry(plan, "dec-tail-sections.md")
            self.assertIsNotNone(entry)
            # `zebra` only appeared under ## References (excluded by main_text_ends_at) -> warned missing_from_body
            self.assertIn("missing_from_body: zebra", entry["warnings"])
            self.assertNotIn("decision", entry["new"])
            self.assertIn("security", entry["new"])

            plan_file = root / "plan.json"
            plan_file.write_text(stdout_plan, encoding="utf-8", newline="\n")
            self._run_cli(["apply", str(vault), str(plan_file)])

            # Entire vault passes validate_cam cleanly with zero hard errors and zero tag warnings
            self.assertEqual(validate_cam.validate_vault(vault), [])
            self.assertEqual(validate_cam.collect_tag_warnings(vault), [])
            self.assertIn("billing]", (vault / "INDEX.md").read_text(encoding="utf-8"))

    def test_apply_commit_checkpoints_dirty_edits_and_reverts_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vault = self._make_cam_vault(root, with_vocab=True)
            git = ["git", "-C", str(vault)]
            for args in (
                ["init", "-q"],
                ["config", "user.email", "test@example.com"],
                ["config", "user.name", "Test"],
                ["add", "-A"],
                ["commit", "-qm", "init"],
            ):
                subprocess.run([*git, *args], check=True, capture_output=True)

            # Uncommitted edit to planned note + unrelated untracked file
            note = vault / "dec-use-queue.md"
            note.write_text(
                note.read_text(encoding="utf-8") + "- Uncommitted manual note edit.\n",
                encoding="utf-8",
                newline="\n",
            )
            (vault / "scratch.md").write_text("no front matter\n", encoding="utf-8", newline="\n")

            plan_file = root / "plan.json"
            self._run_cli(["plan", str(vault), "-o", str(plan_file)])
            out, _ = self._run_cli(["apply", str(vault), str(plan_file), "--commit"])
            self.assertIn("committed: tags: prune to 6 per note (1 notes)", out)

            log = subprocess.run(
                [*git, "log", "--format=%s"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=True,
            ).stdout.splitlines()
            self.assertEqual(
                log,
                [
                    "tags: prune to 6 per note (1 notes)",
                    "vault: checkpoint before tag pruning (1 files)",
                    "init",
                ],
            )
            head_files = sorted(
                subprocess.run(
                    [*git, "show", "--name-only", "--format=", "HEAD"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    check=True,
                ).stdout.split()
            )
            self.assertEqual(head_files, ["INDEX.md", "dec-use-queue.md"])
            status = subprocess.run(
                [*git, "status", "--short"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=True,
            ).stdout
            self.assertIn("?? scratch.md", status)

            # Reverting HEAD restores tags while preserving the pre-existing manual edit
            subprocess.run([*git, "revert", "--no-edit", "HEAD"], check=True, capture_output=True)
            reverted = note.read_text(encoding="utf-8")
            self.assertIn("- Uncommitted manual note edit.", reverted)
            self.assertIn("- tool-zebra", reverted)

    def test_audit_suggest_and_gaps_on_cam_vault(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vault = self._make_cam_vault(root, with_vocab=True)
            # 3 notes across 2 projects mentioning an uncovered term + ticket/version noise
            for i, (suffix, proj) in enumerate((("x", "alpha"), ("y", "alpha"), ("z", "beta"))):
                self._write_cam_note(
                    vault,
                    f"arch-quasar-pump-{suffix}",
                    ["testing"],
                    title=f"Quasar Pump {suffix.upper()}",
                    summary=f"The quasar engine runs pipelines, see ABC-12{i} and 1.2.{i}.",
                    project=proj,
                    block_list=False,
                )
            # 2 notes mentioning nimbus (below gaps df=3, enough for suggest uncovered df=2)
            self._write_cam_note(
                vault,
                "con-nimbus-a",
                ["testing"],
                title="Nimbus A",
                summary="Nimbus setup notes.",
                project="alpha",
                block_list=False,
            )
            self._write_cam_note(
                vault,
                "con-nimbus-b",
                ["testing"],
                title="Nimbus B",
                summary="Nimbus batch limits.",
                project="beta",
                block_list=False,
            )

            # audit (add over-cap note >6 tags so audit exercises 'notes over the cap: 1')
            self._write_cam_note(
                vault,
                "arch-audit-over-cap",
                ["testing", "caching", "security", "api", "cli", "build", "docs"],
                title="Audit Over Cap",
                summary="Exceeds cap of 6.",
                project="alpha",
                block_list=False,
            )
            audit_out, _ = self._run_cli(["audit", str(vault)])
            self.assertIn("vocabulary:", audit_out)
            self.assertIn("type echoes: 2:", audit_out)
            self.assertIn("project echoes (report only): 3:", audit_out)
            self.assertIn("notes over the cap: 1", audit_out)
            self.assertIn("arch-audit-over-cap.md", audit_out)

            # Audio decibel text ('0.24 dB', '-24 dBFS') and native 'UI' never false-match database/frontend
            sug_audio_raw, _ = self._run_cli(
                ["suggest", str(vault)],
                stdin_text="# Amp Master Level\n\nMaster gain is 0.24 dB/step at -24 dBFS in desktop UI.\n",
            )
            sug_audio = json.loads(sug_audio_raw)
            suggested_names = {t["tag"] for t in sug_audio["tags"]}
            self.assertNotIn("database", suggested_names)
            self.assertNotIn("frontend", suggested_names)

            # suggest with >= 2 matched tags via --file -> uncovered is empty
            draft_hit = root / "draft-hit.md"
            draft_hit.write_text(
                "# Queue Caching\n\nThe caching layer broke the tests of the quasar engine.\n",
                encoding="utf-8",
                newline="\n",
            )
            sug_hit_raw, _ = self._run_cli(["suggest", str(vault), "--file", str(draft_hit)])
            sug_hit = json.loads(sug_hit_raw)
            self.assertEqual([t["tag"] for t in sug_hit["tags"]][:2], ["caching", "testing"])
            self.assertEqual(sug_hit["uncovered"], [])

            # suggest with < 2 matched tags via stdin -> proposes uncovered term
            sug_new_raw, _ = self._run_cli(
                ["suggest", str(vault)],
                stdin_text="Nimbus refuses large batches.\n",
            )
            sug_new = json.loads(sug_new_raw)
            self.assertEqual(sug_new["tags"], [])
            self.assertEqual(
                sug_new["uncovered"],
                [
                    {
                        "term": "nimbus",
                        "suggested": "nimbus",
                        "df": 2,
                        "examples": ["con-nimbus-a.md", "con-nimbus-b.md"],
                    }
                ],
            )

            # gaps (JSON + text)
            gaps_raw, _ = self._run_cli(["gaps", str(vault), "--json"])
            gaps_data = json.loads(gaps_raw)
            by_term = {g["term"]: g for g in gaps_data}
            self.assertEqual(by_term["quasar"]["df"], 3)
            self.assertEqual(by_term["quasar-pump"]["df"], 3)
            self.assertNotIn("nimbus", by_term)
            self.assertFalse({"abc", "abc-120"} & set(by_term))
            gaps_text, _ = self._run_cli(["gaps", str(vault)])
            self.assertIn("quasar", gaps_text)

    def test_bundled_cam_tags_and_shell_wrapper_run_standalone(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_home = root / "home"
            fake_home.mkdir()
            install_cam.install_global(
                home_dir=fake_home,
                targets={"claude", "antigravity"},
                init_vault=False,
                link_mode="copy",
            )
            vault = self._make_cam_vault(root, with_vocab=False)
            for bundled in (
                fake_home / ".claude" / "plugins" / "cam" / "scripts" / "cam_tags.py",
                fake_home / ".gemini" / "config" / "plugins" / "cam" / "scripts" / "cam_tags.py",
            ):
                self.assertTrue(bundled.is_file())
                self.assertTrue(bundled.with_name("vocab-general.json").is_file())
                proc = subprocess.run(
                    [sys.executable, str(bundled), "audit", str(vault)],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    check=False,
                )
                self.assertEqual(proc.returncode, 0, msg=proc.stderr)
                self.assertIn("vocab-general.json", proc.stdout)

            if os.name != "nt":
                sh_proc = subprocess.run(
                    [str(SCRIPTS_DIR / "cam_tags.sh"), "audit", str(vault)],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    check=False,
                )
                self.assertEqual(sh_proc.returncode, 0, msg=sh_proc.stderr)
                self.assertIn("dec-use-queue.md", sh_proc.stdout)


if __name__ == "__main__":
    unittest.main()
