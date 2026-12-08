set -eu
world=/var/game/world
server="/opt/factorio/server/bin/x64/factorio --config /var/game/server-config.ini --mod-directory /var/game/server/mods"
save=/var/game/server/saves/task.zip
mkdir -p /var/game/server/saves /var/game/server/scenarios
if [ -d "$world/mods" ]; then
  cp -r "$world/mods/." /var/game/mods/
  cp -r "$world/mods/." /var/game/server/mods/
fi
cd "$world"
python3 -m zipfile -c /var/game/server/saves/base.zip save
python3 /opt/task/compile-save.py $server
test -f "$save"
