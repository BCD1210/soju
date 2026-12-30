#!/usr/bin/env python3
"""Anonymous play counts for the game pages at didimlabs.com.

  soju stats play <library id> --launcher L --title T --path P [--pid N]
      Waits for the game to start, counts the minutes it stays open, then sends the
      game, its store and the minutes, with the Mac model, chip, macOS and Soju version.
      Also sends how the start went: ran, quick_exit (closed within a minute) or no_start.
      For a start that did not run, a short reason read on this Mac from Soju's own launch log:
      one word (crash, missing_dll, graphics, memory, dotnet, or whether the store was still
      open when the game never appeared), at most one name with it (the
      missing file, or the error number), and which anti-cheat the game folder carries.
      The log itself is never sent.
      When the game did not run, the last line it prints starts with "soju: " and says what to do; the app
      shows it. Followed with sharing off too, for that and for the local play log; nothing is sent then.
  soju stats watch [steam|battlenet|epic|gog]
      While that store runs, counts games started from its own window the same way
      (how: steam for Steam's window, store for the others).
  soju stats library
      Which games are installed (library id, title, store): when that list changed, and at most
      once a day otherwise, so the site can count installs that opened Soju that week.
  soju stats on | off | status

Each finished game is also written to play-log.jsonl in the Soju folder (start, minutes, game,
title) for the Soju Garden in the app. That file stays on the Mac, with sharing on or off.

Nothing else leaves the Mac: no account, email, user name or file path. A random id
(stats-id in the Soju folder) lets the site count players rather than sessions.
Turn it off in Soju (Stores > Share which games I play), with `soju stats off`,
or with SOJU_NO_STATS=1.
"""
import argparse
import json
import os
import platform
import re
import subprocess
import sys
import time
import urllib.request
import uuid
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from soju_anticheat import anticheat  # noqa: E402
BASE = Path(os.environ.get("SOJU_BASE", str(Path.home() / ".battlenet-macos")))
URL = os.environ.get("SOJU_STATS_URL", "https://didimlabs.com/api/stats")
OFF = BASE / "stats-off"
QUEUE = BASE / "stats-queue.jsonl"
POLL = 20                # seconds between process checks
START_WITHIN = 15 * 60   # a game that has not started by then is not counted
GONE_AFTER = 3           # checks in a row without the game: it has quit
MAX_HOURS = 12
RUNS_IN_SOJU = ("xbox", "didim")   # the soju game process is the game itself


def enabled():
    return not OFF.exists() and os.environ.get("SOJU_NO_STATS") != "1"


def install_id():
    path = BASE / "stats-id"
    try:
        value = path.read_text().strip()
        uuid.UUID(value)
        return value
    except (OSError, ValueError):
        value = str(uuid.uuid4())
        BASE.mkdir(parents=True, exist_ok=True)
        path.write_text(value + "\n")
        os.chmod(path, 0o600)
        return value


