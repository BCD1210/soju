#!/usr/bin/env bash
# Soju one-line installer: Battle.net, Steam, Epic, GOG, EA app, Rockstar and Ubisoft Connect launchers (plus Xbox PC, experimental) on Apple Silicon, no CrossOver.
#   curl -fsSL https://didimlabs.com/install.sh | bash
#   curl -fsSL https://didimlabs.com/install.sh | SOJU_PLATFORMS=battlenet,epic,gog bash     (non-interactive selection)
#
# What it does:
#   1. Asks which launchers you want before downloading anything
#   2. Installs only their dependencies (Steam skips the CX engine and Apple GPTK)
#   3. Installs each official client into its own bottle
#   4. Creates a double-clickable app in ~/Applications for each launcher
set -euo pipefail

REPO="BCD1210/soju"
BASE="${SOJU_BASE:-$HOME/.battlenet-macos}"
export SOJU_BASE="$BASE"
ENGINE="${ENGINE:-$BASE/cx26-engine}"
BOTTLE="$BASE/bottle"
TTY=/dev/tty

say(){ printf '\n\033[1m%s\033[0m\n' "$*"; }

# The prebuilt engine is pinned: a new engine release only reaches users once
# these two lines (here and in scripts/update.sh) name it.
ENGINE_TAG="engine-v1.12"
ENGINE_SHA256="be2314cb36f937c0f24bcd5aab4ec7e3dc86badfad7845b9d4a17d173b60b8fb"
ENGINE_URL="https://github.com/$REPO/releases/download/$ENGINE_TAG/wine-engine-x86_64.tar.xz"

# Download to a .part file and keep it only when its SHA-256 matches.
fetch_verified(){   # url, dest, sha256
  local got
  rm -f "$2.part"
  curl -fL "$1" -o "$2.part" || { rm -f "$2.part"; return 1; }
  got=$(shasum -a 256 "$2.part" | awk '{print $1}')
  if [ "$got" != "$3" ]; then
    rm -f "$2.part"
    printf 'Checksum mismatch for %s\n  expected %s\n  got      %s\n' "$1" "$3" "$got"
    return 1
  fi
  mv -f "$2.part" "$2"
}

# Newest stable vX.Y.Z release whose app zip has a SHA-256 recorded by GitHub.
# Prints "<tag> <zip url> <sha256>". The zip carries the scripts and this
# installer, so a one-line install runs released code, never main.
latest_release(){
  local json i j tag name n digest
  json=$(mktemp) || return 1
  if ! curl -fsSL "https://api.github.com/repos/$REPO/releases?per_page=30" -o "$json"; then
    rm -f "$json"; return 1
  fi
  for i in $(seq 0 29); do
    tag=$(plutil -extract "$i.tag_name" raw -o - "$json" 2>/dev/null) || break
    [[ "$tag" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || continue
    [ "$(plutil -extract "$i.prerelease" raw -o - "$json" 2>/dev/null)" = false ] || continue
    name="Soju-${tag#v}-macos-arm64.zip"
    for j in $(seq 0 19); do
      n=$(plutil -extract "$i.assets.$j.name" raw -o - "$json" 2>/dev/null) || break
      [ "$n" = "$name" ] || continue
      digest=$(plutil -extract "$i.assets.$j.digest" raw -o - "$json" 2>/dev/null) || break
      [[ "$digest" =~ ^sha256:[0-9a-f]{64}$ ]] || break
      echo "$tag https://github.com/$REPO/releases/download/$tag/$name ${digest#sha256:}"
      rm -f "$json"; return 0
    done
  done
  rm -f "$json"; return 1
}

# ---------- 1. Choose launchers before any download ----------
ALL="battlenet steam epic gog xbox ea rockstar ubisoft nexon"
if [ -n "${SOJU_PLATFORMS:-}" ]; then
  PLATFORMS="$(echo "$SOJU_PLATFORMS" | tr ',' ' ')"
else
  say "[1/4] Which launchers do you want? (numbers separated by spaces, Enter = Battle.net only)"
  cat <<'EOT'
  1) Battle.net           (Diablo II: Resurrected etc.)
  2) Steam                (Windows client on private Wine 11, D3D11 games via DXMT)
  3) Epic Games Launcher
  4) GOG GALAXY
  5) Xbox PC / Microsoft Store (Xodus backend, experimental: sign-in, library,
     downloads and play on the CX engine; builds from source, a few minutes)
  6) EA app
  7) Rockstar Games Launcher
  8) Ubisoft Connect
  9) Nexon Plug & NGM     (Korean/JP Nexon launcher + browser ngm:// launch)
EOT
  read -r -p "  Your choice [1]: " choice < "$TTY" || choice=1
  [ -n "$choice" ] || choice=1
  PLATFORMS=""
  for c in $choice; do
    case "$c" in
      1|battlenet) PLATFORMS="$PLATFORMS battlenet" ;;
      2|steam)     PLATFORMS="$PLATFORMS steam" ;;
      3|epic)      PLATFORMS="$PLATFORMS epic" ;;
      4|gog)       PLATFORMS="$PLATFORMS gog" ;;
      5|xbox)      PLATFORMS="$PLATFORMS xbox" ;;
      6|ea)        PLATFORMS="$PLATFORMS ea" ;;
      7|rockstar)  PLATFORMS="$PLATFORMS rockstar" ;;
      8|ubisoft)   PLATFORMS="$PLATFORMS ubisoft" ;;
      9|nexon)     PLATFORMS="$PLATFORMS nexon" ;;
      *) echo "Unknown choice: $c"; exit 64 ;;
    esac
  done
