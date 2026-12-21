#!/usr/bin/env python3
"""Git version-control and remote sync helper for the shared `~/.cam/` memory vault.

Makes `~/.cam/` first-class committable to Git:
- Automatic fast local commits on `cam_save` / `cam_handoff` (disable via `CAM_GIT_AUTOCOMMIT=0`).
- Optional background auto-push when `CAM_GIT_AUTOPUSH=1` and `origin` is configured.
- Manual / scheduled sync (`cam_git.py sync`) that commits manual Obsidian edits,
  rebases onto `origin`, and pushes cleanly.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Iterator

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import cam_paths  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

VAULT_GITATTRIBUTES = "* text=auto\n*.md text eol=lf\n"

_THREAD_LOCK_STATE = threading.local()


def _lock_file_for(vault: Path) -> Path:
    key = str(vault.expanduser().resolve())
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
    return cam_paths.state_dir() / "locks" / f"vault-{digest}.lock"


@contextlib.contextmanager
def vault_lock(vault: Path, timeout: float = 5.0) -> Iterator[bool]:
    """Cross-platform, thread-reentrant advisory lock for vault writes and Git operations.

    Uses `fcntl.flock` on POSIX and `msvcrt.locking` on Windows on a lock file in
    `cam_paths.state_dir()` so no lock file is ever created inside `~/.cam/`.
    Never raises on lock failure (yields False on timeout/error).
    """
    key = str(vault.expanduser().resolve())
    counts: dict[str, int] = getattr(_THREAD_LOCK_STATE, "counts", None)
    if counts is None:
        counts = {}
        _THREAD_LOCK_STATE.counts = counts

    if counts.get(key, 0) > 0:
        counts[key] += 1
        try:
            yield True
        finally:
            counts[key] -= 1
            if counts[key] <= 0:
                counts.pop(key, None)
        return

    lock_path = _lock_file_for(vault)
    fh = None
    acquired = False
    try:
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        fh = lock_path.open("a+b")
        if os.name == "nt":
            fh.seek(0, os.SEEK_END)
            if fh.tell() == 0:
                fh.write(b"\0")
                fh.flush()
            import msvcrt  # noqa: PLC0415

            deadline = time.monotonic() + max(0.0, timeout)
            while True:
                try:
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                    acquired = True
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        break
                    time.sleep(0.02)
        else:
            import fcntl  # noqa: PLC0415

            deadline = time.monotonic() + max(0.0, timeout)
            while True:
                try:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    acquired = True
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        break
                    time.sleep(0.02)
    except OSError:
        acquired = False

    if acquired:
        counts[key] = 1
    try:
        yield acquired
    finally:
        if acquired:
            counts.pop(key, None)
        if fh is not None:
            if acquired:
                try:
                    if os.name == "nt":
                        import msvcrt  # noqa: PLC0415

                        fh.seek(0)
                        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        import fcntl  # noqa: PLC0415

                        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                except OSError:
                    pass
            try:
                fh.close()
            except OSError:
                pass


def _git_bin() -> str | None:
    return shutil.which("git")


def _no_window_kw() -> dict:
    if os.name == "nt":
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    return {}


def _run_git(vault: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    git = _git_bin()
    if not git:
        raise RuntimeError("git binary not found on PATH")
    return subprocess.run(
        [git, "-C", str(vault), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        **_no_window_kw(),
    )


def ensure_git_repo(vault: Path) -> tuple[bool, str]:
    """Initialize `~/.cam/` as a clean LF-normalized `main`-branch Git repository."""
    git = _git_bin()
    if not git:
        return False, "git not found on PATH"

    vault = vault.expanduser().resolve()
    vault.mkdir(parents=True, exist_ok=True)

    gitattr = vault / ".gitattributes"
    if not gitattr.exists():
        gitattr.write_text(VAULT_GITATTRIBUTES, encoding="utf-8", newline="\n")

    if not (vault / ".git").exists():
        res = _run_git(vault, ["init", "-b", "main"])
        if res.returncode != 0:
            res = _run_git(vault, ["init"])
            if res.returncode != 0:
                return False, res.stderr.strip() or "git init failed"
            _run_git(vault, ["symbolic-ref", "HEAD", "refs/heads/main"])
        return True, f"initialized git repository in {vault}"
    return True, f"git repository already active in {vault}"


def has_origin(vault: Path) -> str:
    res = _run_git(vault, ["remote", "get-url", "origin"])
    return res.stdout.strip() if res.returncode == 0 else ""


def auto_commit(
    vault: Path,
    message: str,
    paths: list[str | Path] | None = None,
) -> tuple[bool, str]:
    """Fast, non-failing local Git commit when `(vault / '.git').exists()`.

    Respects `CAM_GIT_AUTOCOMMIT=0` to disable, and `CAM_GIT_AUTOPUSH=1` to
    push in the background when `origin` is configured.
    """
    if os.environ.get("CAM_GIT_AUTOCOMMIT", "1").strip().lower() in ("0", "false", "no", "off"):
        return False, "autocommit disabled"
    if not (vault / ".git").exists() or not _git_bin():
        return False, "not a git repo"

    with vault_lock(vault):
        rel_args: list[str] = []
        if paths:
            v_res = vault.resolve()
            for p in paths:
                pp = Path(p)
                if pp.is_absolute():
                    try:
                        rel_args.append(pp.resolve().relative_to(v_res).as_posix())
                    except ValueError:
                        continue
                else:
                    rel_args.append(pp.as_posix())

        if rel_args:
            _run_git(vault, ["add", "--", *rel_args])
            status = _run_git(vault, ["status", "--porcelain", "--", *rel_args])
            if status.returncode != 0 or not status.stdout.strip():
                return False, "clean"
            commit_args = ["commit", "-m", message, "--", *rel_args]
        else:
            _run_git(vault, ["add", "-A"])
            status = _run_git(vault, ["status", "--porcelain"])
            if status.returncode != 0 or not status.stdout.strip():
                return False, "clean"
            commit_args = ["commit", "-m", message]

        commit_res = _run_git(vault, commit_args)
        if commit_res.returncode != 0:
            # Fallback when global git user.name / user.email is unconfigured (e.g. CI / fresh machine)
            commit_res = _run_git(
                vault,
                [
                    "-c",
                    "user.name=CAM Memory",
                    "-c",
                    "user.email=cam@localhost",
                    *commit_args,
                ],
            )
            if commit_res.returncode != 0:
                return False, commit_res.stderr.strip() or "git commit failed"

    if os.environ.get("CAM_GIT_AUTOPUSH", "0").strip().lower() in ("1", "true", "yes", "on"):
        if has_origin(vault):
            _push_background(vault)

    return True, "committed"


def _push_background(vault: Path) -> None:
    git = _git_bin()
    if not git:
        return
    try:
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
        subprocess.Popen([git, "-C", str(vault), "push", "origin", "HEAD"], **kwargs)
    except OSError:
        pass


def cmd_status(vault: Path) -> int:
    if not (vault / ".git").exists():
        print(f"[cam:git] {vault} is not a git repository yet (run: cam_git.py init)")
        return 1
    origin = has_origin(vault) or "(none — local git history only; set with `cam_git.py remote <URL>`)"
    branch = _run_git(vault, ["rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip() or "main"
    dirty = _run_git(vault, ["status", "--short"]).stdout.strip()
    log = _run_git(vault, ["log", "--oneline", "-n", "5"]).stdout.strip()
    print(f"[cam:git] vault  : {vault}")
    print(f"[cam:git] branch : {branch}")
    print(f"[cam:git] origin : {origin}")
    print(f"[cam:git] status : {'clean' if not dirty else 'uncommitted changes'}")
    if dirty:
        print(dirty)
    if log:
        print("[cam:git] recent commits:")
        for ln in log.splitlines():
            print(f"  {ln}")
    return 0


def cmd_remote(vault: Path, url: str) -> int:
    ensure_git_repo(vault)
    # On Windows, convert local drive paths (<drive>:\...) to forward-slash paths
    # so Git does not misparse the drive letter prefix as an SSH host.
    if os.name == "nt" and re.match(r"^[A-Za-z]:[/\\]", url):
        url = Path(url).resolve().as_posix()
    existing = has_origin(vault)
    if existing:
        res = _run_git(vault, ["remote", "set-url", "origin", url])
        verb = "updated"
    else:
        res = _run_git(vault, ["remote", "add", "origin", url])
        verb = "added"
    if res.returncode != 0:
        print(f"[cam:git] failed to set origin: {res.stderr.strip()}", file=sys.stderr)
        return 1
    print(f"[cam:git] {verb} origin -> {url}")
    return 0


def cmd_sync(vault: Path, message: str = "cam: sync memory vault") -> int:
    with vault_lock(vault):
        ensure_git_repo(vault)
        committed, state = auto_commit(vault, message)
        if committed:
            print(f"[cam:git] committed pending changes ({message})")
        else:
            print(f"[cam:git] working tree {state}")

        origin = has_origin(vault)
        if not origin:
            print("[cam:git] no 'origin' remote configured; local commit complete.")
            return 0

        branch = _run_git(vault, ["rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip() or "main"
        ls_rem = _run_git(vault, ["ls-remote", "--heads", "origin", branch])
        if ls_rem.returncode == 0 and ls_rem.stdout.strip():
            pull_res = _run_git(vault, ["pull", "--rebase", "--autostash", "origin", branch])
            if pull_res.returncode != 0:
                print(f"[cam:git] pull --rebase failed:\n{pull_res.stderr.strip()}", file=sys.stderr)
                return pull_res.returncode

        push_res = _run_git(vault, ["push", "-u", "origin", branch])
        if push_res.returncode != 0:
            print(f"[cam:git] push failed:\n{push_res.stderr.strip()}", file=sys.stderr)
            return push_res.returncode
        print(f"[cam:git] synced {vault} with {origin} ({branch})")
        return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description="Manage Git commits and remote sync for the CAM memory vault (~/.cam/)."
    )
    ap.add_argument("--vault", default=None, help="Vault directory (default: $CAM_VAULT or ~/.cam).")
    sub = ap.add_subparsers(dest="command")

    sub.add_parser("init", help="Ensure the vault is initialized as a Git repo with LF line endings.")
    sub.add_parser("status", help="Show Git branch, remote, working tree status, and recent commits.")

    p_commit = sub.add_parser("commit", help="Commit all pending vault changes locally.")
    p_commit.add_argument("-m", "--message", default="cam: commit vault updates")

    p_remote = sub.add_parser("remote", help="Set or update the 'origin' Git remote URL for ~/.cam/.")
    p_remote.add_argument("url", help="Git remote URL (e.g. https://github.com/<user>/cam-vault.git)")

    p_sync = sub.add_parser("sync", help="Commit local edits, pull --rebase (if remote exists), and push.")
    p_sync.add_argument("-m", "--message", default="cam: sync memory vault")

    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    vault = cam_paths.resolve_vault_arg(args.vault)
    cmd = args.command or "status"

    if cmd == "init":
        ok, msg = ensure_git_repo(vault)
        if not ok:
            print(f"[cam:git] {msg}", file=sys.stderr)
            return 1
        auto_commit(vault, "cam: initialize memory vault")
        print(f"[cam:git] {msg}")
        return 0
    if cmd == "status":
        return cmd_status(vault)
    if cmd == "commit":
        ensure_git_repo(vault)
        committed, msg = auto_commit(vault, args.message)
        print(f"[cam:git] {'committed' if committed else msg}")
        return 0
    if cmd == "remote":
        return cmd_remote(vault, args.url)
    if cmd == "sync":
        return cmd_sync(vault, message=args.message)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
