#!/usr/bin/env python3
"""Helper for initializing, updating, and serving `@tobilu/qmd` for CAM.

Indexes the shared global `~/.cam/` vault (or `$CAM_VAULT` / `--vault`) under
the `cam` collection and manages the shared local HTTP MCP server
(`http://localhost:8181/mcp`).
"""

from __future__ import annotations

import argparse
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import cam_paths  # noqa: E402

DEFAULT_PORT = 8181
DEFAULT_HOST = "127.0.0.1"
DEFAULT_COLLECTION = "cam"


def find_qmd() -> str | None:
    return shutil.which("qmd")


def is_port_open(host: str, port: int, timeout: float = 0.75) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _run(cmd: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    extra = (
        {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
        if os.name == "nt"
        else {}
    )
    return subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        text=True,
        capture_output=True,
        check=False,
        **extra,
    )


def cmd_sync(
    vault_path: Path | None = None,
    collection: str = DEFAULT_COLLECTION,
    embed: bool = True,
) -> int:
    qmd = find_qmd()
    if not qmd:
        print(
            "[cam:qmd] 'qmd' not found on PATH.\n"
            "Install with: npm install -g @tobilu/qmd\n"
            "CAM's built-in zero-dependency BM25F + wikilink search (`cam_mcp.py` / `cam_recall.py`) "
            "works automatically without QMD.",
            file=sys.stderr,
        )
        return 1

    cam_dir = cam_paths.resolve_vault_arg(vault_path)
    if not cam_dir.is_dir():
        print(
            f"[cam:qmd] CAM vault not found at {cam_dir}. Run init_cam.py first.",
            file=sys.stderr,
        )
        return 1

    print(f"[cam:qmd] registering collection '{collection}' for {cam_dir}")
    add_res = _run([qmd, "collection", "add", str(cam_dir), "--name", collection])
    if add_res.returncode != 0:
        combined = f"{add_res.stdout}\n{add_res.stderr}".lower()
        if "already exists" in combined or "exists" in combined:
            print(f"[cam:qmd] collection '{collection}' already registered; continuing.")
        else:
            print(
                f"[cam:qmd] note: 'qmd collection add' returned {add_res.returncode}:\n"
                f"{add_res.stderr or add_res.stdout}",
                file=sys.stderr,
            )

    print("[cam:qmd] running: qmd update")
    upd_res = _run([qmd, "update"])
    if upd_res.stdout.strip():
        print(upd_res.stdout.strip())
    if upd_res.returncode != 0:
        print(f"[cam:qmd] qmd update failed:\n{upd_res.stderr}", file=sys.stderr)
        return upd_res.returncode

    if embed:
        print("[cam:qmd] running: qmd embed")
        emb_res = _run([qmd, "embed"])
        if emb_res.stdout.strip():
            print(emb_res.stdout.strip())
        if emb_res.returncode != 0:
            print(f"[cam:qmd] qmd embed failed:\n{emb_res.stderr}", file=sys.stderr)
            return emb_res.returncode

    print(f"[cam:qmd] sync complete for collection '{collection}' ({cam_dir}).")
    return 0


def _clear_offline_cache_best_effort() -> None:
    try:
        import cam_recall  # noqa: PLC0415

        cam_recall.clear_qmd_offline_cache()
    except Exception:
        pass


def cmd_serve(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT, daemon: bool = False) -> int:
    if is_port_open(host, port):
        _clear_offline_cache_best_effort()
        print(f"[cam:qmd] MCP HTTP server already listening at http://localhost:{port}/mcp")
        return 0

    qmd = find_qmd()
    if not qmd:
        print(
            "[cam:qmd] 'qmd' not found on PATH. Install with: npm install -g @tobilu/qmd",
            file=sys.stderr,
        )
        return 1

    cmd = [qmd, "mcp", "--http", "--port", str(port)]
    if daemon:
        kwargs: dict = {
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
        }
        if os.name == "nt":
            kwargs["creationflags"] = (
                getattr(subprocess, "CREATE_NO_WINDOW", 0)
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            )
        else:
            kwargs["start_new_session"] = True
        proc = subprocess.Popen(cmd, **kwargs)
        _clear_offline_cache_best_effort()
        print(
            f"[cam:qmd] started background QMD MCP HTTP server (PID {proc.pid}) "
            f"at http://localhost:{port}/mcp"
        )
        return 0

    _clear_offline_cache_best_effort()
    print(f"[cam:qmd] starting foreground QMD MCP HTTP server at http://localhost:{port}/mcp")
    return subprocess.run(cmd, check=False).returncode


def cmd_status(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> int:
    qmd = find_qmd()
    print(f"[cam:qmd] vault: {cam_paths.vault_dir()}")
    print(f"[cam:qmd] binary: {qmd or 'NOT INSTALLED (npm install -g @tobilu/qmd)'}")
    listening = is_port_open(host, port)
    state = "LISTENING" if listening else "OFFLINE (built-in BM25F fallback active)"
    print(f"[cam:qmd] HTTP MCP (http://localhost:{port}/mcp): {state}")
    if qmd:
        res = _run([qmd, "collection", "list"])
        if res.returncode == 0 and res.stdout.strip():
            print("[cam:qmd] collections:")
            print(res.stdout.strip())
    return 0 if (qmd and listening) else 1


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Manage the @tobilu/qmd index and shared HTTP MCP server for CAM (~/.cam/)."
    )
    sub = parser.add_subparsers(dest="command")

    p_sync = sub.add_parser("sync", help="Register ~/.cam as a QMD collection, update, and embed.")
    p_sync.add_argument(
        "--vault",
        default=None,
        help="CAM vault directory (default: $CAM_VAULT or ~/.cam).",
    )
    p_sync.add_argument(
        "--collection", default=DEFAULT_COLLECTION, help="QMD collection name (default: cam)."
    )
    p_sync.add_argument(
        "--no-embed", action="store_true", help="Skip 'qmd embed' (fast BM25-only refresh)."
    )

    p_serve = sub.add_parser("serve", help="Start the shared local QMD HTTP MCP server.")
    p_serve.add_argument("--host", default=DEFAULT_HOST, help="Probe host (default: 127.0.0.1).")
    p_serve.add_argument("--port", type=int, default=DEFAULT_PORT, help="HTTP port (default: 8181).")
    p_serve.add_argument(
        "--daemon", action="store_true", help="Detach QMD MCP server into the background."
    )

    p_status = sub.add_parser("status", help="Check QMD installation, collections, and HTTP health.")
    p_status.add_argument("--host", default=DEFAULT_HOST, help="Probe host (default: 127.0.0.1).")
    p_status.add_argument("--port", type=int, default=DEFAULT_PORT, help="HTTP port (default: 8181).")

    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.command in (None, "sync"):
        vault = getattr(args, "vault", None)
        collection = getattr(args, "collection", DEFAULT_COLLECTION)
        no_embed = getattr(args, "no_embed", False)
        return cmd_sync(vault_path=vault, collection=collection, embed=not no_embed)
    if args.command == "serve":
        return cmd_serve(host=args.host, port=args.port, daemon=args.daemon)
    if args.command == "status":
        return cmd_status(host=args.host, port=args.port)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
