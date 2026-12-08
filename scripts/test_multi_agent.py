#!/usr/bin/env python3
"""Unit tests for multi-agent/generate.py, comms server, and multi-agent score.py compatibility."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import tomllib
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
MULTI_AGENT_DIR = REPO_ROOT / "multi-agent"

sys.path.insert(0, str(REPO_ROOT / "scripts"))
import score  # noqa: E402


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


generate = _load_module("multi_agent_generate", MULTI_AGENT_DIR / "generate.py")
comms_server = _load_module("multi_agent_comms_server", MULTI_AGENT_DIR / "comms" / "server.py")


class MultiAgentGenerateTests(unittest.TestCase):
    def test_generate_all_41_tasks(self) -> None:
        slugs = generate.load_all_slugs()
        self.assertEqual(len(slugs), 41)

        with tempfile.TemporaryDirectory(prefix="fb-ma-all-") as tmp:
            out_root = Path(tmp)
            rc = generate.main(["--all", "--seats", "4", "--output", str(out_root)])
            self.assertEqual(rc, 0)

            generated = sorted(p.name for p in out_root.iterdir() if p.is_dir())
            self.assertEqual(generated, sorted(slugs))

            for slug in slugs:
                task_dir = out_root / slug
                src_dir = REPO_ROOT / "tasks" / slug
                src_toml = tomllib.loads((src_dir / "task.toml").read_text(encoding="utf-8"))
                dst_toml = tomllib.loads((task_dir / "task.toml").read_text(encoding="utf-8"))

                self.assertEqual(dst_toml["schema_version"], "1.4")
                self.assertNotIn("version", dst_toml)
                self.assertEqual(dst_toml["task"]["name"], src_toml["task"]["name"])
                self.assertEqual(dst_toml["verifier"], src_toml["verifier"])
                self.assertEqual(dst_toml["agent"]["timeout_sec"], src_toml["agent"]["timeout_sec"])
                self.assertNotIn("user", dst_toml["agent"])
                self.assertEqual(dst_toml["environment"]["cpus"], 16)
                self.assertEqual(dst_toml["environment"]["memory_mb"], 32768)
                self.assertEqual(dst_toml["environment"]["storage_mb"], 65536)
                self.assertEqual(dst_toml["environment"]["network_mode"], "public")
                self.assertEqual(list(dst_toml["agents"].keys()), ["seat-1", "seat-2", "seat-3", "seat-4"])
                self.assertIn("multi-agent", dst_toml["task"]["keywords"])
                self.assertNotIn("single-player", dst_toml["task"]["keywords"])
                self.assertEqual(
                    dst_toml["artifacts"],
                    [{"source": "/shared/chat.jsonl", "destination": "comms/chat.jsonl", "service": "comms"}],
                )

                self.assertFalse((task_dir / "instruction.md").exists())
                for seat_idx in range(1, 5):
                    seat_md = (task_dir / "instructions" / f"seat-{seat_idx}.md").read_text(encoding="utf-8")
                    self.assertIn(f"You are `seat-{seat_idx}` on a 4-agent cooperative team", seat_md)
                    self.assertIn("http://comms:8080/messages", seat_md)
                    self.assertNotIn(generate.SOLO_STOP_SENTENCE, seat_md)

                compose = (task_dir / "environment" / "docker-compose.yaml").read_text(encoding="utf-8")
                self.assertIn('pid: "service:main"', compose)
                self.assertIn("seat-4:", compose)
                self.assertNotIn("cache_from", compose)

                clock_py = (task_dir / "environment" / "clock.py").read_text(encoding="utf-8")
                self.assertIn(generate.NEW_MKDTEMP, clock_py)
                self.assertNotIn(generate.OLD_MKDTEMP, clock_py)

                start_sh = task_dir / "environment" / "start.sh"
                self.assertIn("chmod 1777 /tmp/.X11-unix\n", start_sh.read_text(encoding="utf-8"))
                sh_check = subprocess.run(["sh", "-n", str(start_sh)], capture_output=True, text=True)
                self.assertEqual(sh_check.returncode, 0, sh_check.stderr)

                handoff_py = (task_dir / "tests" / "dst" / "handoff.py").read_text(encoding="utf-8")
                self.assertIn(generate.NEW_QUIESCE, handoff_py)
                self.assertNotIn('pkill", "-KILL", "-u", "agent"', handoff_py)

                self.assertTrue((task_dir / "environment" / "comms" / "Dockerfile").is_file())
                self.assertTrue((task_dir / "environment" / "comms" / "server.py").is_file())
                self.assertTrue((task_dir / "environment" / "seat" / "Dockerfile").is_file())
                self.assertTrue(os.access(task_dir / "environment" / "seat" / "scrot", os.X_OK))

    def test_seat_count_force_and_validation(self) -> None:
        with tempfile.TemporaryDirectory(prefix="fb-ma-opts-") as tmp:
            out_root = Path(tmp)
            out = generate.generate_task(
                "tasks/build-compact-13-lane-balancer",
                output_root=out_root,
                seats=2,
                cpus=8,
                memory_mb=16384,
                storage_mb=40960,
            )
            self.assertEqual(out.name, "build-compact-13-lane-balancer")
            cfg = tomllib.loads((out / "task.toml").read_text(encoding="utf-8"))
            self.assertEqual(list(cfg["agents"].keys()), ["seat-1", "seat-2"])
            self.assertEqual(cfg["environment"]["cpus"], 8)
            self.assertEqual(cfg["environment"]["memory_mb"], 16384)
            self.assertEqual(cfg["environment"]["storage_mb"], 40960)
            self.assertEqual(sorted(p.name for p in (out / "instructions").iterdir()), ["seat-1.md", "seat-2.md"])

            with self.assertRaises(FileExistsError):
                generate.generate_task("build-compact-13-lane-balancer", output_root=out_root, seats=3)

            generate.generate_task("build-compact-13-lane-balancer", output_root=out_root, seats=3, force=True)
            cfg3 = tomllib.loads((out / "task.toml").read_text(encoding="utf-8"))
            self.assertEqual(list(cfg3["agents"].keys()), ["seat-1", "seat-2", "seat-3"])

            with self.assertRaises(ValueError):
                generate.generate_task("build-compact-13-lane-balancer", output_root=out_root, seats=1, force=True)

            with self.assertRaises(FileNotFoundError):
                generate.generate_task("does-not-exist", output_root=out_root, seats=2)

    def test_score_py_handles_multi_agent_result_json(self) -> None:
        tasks, identities, dir_identities = score.load_manifest_identities(REPO_ROOT / "manifest.json")
        with tempfile.TemporaryDirectory(prefix="fb-ma-score-") as tmp:
            job_dir = Path(tmp) / "team-job"
            t1 = job_dir / "build-compact-13-lane-balancer__abc123"
            t1.mkdir(parents=True)
            (t1 / "result.json").write_text(
                json.dumps(
                    {
                        "task_name": "olamlabs/build-compact-13-lane-balancer",
                        "config": {
                            "task": {"path": "multi-agent/tasks/build-compact-13-lane-balancer"},
                            "participants": [
                                {"seat": "seat-1", "name": "codex", "model_name": "openai/gpt-6.2-sol"},
                                {"seat": "seat-2", "name": "claude-code", "model_name": "anthropic/claude-opus-5-5"},
                            ],
                        },
                        "agent_result": {"cost_usd": 4.25},
                        "seat_results": [
                            {"seat": "seat-1", "under_test": True, "agent_result": {"cost_usd": 1.75}},
                            {"seat": "seat-2", "under_test": True, "agent_result": {"cost_usd": 2.50}},
                        ],
                        "verifier_result": {"rewards": {"reward": 1}},
                    }
                ),
                encoding="utf-8",
            )
            records = score.discover_trials(
                [job_dir], tasks, identities=identities, dir_identities=dir_identities
            )
            self.assertEqual(len(records), 1)
            self.assertEqual(records[0].task, "build-compact-13-lane-balancer")
            self.assertEqual(records[0].reward, 1)
            self.assertAlmostEqual(records[0].cost_usd or 0.0, 4.25)

    def test_comms_server_round_trip(self) -> None:
        with tempfile.TemporaryDirectory(prefix="fb-ma-comms-") as tmp:
            orig_dir = comms_server.SHARED_DIR
            orig_log = comms_server.CHAT_LOG
            orig_msgs = comms_server.MESSAGES
            comms_server.SHARED_DIR = tmp
            comms_server.CHAT_LOG = os.path.join(tmp, "chat.jsonl")
            comms_server.MESSAGES = []
            comms_server.init_storage()

            httpd = ThreadingHTTPServer(("127.0.0.1", 0), comms_server.Handler)
            port = httpd.server_address[1]
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/health") as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertEqual(json.loads(resp.read()), {"ok": True})

                for sender, text in (("seat-1", "taking north belt"), ("seat-2", "simulating splitter layout")):
                    req = urllib.request.Request(
                        f"http://127.0.0.1:{port}/messages",
                        data=json.dumps({"from": sender, "text": text}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req) as resp:
                        self.assertEqual(resp.status, 201)

                with urllib.request.urlopen(f"http://127.0.0.1:{port}/messages?since=1") as resp:
                    payload = json.loads(resp.read())
                self.assertEqual(len(payload["messages"]), 1)
                self.assertEqual(payload["messages"][0]["from"], "seat-2")

                lines = Path(comms_server.CHAT_LOG).read_text(encoding="utf-8").splitlines()
                self.assertEqual(len(lines), 2)
            finally:
                httpd.shutdown()
                httpd.server_close()
                thread.join(timeout=5)
                comms_server.SHARED_DIR = orig_dir
                comms_server.CHAT_LOG = orig_log
                comms_server.MESSAGES = orig_msgs


if __name__ == "__main__":
    unittest.main()
