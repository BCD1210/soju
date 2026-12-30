#!/usr/bin/env bash
# Create the bottle for the EA app, the Rockstar Games Launcher, Ubisoft Connect
# or Nexon Plug and run the publisher's official installer in it, on the launcher
# engine (scripts/launcher-engine.sh).
set -euo pipefail
MODE="${1:?usage: create-launcher-bottle.sh ea|rockstar|ubisoft|nexon}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BASE="${SOJU_BASE:-$HOME/.battlenet-macos}"
case "$MODE" in
  ea)       NAME="EA app"; CLIENT="Program Files/Electronic Arts/EA Desktop"
            URL="https://origin-a.akamaihd.net/EA-Desktop-Client-Download/installer-releases/EAappInstaller.exe"
            FILE="EAappInstaller.exe"; ARGS=() ;;
  rockstar) NAME="Rockstar Games Launcher"; CLIENT="Program Files/Rockstar Games/Launcher/Launcher.exe"
            URL="https://gamedownloads.rockstargames.com/public/installer/Rockstar-Games-Launcher.exe"
            FILE="Rockstar-Games-Launcher.exe"; ARGS=() ;;
  ubisoft)  NAME="Ubisoft Connect"; CLIENT="Program Files (x86)/Ubisoft/Ubisoft Game Launcher/UbisoftConnect.exe"
            URL="https://static3.cdn.ubi.com/orbit/launcher_installer/UbisoftConnectInstaller.exe"
            FILE="UbisoftConnectInstaller.exe"; ARGS=(/S) ;;
  nexon)    NAME="Nexon Plug"; CLIENT="Nexon/NexonPlug/NexonPlug.exe"
            URL=""; FILE=""; ARGS=() ;;
  *) echo "Unknown launcher: $MODE" >&2; exit 64 ;;
esac
export WINEPREFIX="${WINEPREFIX:-$BASE/$MODE-bottle}"
# The EA app lives in "EA Desktop\<version>\EA Desktop", reached through a
# junction ("EA Desktop\EA Desktop") that only Wine resolves and that the EA
# app's updater moves itself, so look for any installed version.
installed(){
  if [ "$MODE" = ea ]; then
    compgen -G "$WINEPREFIX/drive_c/$CLIENT/*/EA Desktop/EADesktop.exe" >/dev/null
  elif [ "$MODE" = nexon ]; then
    python3 "$ROOT/scripts/install-nexon.py" --check "$WINEPREFIX"
  else
    [ -f "$WINEPREFIX/drive_c/$CLIENT" ]
  fi
}
if installed; then echo "==> $NAME already installed"; exit 0; fi

ENGINE=$(bash "$ROOT/scripts/launcher-engine.sh")
if [ "$MODE" = nexon ] && ! SOJU_BASE="$BASE" python3 "$ROOT/scripts/fetch-gstreamer.py" --check; then
  echo "==> Installing GStreamer runtime for Nexon game video & audio"
  SOJU_BASE="$BASE" python3 "$ROOT/scripts/fetch-gstreamer.py" >/dev/null || true
fi
GST="$BASE/gstreamer"
export WINEDEBUG="${WINEDEBUG:-fixme-all}" WINEMSYNC=1 ROSETTA_ADVERTISE_AVX=1 WINE_SIMULATE_WRITECOPY=1
export CX_APPLEGPTK_LIBD3DSHARED_PATH="$ENGINE/lib/external/libd3dshared.dylib"
if [ -f "$GST/.soju-gstreamer" ]; then
  export DYLD_FALLBACK_LIBRARY_PATH="$ENGINE/lib:$GST/lib:/usr/lib"
  export GST_PLUGIN_SYSTEM_PATH_1_0="$GST/lib/gstreamer-1.0"
  export GST_PLUGIN_SCANNER_1_0="$GST/libexec/gstreamer-1.0/gst-plugin-scanner"
  export GST_REGISTRY_1_0="$GST/registry.x86_64.bin"
else
  export DYLD_FALLBACK_LIBRARY_PATH="$ENGINE/lib:/usr/lib"
fi
W="$ENGINE/bin/wine"
# winemenubuilder would turn their desktop shortcuts into Mac files, and it
# hangs on this engine; Soju makes its own app instead.
export WINEDLLOVERRIDES="${WINEDLLOVERRIDES:+$WINEDLLOVERRIDES;}winemenubuilder.exe="
WORK="$BASE/build"; mkdir -p "$WORK"

fetch_checked(){   # url, dest, sha256
  local got
  [ -f "$2" ] || { curl -fL --proto =https --retry 3 "$1" -o "$2.part" && mv -f "$2.part" "$2"; }
  got=$(shasum -a 256 "$2" | awk '{print $1}')
  [ "$got" = "$3" ] || { rm -f "$2"; echo "Checksum mismatch for $1" >&2; return 1; }
}

echo "==> Initializing the prefix: $WINEPREFIX"
if [ "$MODE" = nexon ]; then
  export LANG=ko_KR.UTF-8 LC_CTYPE=ko_KR.UTF-8
  # If upgrading an existing bottle where NGM previously re-enabled "Nexon Launcher"
  # auto-start, disable it offline before wineboot so wineboot does not stall.
  "$ENGINE/bin/wineserver" -k 2>/dev/null || true
  python3 "$ROOT/scripts/install-nexon.py" --prepare-offline "$WINEPREFIX" || true
fi
"$W" wineboot -u >/dev/null 2>&1 || true
"$ENGINE/bin/wineserver" -w
if [ -L "$WINEPREFIX/dosdevices/c:" ] && [ "$(readlink "$WINEPREFIX/dosdevices/c:")" = "../drive_c" ]; then
  rm -f "$WINEPREFIX/dosdevices/c:"
  ln -s "$WINEPREFIX/drive_c" "$WINEPREFIX/dosdevices/c:"
