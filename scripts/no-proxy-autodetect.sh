#!/usr/bin/env bash
# Turn off "automatically detect proxy settings" in a bottle.
#
# A bottle without Internet Settings counts as "detect automatically", so the Battle.net Agent
# looks for a proxy every time it starts: Wine asks the Mac for wpad.<the Mac's domain>. A Mac
# whose name ends in .local (the default when the router hands out no domain) asks for
# wpad.local, which goes out over Bonjour and comes back empty only after about 35 s, twice.
# The agent answers nobody that long, drops its client after 10 s, and Blizzard's setup stays
# at 45% (#256: M1 Air, the agent's connection check took 60 s against 0.4 s on a .lan Mac).
# With detection off the lookup is not made. A proxy the user set by hand is not touched.
set -u
[ -n "${WINEPREFIX:-}" ] && [ -x "${ENGINE:-}/bin/wine" ] || exit 0
if grep -qF '"DefaultConnectionSettings"=' "$WINEPREFIX/user.reg" 2>/dev/null; then
  exit 0
fi
# The settings blob Windows writes for "no proxy, no detection": version 0x46, counter 0, flags 1 (direct), three empty strings.
"$ENGINE/bin/wine" reg add 'HKCU\Software\Microsoft\Windows\CurrentVersion\Internet Settings\Connections' \
  /v DefaultConnectionSettings /t REG_BINARY /d 460000000000000001000000000000000000000000000000 /f >/dev/null 2>&1 || true
exit 0
