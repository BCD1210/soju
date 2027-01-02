#!/usr/bin/env python3
"""Galaxy uses exit 255 for a successful handoff to an already running client.

Preserve every other failure. Match its explicit success message, not just 255,
and stream output instead of retaining an unbounded copy of the client log.
"""
import os
from pathlib import Path
import subprocess
import sys

SUCCESS = b"returned exit code -1 (Message passed in argument has been sent successfully to another client.)"


def child_env(command):
    """Restore DYLD_FALLBACK_LIBRARY_PATH stripped by macOS SIP across /usr/bin/python3 or /usr/bin/env (#315)."""
    env = os.environ.copy()
    if not env.get("DYLD_FALLBACK_LIBRARY_PATH"):
        fallback = env.get("SOJU_DYLD_FALLBACK_LIBRARY_PATH", "")
        if not fallback and command and "/" in command[0]:
            exe = Path(command[0])
            for candidate in (exe, exe.resolve()):
                if candidate.parent.name == "bin" and (candidate.parent.parent / "lib").is_dir():
                    fallback = f"{candidate.parent.parent / 'lib'}:/usr/lib"
                    break
        if fallback:
            env["DYLD_FALLBACK_LIBRARY_PATH"] = fallback
    return env


def main():
    if len(sys.argv) < 2:
        return 64
    forwarded = False
    cmd = sys.argv[1:]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=child_env(cmd)) as process:
        for line in process.stdout:
            forwarded = forwarded or SUCCESS in line
            sys.stdout.buffer.write(line)
            sys.stdout.buffer.flush()
        code = process.wait()
    return 0 if code == 255 and forwarded else code


if __name__ == '__main__':
    sys.exit(main())
