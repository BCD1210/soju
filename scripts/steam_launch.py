#!/usr/bin/env python3
"""What Steam did with a request to start a game, read from Steam's own console_log.txt.

Steam writes each step of a start there, per game:
  GameAction [AppID 1385950, ActionID 2] : LaunchApp changed task to CreatingProcess with ""
  GameAction [AppID 1385950, ActionID 2] : LaunchApp failed with AppError_18 with ""
  GameAction [AppID 1385950, ActionID 2] : LaunchApp waiting for user response to ShowEula ""

  steam_launch.py watch <Steam folder> <appid> -- <command that hands steam://rungameid/<appid> to Steam>
      Starts the command and follows the log for up to a minute. A start that goes through ends quietly;
      one that Steam refused, or that waits for an answer in Steam's window, ends with a "soju: ..." line
      the app shows, and a non-zero status.

Also used by scripts/play-stats.py: outcome(text, appid) gives the reason sent with a start that did not run.
"""
from contextlib import suppress
import os
from pathlib import Path
import re
import subprocess
import sys
import time

# Steps Steam passes through by itself; anything else it waits on is a question for the player.
AUTO = {"ShowInterstitials", "CreatingProcess"}
# Seen here: AppError_18 for a game in the library that is not installed in this Steam (2026-11-23).
HINTS = {
    "18": "Steam gives this when the game is not installed or not finished in this Steam. Open Steam, check the game in your Library, then press Play again.",
}


def outcome(text, appid):
    """(kind, detail) for the last start of this game in the text: ("ok", ""), ("error", "AppError_18"),
    ("waiting", "<step>"), ("updating", "<step>"), ("busy", "<step>") or ("", "") when the start is not there."""
    tag = "[AppID %s," % appid
    kind, detail = "", ""
    for line in text.splitlines():
        if tag not in line or "LaunchApp" not in line:
            continue
        if "changed task to Completed" in line:
            kind, detail = "ok", ""
        elif (m := re.search(r"failed with (AppError_\d+)", line)):
            kind, detail = "error", m.group(1)
        elif kind == "error" and "changed task to Failed" in line:
            pass
        elif (m := re.search(r"waiting for user response to (\w+)", line)):
            if m.group(1) not in AUTO:
                kind, detail = "waiting", m.group(1)
        elif (m := re.search(r"continues with user response \"?(\w+)", line)):
            if kind == "waiting" and detail == m.group(1):
                kind, detail = "busy", detail
        elif (m := re.search(r"changed task to (\w+)", line)):
            step = m.group(1)
            kind, detail = ("updating" if "Update" in step and step != "UpdatingAppTicket" else "busy"), step
    return kind, detail


def message(kind, detail):
    if kind == "error":
        number = detail.split("_")[-1]
        return "Steam could not start the game (" + detail + "). " + HINTS.get(number, "Open Steam to see why, then press Play again.")
    if kind == "waiting":
        return "Steam is waiting for you before it starts the game (" + detail + "). Its window is open now: answer there and the game starts."
    if kind == "updating":
        return "Steam is updating the game first. It starts by itself when the download in Steam finishes."
    if kind == "signin":
        return "Steam is waiting for you to sign in. Its window is open now: sign in there and the game starts."
    return ""


def read_from(path, mark):
    """The log since mark (inode, size); all of it when Steam started a new log meanwhile."""
    try:
        st = os.stat(path)
        start = mark[1] if st.st_ino == mark[0] and st.st_size >= mark[1] else 0
        with open(path, "rb") as f:
            f.seek(start)
            return f.read().decode("utf-8", "replace")
    except OSError:
        return ""


