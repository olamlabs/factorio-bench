import json
import os
import sys
import time
import uuid

OUTPUT = "/var/game/server/script-output"


def run(code, pipe="/var/game/console", output=OUTPUT, alive=None):
    name = f"console-{uuid.uuid4().hex}"
    end = f"\n{name}"
    chunk = json.dumps(code, ensure_ascii=False)
    command = (
        f"/silent-command local ok, result = pcall(assert(load({chunk}))) "
        f"helpers.write_file({json.dumps(name)}, (ok and '' or 'error: ') .. tostring(result) .. {json.dumps(end)})\n"
    )
    with open(pipe, "w") as console:
        console.write(command)
    path = os.path.join(output, name)
    while True:
        if alive is not None and not alive():
            raise RuntimeError("Factorio exited before answering the console command")
        if os.path.exists(path):
            with open(path, "rb") as result:
                data = result.read().decode()
            if data.endswith(end):
                break
        time.sleep(0.002)
    os.remove(path)
    text = data[: -len(end)]
    if text.startswith("error: "):
        raise SystemExit(text)
    return text


if __name__ == "__main__":
    code = open(sys.argv[2]).read() if sys.argv[1] == "--file" else sys.argv[1]
    print(run(code))
