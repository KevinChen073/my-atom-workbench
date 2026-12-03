"""Aggregate native_smoke.py results without sending model requests."""
import argparse
import csv
import json
import sqlite3
from collections import Counter
from datetime import datetime
from pathlib import Path


def call_seconds(database, run_id):
    with sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True) as db:
        events = db.execute("SELECT type, at, payload_json FROM events WHERE run_id=? "
                            "AND type IN ('model_started','model_response') ORDER BY seq", (run_id,)).fetchall()
    durations = []
    start = None
    for kind, stamp, payload in events:
        node = json.loads(payload)["node"]
        timestamp = datetime.fromisoformat(stamp)
        if kind == "model_started" and start is None:
            start = (node, timestamp)
        elif kind == "model_response" and start and start[0] == node:
            durations.append((timestamp - start[1]).total_seconds())
            start = None
        else:
            raise ValueError(f"Cannot pair model events for {run_id}")
    if start is not None:
        raise ValueError(f"Missing model response for {run_id}")
    return durations


def summarize(folder, database=None):
    trials = [json.loads(f.read_text("utf-8")) for f in sorted(folder.glob("[0-9][0-9].json"))]
    manifest=folder/"batch.json"
    expected=json.loads(manifest.read_text("utf-8"))["ids"] if manifest.exists() else [f"N{i:02d}" for i in range(1,6)]
    if [f"N{row['trial']:02d}" for row in trials] != expected:
        raise ValueError("Trial records do not match the expected batch IDs.")
    calls = []
    rows = []
    for trial in trials:
        stages = Counter()
        durations = call_seconds(database, trial["run_id"]) if database and trial.get("run_id") else None
        if durations is not None and len(durations) != len(trial["calls"]):
            raise ValueError(f"Call count mismatch in trial {trial['trial']}")
        recheck_path = folder / f"{trial['trial']:02d}.recheck.json"
        recheck = json.loads(recheck_path.read_text("utf-8")) if recheck_path.exists() else {}
        for index, event in enumerate(trial["calls"], 1):
            usage = [event.get("prompt_tokens"), event.get("completion_tokens")]
            measured = all(isinstance(value, int) for value in usage)
            total = sum(usage) if measured else None
            if measured:
                stages[event["node"]] += total
            calls.append({"trial": trial["trial"], "call": index, **event, "total": total,
                          "model_seconds": round(durations[index-1], 3) if durations is not None else None})
        rows.append({
            "trial": trial["trial"], "task": trial["task"], "mode": trial["mode"],
            "status": trial.get("stop_reason") or trial.get("native_status") or trial.get("driver_error"),
            "calls": trial.get("attempts"), "responses": len(trial["calls"]), "fix_rounds": trial.get("fix_rounds"),
            "tokens": trial.get("tokens"), "clarify": stages["clarify"], "clarity_gate": stages["clarity_gate"],
            "plan": stages["plan"], "code_loop": stages["code_loop"],
            "other_nodes": sum(value for key, value in stages.items() if key not in {"clarify","clarity_gate","plan","code_loop"}),
            "unattributed": trial.get("tokens", 0) - sum(stages.values()),
            "to_native_status_seconds": trial.get("elapsed_seconds"), "with_browser_seconds": trial["wall_seconds"],
            "build_ok": trial.get("build_ok"), "browser": trial.get("browser", {}).get("status", "not_run"),
            "saved_version_recheck": recheck.get("browser", {}).get("status"),
            "model_seconds": round(sum(durations), 2) if durations is not None else None,
        })
    for name, records in [("trials.csv",rows), ("calls.csv",calls)]:
        if not records:
            continue
        with (folder/name).open("w",encoding="utf-8-sig",newline="") as file:
            writer=csv.DictWriter(file,fieldnames=records[0]);writer.writeheader();writer.writerows(records)
    return rows


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("folder",type=Path)
    parser.add_argument("--database", type=Path, help="Optional native SQLite database for model elapsed times")
    args=parser.parse_args()
    print(json.dumps(summarize(args.folder,args.database),ensure_ascii=False,indent=2))
