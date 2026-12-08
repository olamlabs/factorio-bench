import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))

import grade

ITEMS = [("iron-gear-wheel", "copper-cable")] * 6


def handoff(ghosts=None, allowed=("copy", "activate_paste"), reasons=None):
    return {
        "actor_audit": {"valid": not reasons, "reasons": reasons or {}, "seats": [{"index": 1}]},
        "permissions": [{"group": "Default", "allowed": list(allowed)}, {"group": "puzzle-play", "allowed": list(allowed)}],
        "ghosts": ghosts or {},
    }


def trace(round_, delivered=12, crafted=9, **handoff_args):
    boards = []
    for i, machines in enumerate(grade.EXPECTED_MACHINES):
        lanes = [
            {
                "item": ITEMS[i][j],
                "delivered": [0, delivered],
                "machines": [
                    {"name": "assembling-machine-1", "baseline": 4, "crafted": [0, crafted]} for _ in range(machines // 2)
                ],
            }
            for j in range(2)
        ]
        boards.append({"surface": f"puzzle-{i + 1}", "lanes": lanes})
    inspect = {"boards": [{"lanes": [{"item": l["item"], "sink_count": delivered} for l in b["lanes"]]} for b in boards]}
    return {
        "completed": True,
        "round": round_,
        "sample_offsets": [60, grade.ROUND_TICKS],
        "handoff": handoff(**handoff_args),
        "boards": boards,
        "inspect_end": inspect,
    }


def passing():
    return {f"round-{r}": trace(r) for r in grade.ROUNDS}


def reward(traces):
    predicates, _ = grade.grade(traces)
    return int(all(p["passed"] for p in predicates.values())), [n for n, p in predicates.items() if not p["passed"]]


class GradeTests(unittest.TestCase):
    def test_pass(self):
        self.assertEqual(reward(passing()), (1, []))

    def test_every_line_must_deliver_in_both_rounds(self):
        for r in grade.ROUNDS:
            for i in range(6):
                for j in range(2):
                    traces = passing()
                    lane = traces[f"round-{r}"]["boards"][i]["lanes"][j]
                    lane["delivered"][-1] = 7
                    traces[f"round-{r}"]["inspect_end"]["boards"][i]["lanes"][j]["sink_count"] = 7
                    name = f"round_{r}.workshop_{i + 1}.lane_{j + 1}.delivered"
                    self.assertEqual(reward(traces), (0, [name]))
                    self.assertEqual(grade.grade(traces)[0][name]["physical_margin"], -1)

    def test_every_machine_must_craft_in_both_rounds(self):
        for r in grade.ROUNDS:
            for i, count in enumerate(grade.EXPECTED_MACHINES):
                for j in range(2):
                    for m in range(count // 2):
                        traces = passing()
                        traces[f"round-{r}"]["boards"][i]["lanes"][j]["machines"][m]["crafted"][-1] = 0
                        name = f"round_{r}.workshop_{i + 1}.lane_{j + 1}.machine_{m + 1}.crafted"
                        self.assertEqual(reward(traces), (0, [name]))

    def test_unfinished_ghost_fails(self):
        ghost = [{"surface": "puzzle-1", "type": "entity-ghost", "ghost_name": "transport-belt"}]
        traces = {f"round-{r}": trace(r, ghosts=ghost) for r in grade.ROUNDS}
        self.assertEqual(reward(traces), (0, ["handoff.no_ghosts"]))

    def test_gated_permission_fails_and_ungated_is_ignored(self):
        for action in ("craft", "fast_entity_transfer", "inventory_transfer", "import_blueprint_string"):
            traces = {f"round-{r}": trace(r, allowed=("copy", action)) for r in grade.ROUNDS}
            self.assertEqual(reward(traces), (0, ["handoff.crafting_transfers_imports_editor_denied"]))
        traces = {f"round-{r}": trace(r, allowed=("copy", "open_item", "export_blueprint", "delete_blueprint_record")) for r in grade.ROUNDS}
        self.assertEqual(reward(traces), (1, []))

    def test_actor_audit_fails(self):
        traces = {f"round-{r}": trace(r, reasons=["player 1 is admin"]) for r in grade.ROUNDS}
        self.assertEqual(reward(traces), (0, ["handoff.actor_audit"]))

    def test_nop(self):
        traces = {f"round-{r}": trace(r, delivered=0, crafted=0) for r in grade.ROUNDS}
        result, failed = reward(traces)
        self.assertEqual(result, 0)
        self.assertEqual(len(failed), 2 * (12 + sum(grade.EXPECTED_MACHINES)))

    def test_rounds_must_see_the_same_handoff(self):
        traces = passing()
        traces["round-2"]["handoff"]["ghosts"] = [{"surface": "puzzle-1"}]
        with self.assertRaises(RuntimeError):
            grade.grade(traces)

    def test_fixture_map_must_agree_with_inspect(self):
        traces = passing()
        traces["round-1"]["inspect_end"]["boards"][3]["lanes"][1]["sink_count"] = 0
        with self.assertRaises(RuntimeError):
            grade.grade(traces)

    def test_short_trace_is_an_error(self):
        traces = passing()
        traces["round-2"]["sample_offsets"][-1] = 10740
        with self.assertRaises(RuntimeError):
            grade.grade(traces)


class CliTests(unittest.TestCase):
    def write_logs(self, root, traces):
        (root / "traces").mkdir()
        (root / "handoff.json").write_text(json.dumps({"sha256": "ab" * 32, "mode": "from-save"}))
        for world_id, data in traces.items():
            (root / "traces" / f"trace-{world_id}.json").write_text(json.dumps(data))

    def test_offline_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_logs(root, passing())
            self.assertEqual(grade.main(["--offline", str(root)]), 0)
            self.assertEqual(json.loads((root / "reward.json").read_text()), {"reward": 1})
            metrics = json.loads((root / "metrics.json").read_text())
            self.assertEqual(metrics["source_sha256"], "ab" * 32)
            self.assertEqual(metrics["failed_predicates"], [])
            for p in metrics["predicates"].values():
                self.assertEqual(set(p), {"measured", "threshold", "physical_margin", "passed"})

    def test_incomplete_trace_leaves_no_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            traces = passing()
            traces["round-2"]["completed"] = False
            self.write_logs(root, traces)
            (root / "reward.json").write_text('{"reward": 1}')
            self.assertEqual(grade.main(["--offline", str(root)]), 1)
            self.assertFalse((root / "reward.json").exists())
            self.assertFalse((root / "reward.txt").exists())

    def test_missing_trace_leaves_no_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            traces = passing()
            self.write_logs(root, traces)
            (root / "traces" / "trace-round-1.json").unlink()
            self.assertEqual(grade.main(["--offline", str(root)]), 1)
            self.assertFalse((root / "reward.json").exists())

    def test_missing_witness_leaves_no_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            save = root / "save.zip"
            with zipfile.ZipFile(save, "w") as archive:
                archive.writestr("level.dat0", b"x")
            logs = root / "logs"
            rc = grade.main(["--from-save", str(save), "--witness", str(root / "missing.json"), "--logs-dir", str(logs)])
            self.assertEqual(rc, 1)
            self.assertFalse((logs / "reward.json").exists())
            self.assertFalse((logs / "reward.txt").exists())


if __name__ == "__main__":
    unittest.main()