fi
# "engine" is not a launcher: SOJU_PLATFORMS=engine installs only the CX engine and Apple GPTK, for a Steam game
# that needs Direct3D 12 on a Mac that has Steam alone (scripts/steam-gptk.sh play).
for p in $PLATFORMS; do case " $ALL engine " in *" $p "*) ;; *) echo "Unknown platform: $p"; exit 1;; esac; done
[ -n "${PLATFORMS// /}" ] || { echo "Nothing selected."; exit 64; }
echo "  Installing:$PLATFORMS"

NEEDS_CX=0; NEEDS_STEAM=0; NEEDS_XODUS=0
for p in $PLATFORMS; do
  # Xbox PC games run on the CX engine with D3DMetal, like Battle.net/Epic/GOG.
  case "$p" in steam) NEEDS_STEAM=1 ;; xbox) NEEDS_XODUS=1; NEEDS_CX=1 ;; *) NEEDS_CX=1 ;; esac
done
if [ "${1:-}" = "--plan" ]; then
  printf 'platforms=%s\ncx_engine=%s\napple_gptk=%s\nsteam_runtime=%s\nxodus_backend=%s\n' "$PLATFORMS" "$NEEDS_CX" "$NEEDS_CX" "$NEEDS_STEAM" "$NEEDS_XODUS"
  exit 0
fi

[ "$(uname -m)" = "arm64" ] || { echo "This installer is for Apple Silicon Macs only."; exit 1; }
# Rosetta 2 runs the x86_64 engine. Without it, offer to install it: Apple's
# softwareupdate needs an administrator, so the terminal asks for the password
# with sudo, and the app (no terminal) shows macOS's own administrator dialog.
rosetta_ok(){ /usr/bin/pgrep -q oahd || /usr/bin/arch -x86_64 /usr/bin/true 2>/dev/null; }
if ! rosetta_ok; then
  say "Rosetta 2 is not installed. The Windows engine needs it."
  RCMD="/usr/sbin/softwareupdate --install-rosetta --agree-to-license"
  if ( : < "$TTY" ) 2>/dev/null; then
    read -r -p "  Install Rosetta 2 now (Apple's license applies; asks for your password)? [Y/n]: " a < "$TTY" || a=n
    case "$a" in n|N) echo "Run later: $RCMD"; exit 1 ;; esac
    sudo $RCMD || true
  else
    /usr/bin/osascript -e "do shell script \"$RCMD\" with administrator privileges with prompt \"Soju needs Rosetta 2 from Apple to run Windows launchers.\"" >/dev/null || true
  fi
  rosetta_ok || { echo "Rosetta 2 is still missing. Install it with: $RCMD"; exit 1; }
  echo "  Rosetta 2 installed"
