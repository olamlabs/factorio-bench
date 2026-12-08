import json
import os
import sys
import time
import uuid

def run(code, directory="/var/game"):
    name = f"console-{uuid.uuid4().hex}"
    chunk = json.dumps(code, ensure_ascii=False)
    command = (
        f"/silent-command local ok, result = pcall(assert(load({chunk}))) "
        f"helpers.write_file({json.dumps(name)}, (ok and '' or 'error: ') .. tostring(result) .. '\\n<<END>>')\n"
    )
    with open(os.path.join(directory, "console"), "w") as console:
        console.write(command)
    path = os.path.join(directory, "server", "script-output", name)
    while True:
        if os.path.exists(path):
            with open(path) as result:
                text = result.read()
            if text.endswith("\n<<END>>"):
                text = text[:-8]
                break
        time.sleep(0.002)
    os.remove(path)
    if text.startswith("error: "):
        raise SystemExit(text)
    return text


if __name__ == "__main__":
    code = open(sys.argv[2]).read() if sys.argv[1] == "--file" else sys.argv[1]
    print(run(code))