def run(*cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


try:
    # Read once, when this process starts: a count can wait a quarter of an hour, and Soju may update itself
    # meanwhile; the version sent is the one whose code did the counting.
    STARTED_VERSION = (ROOT / "VERSION").read_text().strip()
except OSError:
    STARTED_VERSION = ""


def machine():
    version = STARTED_VERSION
    return {"mac": run("sysctl", "-n", "hw.model")[:40], "chip": run("sysctl", "-n", "machdep.cpu.brand_string")[:60],
            "macos": platform.mac_ver()[0][:20], "soju": version[:20]}


def needles(path):
    """Strings that appear in the command line of a process started from the game folder."""
    s = str(path or "").rstrip("/")
    if len(s) < 8:
        return []
    out = [s.lower() + "/"]
    i = s.lower().find("/drive_c/")
    if i >= 0 and len(s) - i > 12:
        out.append("c:\\" + s[i + 9:].replace("/", "\\").lower() + "\\")
    return out


def running(found, pid=None):
    if pid:
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    table = run("ps", "-axww", "-o", "command=").lower()
    return any(n in line for line in table.splitlines() for n in found)


def track(found, pid=None, clock=time.monotonic, sleep=time.sleep, poll=POLL):
    """Minutes the game was open, 0 if it never started."""
    return track_run(found, pid, clock, sleep, poll)[1]


def outcome(started, minutes):
    """How a start went: the game never appeared, closed within about a minute, or ran."""
    if not started:
        return "no_start"
    return "ran" if minutes >= 1 else "quick_exit"


def track_run(found, pid=None, clock=time.monotonic, sleep=time.sleep, poll=POLL):
    """(started, minutes): whether the game appeared at all, and how long it stayed open."""
    begun = clock()
    first = last = None
    misses = 0
    while True:
        sleep(poll)
        now = clock()
        if running(found, pid):
            first = first or now
            last = now
            misses = 0
        elif first is None:
            if now - begun > START_WITHIN:
                return False, 0
        else:
            misses += 1
            if misses >= GONE_AFTER:
                break
        if first is not None and now - first > MAX_HOURS * 3600:
            break
    return True, int((last - first + poll) // 60)


def log_local(game, title, minutes, now=None):
    """This Mac's own play history, read by the Soju Garden (app/GardenStats.swift). Never sent."""
    if minutes < 1:
        return
    now = now or datetime.now().astimezone()
    minutes = min(minutes, MAX_HOURS * 60)
    line = {"start": (now - timedelta(minutes=minutes)).isoformat(timespec="seconds"),
            "minutes": minutes, "game": game[:120], "title": title[:120]}
    path = BASE / "play-log.jsonl"
    try:
        BASE.mkdir(parents=True, exist_ok=True)
        with open(path, "a") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
        os.chmod(path, 0o600)
    except OSError:
        pass


SAFE = re.compile(r"[^A-Za-z0-9._+-]")


def log_marks(game, launcher):
    """Where Soju's launch logs end now, so that only what a start adds to them is read afterwards."""
    logs = BASE / "logs"
    out = {}
    paths = [logs / ("game-" + game.replace(":", "-") + ".log"), logs / ("desktop-" + launcher + ".log")]
    if launcher == "steam":   # Steam's own log of each start, in whichever bottle it runs from
        paths += [BASE / b / "drive_c/Program Files (x86)/Steam/logs" / f for b in ("steam-bottle", "steam-gptk-bottle")
                  for f in ("console_log.txt", "gameprocess_log.txt")]
    for path in paths:
        try:
            st = path.stat()
            out[str(path)] = (st.st_ino, st.st_size)
        except OSError:
            out[str(path)] = (0, 0)
    out["_t"] = time.time()
    return out


def log_since(marks, limit=400_000):
    """What the launch logs gained since log_marks (all of a log that was started again meanwhile)."""
    text = []
    for name, (inode, size) in ((k, v) for k, v in (marks or {}).items() if not k.startswith("_")):
        try:
            st = os.stat(name)
            start = size if st.st_ino == inode and st.st_size >= size else 0
            with open(name, "rb") as f:
                f.seek(max(start, st.st_size - limit))
                text.append(f.read(limit).decode("utf-8", "replace"))
        except OSError:
            pass
    return "\n".join(text)


def why(text, found=()):
    """(word, name) for a start that did not run, from what Wine wrote: the first cause that is clearly there.
    A file is counted as missing only when the game's own folder asked for it; Steam's helpers miss a few always."""
    low = text.lower()
    for m in re.finditer(r'err:module:import_dll library (\S+) \(which is needed by l?"([^"]*)"\) not found', low):
        needed = m.group(2).replace("\\\\", "\\")
        if any(n.startswith("c:") and needed.startswith(n) for n in found):
            return "missing_dll", SAFE.sub("", m.group(1))[:40]
    if "wine mono is not installed" in low or "mscoree" in low and "could not" in low:
        return "dotnet", ""
    m = re.search(r"unhandled exception:? (?:0x)?([0-9a-f]{8})|unhandled exception: ([a-z ]+?) (?:on|in) ", low)
    if m:
        return "crash", SAFE.sub("_", (m.group(1) or m.group(2) or "").strip())[:40]
    if "unhandled page fault" in low:
        return "crash", "page_fault"
    if "virtual_setup_exception" in low:
        return "crash", "nested_exception"
    if "stack overflow" in low or "out of memory" in low:
        return "memory", ""
    # (Wine says a good deal about graphics in a start that goes well; only what says something failed counts.)
    m = re.search(r"err:(vkd3d|vulkan)|vk_error_|failed to (?:create|initiali[sz]e)[^\n]{0,60}(device|swapchain|vulkan|metal|d3d)"
                  r"|no (?:suitable|compatible)[^\n]{0,40}(adapter|device)|suitable (pixel format)", low)
    if m:
        return "graphics", SAFE.sub("_", next((g for g in m.groups() if g), "vulkan"))[:40]
    return "", ""


LAUNCHER_EXE = {"battlenet": "battle.net.exe", "steam": "\\steam.exe", "epic": "epicgameslauncher.exe", "gog": "galaxyclient.exe",
                "ea": "eadesktop.exe", "rockstar": "\\launcher.exe", "ubisoft": "upc.exe", "nexon": "nexonplug.exe"}


def launcher_state(launcher, table=None):
    """For a game that never appeared: was its store still open (waiting at a sign-in, an update or a dialog),
    or gone as well?"""
    exe = LAUNCHER_EXE.get(launcher)
    if not exe:
        return ""
    text = table if table is not None else run("ps", "-axww", "-o", "command=").lower()
    return "launcher_open" if exe in text else "launcher_closed"


def engine_gptk(base=None):
    """Which Apple toolkit the engine has, e.g. gptk3.0: read from D3DMetal.framework's own Info.plist."""
    import plistlib
    plist = Path(base or BASE) / "cx26-engine/lib/external/D3DMetal.framework/Versions/A/Resources/Info.plist"
    try:
        with open(plist, "rb") as f:
            version = str(plistlib.load(f).get("CFBundleShortVersionString") or "")
    except Exception:
        return "gptk_none"
    return "gptk" + SAFE.sub("", version)[:12] if version else "gptk_none"


def blizzard_crash(path, since):
    """(word, name) from the crash report a Blizzard game writes itself (errors/<time>/Crash.txt in its
    folder) when it caught its own crash: the exception and the module it happened in, nothing else.
    Wine says nothing then, because the game handles the crash and only its reporter runs."""
    try:
        root = Path(path) / "errors"
        reports = [d for d in root.iterdir() if d.is_dir() and d.stat().st_mtime >= since - 5]
    except (OSError, TypeError):
        return "", ""
    for d in sorted(reports, key=lambda d: d.stat().st_mtime, reverse=True):
        try:
            text = (d / "Crash.txt").read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        m = re.search(r"<BlizzardError\.Summary:>\s*([A-Z][A-Z0-9_]+)", text)
        if not m:
            continue
        # The first module on the stack that is not Windows' own (kernelbase raises most exceptions).
        modules = [x for x in re.findall(r'DBG-ADDR<[0-9A-Fa-f]+>\("([^"]+)"\)', text)
                   if x.lower() not in ("kernelbase.dll", "ntdll.dll", "kernel32.dll", "ucrtbase.dll", "msvcrt.dll")]
        name = m.group(1) + ("+" + modules[0] if modules else "")
        return "crash", SAFE.sub("_", name)[:40]
    return "", ""


def reason(started, minutes, marks, found, path, launcher="", game=""):
    """What to add to a start that did not run; nothing for one that ran."""
    if outcome(started, minutes) == "ran":
        return {}
    text = log_since(marks)
    word, name = "", ""
    if launcher == "steam" and ":" in game:
        try:
            import steam_launch
            kind, step = steam_launch.outcome(text, game.split(":", 1)[1])
            if kind in ("error", "waiting", "updating"):
                word, name = "steam_" + kind, SAFE.sub("", step)[:40]
            else:
                # Steam started it: how the game's process ended, as Steam saw it ("exit code -1073741819" is a crash).
                codes = re.findall(r"AppID %s no longer tracking PID \d+, exit code (-?\d+)" % re.escape(game.split(":", 1)[1]), text)
                if codes:
                    word, name = "steam_exit", "exit_" + codes[-1][:20]
        except Exception:
            pass
    if not word and launcher == "battlenet" and ":" in game and isinstance(marks, dict) and marks.get("_t"):
        try:
            import battlenet_launch
            word = battlenet_launch.reason(BASE / "bottle", game.split(":", 1)[1], marks["_t"])
        except Exception:
            word = ""
        # Battle.net started it and the game was never seen: what Wine said, if anything, goes along.
        # The engine's toolkit version goes too: a game that dies before it writes anything leaves no other clue.
        if word == "bnet_launched":
            name = "_".join(x for x in (*why(text, found), engine_gptk()) if x)[:40]
    if launcher == "battlenet" and isinstance(marks, dict) and marks.get("_t"):
        # The game caught its own crash and wrote a report: that says more than anything above.
        crash = blizzard_crash(path, marks["_t"])
        if crash[0]:
            word, name = crash
    if not word:
        word, name = why(text, found)
    if not word and not started:
        word = launcher_state(launcher)
    out = {"why": word, "detail": name, "ac": anticheat(path)}
    return {k: v for k, v in out.items() if v}


STORE = {"steam": "Steam", "epic": "the Epic Games Launcher", "battlenet": "Battle.net", "gog": "GOG Galaxy",
         "ea": "the EA app", "rockstar": "the Rockstar Games Launcher", "ubisoft": "Ubisoft Connect", "nexon": "Nexon Plug"}
# Windows status codes a game exits with when Wine stopped it, and what they mean for the player.
EXIT_CODES = {
    "-1073741819": "It crashed",                                                      # 0xC0000005
    "-1073741515": "A file it needs is missing from Windows here",                    # 0xC0000135
    "-1073741795": "It uses processor instructions the Mac does not run",             # 0xC000001D
    "-1073740791": "It stopped itself after an error",                                # 0xC0000409
    "-1073741571": "It ran out of stack space",                                       # 0xC00000FD
}
REPORT = " If it keeps happening, Report How It Ran sends what happened."


def notice(title, launcher, started, minutes, extra=None):
    """What to tell the player after a Play that did not end in a running game, or None.
    A game closed within a minute with no sign of trouble says nothing: players quit too."""
    result, extra = outcome(started, minutes), extra or {}
    if result == "ran":
        return None
    word, detail, ac = extra.get("why", ""), extra.get("detail", ""), extra.get("ac", "")
    name, store = title or "The game", STORE.get(launcher, "its store")
    if result == "no_start":
        if word == "launcher_open":
            return (name + " did not start. " + store[0].upper() + store[1:] + " is still open: look in its window for "
                    "a sign-in, an update or a question, then press Play again.")
        if word == "launcher_closed":
            return name + " did not start, and " + store + " closed as well. Press Play again." + REPORT
        if word == "steam_waiting":
            return name + " did not start: Steam is waiting for an answer in its window."
        if word == "steam_updating":
            return name + " did not start: Steam is still updating it. Press Play again when the update is done."
        if word == "steam_error":
            return name + " did not start: Steam refused it (" + detail + "). Open Steam to see why."
        if word == "bnet_updating":
            return name + " did not start: Battle.net is updating it. Press Play again when the update is done."
        if word == "bnet_launched":
            return "Battle.net started " + name + ", but it closed before its window appeared." + REPORT
        if word == "bnet_signin":
            return name + " did not start: Battle.net is waiting for you to sign in."
        return name + " did not start within 15 minutes." + REPORT
    # Closed within a minute: only when something says it went wrong.
    if word == "steam_exit":
        code = detail[len("exit_"):]
        if code in ("0", ""):
            return None
        what = EXIT_CODES.get(code, "It ended with error code " + code)
        message = name + " closed within a minute. " + what + "."
    elif word == "missing_dll":
        message = name + " closed within a minute: it needs " + detail + ", which Windows here does not have."
    elif word == "dotnet":
        message = name + " closed within a minute: it needs Microsoft .NET, which Windows here does not have."
    elif word == "graphics":
        message = name + " closed within a minute: it could not set up its graphics."
    elif word == "memory":
        message = name + " closed within a minute: it ran out of memory."
    elif word == "crash":
        message = name + " closed within a minute: it crashed."
    else:
        return None
    if ac:
        message += " It carries " + ac + " anti-cheat, which often closes games on a Mac."
    return message + REPORT


def report(game, title, launcher, started, minutes, how, extra=None):
    """One start: its outcome always, and the minutes when there were any. Nothing once sharing is off.
    The minutes also go to this Mac's own play log, sharing or not."""
    log_local(game, title, minutes)
    if not enabled():
        return
    item = {"game": game[:120], "title": title[:120], "launcher": launcher[:20]}
    send({"kind": "launch", "games": [dict(item, result=outcome(started, minutes), how=how, **(extra or {}))]})
    if minutes >= 1:
        send({"kind": "play", "games": [dict(item, minutes=min(minutes, MAX_HOURS * 60))]})


STEAM_PROCESS = "\\steam\\steam.exe"
STEAM_GRACE = 5 * 60              # Steam may take this long to show its window
# The store's own process, seen in `ps` while it is open. Games started from these windows were not counted
# before, so players who press Play in Battle.net or Epic looked inactive.
STORE_PROCESS = {"steam": STEAM_PROCESS, "battlenet": "battle.net.exe", "epic": "epicgameslauncher.exe",
                 "gog": "galaxyclient.exe"}


def steam_games(snapshot):
    """Installed Steam games with the strings their processes carry."""
    return store_games(snapshot, "steam")


def store_games(snapshot, launcher):
    """Installed games of one store with the strings their processes carry."""
    out = {}
    for g in snapshot.get("games", []):
        if g.get("platform") != launcher or not installed(g):
            continue
        found = needles(g.get("install_path"))
        if found:
            out[g["id"]] = (g.get("title", ""), found, g.get("install_path"))
    return out


def load_snapshot(launcher="steam"):
    """A store's games as installed now: read from the store's own records, so a game installed after the
    library's last refresh is counted too. Falls back to that refresh's list."""
    try:
        import importlib.util
        sys.path.insert(0, str(ROOT / "scripts"))
        spec = importlib.util.spec_from_file_location("soju_game_library", ROOT / "scripts/game-library.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        lib = module.Library(BASE)
        getattr(lib, launcher)()
        return {"games": list(lib.games.values())}
    except Exception:
        pass
    try:
        return json.loads((BASE / "logs/library-scan.log").read_text())
    except (OSError, ValueError):
        return {}


def watch(clock=time.monotonic, sleep=time.sleep, poll=POLL, table=None, snapshot=load_snapshot, deliver=report,
          launcher="steam"):
    """While the store runs, count the games started from its own window. A game that the
    library's Play button is already counting (its lock is held) is left to that count.
    Turning sharing off stops the watch at once and drops what it was counting."""
    table = table or (lambda: run("ps", "-axww", "-o", "command=").lower())
    if snapshot is load_snapshot:
        snapshot = lambda: load_snapshot(launcher)  # noqa: E731
    process = STORE_PROCESS[launcher]
    begun = clock()
    games, seen, missing, polls, marks = {}, {}, 0, 0, {}
    try:
        while True:
            if polls % 15 == 0:
                games = store_games(snapshot(), launcher)
            polls += 1
            sleep(poll)
            now = clock()
            if not enabled():
                for gid in list(seen):
                    seen.pop(gid)["lock"].unlink(missing_ok=True)
                return
            lines = table().splitlines()
            missing = 0 if any(process in line for line in lines) else missing + 1
            for gid, (title, found, path) in games.items():
                up = any(n in line for line in lines for n in found)
                st = seen.get(gid)
                if up and st is None:
                    lock = claim(gid)
                    if lock is not None:
                        # (The logs as they stood at the check before this one: the game started after it.)
                        seen[gid] = {"first": now, "last": now, "misses": 0, "lock": lock, "title": title,
                                     "marks": marks.get(gid), "found": found, "path": path}
                elif up:
                    st["last"], st["misses"] = now, 0
                elif st is not None:
                    st["misses"] += 1
                    if st["misses"] >= GONE_AFTER:
                        finish(gid, seen.pop(gid), poll, deliver, launcher)
            marks = {gid: log_marks(gid, launcher) for gid in games if gid not in seen}
            if missing >= GONE_AFTER and now - begun > STEAM_GRACE:
                break
            if now - begun > 24 * 3600:
                break
    finally:
        for gid in list(seen):
            finish(gid, seen.pop(gid), poll, deliver, launcher)


def finish(gid, st, poll, deliver, launcher="steam"):
    st["lock"].unlink(missing_ok=True)
    minutes = int((st["last"] - st["first"] + poll) // 60)
    extra = reason(True, minutes, st.get("marks"), st.get("found") or (), st.get("path"), launcher, gid)
    how = "steam" if launcher == "steam" else "store"
    if extra:
        deliver(gid, st["title"], launcher, True, minutes, how, extra)
    else:
        deliver(gid, st["title"], launcher, True, minutes, how)


def post(body):
    req = urllib.request.Request(URL, data=json.dumps(body).encode(), method="POST",
                                 headers={"content-type": "application/json", "user-agent": "soju-stats"})
    with urllib.request.urlopen(req, timeout=15) as res:
        return 200 <= res.status < 300


def send(payload):
    body = {"id": install_id(), **machine(), **payload}
    pending = []
    try:
        pending = [json.loads(line) for line in QUEUE.read_text().splitlines() if line.strip()]
    except (OSError, ValueError):
        pass
    left = []
    for item in pending + [body]:
        try:
            if not post(item):
                left.append(item)
        except Exception:
            left.append(item)
    try:
        if left:
            QUEUE.write_text("".join(json.dumps(i) + "\n" for i in left[-50:]))
            os.chmod(QUEUE, 0o600)
        elif QUEUE.exists():
            QUEUE.unlink()
    except OSError:
        pass
    return not left


def installed(game):
    if game.get("platform") == "xbox":
        return game.get("downloaded") is True
    return bool(game.get("install_path"))


def library_payload(snapshot):
    games = [{"game": g["id"][:120], "title": (g.get("title") or "")[:120], "launcher": g.get("platform", "")[:20]}
             for g in snapshot.get("games", []) if g.get("id") and installed(g)]
    return {"kind": "library", "games": games[:500]}


def library_digest(payload):
    import hashlib
    ids = sorted(g["game"] for g in payload["games"])
    return hashlib.sha256("\n".join(ids).encode()).hexdigest()


def claim(game):
    """A lock file per game, so starting a game twice does not count its minutes twice."""
    folder = BASE / "stats-running"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / ("".join(c if c.isalnum() or c in "-_" else "-" for c in game)[:100] + ".pid")
    for _ in range(2):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            return path
        except FileExistsError:
            try:
                os.kill(int(path.read_text().strip() or 0), 0)
                return None            # another count of this game is running
            except (OSError, ValueError):
                path.unlink(missing_ok=True)   # left by a count that ended without cleaning up
    return None


def main(argv):
    ap = argparse.ArgumentParser(prog="soju stats")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("play")
    p.add_argument("game")
    p.add_argument("--launcher", required=True)
    p.add_argument("--title", default="")
    p.add_argument("--path", default="")
    p.add_argument("--pid", type=int)
    sub.add_parser("library")
    w = sub.add_parser("watch")
    w.add_argument("launcher", nargs="?", default="steam", choices=sorted(STORE_PROCESS))
    for name in ("on", "off", "status"):
        sub.add_parser(name)
    a = ap.parse_args(argv)

    if a.cmd == "off":
        BASE.mkdir(parents=True, exist_ok=True)
        OFF.touch()
        print("Sharing which games you play is off.")
        return 0
    if a.cmd == "on":
        OFF.unlink(missing_ok=True)
        print("Sharing which games you play is on.")
        return 0
    if a.cmd == "status":
        print("on" if enabled() else "off")
        return 0
    # A Play is followed with sharing off too: it feeds this Mac's own play log and tells the player when the game
    # did not run. report() sends nothing then.
    if not enabled() and a.cmd != "play":
        return 0
    if a.cmd == "library":
        try:
            snapshot = json.loads((BASE / "logs/library-scan.log").read_text())
        except (OSError, ValueError):
            return 0
        payload = library_payload(snapshot)
        # Sent when the list of installed games changed since the last time it went through, and otherwise at
        # most once a day: the site counts an install as active in a week when Soju was opened in it, not only
        # when a game was started from the Play button or Steam's window.
        stamp = BASE / "stats-library-sent"
        mark = library_digest(payload) + " " + datetime.now().date().isoformat()
        try:
            sent = stamp.read_text().strip()
        except OSError:
            sent = ""
        if not payload["games"] or sent == mark:
            return 0
        if send(payload):
            stamp.write_text(mark + "\n")
        return 0
    if a.cmd == "watch":
        lock = claim(a.launcher + "-watch")
        if lock is None:
            return 0   # this store is already being watched
        try:
            watch(launcher=a.launcher)
        finally:
            lock.unlink(missing_ok=True)
        return 0
    found = needles(a.path)
    pid = a.pid if a.launcher in RUNS_IN_SOJU else None
    if not found and not pid:
        return 0
    lock = claim(a.game)
    if lock is None:
        return 0   # this game is already being counted
    marks = log_marks(a.game, a.launcher)
    try:
        started, minutes = track_run(found, pid)
    finally:
        lock.unlink(missing_ok=True)
    extra = reason(started, minutes, marks, found, a.path, a.launcher, a.game)
    report(a.game, a.title, a.launcher, started, minutes, "soju", extra)
    message = notice(a.title, a.launcher, started, minutes, extra)
    if message:
        print("soju: " + message, flush=True)   # the app shows the last such line (app/Soju.swift, trackPlay)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
