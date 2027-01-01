#!/usr/bin/env python3
"""Record bounded, structured Wine diagnostics without launch arguments or tokens."""
import collections
import os
from pathlib import Path
import re
import sys
import tempfile
import time

TARGETS = {
    "fclauncher.exe", "fczf.exe", "ngm64.exe", "nexonlauncher64.exe",
    "nexonplug.exe", "nmcogame64.dll", "nmconew64.dll", "ngservice.exe",
}
MAX_BYTES = 512 * 1024
MAX_KEYS = 1024
MAX_REPEATS = 4


def diagnostic_event(line):
    """Return only allowlisted fields. Never retain the original line."""
    if re.match(r"^wine: Unhandled (?:page fault|exception|privileged instruction|illegal instruction)", line, re.I):
        return ("unhandled-wine-exception",)
    if ":err:seh:" in line:
        function = re.search(r":err:seh:(NtRaiseException|dispatch_user_callback|raise_exception|dispatch_exception)\b", line)
        if function:
            return ("seh-error", function.group(1))
    if ":seh:" in line and re.search(r"\b(?:dispatch_exception|raise_exception)\b", line):
        code = re.search(r"\bcode=(?:0x)?([0-9a-fA-F]{1,8})\b", line)
        addr = re.search(r"\baddr=(?:0x)?([0-9a-fA-F]{1,16})\b", line)
        if code:
            return ("exception", code.group(1).lower(), addr.group(1).lower() if addr else "-")
    if ":module:" in line and "not found" in line:
        dll = re.search(r"\bLibrary ([a-zA-Z0-9_.+-]+\.dll)\b", line, re.I)
        if dll:
            return ("missing-dll", dll.group(1).lower())
    if ":loaddll:" in line:
        loaded = re.search(r'\bLoaded L"([^"]+)"', line, re.I)
        if loaded:
            name = re.split(r"[\\/]", loaded.group(1))[-1].lower()
            if name in TARGETS:
                return ("loaded", name)
    if ":process:" in line:
        for name in TARGETS:
            if name.endswith(".exe") and re.search(
                r"(?<![a-zA-Z0-9_.+-])" + re.escape(name) + r"(?![a-zA-Z0-9_.+-])",
                line, re.I,
            ):
                if " cmdline " in line and name in ("fclauncher.exe", "fczf.exe"):
                    flags = [flag for flag in ("launchgame", "gamecode", "mode", "passarg", "token", "insign_token",
                                               "nexonpassport", "sessionid")
                             if re.search(r"(?<![a-zA-Z0-9_])[-/]" + flag + r"(?![a-zA-Z0-9_])", line, re.I)]
                    return ("process-command", name, ",".join(flags) or "no-switches-observed")
                return ("process-reference", name)
    return None


class TraceContext:
    """Associate Wine's optional PID and thread prefix with structured events."""
    def __init__(self):
        self.images = {}
        self.exceptions = {}
        self.handler_kinds = {}

    def event(self, line):
        prefix = re.match(r"^([0-9a-fA-F]{4,8}):([0-9a-fA-F]{4,8}):(?:trace|warn|err):", line)
        pid, tid = (x.lower() for x in prefix.groups()) if prefix else ("", "")
        event = diagnostic_event(line)
        if pid and event and event[0] == "loaded" and event[1].endswith(".exe"):
            if len(self.images) < MAX_KEYS:
                self.images[pid] = event[1]
        if pid and event and event[0] == "exception":
            thread = (pid, tid)
            self.handler_kinds.pop(thread, None)
            if thread in self.exceptions or len(self.exceptions) < MAX_KEYS:
                self.exceptions[thread] = event[1]
        thread = (pid, tid)
        if pid and thread in self.exceptions:
            if ":trace:seh:calling handler at " in line:
                self.handler_kinds[thread] = "vectored"
            elif ":trace:seh:calling handler " in line:
                self.handler_kinds[thread] = "frame"
            elif ":trace:seh:calling TEB handler " in line:
                self.handler_kinds[thread] = "teb"
            else:
                handler = re.search(
                    r":trace:seh:(?:TEB )?handler at [0-9a-fA-Fx]+ returned ([0-9a-fA-F]{1,16})\b", line)
                kind = self.handler_kinds.pop(thread, None) if handler else None
                if handler and kind:
                    event = ("seh-handler-return", kind, self.exceptions[thread], handler.group(1).lower())
        if event and pid:
            return (*event, "pid=" + pid, "tid=" + tid, self.images.get(pid, "image=unknown"))
        return event


def main():
    base = Path(os.environ.get("SOJU_BASE", Path.home() / ".battlenet-macos"))
    counts = collections.Counter()
    output = None
    try:
        logs = base / "logs"
        logs.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd, path = tempfile.mkstemp(prefix="nexon-runtime-trace-", suffix=".log", dir=logs)
        output = os.fdopen(fd, "w", encoding="utf-8", buffering=1)
        print("Nexon diagnostic trace: " + path, file=sys.stderr, flush=True)
    except OSError:
        print("Could not create Nexon diagnostic trace.", file=sys.stderr, flush=True)
    started = time.monotonic()
    written = 0
    context = TraceContext()
    try:
        while chunk := sys.stdin.buffer.readline(16384):
            if output is None or written >= MAX_BYTES:
                continue
            event = context.event(chunk.decode("utf-8", "replace"))
            if event is None or (event not in counts and len(counts) >= MAX_KEYS):
                continue
            counts[event] += 1
            if counts[event] > MAX_REPEATS:
                continue
            record = f"{time.monotonic() - started:.3f}s " + " ".join(event) + "\n"
            if written + len(record) <= MAX_BYTES:
                try:
                    output.write(record)
                    written += len(record)
                except OSError:
                    output.close()
                    output = None
    finally:
        if output is not None:
            output.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
