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
  cd "$world"
  python3 - "$save" <<'PY'
import pathlib
import sys
import zipfile

with zipfile.ZipFile(sys.argv[1], "w") as archive:
    for path in sorted(pathlib.Path("save").rglob("*")):
        if path.is_file():
            entry = zipfile.ZipInfo(path.as_posix())
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
PY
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
