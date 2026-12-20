"""Restore Soju's Steam display wrapper after a client update."""
import fcntl
import os
from pathlib import Path, PureWindowsPath
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory


# All versions of Soju's wrapper delegate to this name (a Windows wide string).
REAL = "steamwebhelper_real.exe"
TARGET = REAL.encode("utf-16le")


def install(folder, wrapper):
    entry = folder / "steamwebhelper.exe"
    real = folder / REAL
    for path in (entry, real):
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError(f"Expected a regular file at {path}")
    if not entry.exists() and not real.exists():
        return
    current = entry.read_bytes() if entry.exists() else None
    if current == wrapper and real.is_file() and real.stat().st_size:
        return

    # A different wrapper is an upgrade, not a new Steam binary. Never save
    # the wrapper as its own target, even when the previous install is incomplete.
    updated = current is not None and TARGET not in current
    original = current if updated else real.read_bytes()
    if not original.startswith(b"MZ") or b"cef_execute_process\0" not in original or TARGET in original:
        raise ValueError(f"Cannot identify Steam's original web helper in {folder}")

    # Stage both names on this filesystem. Steam can still run the original
    # if a copy fails, and an already running helper keeps the same inode.
    with TemporaryDirectory(dir=folder) as tmp:
        staged = Path(tmp) / entry.name
        staged.write_bytes(wrapper)
        staged.chmod(0o755)
        if updated:
            saved = Path(tmp) / REAL
            os.link(entry, saved)
            if saved.read_bytes() != original:
                raise ValueError("Steam is updating its web helper. Try again when the update finishes.")
            os.replace(saved, real)
        os.replace(staged, entry)


def direct_browsers(steam, folder):
    # The old browser can still be drawing a black window from the executable
    # we just saved. Require BOTH its working directory and that mapped file.
    # A healthy wrapper maps a different file, and its child has a different name.
    original = folder / REAL
    if not original.is_file():
        return
    # Query one executable at a time. macOS lsof returns failure if any
    # requested path is unused, as it is for an older CEF still installed.
    result = subprocess.run(["/usr/sbin/lsof", "-anP", "-d", "cwd,txt", "-Fpf", "--", steam, original],
                            capture_output=True, text=True, timeout=3)
    if result.returncode:
        return
    exe = PureWindowsPath("C:/Program Files (x86)/Steam/bin/cef", folder.name, "steamwebhelper.exe")
    for record in result.stdout.split("p")[1:]:
        pid, *descriptors = record.splitlines()
        if not pid.isdecimal() or int(pid) <= 1 or not {"fcwd", "ftxt"}.issubset(descriptors):
            continue
        args = subprocess.run(["/bin/ps", "-ww", "-p", pid, "-o", "args="],
                              capture_output=True, text=True, timeout=3).stdout.strip()
        # Only the original browser, never Chromium subprocesses or Steam itself.
        if args.casefold().startswith(str(exe).casefold() + " ") and " -steampid=" in args and " --type=" not in args:
            yield int(pid)


def refresh(steam, folders):
    matches = [pid for folder in folders for pid in direct_browsers(steam, folder)]
    if len(matches) == 1:
        try:
            os.kill(matches[0], signal.SIGTERM)
        except ProcessLookupError:
            return  # Steam already replaced this process.
        print("Steam updated its display helper. Asking Steam to reload the window.")


def restore(steam, source, reopen=False):
    wrapper = source.read_bytes()
    if not wrapper.startswith(b"MZ") or TARGET not in wrapper:
        raise ValueError("Steam display support is damaged. Run soju steam-install.")
    cef = steam / "bin/cef"
    # Game starts and Open can overlap. Recheck the files under one lock.
    fd = os.open(cef, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        folders = [folder for folder in cef.glob("cef.win*") if folder.is_dir() and not folder.is_symlink()]
        for folder in folders:
            install(folder, wrapper)
        if reopen:
            refresh(steam, folders)
    finally:
        os.close(fd)


if __name__ == "__main__":
    try:
        restore(Path(sys.argv[1]), Path(sys.argv[2]), "--reopen" in sys.argv[3:])
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"Steam display repair failed: {error}")
