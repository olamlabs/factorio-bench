import json
import os
import sys
import time
import uuid

OUTPUT = "/var/game/server/script-output"


def run(code, fifo="/var/game/console", output=OUTPUT, check_running=lambda: None):
    name = f"console-{uuid.uuid4().hex}"
    end = f"\n{name}"
    chunk = json.dumps(code, ensure_ascii=False)
    command = (
        f"/silent-command local ok, result = pcall(function() return assert(load({chunk}))() end) "
        f"helpers.write_file({json.dumps(name)}, (ok and '' or 'error: ') .. tostring(result) .. {json.dumps(end)})\n"
    )
    fd = os.open(fifo, os.O_WRONLY | os.O_NONBLOCK)
    os.set_blocking(fd, True)
    with os.fdopen(fd, "w", encoding="utf-8") as console:
        console.write(command)
    path = os.path.join(output, name)
    while True:
        if os.path.exists(path):
            with open(path, "rb") as result:
                data = result.read().decode()
            if data.endswith(end):
                break
        check_running()
        time.sleep(0.002)
    os.remove(path)
    text = data[: -len(end)]
    if text.startswith("error: "):
        raise SystemExit(text)
    return text


if __name__ == "__main__":
    code = open(sys.argv[2]).read() if sys.argv[1] == "--file" else sys.argv[1]
    print(run(code))
