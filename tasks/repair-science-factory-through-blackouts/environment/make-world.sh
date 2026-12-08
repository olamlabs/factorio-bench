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
  $server --create "$save" --map-gen-seed "$(cat "$world/seed")" --map-gen-settings "$world/map-gen-settings.json"
  $server --map2scenario task
  rm "$save" /var/game/server/scenarios/task/script.dat
  cp -r "$world/scenario/." /var/game/server/scenarios/task/
  $server --scenario2map task
else
  set -- --create "$save" --map-gen-seed "$(cat "$world/seed")"
  [ -f "$world/map-gen-settings.json" ] && set -- "$@" --map-gen-settings "$world/map-gen-settings.json"
  [ -f "$world/map-settings.json" ] && set -- "$@" --map-settings "$world/map-settings.json"
  $server "$@"
fi
test -f "$save"
python3 - "$save" <<'PYZIP'
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

save = Path(sys.argv[1])
canonical = save.with_suffix(".canonical.zip")
with ZipFile(save) as source, ZipFile(canonical, "w") as target:
    for member in sorted(source.infolist(), key=lambda entry: entry.filename):
        entry = ZipInfo(member.filename, (1980, 1, 1, 0, 0, 0))
        entry.create_system = 3
        entry.external_attr = 0o100644 << 16
        target.writestr(entry, source.read(member), compress_type=ZIP_DEFLATED, compresslevel=9)
canonical.replace(save)
PYZIP
