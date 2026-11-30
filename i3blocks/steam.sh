#!/usr/bin/env bash
# i3blocks steam (interval=persist): nerd font icon while Steam is running.
# Adds the name of the game being played, or "Steam" while the Steam window
# is open; just the icon when Steam only sits in the tray. Prints an empty
# line when Steam isn't running so the block is hidden. Left click focuses
# the Steam window (reopens it from the tray); right click opens a menu to
# fully quit Steam.
#
# Stays running and reprints whenever i3 reports a Steam window (the client
# or a game, "steam_app_<id>") opening or closing. Games whose window has
# another class, and Steam quitting with no window open, are caught by a
# 10s re-check.

icon=$'\xf3\xb0\x93\x93' # nf-md-steam (U+F04D3)
steamdir=~/.local/share/Steam

running() {
  pgrep -x steam >/dev/null
}

# Is the Steam client's own window (main window, friends list, ...) open?
window_open() {
  i3-msg -t get_tree 2>/dev/null |
    jq -e 'any(.. | objects; (.window_properties?.class // "" | ascii_downcase) == "steam")' >/dev/null
}

# Name of the game Steam is running, from its AppId: Steam starts every game
# under "reaper SteamLaunch AppId=<id>", and the name is in that game's
# appmanifest in whichever library folder holds it.
game() {
  local id lib manifest
  id=$(pgrep -a reaper | sed -nE 's/.*SteamLaunch AppId=([0-9]+).*/\1/p' | head -n1)
  [ -n "$id" ] || return 0
  for lib in "$steamdir" $(sed -nE 's/^\s*"path"\s*"(.*)"/\1/p' "$steamdir/steamapps/libraryfolders.vdf" 2>/dev/null); do
    manifest="$lib/steamapps/appmanifest_$id.acf"
    if [ -f "$manifest" ]; then
      sed -nE 's/^\s*"name"\s*"(.*)"/\1/p' "$manifest" | head -n1
      return 0
    fi
  done
}

last=unset
update() {
  local t name
  if running; then
    name=$(game)
    if [ -z "$name" ] && window_open; then
      name=Steam
    fi
    t="$icon"
    [ -n "$name" ] && t="$icon $name"
  else
    t= # empty line hides the block
  fi
  if [ "$t" != "$last" ]; then
    echo "$t"
    last=$t
  fi
}

click() {
  [ "$1" = 1 ] || return
  running || return
  if window_open; then
    i3-msg '[class="(?i)^steam$"] focus' >/dev/null 2>&1
  else
    steam >/dev/null 2>&1 & # in the tray: launching again reopens the window
  fi
}

# Exact process names, so nothing that merely mentions Steam gets killed
procs='(steam|steamwebhelper)'

# Right click. Asks first, then asks Steam to shut down (it saves its state
# and stops games cleanly), and kills what is left after 10s. Prints "evt" so
# the block hides right away.
quit_menu() {
  local choice i
  running || return
  choice=$(printf 'Quit Steam\n' | rofi -dmenu -i -no-custom -p Steam) || return
  [ "$choice" = "Quit Steam" ] || return
  steam -shutdown >/dev/null 2>&1 &
  for ((i = 0; i < 100; i++)); do
    pgrep -x "$procs" >/dev/null || break
    sleep 0.1
  done
  pkill -KILL -x "$procs"
  echo evt
}

# One stream of "evt" (a Steam window opened or closed) and "click N"
# (i3blocks writes the mouse button to our stdin) lines. The quit menu runs on
# the side so the block keeps updating while it is open.
exec 3<&0
events() {
  while read -r b <&3; do
    if [ "$b" = 3 ]; then
      quit_menu </dev/null &
    else
      echo "click $b"
    fi
  done &
  local reader=$!
  i3-msg -t subscribe -m '["window"]' 2>/dev/null |
    jq --unbuffered -r 'select((.container.window_properties.class // "" | ascii_downcase | startswith("steam"))
      and (.change == "new" or .change == "close")) | "evt"'
  kill "$reader" 2>/dev/null # subscription ended: end the stream so the caller reattaches
}

while :; do
  update
  while :; do
    if read -r -t 10 kind arg; then
      [ "$kind" = click ] && click "$arg"
      [ "$kind" = evt ] && sleep 0.1 # let i3's tree catch up with the event
    elif [ $? -le 128 ]; then
      break # event stream ended (i3 restarting): reattach
    fi
    update
  done < <(events)
  sleep 2
done
