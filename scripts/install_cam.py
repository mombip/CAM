#!/usr/bin/env python3
"""Install or uninstall CAM (Common Agents Memory) globally or into a workspace.

Global-first shared memory architecture (`~/.cam/` by default, overridable via
`CAM_VAULT`) so every project and AI agent benefits from shared standards,
decisions, architecture, and fixes.

Supports:
- Claude Code (global `~/.claude/plugins/cam/` + `~/.claude/skills/cam/`, or workspace `.claude/`)
- Google Antigravity (`~/.gemini/config/plugins/cam/` with bundled `cam_mcp.py`, `cam_hook.py`, rules, skills)
- Codex & Open Agent Standard (`~/.agents/skills/cam/SKILL.md` or workspace `.agents/skills/cam/SKILL.md`)
- Unified entry instructions (`AGENTS.md` + symlinked/synced `CLAUDE.md` and `GEMINI.md`)
- Zero-dependency internal MCP server (`cam_mcp.py`) that seamlessly blends `@tobilu/qmd`
  vector search whenever QMD is online on `http://localhost:8181/mcp`
- Safe ownership markers (`.cam-install.json`) + `--uninstall`

Cross-platform (Windows, macOS, Linux) with zero third-party dependencies.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent

INSTALL_MARKER = ".cam-install.json"
CAM_BLOCK_START = "<!-- CAM:START -->"
CAM_BLOCK_END = "<!-- CAM:END -->"
CAM_BLOCK_RE = re.compile(
    rf"{re.escape(CAM_BLOCK_START)}.*?{re.escape(CAM_BLOCK_END)}",
    re.DOTALL,
)

DEFAULT_QMD_URL = "http://localhost:8181/mcp"
AGY_GUARD_MATCHER = "run_command|find_by_name|list_dir"
AGY_WRITE_MATCHER = "write_file|edit_file"
CLAUDE_WRITE_MATCHER = "Edit|Write|MultiEdit|NotebookEdit"
RUNTIME_SCRIPTS = (
    "cam_paths.py",
    "cam_git.py",
    "cam_hook.py",
    "cam_recall.py",
    "cam_mcp.py",
    "cam_tags.py",
    "vocab-general.json",
    "cam_ui.py",
    "cam_ui_html.py",
    "init_cam.py",
)


def _source_skill_path() -> Path:
    return REPO_ROOT / ".claude" / "skills" / "cam" / "SKILL.md"


def _source_claude_plugin_json() -> Path:
    return REPO_ROOT / ".claude" / ".claude-plugin" / "plugin.json"


def _source_agents_md() -> Path:
    candidate = REPO_ROOT / "templates" / "AGENTS.md"
    if candidate.is_file():
        return candidate
    return REPO_ROOT / "AGENTS.md"


def _source_antigravity_dir() -> Path:
    return REPO_ROOT / "antigravity-plugin"


def _python_cmd() -> str:
    return "python" if os.name == "nt" else "python3"


def _try_symlink_or_copy(
    source: Path,
    dest: Path,
    link_mode: str = "auto",
    relative_target: Path | None = None,
    dry_run: bool = False,
) -> str:
    """Create a symlink from dest -> source (or relative_target), or copy on fallback."""
    if not dry_run:
        dest.parent.mkdir(parents=True, exist_ok=True)

    if dest.exists() and not dest.is_symlink():
        try:
            if dest.resolve() == source.resolve():
                return f"unchanged (same path) {dest}"
        except OSError:
            pass

    if link_mode in ("auto", "symlink"):
        target_str = str(relative_target) if relative_target is not None else str(source)
        if dry_run:
            return f"would link {dest} -> {target_str}"
        if dest.is_symlink() or dest.exists():
            dest.unlink()
        try:
            os.symlink(target_str, dest)
            return f"symlinked {dest} -> {target_str}"
        except (OSError, NotImplementedError):
            if link_mode == "symlink":
                raise

    if dry_run:
        return f"would copy {dest} from {source}"
    if dest.is_symlink():
        dest.unlink()
    shutil.copyfile(source, dest)
    return f"synced copy {dest}"


def _write_text(dest: Path, content: str, dry_run: bool = False) -> str:
    if dry_run:
        return f"would write {dest}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_symlink():
        dest.unlink()
    dest.write_text(content, encoding="utf-8", newline="\n")
    return f"wrote {dest}"


def _merge_mcp_json(dest: Path, server_name: str, entry: dict, dry_run: bool = False) -> str:
    """Idempotently merge a single MCP server entry into a JSON config file."""
    data: dict = {}
    if dest.is_file():
        raw = dest.read_text(encoding="utf-8").strip()
        if raw:
            try:
                data = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Existing MCP config is not valid JSON: {dest} ({exc})") from exc
        if not isinstance(data, dict):
            raise ValueError(f"Expected JSON object at root of {dest}")

    mcp_servers = data.setdefault("mcpServers", {})
    if not isinstance(mcp_servers, dict):
        raise ValueError(f"Expected 'mcpServers' object in {dest}")

    existed = server_name in mcp_servers
    mcp_servers[server_name] = entry
    rendered = json.dumps(data, indent=2) + "\n"

    if dry_run:
        verb = "update" if existed else "merge"
        return f"would {verb} '{server_name}' in {dest}"

    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(rendered, encoding="utf-8", newline="\n")
    verb = "updated" if existed else "merged"
    return f"{verb} '{server_name}' in {dest}"


def _upsert_cam_instructions(dest: Path, block: str, dry_run: bool = False) -> str:
    """Create or idempotently update the CAM instruction block in a Markdown file."""
    clean_block = block.strip() + "\n"
    if not dest.exists() and not dest.is_symlink():
        return _write_text(dest, clean_block, dry_run=dry_run)

    existing = dest.read_text(encoding="utf-8")
    if CAM_BLOCK_RE.search(existing):
        updated = CAM_BLOCK_RE.sub(clean_block.strip(), existing, count=1)
        if not updated.endswith("\n"):
            updated += "\n"
        if updated == existing:
            return f"unchanged {dest}"
        if dry_run:
            return f"would update CAM block in {dest}"
        dest.write_text(updated, encoding="utf-8", newline="\n")
        return f"updated CAM block in {dest}"

    separator = "\n\n" if existing.strip() else ""
    combined = existing.rstrip() + separator + clean_block
    if dry_run:
        return f"would append CAM block to {dest}"
    dest.write_text(combined, encoding="utf-8", newline="\n")
    return f"appended CAM block to {dest}"


def _assert_owned_or_absent(dest_dir: Path) -> None:
    """Prevent clobbering a pre-existing plugin folder not created by CAM."""
    if dest_dir.exists() and not (dest_dir / INSTALL_MARKER).is_file():
        raise ValueError(
            f"{dest_dir} already exists and was not installed by CAM "
            f"(missing {INSTALL_MARKER}); move or remove it first."
        )


def _write_marker(dest_dir: Path, dry_run: bool = False) -> str:
    payload = {
        "installer": "cam",
        "source": str(REPO_ROOT),
        "installed_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    return _write_text(dest_dir / INSTALL_MARKER, json.dumps(payload, indent=2) + "\n", dry_run=dry_run)


def _bundle_runtime_scripts(dest_dir: Path, dry_run: bool = False) -> list[str]:
    """Copy self-contained stdlib scripts into a plugin directory so temp-clone installs persist."""
    actions: list[str] = []
    for name in RUNTIME_SCRIPTS:
        src = SCRIPT_DIR / name
        if src.is_file():
            actions.append(
                _write_text(dest_dir / "scripts" / name, src.read_text(encoding="utf-8"), dry_run=dry_run)
            )
    return actions


def _install_antigravity_bundle(
    dest_dir: Path,
    qmd_url: str = DEFAULT_QMD_URL,
    with_hooks: bool = True,
    with_pretool_guard: bool = False,
    with_qmd_mcp: bool = False,
    dry_run: bool = False,
) -> list[str]:
    """Install a self-contained Antigravity plugin bundle (`plugin.json`, `mcp_config.json`, hooks, rules, skills).

    Note: Skills are copied as real files (never symlinked), because Antigravity's
    plugin loader skips symlinked skill directories.
    """
    _assert_owned_or_absent(dest_dir)
    actions: list[str] = []
    ag_src = _source_antigravity_dir()
    skill_src = _source_skill_path()

    actions.append(
        _write_text(
            dest_dir / "plugin.json",
            (ag_src / "plugin.json").read_text(encoding="utf-8"),
            dry_run=dry_run,
        )
    )
    actions.extend(_bundle_runtime_scripts(dest_dir, dry_run=dry_run))

    # Zero-dependency built-in CAM MCP server (automatically blends QMD over HTTP when online)
    mcp_servers: dict = {
        "cam": {
            "command": _python_cmd(),
            "args": [str(dest_dir / "scripts" / "cam_mcp.py")],
            "env": {"CAM_QMD_URL": qmd_url},
        }
    }
    if with_qmd_mcp:
        mcp_servers["cam-qmd"] = {"url": qmd_url}

    actions.append(
        _write_text(
            dest_dir / "mcp_config.json",
            json.dumps({"mcpServers": mcp_servers}, indent=2) + "\n",
            dry_run=dry_run,
        )
    )
    actions.append(
        _write_text(
            dest_dir / "rules" / "AGENTS.md",
            _source_agents_md().read_text(encoding="utf-8"),
            dry_run=dry_run,
        )
    )
    # Copy skill as a real file (Antigravity skips symlinked skills in plugins)
    actions.append(
        _write_text(
            dest_dir / "skills" / "cam" / "SKILL.md",
            skill_src.read_text(encoding="utf-8"),
            dry_run=dry_run,
        )
    )

    if with_hooks:
        hook_script = dest_dir / "scripts" / "cam_hook.py"
        cmd_entry = {
            "type": "command",
            "command": f'{_python_cmd()} "{hook_script}"',
            "timeout": 10,
        }
        fast_entry = {
            "type": "command",
            "command": f'{_python_cmd()} "{hook_script}"',
            "timeout": 5,
        }
        cam_events: dict = {
            "SessionStart": [cmd_entry],
            "PostToolUse": [{"matcher": AGY_WRITE_MATCHER, "hooks": [fast_entry]}],
            "Stop": [fast_entry],
        }
        if with_pretool_guard:
            cam_events["PreToolUse"] = [{"matcher": AGY_GUARD_MATCHER, "hooks": [cmd_entry]}]
        hooks_payload = {"cam": cam_events}
        actions.append(
            _write_text(
                dest_dir / "hooks.json",
                json.dumps(hooks_payload, indent=2) + "\n",
                dry_run=dry_run,
            )
        )

    actions.append(_write_marker(dest_dir, dry_run=dry_run))
    return actions


def install_workspace(
    workspace: Path,
    qmd_url: str = DEFAULT_QMD_URL,
    link_mode: str = "auto",
    local_vault: bool = False,
    with_antigravity_plugin: bool = False,
    with_qmd_mcp: bool = False,
    dry_run: bool = False,
) -> list[str]:
    """Wire CAM into a target repository workspace (uses global `~/.cam/` unless `local_vault=True`)."""
    workspace = workspace.resolve()
    if not workspace.exists() and not dry_run:
        workspace.mkdir(parents=True, exist_ok=True)

    actions: list[str] = []
    skill_src = _source_skill_path()
    plugin_json_src = _source_claude_plugin_json()
    agents_block = _source_agents_md().read_text(encoding="utf-8")

    # 1. Claude Code plugin manifest, skill & bundled stdlib MCP runtime
    claude_plugin_dest = workspace / ".claude" / ".claude-plugin" / "plugin.json"
    claude_skill_dest = workspace / ".claude" / "skills" / "cam" / "SKILL.md"
    actions.append(
        _write_text(claude_plugin_dest, plugin_json_src.read_text(encoding="utf-8"), dry_run=dry_run)
    )
    actions.append(
        _write_text(claude_skill_dest, skill_src.read_text(encoding="utf-8"), dry_run=dry_run)
    )
    actions.extend(_bundle_runtime_scripts(workspace / ".claude" / "cam", dry_run=dry_run))

    # 2. Antigravity & Open Agent Standard skill (.agents/skills/cam/SKILL.md)
    agents_skill_dest = workspace / ".agents" / "skills" / "cam" / "SKILL.md"
    rel_to_claude_skill = Path("..") / ".." / ".." / ".claude" / "skills" / "cam" / "SKILL.md"
    actions.append(
        _try_symlink_or_copy(
            source=claude_skill_dest if not dry_run else skill_src,
            dest=agents_skill_dest,
            link_mode=link_mode,
            relative_target=rel_to_claude_skill,
            dry_run=dry_run,
        )
    )

    # 3. Optional workspace-level Antigravity plugin bundle (.agents/plugins/cam/)
    if with_antigravity_plugin:
        actions.extend(
            _install_antigravity_bundle(
                dest_dir=workspace / ".agents" / "plugins" / "cam",
                qmd_url=qmd_url,
                with_qmd_mcp=with_qmd_mcp,
                dry_run=dry_run,
            )
        )

    # 4. Internal zero-dependency CAM MCP server (+ optional direct QMD HTTP MCP) in `.mcp.json`
    mcp_dest = workspace / ".mcp.json"
    cam_env: dict[str, str] = {"CAM_QMD_URL": qmd_url}
    if local_vault:
        cam_env["CAM_VAULT"] = str(workspace / ".cam")
    actions.append(
        _merge_mcp_json(
            dest=mcp_dest,
            server_name="cam",
            entry={
                "command": _python_cmd(),
                "args": ["./.claude/cam/scripts/cam_mcp.py"],
                "env": cam_env,
            },
            dry_run=dry_run,
        )
    )
    if with_qmd_mcp:
        actions.append(
            _merge_mcp_json(
                dest=mcp_dest,
                server_name="qmd",
                entry={"type": "http", "url": qmd_url},
                dry_run=dry_run,
            )
        )

    # 5. Unified entry instructions: AGENTS.md + CLAUDE.md + GEMINI.md
    agents_md_dest = workspace / "AGENTS.md"
    actions.append(_upsert_cam_instructions(agents_md_dest, agents_block, dry_run=dry_run))

    for alias_name in ("CLAUDE.md", "GEMINI.md"):
        alias_dest = workspace / alias_name
        if alias_dest.exists() and not alias_dest.is_symlink():
            actions.append(_upsert_cam_instructions(alias_dest, agents_block, dry_run=dry_run))
        else:
            actions.append(
                _try_symlink_or_copy(
                    source=agents_md_dest if not dry_run else _source_agents_md(),
                    dest=alias_dest,
                    link_mode=link_mode,
                    relative_target=Path("AGENTS.md"),
                    dry_run=dry_run,
                )
            )

    # 6. Optionally initialize repo-local `.cam/` vault only when explicitly requested
    if local_vault:
        if dry_run:
            actions.append(f"would initialize local vault at {workspace / '.cam'}")
        else:
            sys.path.insert(0, str(SCRIPT_DIR))
            import init_cam  # noqa: PLC0415

            _, init_actions = init_cam.init_vault(workspace / ".cam", force=False, git_init=False)
            actions.extend(init_actions)

    return actions


def install_global(
    home_dir: Path,
    targets: set[str],
    qmd_url: str = DEFAULT_QMD_URL,
    link_mode: str = "auto",
    with_hooks: bool = True,
    with_pretool_guard: bool = False,
    with_qmd_mcp: bool = False,
    init_vault: bool = True,
    dry_run: bool = False,
) -> list[str]:
    """Install CAM globally for Claude Code, Antigravity, and Codex/Agents, backed by `~/.cam/`."""
    home_dir = home_dir.resolve()
    actions: list[str] = []
    skill_src = _source_skill_path()
    plugin_json_src = _source_claude_plugin_json()

    if "claude" in targets:
        claude_skill_dir = home_dir / ".claude" / "skills" / "cam"
        actions.append(
            _write_text(claude_skill_dir / "SKILL.md", skill_src.read_text(encoding="utf-8"), dry_run=dry_run)
        )
        actions.append(_write_marker(claude_skill_dir, dry_run=dry_run))

        claude_plugin_root = home_dir / ".claude" / "plugins" / "cam"
        _assert_owned_or_absent(claude_plugin_root)
        plugin_meta = json.loads(plugin_json_src.read_text(encoding="utf-8"))
        plugin_meta["skills"] = ["./skills/cam"]
        plugin_meta["mcpServers"] = "./.mcp.json"
        if with_hooks:
            plugin_meta["hooks"] = "./hooks/hooks.json"
        actions.append(
            _write_text(
                claude_plugin_root / ".claude-plugin" / "plugin.json",
                json.dumps(plugin_meta, indent=2) + "\n",
                dry_run=dry_run,
            )
        )
        marketplace_src = REPO_ROOT / ".claude-plugin" / "marketplace.json"
        if marketplace_src.is_file():
            actions.append(
                _write_text(
                    claude_plugin_root / ".claude-plugin" / "marketplace.json",
                    marketplace_src.read_text(encoding="utf-8"),
                    dry_run=dry_run,
                )
            )
        actions.append(
            _write_text(
                claude_plugin_root / "skills" / "cam" / "SKILL.md",
                skill_src.read_text(encoding="utf-8"),
                dry_run=dry_run,
            )
        )
        actions.extend(_bundle_runtime_scripts(claude_plugin_root, dry_run=dry_run))
        if with_hooks:
            hook_cmd = {
                "type": "command",
                "command": f'{_python_cmd()} "${{CLAUDE_PLUGIN_ROOT}}/scripts/cam_hook.py"',
                "timeout": 10,
            }
            fast_cmd = {
                "type": "command",
                "command": f'{_python_cmd()} "${{CLAUDE_PLUGIN_ROOT}}/scripts/cam_hook.py"',
                "timeout": 5,
            }
            claude_events: dict = {
                "SessionStart": [{"hooks": [hook_cmd]}],
                "SubagentStart": [{"hooks": [hook_cmd]}],
                "PostToolUse": [{"matcher": CLAUDE_WRITE_MATCHER, "hooks": [fast_cmd]}],
                "Stop": [{"hooks": [fast_cmd]}],
            }
            if with_pretool_guard:
                claude_events["PreToolUse"] = [{"matcher": "Bash|Glob", "hooks": [hook_cmd]}]
            hooks_payload = {"hooks": claude_events}
            actions.append(
                _write_text(
                    claude_plugin_root / "hooks" / "hooks.json",
                    json.dumps(hooks_payload, indent=2) + "\n",
                    dry_run=dry_run,
                )
            )
        actions.append(
            _merge_mcp_json(
                dest=claude_plugin_root / ".mcp.json",
                server_name="cam",
                entry={
                    "command": _python_cmd(),
                    "args": ["${CLAUDE_PLUGIN_ROOT}/scripts/cam_mcp.py"],
                    "env": {"CAM_QMD_URL": qmd_url},
                },
                dry_run=dry_run,
            )
        )
        if with_qmd_mcp:
            actions.append(
                _merge_mcp_json(
                    dest=claude_plugin_root / ".mcp.json",
                    server_name="qmd",
                    entry={"type": "http", "url": qmd_url},
                    dry_run=dry_run,
                )
            )
        actions.append(_write_marker(claude_plugin_root, dry_run=dry_run))

    if "antigravity" in targets:
        # Self-contained plugin at ~/.gemini/config/plugins/cam/ (never edits config.json).
        ag_dest = home_dir / ".gemini" / "config" / "plugins" / "cam"
        actions.extend(
            _install_antigravity_bundle(
                ag_dest,
                qmd_url=qmd_url,
                with_hooks=with_hooks,
                with_pretool_guard=with_pretool_guard,
                with_qmd_mcp=with_qmd_mcp,
                dry_run=dry_run,
            )
        )

    if "agents" in targets:
        agents_skill_dir = home_dir / ".agents" / "skills" / "cam"
        agents_skill_dest = agents_skill_dir / "SKILL.md"
        claude_skill_dest = home_dir / ".claude" / "skills" / "cam" / "SKILL.md"
        if "claude" in targets and not dry_run and claude_skill_dest.is_file():
            actions.append(
                _try_symlink_or_copy(
                    source=claude_skill_dest,
                    dest=agents_skill_dest,
                    link_mode=link_mode,
                    dry_run=dry_run,
                )
            )
        else:
            actions.append(
                _write_text(
                    agents_skill_dest, skill_src.read_text(encoding="utf-8"), dry_run=dry_run
                )
            )
        actions.append(_write_marker(agents_skill_dir, dry_run=dry_run))

    if init_vault:
        vault_path = home_dir / ".cam"
        if dry_run:
            actions.append(f"would initialize global vault at {vault_path}")
        else:
            sys.path.insert(0, str(SCRIPT_DIR))
            import init_cam  # noqa: PLC0415

            _, init_actions = init_cam.init_vault(vault_path, force=False, git_init=True)
            actions.extend(init_actions)

    return actions


def uninstall_global(home_dir: Path, targets: set[str], dry_run: bool = False) -> list[str]:
    """Safely remove global CAM installs that carry `.cam-install.json` (never deletes `~/.cam/` notes)."""
    home_dir = home_dir.resolve()
    actions: list[str] = []
    candidates: list[Path] = []
    if "claude" in targets:
        candidates.append(home_dir / ".claude" / "plugins" / "cam")
        candidates.append(home_dir / ".claude" / "skills" / "cam")
    if "antigravity" in targets:
        candidates.append(home_dir / ".gemini" / "config" / "plugins" / "cam")
    if "agents" in targets:
        candidates.append(home_dir / ".agents" / "skills" / "cam")

    for folder in candidates:
        if not folder.exists():
            actions.append(f"not installed: {folder}")
            continue
        if not (folder / INSTALL_MARKER).is_file():
            actions.append(f"skipped (not owned by CAM): {folder}")
            continue
        if dry_run:
            actions.append(f"would remove {folder}")
        else:
            shutil.rmtree(folder)
            actions.append(f"removed {folder}")
    return actions


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Install or uninstall CAM (Common Agents Memory) globally (~/.cam/) or in a workspace."
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--global",
        dest="is_global",
        action="store_true",
        help="Install (or with --uninstall, remove) CAM globally for Claude Code, Antigravity, and Codex/Open Agents (recommended).",
    )
    mode.add_argument(
        "--workspace",
        metavar="DIR",
        help="Wire CAM into a specific project workspace directory (shares global ~/.cam/ unless --local-vault is set).",
    )
    parser.add_argument(
        "--uninstall",
        action="store_true",
        help="With --global: safely remove CAM plugin/skill folders containing .cam-install.json (preserves ~/.cam/ notes).",
    )
    parser.add_argument(
        "--home",
        metavar="DIR",
        help="Override home directory for --global installs (default: current user home).",
    )
    parser.add_argument(
        "--targets",
        default="all",
        help="For --global: comma-separated list from {claude,antigravity,agents} or 'all' (default: all).",
    )
    parser.add_argument(
        "--qmd-url",
        default=DEFAULT_QMD_URL,
        help=f"QMD Streamable HTTP MCP endpoint URL for automatic hybrid vector search (default: {DEFAULT_QMD_URL}).",
    )
    parser.add_argument(
        "--with-qmd-mcp",
        action="store_true",
        help="Also register the standalone QMD HTTP server directly in MCP config alongside the built-in hybrid `cam` server.",
    )
    parser.add_argument(
        "--link-mode",
        choices=("auto", "symlink", "copy"),
        default="auto",
        help="How to wire skill/instruction mirrors: auto (symlink with copy fallback), symlink, or copy.",
    )
    parser.add_argument(
        "--no-hooks",
        action="store_true",
        help="Skip installing SessionStart hooks in global plugin bundles.",
    )
    parser.add_argument(
        "--with-pretool-guard",
        action="store_true",
        help="Opt in to PreToolUse bulk-dump guard hook (off by default so run_command/Bash is never intercepted).",
    )
    parser.add_argument(
        "--no-init-vault",
        action="store_true",
        help="Skip creating ~/.cam/INDEX.md and ~/.cam/handoff-current.md during --global install.",
    )
    parser.add_argument(
        "--local-vault",
        action="store_true",
        help="For --workspace: create and bind a repo-local <workspace>/.cam/ vault instead of sharing ~/.cam/.",
    )
    parser.add_argument(
        "--with-antigravity-plugin",
        action="store_true",
        help="For --workspace: also install a workspace-scoped Antigravity plugin bundle at .agents/plugins/cam/.",
    )
    parser.add_argument(
        "--qmd-sync",
        action="store_true",
        help="After install, register and index the vault with @tobilu/qmd.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print planned actions without writing or modifying files.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    if args.uninstall and not args.is_global:
        print("[cam:install] --uninstall is supported with --global.", file=sys.stderr)
        return 2

    # Default to --global if neither --global nor --workspace was specified
    is_global = args.is_global or not args.workspace

    if is_global:
        if args.targets.strip().lower() == "all":
            targets = {"claude", "antigravity", "agents"}
        else:
            targets = {t.strip().lower() for t in args.targets.split(",") if t.strip()}
            invalid = targets - {"claude", "antigravity", "agents"}
            if invalid:
                print(f"[cam:install] unknown global target(s): {sorted(invalid)}", file=sys.stderr)
                return 2
        home_dir = Path(args.home).expanduser().resolve() if args.home else Path.home()
        try:
            if args.uninstall:
                actions = uninstall_global(home_dir=home_dir, targets=targets, dry_run=args.dry_run)
            else:
                actions = install_global(
                    home_dir=home_dir,
                    targets=targets,
                    qmd_url=args.qmd_url,
                    link_mode=args.link_mode,
                    with_hooks=not args.no_hooks,
                    with_pretool_guard=args.with_pretool_guard,
                    with_qmd_mcp=args.with_qmd_mcp,
                    init_vault=not args.no_init_vault,
                    dry_run=args.dry_run,
                )
        except ValueError as exc:
            print(f"[cam:install] error: {exc}", file=sys.stderr)
            return 1
        for action in actions:
            print(f"[cam:install] {action}")
        if args.qmd_sync and not args.uninstall and not args.dry_run:
            qmd_script = SCRIPT_DIR / "qmd_sync.py"
            if qmd_script.is_file():
                subprocess.run(
                    [sys.executable, str(qmd_script), "sync", "--vault", str(home_dir / ".cam")],
                    check=False,
                )
        verb = "uninstall" if args.uninstall else "installation"
        print(f"[cam:install] global {verb} complete for targets: {', '.join(sorted(targets))}")
        return 0

    workspace = Path(args.workspace).expanduser().resolve()
    try:
        actions = install_workspace(
            workspace=workspace,
            qmd_url=args.qmd_url,
            link_mode=args.link_mode,
            local_vault=args.local_vault,
            with_antigravity_plugin=args.with_antigravity_plugin,
            with_qmd_mcp=args.with_qmd_mcp,
            dry_run=args.dry_run,
        )
    except ValueError as exc:
        print(f"[cam:install] error: {exc}", file=sys.stderr)
        return 1

    for action in actions:
        print(f"[cam:install] {action}")

    if args.qmd_sync and not args.dry_run:
        qmd_script = SCRIPT_DIR / "qmd_sync.py"
        if qmd_script.is_file():
            vault_arg = str(workspace / ".cam") if args.local_vault else str(Path.home() / ".cam")
            subprocess.run(
                [sys.executable, str(qmd_script), "sync", "--vault", vault_arg],
                check=False,
            )

    print(f"[cam:install] workspace installation complete at {workspace}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
