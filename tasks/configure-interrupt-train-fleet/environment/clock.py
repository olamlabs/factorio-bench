import array
import json
import os
import pwd
import queue
import select
import signal
import socket
import stat
import struct
import tempfile
import threading
import time
import uuid

from console import run

TAIL_SECONDS = 0.1
POLL_SECONDS = 0.02
DISPLAY_SOCKET = "/tmp/.X11-unix/X99"
started = queue.Queue()
stopping = threading.Event()


def session_leader_start(sid):
    try:
        with open(f"/proc/{sid}/stat") as process:
            fields = process.read().rsplit(")", 1)[1].split()
    except (FileNotFoundError, ProcessLookupError):
        return None
    if fields[0] not in ("Z", "X") and int(fields[3]) == sid:
        return fields[19]
    return None


def describe(pid):
    try:
        sid = os.getsid(pid)
    except OSError:
        return None, None
    try:
        command = open(f"/proc/{pid}/cmdline", "rb").read().replace(b"\0", b" ").decode(errors="replace").strip()
    except OSError:
        command = None
    return sid, command


def forward(source, target):
    try:
        while True:
            data, ancillary, flags, _ = source.recvmsg(65536, socket.CMSG_SPACE(64), socket.MSG_CMSG_CLOEXEC)
            descriptors = []
            for level, kind, value in ancillary:
                if level == socket.SOL_SOCKET and kind == socket.SCM_RIGHTS:
                    descriptors.extend(array.array("i", value))
            try:
                if flags & socket.MSG_CTRUNC:
                    raise RuntimeError("X11 file-descriptor message was truncated")
                if not data:
                    break
                sent = target.sendmsg([data], ancillary)
                target.sendall(data[sent:])
            finally:
                for descriptor in descriptors:
                    os.close(descriptor)
    except (BrokenPipeError, ConnectionResetError):
        pass
    finally:
        try:
            target.shutdown(socket.SHUT_WR)
        except OSError:
            pass


def relay(client, backend, ready):
    with client, socket.socket(socket.AF_UNIX) as server:
        if ready:
            ready.wait()
        server.connect(backend)
        requests = threading.Thread(target=forward, args=(client, server), daemon=True)
        requests.start()
        forward(server, client)
        requests.join()


def watch_clients(listeners, backend):
    agent_uid = pwd.getpwnam("agent").pw_uid
    while not stopping.is_set():
        try:
            readable, _, _ = select.select(listeners, [], [], POLL_SECONDS)
            for listener in readable:
                client, _ = listener.accept()
                pid, uid, _ = struct.unpack("3i", client.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                ready = None
                if uid == agent_uid:
                    sid, command = describe(pid)
                    leader_start = session_leader_start(sid) if sid is not None else None
                    ready = threading.Event()
                    started.put((pid, sid, leader_start, command, ready))
                threading.Thread(target=relay, args=(client, backend, ready), daemon=True).start()
        except OSError:
            if not stopping.is_set():
                raise


def set_running(running):
    event = "run" if running else "pause"
    marker = uuid.uuid4().hex
    acknowledged = int(run(
        f"game.tick_paused = {'false' if running else 'true'} "
        f"helpers.write_file('clock.log', '{{\"time\": {time.time():.3f}, \"event\": \"{event}\", \"tick\": ' .. game.tick .. '}}\\n', true) "
        f"helpers.write_file('clock-ready', '{marker}') return #game.connected_players"
    )) > 0
    client_marker = "/var/game/script-output/clock-ready"
    while acknowledged:
        if os.path.exists(client_marker):
            with open(client_marker) as response:
                if response.read() == marker:
                    break
        time.sleep(POLL_SECONDS)
        acknowledged = int(run("return #game.connected_players")) > 0
    for path in (client_marker, "/var/game/server/script-output/clock-ready"):
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
    return acknowledged


def main():
    directory = tempfile.mkdtemp(prefix="task-x11-", dir="/tmp")
    backend = os.path.join(directory, "server")
    mode = stat.S_IMODE(os.stat(DISPLAY_SOCKET).st_mode)
    listeners = []
    clients = open("/var/game/clients.log", "a", buffering=1)
    try:
        os.rename(DISPLAY_SOCKET, backend)
        os.chmod(backend, 0o700)
        for address in (DISPLAY_SOCKET, "\0" + DISPLAY_SOCKET):
            listener = socket.socket(socket.AF_UNIX)
            listener.bind(address)
            listener.listen()
            listeners.append(listener)
        os.chmod(DISPLAY_SOCKET, 0o777)
        acknowledged = set_running(False)
        threading.Thread(target=watch_clients, args=(listeners, backend), daemon=True).start()
        sessions = {}
        tail_until = 0.0
        running = False
        while True:
            ready = None
            try:
                pid, sid, leader_start, command, ready = started.get(timeout=POLL_SECONDS)
            except queue.Empty:
                pass
            else:
                clients.write(json.dumps({"time": round(time.time(), 3), "pid": pid, "session": sid, "command": command}) + "\n")
                if leader_start is not None:
                    sessions[sid] = leader_start
                tail_until = time.time() + TAIL_SECONDS
            for sid in [sid for sid, start in sessions.items() if session_leader_start(sid) != start]:
                del sessions[sid]
                tail_until = time.time() + TAIL_SECONDS
            wanted = bool(sessions) or time.time() < tail_until
            if wanted != running or (ready and not acknowledged):
                acknowledged = set_running(wanted)
                running = wanted
            if ready:
                ready.set()
    finally:
        stopping.set()
        clients.close()
        for listener in listeners:
            listener.close()
        if os.path.exists(backend):
            os.chmod(backend, mode)
            os.replace(backend, DISPLAY_SOCKET)
        os.rmdir(directory)


def stop(signum, frame):
    raise SystemExit


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop)
    main()
