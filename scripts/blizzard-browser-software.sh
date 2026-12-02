#!/usr/bin/env bash
# Make the browser inside Blizzard games draw in software.
#
# Heroes of the Storm (StarCraft II and others ship the same Support\BlizzardBrowser) starts
# BlizzardBrowser.exe for a moment every time it starts, and again for its shop pages. The
# browser's GPU helper finds no Direct3D 11 it can use and settles for Direct3D 9, which here
# is wined3d on Apple's OpenGL. About one start in nine (2 of 18 on an M4 Pro) that helper
# hangs, is started again by the game, and the second one never leaves: it spins in wined3d
# (glClientWaitSync fails, forever) at 160-185% CPU for the whole session, matches included
# (#248). With wined3d's "no3d" renderer for this exe alone the helper finds no Direct3D at
# all, exits at once, and the browser draws its pages in software, as Battle.net itself
# already does here. The game's own graphics are another process and are not touched.
#
#   blizzard-browser-software.sh     needs WINEPREFIX and ENGINE (and the Wine environment of play.sh)
#
# A key that already exists is left alone, so a value set by hand stays (renderer=gl brings
# the old behaviour back). Reads user.reg instead of asking Wine, so a start that has
# nothing to add costs no Wine process.
set -u
EXE="BlizzardBrowser.exe"
[ -n "${WINEPREFIX:-}" ] && [ -x "${ENGINE:-}/bin/wine" ] || exit 0
if grep -qiF "[Software\\\\Wine\\\\AppDefaults\\\\$EXE\\\\Direct3D]" "$WINEPREFIX/user.reg" 2>/dev/null; then
  exit 0
fi
"$ENGINE/bin/wine" reg add "HKCU\\Software\\Wine\\AppDefaults\\$EXE\\Direct3D" /v renderer /t REG_SZ /d no3d /f >/dev/null 2>&1 || true
exit 0
