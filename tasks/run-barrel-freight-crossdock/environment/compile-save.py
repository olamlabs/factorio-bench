import json
import subprocess
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


def archive(path):
    with ZipFile(path) as source:
        prefix = source.namelist()[0].split("/")[0]
        members = {
            f"save/{name.removeprefix(prefix + '/')}": source.read(name)
            for name in source.namelist()
            if not name.endswith("/")
        }
    with ZipFile(path.with_name("task.zip"), "w", ZIP_DEFLATED, compresslevel=6) as dest:
        for name, data in sorted(members.items()):
            dest.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED)


def main(server):
    root = Path("/var/game")
    saves = root / "server/saves"
    settings = root / "server/build-settings.json"
    config = json.loads((root / "server-settings.json").read_text())
    config["auto_pause"] = True
    settings.write_text(json.dumps(config))
    district = (root / "world/district.lua").read_text()
    build = (
        "/silent-command local ok, result = pcall(assert(load("
        + json.dumps(district)
        + ", '@district.lua'))) log(ok and 'DISTRICT_BUILT' or ('DISTRICT_ERROR: '..tostring(result)))"
        + " if ok then game.server_save('crossdock') end\n"
    )
    with subprocess.Popen(
        [*server, "--start-server", str(saves / "base.zip"), "--server-settings",
         str(settings), "--bind", "127.0.0.1:34198"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, bufsize=1,
    ) as process:
        try:
            for line in process.stdout:
                if " end:1: DISTRICT_" in line:
                    line = line.split(" end:1: ", 1)[1]
                print(line, end="", flush=True)
                if "to(InGame)" in line:
                    process.stdin.write("/silent-command game.tick_paused = true\n" * 2 + build)
                    process.stdin.flush()
                if line.startswith("DISTRICT_ERROR:"):
                    raise RuntimeError(line.strip())
                if "Saving finished" in line:
                    archive(saves / "crossdock.zip")
                    break
            else:
                raise RuntimeError("Factorio exited before the district was saved")
        finally:
            if process.poll() is None:
                process.terminate()
    for path in (settings, saves / "base.zip", saves / "crossdock.zip"):
        path.unlink()


if __name__ == "__main__":
    main(sys.argv[1:])