fi

mkdir -p "$BASE"

# ---------- Soju scripts ----------
# A checkout, the app bundle or Homebrew runs its own copy. The one-line
# installer has none: it fetches the newest release zip, checks its SHA-256,
# and hands over to the installer inside it, so scripts and installer match.
SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd || true)"
if [ -n "$SELF_DIR" ] && [ -f "$SELF_DIR/scripts/play.sh" ]; then
  SOJU_DIR="$SELF_DIR"
  # Homebrew: the Cellar path carries the version and goes away on `brew
  # upgrade`, which would leave every app bundle pointing at nothing. Bake the
  # stable opt/ path into the bundles instead.
  case "$SOJU_DIR" in
    */Cellar/soju/*/libexec) SOJU_DIR="$(brew --prefix 2>/dev/null || echo /opt/homebrew)/opt/soju/libexec" ;;
  esac
else
  SOJU_DIR="$BASE/soju"
  REL=$(latest_release) || { echo "Could not find a Soju release with a recorded checksum (offline?)"; exit 1; }
  read -r REL_TAG REL_URL REL_SHA <<<"$REL"
  say "Fetching the Soju scripts ($REL_TAG) into $SOJU_DIR"
  STAGE="$SOJU_DIR.tmp"
  rm -rf "$STAGE"; mkdir -p "$STAGE"
  fetch_verified "$REL_URL" "$STAGE/soju.zip" "$REL_SHA" || { rm -rf "$STAGE"; exit 1; }
  ditto -x -k "$STAGE/soju.zip" "$STAGE/app"
  [ -f "$STAGE/app/Soju.app/Contents/Resources/soju/install.sh" ] \
    || { echo "The $REL_TAG zip does not contain the Soju scripts"; rm -rf "$STAGE"; exit 1; }
  rm -rf "$SOJU_DIR"; mv "$STAGE/app/Soju.app/Contents/Resources/soju" "$SOJU_DIR"
  rm -rf "$STAGE"
  chmod +x "$SOJU_DIR"/install.sh "$SOJU_DIR"/scripts/*.sh "$SOJU_DIR"/scripts/soju 2>/dev/null || true
  SOJU_PLATFORMS="${PLATFORMS# }" exec /bin/bash "$SOJU_DIR/install.sh" "$@"
fi
chmod +x "$SOJU_DIR"/scripts/*.sh "$SOJU_DIR"/scripts/soju 2>/dev/null || true

# ---------- Apple GPTK helpers ----------
# Installed means all three parts: the Metal side, and Apple's PE shims in
# place of Wine's d3d11 (the shim carries Apple's build path string).
GPTK_OK(){
  local f
  [ -f "$ENGINE/lib/external/libd3dshared.dylib" ] || return 1
  for f in d3d11 d3d12 dxgi; do
    grep -q "D3DMetalDLLsBase" "$ENGINE/lib/wine/x86_64-windows/$f.dll" 2>/dev/null || return 1
    [ -L "$ENGINE/lib/wine/x86_64-unix/$f.so" ] || return 1
  done
}
# Copy an installed GPTK payload from one engine to another (all three parts).
carry_gptk(){   # from, to
  local from="$1" to="$2" f b
  [ -f "$from/lib/external/libd3dshared.dylib" ] || return 0
  mkdir -p "$to/lib/external"
  cp -Rf "$from/lib/external/." "$to/lib/external/"
  for f in "$from"/lib/wine/x86_64-unix/*.so; do
    [ -L "$f" ] || continue
    b=$(basename "$f" .so)
    # only Apple's shims travel; a Wine DLL next to a symlink is an engine set
    # up by an older script, and must not be mistaken for one
    if grep -q "D3DMetalDLLsBase" "$from/lib/wine/x86_64-windows/$b.dll" 2>/dev/null; then
      cp -f "$from/lib/wine/x86_64-windows/$b.dll" "$to/lib/wine/x86_64-windows/$b.dll"
      ln -sf ../../external/libd3dshared.dylib "$to/lib/wine/x86_64-unix/$b.so"
    fi
  done
}
# ---------- 2. Engine (every platform but Steam) ----------
if [ "$NEEDS_CX" = 1 ]; then
# bin/wine alone can be left behind by an interrupted extract; only an engine
# that actually starts counts as present.
if [ -x "$ENGINE/bin/wine" ] && [ -x "$ENGINE/lib/wine/x86_64-unix/wine" ] && DYLD_FALLBACK_LIBRARY_PATH="$ENGINE/lib:/usr/lib" "$ENGINE/bin/wine" --version >/dev/null 2>&1; then
  say "[2/4] Engine already present - skipping"
else
  say "[2/4] Downloading prebuilt engine (~350MB, GPL - built from CodeWeavers' published Wine sources)"
  # Download and check the pinned engine, then extract into a staging directory,
  # so an interrupted run leaves nothing that a re-run would mistake for done.
  fetch_verified "$ENGINE_URL" "$BASE/engine.tar.xz" "$ENGINE_SHA256" || exit 1
  rm -rf "$ENGINE.new"; mkdir -p "$ENGINE.new"
  tar -xJf "$BASE/engine.tar.xz" -C "$ENGINE.new"
  rm -f "$BASE/engine.tar.xz"
  printf '%s\n' "$ENGINE_TAG" > "$ENGINE.new/.soju-engine-release"
  if [ -d "$ENGINE" ]; then
    # A broken engine from an earlier run; keep any GPTK payload in it.
    carry_gptk "$ENGINE" "$ENGINE.new"
    rm -rf "$ENGINE"
  fi
  mv "$ENGINE.new" "$ENGINE"
  v=$(DYLD_FALLBACK_LIBRARY_PATH="$ENGINE/lib:/usr/lib" "$ENGINE/bin/wine" --version 2>&1) \
    || { echo "The engine does not start on this Mac:"; echo "$v"; echo "Please report this with the output of: sw_vers; uname -m"; exit 1; }
  echo "Engine OK: $v"
fi

fi # NEEDS_CX

# ---------- Apple GPTK (every platform but Steam) ----------
if [ "$NEEDS_CX" = 1 ]; then
# scripts/get-gptk.sh finds the payload (mounted toolkit dmg),
# verifies every file (Apple's signature on the Mach-O parts, known Apple
# builds for the PE shims) and installs it. See the notes in that script.
# With no local payload, scripts/fetch-gptk.py downloads one (resources/gptk.json)
# and runs the same verification; SOJU_GPTK_DOWNLOAD=0 keeps it manual.
GPTK="$SOJU_DIR/scripts/get-gptk.sh"
if GPTK_OK; then
  say "[2/4] Apple GPTK already installed - skipping"
else
  say "[2/4] Apple Game Porting Toolkit needed (free, one time)"
  if SRC=$(ENGINE="$ENGINE" bash "$GPTK" --find); then
    echo "Found: $SRC - installing"
    ENGINE="$ENGINE" bash "$GPTK" "$SRC" || echo "  GPTK not installed (see above); the last lines of this installer say how to add it later"
  elif [ "${SOJU_GPTK_DOWNLOAD:-1}" = 1 ] && ENGINE="$ENGINE" SOJU_BASE="$BASE" python3 "$SOJU_DIR/scripts/fetch-gptk.py"; then
    :
  else
    cat <<'EOT'
  Soju could not download Apple's Game Porting Toolkit files, so get them from
  Apple yourself (a free Apple ID is enough):
    1) Open https://developer.apple.com/games/game-porting-toolkit/
    2) Download the "evaluation environment for Windows games" dmg (that is
       the Game Porting Toolkit download) and double-click it to mount it
    3) Come back to this window and press Enter
EOT
    while true; do
      [ "${SOJU_NONINTERACTIVE:-0}" != 1 ] || { echo "  GPTK not mounted. Use Add GPTK in Soju, then install again."; break; }
      read -r -p "  Press Enter when the dmg is mounted, or paste the path of the mounted volume (s to skip): " ans < "$TTY" || ans=s
      [ "$ans" = "s" ] && { echo "  Skipped - the last lines of this installer say how to add it later"; break; }
      ans=${ans//\\ / }; ans=${ans%"${ans##*[! ]}"}   # a path dragged into Terminal comes escaped
      if SRC=$(ENGINE="$ENGINE" bash "$GPTK" --find "$ans"); then
        ENGINE="$ENGINE" bash "$GPTK" "$SRC" || echo "  GPTK not installed (see above); the last lines of this installer say how to add it later"
        break
      fi
      echo "  Not found yet. Disk images mounted right now:"
      bash "$GPTK" --list-images | sed 's/^/    /'
      echo "  If the toolkit is mounted under another name, paste its path (you can drag the volume from Finder into this window)."
    done
  fi
fi

fi # NEEDS_CX

# ---------- 3. Launchers ----------

export ENGINE
for p in $PLATFORMS; do
  case "$p" in
    battlenet)
      if [ -f "$BOTTLE/drive_c/Program Files (x86)/Battle.net/Battle.net.exe" ]; then
        say "Battle.net already installed - skipping"
      else
        say "Battle.net: creating the bottle + running Blizzard's installer (5-10 min)"
        WINEPREFIX="$BOTTLE" bash "$SOJU_DIR/scripts/create-bottle.sh"
      fi ;;
    steam)
      say "Steam: checking runtime and client (existing games are preserved)"
      WINEPREFIX="$BASE/steam-bottle" bash "$SOJU_DIR/scripts/create-steam-bottle.sh"
      WINEPREFIX="$BASE/steam-bottle" bash "$SOJU_DIR/scripts/setup-steam-games.sh" ;;
    epic)
      if [ -f "$BASE/epic-bottle/drive_c/Program Files/Epic Games/Launcher/Portal/Binaries/Win64/EpicGamesLauncher.exe" ]; then
        say "Epic Games Launcher already installed - skipping"
      else
        say "Epic Games Launcher: creating the bottle + running Epic's installer"
        WINEPREFIX="$BASE/epic-bottle" bash "$SOJU_DIR/scripts/create-epic-bottle.sh"
      fi ;;
    gog)
      if [ -f "$BASE/gog-bottle/drive_c/Program Files/GOG Galaxy/GalaxyClient.exe" ]; then
        say "GOG GALAXY already installed - skipping"
      else
        say "GOG GALAXY: creating the bottle + running GOG's installer"
        WINEPREFIX="$BASE/gog-bottle" bash "$SOJU_DIR/scripts/create-gog-bottle.sh"
      fi ;;
    xbox)
      say "Xbox PC: building the Xodus backend from source (Rust; a few minutes the first time)"
      bash "$SOJU_DIR/scripts/xbox.sh" install ;;
    ea|rockstar|ubisoft|nexon)
      case "$p" in ea) n="EA app" ;; rockstar) n="Rockstar Games Launcher" ;; nexon) n="Nexon Plug" ;; *) n="Ubisoft Connect" ;; esac
      say "$n: creating the bottle + running the official installer"
      SOJU_BASE="$BASE" SOJU_CX_ENGINE="$ENGINE" bash "$SOJU_DIR/scripts/create-launcher-bottle.sh" "$p" ;;
  esac
  # The client EXE does not prove its helper build completed.
  case "$p" in
    epic|gog) bash "$SOJU_DIR/scripts/ensure-launcher-helper.sh" "$p" ;;
  esac
done

# ---------- 4. App bundles ----------
say "[4/4] Creating apps in ~/Applications"
make_app(){   # name, play.sh mode, bundle id
  local APP="$HOME/Applications/$1.app"
  mkdir -p "$APP/Contents/MacOS"
  {
    printf '#!/bin/bash\n'
    printf 'export ENGINE=%q\nexport SOJU_BASE=%q\n' "$ENGINE" "$BASE"
    if [ "$2" = steam ]; then
      local startup="$SOJU_DIR/tools/steam-startup"
      # The release ships the signed helper. Source and Homebrew installs
      # build it once, never while the user is waiting for Steam to open.
      if [ ! -x "$startup" ]; then
        startup="$APP/Contents/MacOS/steam-startup"
        swiftc -swift-version 5 -O "$SOJU_DIR/app/DownloadMeter.swift" "$SOJU_DIR/tools/SteamWindow.swift" \
          "$SOJU_DIR/tools/SteamStartup.swift" -o "$startup" || true
      fi
      printf 'export SOJU_STEAM_STARTUP=%q\n' "$startup"
    fi
    printf 'exec /bin/bash %q %q "$@"\n' "$SOJU_DIR/scripts/play.sh" "$2"
  } > "$APP/Contents/MacOS/launcher"
  chmod +x "$APP/Contents/MacOS/launcher"
  local url_types=""
  if [ "$2" = nexon ]; then
    url_types='<key>CFBundleURLTypes</key><array><dict><key>CFBundleURLName</key><string>app.soju.nexon</string><key>CFBundleTypeRole</key><string>Viewer</string><key>CFBundleURLSchemes</key><array><string>ngm</string><string>ngmj</string><string>nexonplug</string></array></dict></array>'
  fi
  cat > "$APP/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleName</key><string>$1</string>
<key>CFBundleExecutable</key><string>launcher</string>
<key>CFBundleIdentifier</key><string>$3</string>
<key>CFBundlePackageType</key><string>APPL</string>
$url_types
</dict></plist>
EOF
  codesign -f -s - "$APP" 2>/dev/null || true
  echo "  ~/Applications/$1.app"
}
mkdir -p "$HOME/Applications"
for p in $PLATFORMS; do
  case "$p" in
    battlenet) make_app "Battle.net" battlenet app.soju.battlenet ;;
    steam)     make_app "Steam (Windows)" steam app.soju.steam ;;
    epic)      make_app "Epic Games Launcher" epic app.soju.epic ;;
    gog)       make_app "GOG GALAXY" gog app.soju.gog ;;
    ea)        make_app "EA app" ea app.soju.ea ;;
    rockstar)  make_app "Rockstar Games Launcher" rockstar app.soju.rockstar ;;
    ubisoft)   make_app "Ubisoft Connect" ubisoft app.soju.ubisoft ;;
    nexon)     make_app "Nexon Plug" nexon app.soju.nexon ;;
    xbox)      echo "  Xbox PC has no launcher app: sign in from Soju > Accounts, or run soju xbox-login" ;;
  esac
done

say "Done! 🍶  Double-click the app(s) above, log in, install and play."
echo "Command line: $SOJU_DIR/scripts/soju  (battlenet | d2r | kill | epic | gog | ea | rockstar | ubisoft | nexon | steam | <name>-kill | doctor | update)"
[ "$NEEDS_CX" = 0 ] || GPTK_OK || echo "NOTE: GPTK was skipped - before launching a game, mount the GPTK dmg and run:  $SOJU_DIR/scripts/soju gptk"
echo
echo "Something broke?  Run 'soju doctor' and paste its output in an issue: https://github.com/BCD1210/soju/issues"
echo "Worked for you?   A star helps other Mac gamers find this:           https://github.com/BCD1210/soju"