fi
"$W" reg add 'HKCU\Software\Wine\WineDbg' /v ShowCrashDialog /t REG_DWORD /d 0 /f >/dev/null 2>&1
# Rockstar/EA/Ubisoft services start slowly under Rosetta (60 s pipe timeout).
# Nexon's background daemon is spawned on demand instead of as a Windows service,
# so keep Wine's fast 10 s timeout in nexon-bottle to avoid boot stalls.
if [ "$MODE" != nexon ]; then
  "$W" reg add 'HKLM\System\CurrentControlSet\Control' /v ServicesPipeTimeout /t REG_SZ /d 60000 /f >/dev/null 2>&1
else
  "$W" reg add 'HKLM\System\CurrentControlSet\Control' /v ServicesPipeTimeout /t REG_SZ /d 10000 /f >/dev/null 2>&1
fi
"$ENGINE/bin/wineserver" -w

if [ "$MODE" = ea ] || [ "$MODE" = nexon ]; then
  # The EA installer's welcome page and Nexon Game Manager's legacy HTML dialogs
  # use mshtml (Wine Gecko) alongside Edge WebView2.
  if [ ! -d "$WINEPREFIX/drive_c/windows/system32/gecko" ]; then
    echo "==> Installing Wine Gecko (HTML dialogs need it)"
    G="https://dl.winehq.org/wine/wine-gecko/2.47.4"
    if fetch_checked "$G/wine-gecko-2.47.4-x86_64.msi" "$WORK/wine-gecko-2.47.4-x86_64.msi" \
         e590b7d988a32d6aa4cf1d8aa3aa3d33766fdd4cf4c89c2dcc2095ecb28d066f \
       && fetch_checked "$G/wine-gecko-2.47.4-x86.msi" "$WORK/wine-gecko-2.47.4-x86.msi" \
         26cecc47706b091908f7f814bddb074c61beb8063318e9efc5a7f789857793d6; then
      "$W" msiexec /i "$WORK/wine-gecko-2.47.4-x86_64.msi" /qn >/dev/null 2>&1 || true
      "$W" msiexec /i "$WORK/wine-gecko-2.47.4-x86.msi" /qn >/dev/null 2>&1 || true
      "$ENGINE/bin/wineserver" -w
    else
      echo "    Wine Gecko could not be downloaded; if Wine offers to install it, press Install"
    fi
  fi
fi

if [ "$MODE" = nexon ]; then
  # 64-bit Nexon games (EA SPORTS FC ONLINE) and 32-bit NGM/SIG helpers link against
  # Microsoft's VC++ 2015-2022 runtimes (x64 + x86).
  if [ ! -f "$WINEPREFIX/.soju-vcredist-x64" ]; then
    echo "==> Installing Microsoft VC++ 2015-2022 x64 runtime (official)"
    VC64_EXE="$WORK/vc_redist.x64-14.44.35211.0.exe"
    if fetch_checked "https://download.visualstudio.microsoft.com/download/pr/bd1c8d9d-ba95-4eee-bc6e-df1fcc876373/CC0FF0EB1DC3F5188AE6300FAEF32BF5BEEBA4BDD6E8E445A9184072096B713B/VC_redist.x64.exe" \
         "$VC64_EXE" cc0ff0eb1dc3f5188ae6300faef32bf5beeba4bdd6e8e445a9184072096b713b; then
      "$W" "$VC64_EXE" /install /quiet /norestart >/dev/null 2>&1 || true
      "$ENGINE/bin/wineserver" -w
      : > "$WINEPREFIX/.soju-vcredist-x64"
    fi
  fi
  if [ ! -f "$WINEPREFIX/.soju-vcredist-x86" ]; then
    echo "==> Installing Microsoft VC++ 2015-2022 x86 runtime (official)"
    VC86_EXE="$WORK/vc_redist.x86-14.44.35211.0.exe"
    if fetch_checked "https://download.visualstudio.microsoft.com/download/pr/ced55bd0-7b56-4221-832d-ba87f2f40e8c/0C09F2611660441084CE0DF425C51C11E147E6447963C3690F97E0B25C55ED64/VC_redist.x86.exe" \
         "$VC86_EXE" 0c09f2611660441084ce0df425c51c11e147e6447963c3690f97e0b25c55ed64; then
      "$W" "$VC86_EXE" /install /quiet /norestart >/dev/null 2>&1 || true
      "$ENGINE/bin/wineserver" -w
      : > "$WINEPREFIX/.soju-vcredist-x86"
    fi
  fi
  echo "==> Installing Nexon Plug, NGM, SIG and Microsoft Edge WebView2 Runtime"
  python3 "$ROOT/scripts/install-nexon.py" "$WINEPREFIX" "$ENGINE"
else
  echo "==> Downloading the $NAME installer (official)"
  curl -fL --proto =https --retry 3 "$URL" -o "$WORK/$FILE.part" && mv -f "$WORK/$FILE.part" "$WORK/$FILE"

  case "$MODE" in
    ubisoft) echo "==> Running the installer (unattended, about a minute)" ;;
    *) echo "==> Running the installer: follow its window (language, terms, Continue / Let's go)" ;;
  esac
  "$W" "$WORK/$FILE" ${ARGS[@]+"${ARGS[@]}"} >/dev/null 2>&1 || true
  [ "$MODE" = ubisoft ] && "$ENGINE/bin/wineserver" -w
fi

if ! installed; then
  echo "$NAME was not installed (the installer was closed or failed). Run it again with: soju $MODE-install" >&2
  exit 1
fi
echo "==> $NAME installed. Open it with: soju $MODE"
