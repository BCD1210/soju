#!/bin/bash
# Heroes of the Storm and StarCraft II pick fullscreen 1920x1200 when they first detect the graphics
# card, whatever the display is. On a display without that mode (a 3440x1440 monitor) the picture is
# drawn in the nearest mode the display has, and part of it can fall off the screen (#248). The first
# start writes the detected settings to Variables.txt and replaces anything put there before, so the
# size is set on the next start: a Variables.txt that has been through detection (lastDeviceId) and
# still holds the 1920x1200 default gets the main display's size, which the display always has. This
# happens once per game; a size picked later in the game's options is left alone.
#
# usage: blizzard-screen-size.sh   (WINEPREFIX set; SOJU_SCREEN_SIZE=WxH overrides the display size)
set -u
[ -n "${WINEPREFIX:-}" ] || exit 0

screen_size(){
  if [ -n "${SOJU_SCREEN_SIZE:-}" ]; then echo "$SOJU_SCREEN_SIZE"; return; fi
  # The display with the menu bar, in points: what Wine reports as the desktop without retina mode.
  osascript -l JavaScript -e 'ObjC.import("AppKit"); var f=$.NSScreen.screens.objectAtIndex(0).frame; Math.round(f.size.width)+"x"+Math.round(f.size.height)' 2>/dev/null
}

size=""
for game in "Heroes of the Storm" "StarCraft II"; do
  [ -d "$WINEPREFIX/drive_c/Program Files (x86)/$game" ] || continue
  for vars in "$WINEPREFIX"/drive_c/users/*/Documents/"$game"/Variables.txt; do
    [ -f "$vars" ] || continue
    mark="$(dirname "$vars")/.soju-screen-size"
    [ -e "$mark" ] && continue
    settings=$(tr -d '\r' < "$vars")
    printf '%s\n' "$settings" | grep -q '^lastDeviceId=' || continue    # not through detection yet
    width=$(printf '%s\n' "$settings" | sed -n 's/^width=\([0-9]*\)$/\1/p' | tail -1)
    height=$(printf '%s\n' "$settings" | sed -n 's/^height=\([0-9]*\)$/\1/p' | tail -1)
    if [ "${width:-1920}" != 1920 ] || [ "${height:-1200}" != 1200 ]; then
      : > "$mark"; continue                                              # a size of the player's own
    fi
    [ -n "$size" ] || size=$(screen_size)
    case "$size" in [1-9]*x[1-9]*) ;; *) exit 0 ;; esac
    tmp="$vars.soju.$$"
    { printf '%s\n' "$settings" | grep -v -E '^(width|height)=' | grep -v '^$'
      echo "width=${size%x*}"; echo "height=${size#*x}"; } | sed 's/$/\r/' > "$tmp" && mv -f "$tmp" "$vars" && : > "$mark"
    echo "soju: $game will start at ${size} (the display's size)"
  done
done
exit 0
