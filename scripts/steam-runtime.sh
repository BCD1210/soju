#!/usr/bin/env bash
# Prefer the prepared renderer, then private upstream Wine, then a legacy install.
SOJU_STEAM_BASE="${SOJU_BASE:-$HOME/.battlenet-macos}"
STEAM_WINE_ROOT="${SOJU_STEAM_WINE:-/Applications/Wine Stable.app/Contents/Resources/wine}"
if [ -z "${SOJU_STEAM_WINE:-}" ]; then
  if [ -f "$SOJU_STEAM_BASE/steam-runtime/.soju-runtime" ] && [ -x "$SOJU_STEAM_BASE/steam-runtime/bin/wine" ]; then
    STEAM_WINE_ROOT="$SOJU_STEAM_BASE/steam-runtime"
  elif [ -f "$SOJU_STEAM_BASE/steam-wine/.soju-wine" ] && [ -x "$SOJU_STEAM_BASE/steam-wine/bin/wine" ]; then
    STEAM_WINE_ROOT="$SOJU_STEAM_BASE/steam-wine"
  fi
fi
STEAM_SUPPORT="$SOJU_STEAM_BASE/steam-support"
if [ -d "$STEAM_SUPPORT/prebuilt" ]; then STEAM_SUPPORT="$STEAM_SUPPORT/prebuilt"; fi
STEAM_WRAPPER="$STEAM_SUPPORT/steamwebhelper-wrapper.exe"
STEAM_REPAIR="$(dirname "${BASH_SOURCE[0]}")/steam-webhelper.py"
if [ -z "${SOJU_SYS_PYTHON:-}" ]; then
  SOJU_SYS_PYTHON=python3
  for _soju_py in /opt/homebrew/bin/python3 /usr/local/bin/python3 \
    /Library/Frameworks/Python.framework/Versions/Current/bin/python3; do
    if [ -x "$_soju_py" ]; then SOJU_SYS_PYTHON="$_soju_py"; break; fi
  done
  if [ "$SOJU_SYS_PYTHON" = python3 ] && [ -x /usr/bin/python3 ] && xcode-select -p >/dev/null 2>&1; then
    SOJU_SYS_PYTHON=/usr/bin/python3
  fi
  unset _soju_py
fi

# Updates can replace the display wrapper while the client stays open. The
# normal case just compares the small wrappers and leaves the bottle alone.
soju_steam_webhelper() {
  local steam="$WINEPREFIX/drive_c/Program Files (x86)/Steam"
  local dir
  for dir in "$steam/bin/cef"/cef.win*; do
    [ -f "$dir/steamwebhelper.exe" ] || [ -f "$dir/steamwebhelper_real.exe" ] || continue
    [ -s "$STEAM_WRAPPER" ] || { echo "Steam display support missing. Run soju steam-install." >&2; return 1; }
    if [ ! -s "$dir/steamwebhelper_real.exe" ] || ! cmp -s "$STEAM_WRAPPER" "$dir/steamwebhelper.exe"; then
      "$SOJU_SYS_PYTHON" "$STEAM_REPAIR" "$steam" "$STEAM_WRAPPER" "$@"
      return $?
    fi
  done
}

# Only desktop Steam launches open fd 9. The helper can exit before setup does.
soju_steam_progress() {
  [ -n "${SOJU_STEAM_PROGRESS:-}" ] || return 0
  (printf '%s\n' "$1" >&9) 2>/dev/null || true
}

# Installation paths call this even when the Steam client already exists.
# Selection alone remains read-only for play/doctor/uninstall.
soju_steam_runtime_ready() {
  [ -x "$STEAM_WINE_ROOT/bin/wine" ] && [ -x "$STEAM_WINE_ROOT/bin/wineserver" ] &&
    [ "$("$STEAM_WINE_ROOT/bin/wine" --version 2>/dev/null || true)" = wine-11.0 ]
}
soju_ensure_steam_runtime() {
  local repo_root="$1"
  soju_steam_runtime_ready && return 0
  if [ -n "${SOJU_STEAM_WINE:-}" ]; then
    echo "SOJU_STEAM_WINE must point to a working Wine 11.0 runtime." >&2
    return 1
  fi
  python3 "$repo_root/scripts/steam-session.py" idle "$STEAM_WINE_ROOT" || return 1
  python3 "$repo_root/scripts/fetch-steam-wine.py" || return 1
  # Do not select an incompatible prepared renderer again after downloading.
  STEAM_WINE_ROOT="$SOJU_STEAM_BASE/steam-wine"
  soju_steam_runtime_ready || { echo "Steam Wine runtime validation failed." >&2; return 1; }
}

# Wine names the socket directory after the resolved prefix's device and inode.
prefix_server_dir() {
  /usr/bin/stat -L -f "/tmp/.wine-$(id -u)/server-%Xd-%Xi" "$WINEPREFIX" 2>/dev/null
}

soju_steam_prefix_idle() {
  local srv
  srv="$(prefix_server_dir)" || return 1
  [ -n "$srv" ] && [ ! -S "$srv/socket" ]
}

# A running wineserver owns the registry and may not have flushed it to disk.
# When idle, avoid starting Wine just to reapply settings already in user.reg.
soju_steam_registry_matches() {
  soju_steam_prefix_idle || return 1
  "$SOJU_SYS_PYTHON" "$(dirname "${BASH_SOURCE[0]}")/steam-registry.py" "$WINEPREFIX/user.reg" "$@"
}
