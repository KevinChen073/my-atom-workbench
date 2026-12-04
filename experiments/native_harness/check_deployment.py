"""Exercise process handoffs and the write-once native store without consuming model tokens."""
import argparse
import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

from deployment_roles import install, recent_outputs


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(args.source.resolve()))
    sys.path.append(str(args.source / ".venv/Lib/site-packages"))
    from backend.model import ModelGateway
    from backend.settings import Settings
    from backend.store import Store
    with tempfile.TemporaryDirectory(prefix="atom-role-check-", ignore_cleanup_errors=True) as tmp:
        folder = Path(tmp)
        for arm in ("multi", "single"):
            calls = []
            store = Store(folder / (arm + ".sqlite3"))
            project = store.create_project("fixture", "dry")
            rid = store.create_run(project["id"], "测试本地计数器", "probe")[0]["id"]
            store.update_run(rid, plan_json=json.dumps({"acceptance": ["count changes"]}))

            def fake(self, run_id, node, key, system, user, *, max_tokens):
                calls.append((node, user))
                return {"handoff": {"brief": "handoff-evidence"}, "review": {"action": "accept"},
                        "code_loop": {"files": {"src/App.tsx": "draft-evidence"}},
                        "locate": {"targets": ["src/App.tsx"]}}.get(node, {"result": node})

            ModelGateway.generate = fake
            install(arm)
            gw = object.__new__(ModelGateway)
            gw.store = store
            gw.settings = SimpleNamespace(data_dir=folder, template_dir=Settings().template_dir)
            for stage, key in (("clarify", "q"), ("plan", "p"), ("code_loop", "candidate-1")):
                gw.generate(rid, stage, key, "instruction", stage + "-payload")
            expected = ["clarify", "plan", "locate", "code_loop", "review"]
            if arm == "multi":
                expected = ["clarify", "plan", "handoff", "locate", "handoff", "code_loop", "handoff", "review"]
                hops = [json.loads(body) for node, body in calls if node == "handoff"]
                assert [(h["from"], h["to"]) for h in hops] == [
                    ("clarification", "location"), ("location", "coding"), ("coding", "verification")]
                assert [r["stage"] for r in hops[-1]["upstream"]] == ["locate", "code_loop"]
                assert all("handoff-evidence" in body for node, body in calls if node in ("locate", "code_loop", "review"))
            assert [node for node, _ in calls] == expected
            assert [entry["stage"] for entry in recent_outputs(store, rid)] == ["code_loop", "review"]
            gw.generate(rid, "code_loop", "candidate-1", "instruction", "again")
            assert len(calls) == len(expected)
            print(arm, "ok", len(calls), "broker requests")


if __name__ == "__main__":
    main()

