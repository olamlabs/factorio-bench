import datetime
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

SHARED_DIR = "/shared"
CHAT_LOG = os.path.join(SHARED_DIR, "chat.jsonl")
LOCK = threading.Lock()
MESSAGES = []


def init_storage():
    os.makedirs(SHARED_DIR, exist_ok=True)
    os.chmod(SHARED_DIR, 0o1777)
    if not os.path.exists(CHAT_LOG):
        with open(CHAT_LOG, "a", encoding="utf-8"):
            pass
    os.chmod(CHAT_LOG, 0o644)
    with open(CHAT_LOG, "r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                MESSAGES.append(json.loads(line))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def send_json(self, code, payload):
        body = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            return self.send_json(200, {"ok": True})
        if parsed.path != "/messages":
            return self.send_json(404, {"error": "not found"})
        params = parse_qs(parsed.query)
        try:
            since = int(params.get("since", ["0"])[0])
            limit_raw = params.get("limit", [None])[0]
            limit = int(limit_raw) if limit_raw is not None else None
        except ValueError as exc:
            return self.send_json(400, {"error": f"invalid query param: {exc}"})
        with LOCK:
            items = [m for m in MESSAGES if m["id"] > since]
            if limit is not None:
                items = items[-limit:] if limit > 0 else []
        return self.send_json(200, {"messages": items})

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path != "/messages":
            return self.send_json(404, {"error": "not found"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception as exc:
            return self.send_json(400, {"error": f"invalid json: {exc}"})
        sender = str(data.get("from", "")).strip()
        text = str(data.get("text", "")).strip()
        if not sender or not text:
            return self.send_json(400, {"error": "fields 'from' and 'text' are required"})
        with LOCK:
            msg = {
                "id": len(MESSAGES) + 1,
                "ts": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "from": sender,
                "text": text,
            }
            with open(CHAT_LOG, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(msg, ensure_ascii=False) + "\n")
                handle.flush()
            MESSAGES.append(msg)
        return self.send_json(201, msg)


if __name__ == "__main__":
    init_storage()
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
