#!/usr/bin/env bash
# The native app passes arguments directly, never shell-interpolated user input.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BASE="${SOJU_BASE:-$HOME/.battlenet-macos}"
export SOJU_BASE="$BASE"
ACTION="${1:-}"; shift || true
case "$ACTION" in
  service) exec python3 "$ROOT/scripts/library-service.py" "$@" ;;
  game-install)
    export SOJU_STEAM_STARTUP="$ROOT/tools/steam-startup"
    exec python3 "$ROOT/scripts/game-library.py" install "${1:?Choose a game}" ;;
  library) exec python3 "$ROOT/scripts/game-library.py" list "$@" ;;
  game) exec python3 "$ROOT/scripts/game-library.py" launch "${1:?Choose a game}" ;;
  game-doctor) exec python3 "$ROOT/scripts/game-library.py" diagnose "${1:?Choose a game}" ;;
  game-settings) exec python3 "$ROOT/scripts/game-settings.py" "$@" ;;
  game-storage) exec python3 "$ROOT/scripts/game-storage.py" "$@" ;;
  doctor) exec bash "$ROOT/scripts/doctor.sh" "$@" ;;
  steam-gptk) exec bash "$ROOT/scripts/steam-gptk.sh" "${1:?on or off}" ;;
  uninstall)
    case "${1:-}" in
      launcher) exec bash "$ROOT/scripts/uninstall.sh" launcher "${2:?Choose a launcher}" ;;
      all) exec bash "$ROOT/scripts/uninstall.sh" --yes ;;
      *) echo "Unknown uninstall action."; exit 64 ;; esac ;;
  report) exec python3 "$ROOT/scripts/report.py" "${1:-}" ;;
  stats) exec python3 "$ROOT/scripts/play-stats.py" "$@" ;;
  self-update)
    # Detached, so it outlives the app it is about to replace.
    nohup /bin/bash "$ROOT/scripts/self-update.sh" "${1:?version}" "${2:?app}" "${3:?pid}" "${4:?state}" \
      >>"$BASE/logs/self-update.log" 2>&1 </dev/null &
    exit 0 ;;
  launch)
    if [ "${1:-}" = steam ]; then export SOJU_STEAM_STARTUP="$ROOT/tools/steam-startup"; fi
    case "${1:-}" in battlenet|steam|epic|gog|ea|rockstar|ubisoft|nexon) exec bash "$ROOT/scripts/play.sh" "$1" ;;
      *) echo "Choose one of the launchers."; exit 64 ;; esac ;;
  nexon-url)
    exec bash "$ROOT/scripts/play.sh" nexon "${1:?Missing Nexon launch URL}" ;;
  show-steam)
    export SOJU_STEAM_STARTUP="$ROOT/tools/steam-startup"
    exec bash "$ROOT/scripts/play.sh" steam-show ;;
  quit)   # Platforms > Force Quit: everything in that launcher's bottle, leftovers of a dead server included
    case "${1:-}" in battlenet) exec bash "$ROOT/scripts/play.sh" kill ;;
      steam|epic|gog|ea|rockstar|ubisoft|nexon) exec bash "$ROOT/scripts/play.sh" "$1-kill" ;;
      *) echo "Choose one of the launchers."; exit 64 ;; esac ;;
  vr)
    case "${1:-}" in setup|play) exec python3 "$ROOT/scripts/d2r-vr.py" "$1" ;;
      status) exec python3 "$ROOT/scripts/d2r-vr.py" status --json ;;
      flat) case "${2:-first}" in first|third|classic) ;; *) echo "soju vr: unknown view" >&2; exit 64 ;; esac
            exec python3 "$ROOT/scripts/d2r-vr.py" play --flat --view "${2:-first}" ;;
      *) echo "Unknown VR action."; exit 64 ;; esac ;;
  tv)
    case "${1:-}" in setup|start|stop|status) exec python3 "$ROOT/scripts/stream_tv.py" "$1" ;;
      pin) exec python3 "$ROOT/scripts/stream_tv.py" pin "${2:?Enter the PIN}" ;;
      unpair) exec python3 "$ROOT/scripts/stream_tv.py" unpair "${2:?Choose a device}" ;;
      *) echo "Unknown TV action."; exit 64 ;; esac ;;
  didim)
    case "${1:-}" in install) exec python3 "$ROOT/scripts/didim_games.py" install "${2:?Choose the game zip}" ;;
      remove) exec python3 "$ROOT/scripts/didim_games.py" remove "${2:?Choose a game}" ;;
      activate) exec python3 "$ROOT/scripts/didim_games.py" activate "${2:?Choose a game}" ;;
      demo) exec python3 "$ROOT/scripts/didim_games.py" demo "${2:?Choose a game}" ;;
      *) echo "Unknown Didim Labs action."; exit 64 ;; esac ;;
  xbox)
    case "${1:-}" in login|logout|kill|status) exec bash "$ROOT/scripts/xbox.sh" "$1" ;;
      location) exec bash "$ROOT/scripts/xbox.sh" location "${2:?Choose a folder}" ;;
      *) echo "Unknown Xbox action."; exit 64 ;; esac ;;
  install)
    export SOJU_PLATFORMS="${1:?Choose at least one launcher}"
    NEEDS_CLT=0; NEEDS_BREW=0
    for p in $(printf '%s' "$SOJU_PLATFORMS" | tr ',' ' '); do
      case "$p" in
        xbox)
          NEEDS_CLT=1
          if [ ! -x "$BASE/xodus/bin/xodus" ]; then
            PATH="$HOME/.cargo/bin:/opt/homebrew/opt/rustup/bin:$PATH" command -v rustup >/dev/null 2>&1 && \
              command -v protoc >/dev/null 2>&1 || NEEDS_BREW=1
          fi ;;
        epic|gog)
          if [ ! -s "$BASE/$p-support/soju-$p-restore.exe" ] && ! command -v x86_64-w64-mingw32-gcc >/dev/null 2>&1; then
            NEEDS_BREW=1
          fi ;;
      esac
    done
    have_python3() {
      local py
      py=$(command -v python3 2>/dev/null) || return 1
      if [ "$py" = /usr/bin/python3 ] && ! xcode-select -p >/dev/null 2>&1; then return 1; fi
      "$py" -c 'import sys' >/dev/null 2>&1
    }
    if ! have_python3 || { [ "$NEEDS_CLT" = 1 ] && ! xcode-select -p >/dev/null 2>&1; }; then
      [ "${SOJU_NO_CLT_PROMPT:-0}" = 1 ] || xcode-select --install >/dev/null 2>&1 || true
      echo "Install Apple's Command Line Tools first: click Install in the macOS prompt (or run xcode-select --install), then retry."
      exit 1
    fi
    if [ "$NEEDS_BREW" = 1 ] && ! command -v brew >/dev/null 2>&1; then
      echo "Install Homebrew from https://brew.sh, then retry."; exit 1
    fi
    # Shortcuts point at a stable managed copy even if the downloaded app moves.
    MANAGED="$BASE/desktop-scripts"
    mkdir -p "$MANAGED"
    ditto "$ROOT" "$MANAGED"
    exec bash "$MANAGED/install.sh" ;;
  sync-scripts)
    # The Dock shortcuts run $BASE/desktop-scripts, copied once at install and
    # never touched by the app's self-update. Swap in this app's scripts when
    # they are newer, so a shortcut runs the same release as the app.
    MANAGED="$BASE/desktop-scripts"
    [ -f "$MANAGED/VERSION" ] || exit 0
    [ "$(cd "$MANAGED" && pwd -P)" != "$(cd "$ROOT" && pwd -P)" ] || exit 0
    NEW=$(tr -d '[:space:]' <"$ROOT/VERSION"); OLD=$(tr -d '[:space:]' <"$MANAGED/VERSION")
    [ "$NEW" != "$OLD" ] || exit 0
    [ "$(printf '%s\n%s\n' "$OLD" "$NEW" | sort -V | tail -1)" = "$NEW" ] || exit 0
    rm -rf "$MANAGED.new" "$MANAGED.old"
    ditto "$ROOT" "$MANAGED.new"
    mv "$MANAGED" "$MANAGED.old" && mv "$MANAGED.new" "$MANAGED" && rm -rf "$MANAGED.old"
    echo "Shortcut scripts $OLD -> $NEW" ;;
  gptk)
    [ -x "$BASE/cx26-engine/bin/wine" ] || {
      echo "Install Battle.net, Epic, GOG, EA, Rockstar or Ubisoft first to prepare its engine, then add GPTK."; exit 1;
    }
    # With a folder the user picked, install from it; without one, download the payload.
    if [ -n "${1:-}" ]; then exec bash "$ROOT/scripts/get-gptk.sh" "$1"; fi
    exec python3 "$ROOT/scripts/fetch-gptk.py" ;;
  update)
    echo "Soju $(cat "$ROOT/VERSION"): component update"
    echo "App updates: https://github.com/BCD1210/soju/releases"
    result=0
    if [ -x "$BASE/cx26-engine/bin/wine" ]; then
      SOJU_UPDATE_ENGINE=1 bash "$ROOT/scripts/update.sh" --scripts-updated || result=1
    fi
    if [ -f "$BASE/steam-bottle/drive_c/Program Files (x86)/Steam/steam.exe" ]; then
      bash "$ROOT/scripts/setup-steam-games.sh" || result=1
    fi
    # A changed backend recipe rebuilds Xodus; an unchanged one is only checked.
    if [ -d "$BASE/xodus" ] && [ -z "${SOJU_XODUS_BIN:-}" ]; then
      python3 "$ROOT/scripts/fetch-xodus-backend.py" || result=1
    fi
    echo "Component update finished."
    exit "$result" ;;
  *) echo "Unknown desktop action: $ACTION"; exit 64 ;;
esac
