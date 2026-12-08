set -eu
world=/var/game/world
server="/opt/factorio/server/bin/x64/factorio --config /var/game/server-config.ini --mod-directory /var/game/server/mods"
save=/var/game/server/saves/task.zip
mkdir -p /var/game/server/saves /var/game/server/scenarios
if [ -d "$world/mods" ]; then
  cp -r "$world/mods/." /var/game/mods/
  cp -r "$world/mods/." /var/game/server/mods/
fi
if [ -d "$world/save" ]; then
  cd "$world" && python3 -m zipfile -c "$save" save
elif [ -d "$world/scenario" ]; then
  cp -r "$world/scenario" /var/game/server/scenarios/task
  if [ -d /var/game/server/scenarios/task/blueprint ]; then
    cd /var/game/server/scenarios/task && python3 -m zipfile -c blueprint.zip blueprint && rm -r blueprint && cd -
  fi
  $server --scenario2map task
else
  set -- --create "$save" --map-gen-seed "$(cat "$world/seed")"
  [ -f "$world/map-gen-settings.json" ] && set -- "$@" --map-gen-settings "$world/map-gen-settings.json"
  [ -f "$world/map-settings.json" ] && set -- "$@" --map-settings "$world/map-settings.json"
  $server "$@"
fi
test -f "$save"
