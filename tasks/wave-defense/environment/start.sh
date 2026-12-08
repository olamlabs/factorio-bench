set -eu
echo 'export DISPLAY=:99' > /etc/profile.d/display.sh
mkfifo -m 0600 /var/game/console && chown game:game /var/game/console
alive() {
  for pid in "$@"; do
    state=$(sed -n 's/^State:[[:space:]]*\(.\).*/\1/p' "/proc/$pid/status" 2>/dev/null || true)
    if [ -z "$state" ] || [ "$state" = Z ]; then
      echo "start.sh: a game process (pid $pid) exited during startup" >&2
      tail -n 40 /var/game/server.log /var/game/xvfb.log /var/game/client.log /var/game/clock.err >&2 2>/dev/null || true
      exit 1
    fi
  done
}
runuser -u game -- sh -c 'exec 0<> /var/game/console; printf "/silent-command game.tick_paused = true\n/silent-command game.tick_paused = true\n" >&0; exec /opt/factorio/server/bin/x64/factorio --config /var/game/server-config.ini --mod-directory /var/game/server/mods --start-server /var/game/server/saves/task.zip --server-settings /var/game/server-settings.json --bind 127.0.0.1:34197 > /var/game/server.log 2>&1' &
server=$!
runuser -u game -- Xvfb :99 -screen 0 1280x720x24 -dpi 96 -s 0 -nolisten tcp -nolisten local -listen unix -ac +extension RECORD > /var/game/xvfb.log 2>&1 &
xvfb=$!
until grep -q 'to(InGame)' /var/game/server.log 2>/dev/null; do alive $server; sleep 0.2; done
python3 /opt/task/console.py 'assert(game.tick_paused, "initial console pause was not applied")'
until [ -S /tmp/.X11-unix/X99 ]; do alive $xvfb; sleep 0.2; done
find /var/game -maxdepth 1 -type f -name 'blueprint-storage*' -delete
runuser -u game -- env DISPLAY=:99 LIBGL_ALWAYS_SOFTWARE=1 SDL_AUDIODRIVER=dummy LANG=C.UTF-8 LC_ALL=C.UTF-8 /opt/factorio/client/bin/x64/factorio --config /var/game/config.ini --mod-directory /var/game/mods --force-graphics-preset very-low --graphics-quality medium --video-memory-usage low --disable-audio --window-size 1280x720 --disable-migration-window --mp-connect 127.0.0.1:34197 > /var/game/client.log 2>&1 &
client=$!
tail -n +1 --pid="$client" -f /var/game/server.log | (
  if grep -Eqm1 '^ *[0-9]+\.[0-9]+ Script .*: Task scenario defeated$'; then
    kill -TERM "$client"
  fi
) &
until [ "$(python3 /opt/task/console.py 'return #game.connected_players')" = 1 ]; do alive $server $xvfb $client; sleep 0.5; done
if [ -f /var/game/world/setup.lua ]; then python3 /opt/task/console.py --file /var/game/world/setup.lua; fi
runuser -u game -- env DISPLAY=:99 python3 /opt/task/display.py 1280 720 /var/game/client.log /var/game/display-proof
python3 /opt/task/clock.py > /var/game/clock.err 2>&1 &
clock=$!
until [ -s /var/game/server/script-output/clock.log ]; do alive $server $xvfb $client $clock; sleep 0.2; done
touch /var/game/ready
exec "$@"
