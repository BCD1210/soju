#!/usr/bin/env python3
"""Validate and translate Nexon web-launch URLs (ngm://, ngmj://, nexonplug://) for Wine.

When a user clicks Game Start on a Nexon website (such as fconline.nexon.com) in macOS
Safari or Chrome, Nexon's npf_ngm.js sees "Mac OS" in navigator.userAgent and emits:
    nexonplug://?game=106566&passarg=...&insignToken=...&passport=...
(or, for MapleStory Mac, nexonplug://?game=589825&windowsArgs=-onMac%20-mode%3Alaunch...).
Windows NGM64.exe instead expects:
    ngm://launch/ <encodeURIComponent("-mode:launch -game:'106566' ...")>

This bridge handles both:
  1. Direct ngm:// or ngmj:// URLs -> C:\\ProgramData\\Nexon\\NGM\\NGM64.exe
  2. macOS nexonplug://?game=... or windowsArgs=... URLs -> translated to Windows NGM64.exe
  3. Bare or UI nexonplug:// URLs without game launch params -> C:\\Nexon\\NexonPlug\\NexonPlug.exe

Prints two lines on stdout:
  line 1: Windows executable path inside the bottle
  line 2: Exact single argument to pass to that executable
"""
import re
import sys
import time
from urllib.parse import parse_qsl, quote, urlsplit

NGM_EXE = r"C:\ProgramData\Nexon\NGM\NGM64.exe"
PLUG_EXE = r"C:\Nexon\NexonPlug\NexonPlug.exe"
MAX_URL_LEN = 8192
GAME_RE = re.compile(r"^[0-9A-Za-z_@-]{1,64}$")
MODE_RE = re.compile(r"^[a-z]{1,24}$")


def _clean_field(value: str) -> str:
    # Strip characters that could break NGM's single-quoted token parser or control lines.
    return value.replace("\x00", "").replace("\r", "").replace("\n", "").replace("'", "")


def translate_nexon_url(raw: str):
    if not isinstance(raw, str):
        raise ValueError("URL must be a string")
    url = raw.strip()
    if not url or len(url) > MAX_URL_LEN:
        raise ValueError("Invalid or oversized Nexon launch URL")
    if any(ch in url for ch in ("\x00", "\r", "\n")):
        raise ValueError("Control characters are not allowed in Nexon launch URL")

    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    if scheme not in ("ngm", "ngmj", "nexonplug"):
        raise ValueError(f"Unsupported Nexon URL scheme: {scheme or '<empty>'}")

    if scheme in ("ngm", "ngmj"):
        return NGM_EXE, url

    # scheme == "nexonplug"
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    win_args = query.get("windowsArgs", "").strip()
    if win_args:
        if win_args.startswith("-onMac "):
            win_args = win_args[len("-onMac "):].lstrip()
        return NGM_EXE, "ngm://launch/ " + quote(win_args, safe="")

    game = query.get("game", "").strip()
    if game:
        if not GAME_RE.fullmatch(game):
            raise ValueError(f"Invalid Nexon game code: {game}")
        mode = query.get("mode", "launch").strip().lower() or "launch"
        if not MODE_RE.fullmatch(mode):
            mode = "launch"
        passarg = _clean_field(query.get("passarg", ""))
        passport = _clean_field(query.get("passport", "") or query.get("token", ""))
        insign = _clean_field(query.get("insignToken", "") or query.get("insign_token", ""))
        a2sk = _clean_field(query.get("a2sk", ""))
        service = _clean_field(query.get("service", ""))
        arch = _clean_field(query.get("architecturePlatform", "") or "none")
        if arch not in ("x86", "x64", "auto", "none"):
            arch = "none"

        pieces = [
            f"-mode:{mode}",
            f"-game:'{game}'",
            f"-passarg:'{passarg}'",
        ]
        if passport:
            pieces.append(f"-token:'{passport}'")
        if insign:
            pieces.append(f"-insign_token:'{insign}'")
        if a2sk:
            pieces.append(f"-a2sk:'{a2sk}'")
        pieces.append("-position:'GameWeb|https://www.nexon.com/'")
        if service and re.fullmatch(r"[0-9A-Za-z_-]{1,32}", service):
            pieces.append(f"-service:{service}")
        pieces.append(f"-architectureplatform:'{arch}'")
        pieces.append(f"-timestamp:{int(time.time() * 1000)}")
        arg = " ".join(pieces)
        return NGM_EXE, "ngm://launch/ " + quote(arg, safe="")

    return PLUG_EXE, url


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: nexon-url.py <ngm://...|ngmj://...|nexonplug://...>", file=sys.stderr)
        return 64
    try:
        exe, translated = translate_nexon_url(args[0])
    except ValueError as exc:
        print(f"soju: {exc}", file=sys.stderr)
        return 1
    print(exe)
    print(translated)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