def signed_state(conn):
    """Steam's sign-in state from the last state tag in connection_log.txt: "Logged On", "Logged Off", ..."""
    try:
        with open(conn, "rb") as f:
            f.seek(max(0, os.path.getsize(conn) - 20000))
            tail = f.read().decode("utf-8", "replace")
    except OSError:
        return ""
    found = re.findall(r"\] \[(Logged On|Logged Off|Logging On|Logging Off|Connected|Connecting|Disconnected)[,\]]", tail)
    return found[-1] if found else ""


def mark_of(path):
    try:
        st = os.stat(path)
        return (st.st_ino, st.st_size)
    except OSError:
        return (0, 0)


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


def watch(steam_dir, appid, command, seconds=60, waiting_after=15, show=None, signin_after=40,
          poll=1.0, clock=time.monotonic, sleep=time.sleep, resend=None, resend_after=25):
    """Follow one start in Steam's log. Steam's window is brought forward when it waits for the player
    (a question, or its sign-in), since a closed Steam window sits in a tray macOS does not show.
    A request Steam never took up (signed in, yet not a word about this game for resend_after seconds) is
    handed to it once more: play counts showed starts of games that ran on other days end with Steam open
    and nothing in its log for them (Garry's Mod, Dead Island 2, Japanese Ramen Simulator, 2026-11-22..25)."""
    log = os.path.join(steam_dir, "logs", "console_log.txt")
    conn = os.path.join(steam_dir, "logs", "connection_log.txt")
    mark = mark_of(log)
    # The command can become Steam itself. Watch its log even if it stays open.
    handoff = subprocess.Popen(command, env=child_env(command)) if command else None
    begun = clock()
    since = on_since = None
    resent = False

    while clock() - begun < seconds:
        if handoff is None:
            sleep(poll)
        else:
            with suppress(subprocess.TimeoutExpired):
                code = handoff.wait(timeout=poll)
                if code and not resent: return code
                handoff = None
        kind, detail = outcome(read_from(log, mark), appid)
        if kind == "ok": return 0
        if kind == "error": break
        if not kind:
            # Steam holds launch requests until sign-in. Only retry a finished handoff.
            can_retry = handoff is None and resend and not resent
            signin_due = clock() - begun >= signin_after
            state = signed_state(conn) if can_retry or signin_due else ""
            if signin_due and state not in ("", "Logged On"):
                kind = "signin"
            elif can_retry and state == "Logged On":
                on_since = on_since or clock()
                if clock() - on_since >= resend_after:
                    resent = True
                    with suppress(OSError, subprocess.SubprocessError):
                        handoff = subprocess.Popen(resend, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                                   env=dict(os.environ, SOJU_STEAM_RESENT="1"))
                    begun = clock()   # a full wait again for the second request

        if kind not in ("waiting", "updating", "signin"):
            since = None
            continue
        since = since or clock()
        if show and (kind == "signin" or (kind == "waiting" and clock() - since >= 3)):
            with suppress(OSError, subprocess.SubprocessError):
                subprocess.call(show, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
            show = None
        if kind == "signin" or clock() - since >= waiting_after: break
    else:
        # A silent log leaves the desktop launch unconfirmed. Keep the CLI quiet.
        return os.EX_TEMPFAIL if os.environ.get("SOJU_NONINTERACTIVE") == "1" else 0
    print("soju: " + message(kind, detail), flush=True)
    return 3 if kind == "error" else 4


def main(argv):
    if len(argv) >= 3 and argv[0] == "watch":
        command = argv[argv.index("--") + 1:] if "--" in argv else []
        head = argv[:argv.index("--")] if "--" in argv else argv
        seconds = int(head[head.index("--seconds") + 1]) if "--seconds" in head else 60
        show = os.environ.get("SOJU_STEAM_SHOW")
        resend = os.environ.get("SOJU_STEAM_RESEND")
        return watch(argv[1], argv[2], command, seconds=seconds, show=show.split("\x1f") if show else None,
                     resend=resend.split("\x1f") if resend else None)
    print("usage: steam_launch.py watch <Steam folder> <appid> -- <command>", file=sys.stderr)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
