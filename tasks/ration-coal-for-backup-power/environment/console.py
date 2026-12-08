import json
import os
import sys
import time
import uuid

OUTPUT = "/var/game/server/script-output"
TERMINATOR = "\n<<END>>"


def run(code, *, pipe="/var/game/console", output=OUTPUT):
    name = f"console-{uuid.uuid4().hex}"
    chunk = json.dumps(code, ensure_ascii=False)
    command = (
        f"/silent-command local ok, result = pcall(assert(load({chunk}))) "
        f"helpers.write_file({json.dumps(name)}, (ok and '' or 'error: ') .. tostring(result) .. '\\n<<END>>')\n"
    )
    with open(pipe, "w") as console:
        console.write(command)
    path = os.path.join(output, name)
    while True:
        if os.path.exists(path):
            with open(path) as result:
                text = result.read()
            if text.endswith(TERMINATOR):
                text = text[:-len(TERMINATOR)]
                break
        time.sleep(0.002)
    os.remove(path)
    if text.startswith("error: "):
        raise SystemExit(text)
    return text


if __name__ == "__main__":
    code = open(sys.argv[2]).read() if sys.argv[1] == "--file" else sys.argv[1]
    print(run(code))
