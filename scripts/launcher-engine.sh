#!/usr/bin/env bash
# Prepare the engine the EA app, the Rockstar Games Launcher, Ubisoft Connect
# and Nexon Plug run on, and print its path.
#
# It is a copy of the CX engine (an APFS clone: no extra disk space) with the
# launcher-support component on top (scripts/build-launcher-support.sh):
#  - winemac.so with patches/engine/0007-remote-child-layers.patch. These
#    launchers draw their browser UI from a GPU process into a window another
#    process owns; the stock driver cannot present that, so the windows stay
#    white (Ubisoft, Nexon Plug) or black (Rockstar, EA).
#  - wineserver with patches/engine/0010-wineserver-fd-poll-guard.patch so
#    unpolled pseudo-fd device probes never trip assert(poll_users[user] == fd).
#  - winegstreamer (64/32-bit DLLs + unixlib) linked against Soju's x86_64
#    GStreamer runtime for game video and audio decoding.
#  - DXMT for d3d10core/d3d11/dxgi, with patches/dxmt-cross-process-window.patch
#    so it accepts that window. D3D12 stays on D3DMetal.
# Battle.net, Epic and GOG keep the CX engine exactly as it is.
#
# The copy is rebuilt when the CX engine, its GPTK payload or the component
# changes, never while one of these launchers is running.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BASE="${SOJU_BASE:-$HOME/.battlenet-macos}"
SRC="${SOJU_CX_ENGINE:-$BASE/cx26-engine}"
DEST="${SOJU_LAUNCHER_ENGINE:-$BASE/cx26-engine-launchers}"

[ -x "$SRC/bin/wine" ] || { echo "soju: the engine is not installed; run: soju install" >&2; exit 1; }
[ -x "$SRC/lib/wine/x86_64-unix/wine" ] || { echo "soju: the engine is missing its wine loader (lib/wine/x86_64-unix/wine); run: soju update" >&2; exit 1; }
SUPPORT=$(SOJU_BASE="$BASE" python3 "$ROOT/scripts/fetch-launcher-support.py") || exit 1

engine_id="$(cat "$SRC/.soju-engine-release" 2>/dev/null || /usr/bin/stat -f %m "$SRC/bin/wine")"
gptk="no-gptk"; [ -f "$SRC/lib/external/libd3dshared.dylib" ] && gptk="gptk"
want="$engine_id|$gptk|$(cat "$SUPPORT/.soju-support-version")"

if [ "$(cat "$DEST/.soju-launcher-engine" 2>/dev/null)" != "$want" ] \
   || [ ! -x "$DEST/bin/wine" ] || [ ! -x "$DEST/lib/wine/x86_64-unix/wine" ]; then
  # Wine starts its server as <engine>/lib/wine/../../bin/wineserver.
  if pgrep -f "$DEST/(lib/wine/\.\./\.\./)?bin/wineserver" >/dev/null 2>&1; then
    echo "soju: quit the EA app, Rockstar Games Launcher, Ubisoft Connect and Nexon Plug first (soju ea-kill, rockstar-kill, ubisoft-kill, nexon-kill)" >&2
    exit 1
  fi
  echo "Preparing the engine for the EA app, Rockstar, Ubisoft and Nexon Plug" >&2
  rm -rf "$DEST.new"
  cp -Rc "$SRC" "$DEST.new" 2>/dev/null || { rm -rf "$DEST.new"; cp -R "$SRC" "$DEST.new"; }
  L="$DEST.new/lib/wine"
  cp -f "$SUPPORT/winemac.so" "$L/x86_64-unix/winemac.so"
  if [ -f "$SUPPORT/wineserver" ]; then
    cp -f "$SUPPORT/wineserver" "$DEST.new/bin/wineserver"
    chmod +x "$DEST.new/bin/wineserver"
    ent="$DEST.new/.ent.plist"
    cat > "$ent" <<'PL'
<?xml version="1.0" encoding="UTF-8"?><!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>com.apple.security.cs.allow-unsigned-executable-memory</key><true/>
<key>com.apple.security.cs.disable-executable-page-protection</key><true/>
<key>com.apple.security.cs.disable-library-validation</key><true/>
<key>com.apple.security.cs.allow-jit</key><true/>
</dict></plist>
PL
    codesign -f -s - --entitlements "$ent" "$DEST.new/bin/wineserver" 2>/dev/null || true
    rm -f "$ent"
  fi
  if [ -f "$SUPPORT/winegstreamer/x86_64-unix/winegstreamer.so" ]; then
    cp -f "$SUPPORT/winegstreamer/x86_64-unix/winegstreamer.so" "$L/x86_64-unix/winegstreamer.so"
    cp -f "$SUPPORT/winegstreamer/x86_64-windows/winegstreamer.dll" "$L/x86_64-windows/winegstreamer.dll"
    cp -f "$SUPPORT/winegstreamer/i386-windows/winegstreamer.dll" "$L/i386-windows/winegstreamer.dll"
    codesign -f -s - "$L/x86_64-unix/winegstreamer.so" 2>/dev/null || true
  fi
  if [ -f "$SUPPORT/icu/icudtl.dat" ]; then
    mkdir -p "$DEST.new/share/wine/nls"
    cp -f "$SUPPORT/icu/icudtl.dat" "$DEST.new/share/wine/nls/icudtl.dat"
    for arch in x86_64-windows i386-windows; do
      for f in icu icuuc icuin; do
        [ -f "$SUPPORT/icu/$arch/$f.dll" ] && cp -f "$SUPPORT/icu/$arch/$f.dll" "$L/$arch/$f.dll"
      done
    done
  fi
  for arch in x86_64-windows i386-windows; do
    [ -f "$SUPPORT/httpapi/$arch/httpapi.dll" ] && cp -f "$SUPPORT/httpapi/$arch/httpapi.dll" "$L/$arch/httpapi.dll"
  done
  for arch in x86_64-windows i386-windows; do
    for f in d3d10core d3d11 dxgi winemetal; do
      rm -f "$L/$arch/$f.dll"; cp "$SUPPORT/dxmt/$arch/$f.dll" "$L/$arch/$f.dll"
    done
  done
  # Apple's unixlib symlinks for these three would send the DXMT DLLs to D3DMetal.
  rm -f "$L/x86_64-unix/d3d10core.so" "$L/x86_64-unix/d3d11.so" "$L/x86_64-unix/dxgi.so"
  cp -f "$SUPPORT/dxmt/x86_64-unix/winemetal.so" "$L/x86_64-unix/winemetal.so"
  chmod +x "$DEST.new/bin/wine" "$DEST.new/bin/wineserver" "$L/x86_64-unix/wine" 2>/dev/null || true
  xattr -d com.apple.quarantine "$DEST.new/bin/wine" "$DEST.new/bin/wineserver" "$L/x86_64-unix/wine" 2>/dev/null || true
  printf '%s\n' "$want" > "$DEST.new/.soju-launcher-engine"
  rm -rf "$DEST"
  mv "$DEST.new" "$DEST"
fi
echo "$DEST"
