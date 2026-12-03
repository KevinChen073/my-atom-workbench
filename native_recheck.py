"""Replay an immutable local version in Chromium without starting a MYATOM run."""
import argparse
import hashlib
import json
import sqlite3
import subprocess
import time
from pathlib import Path
from uuid import UUID


def replay(database, record):
    trial = json.loads(record.read_text(encoding="utf-8"))
    base = "/preview/replay/"
    assets = {}
    digests = {}
    with sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True) as db:
        files = db.execute(
            "SELECT relative_path, text_content, mime_type, sha256 FROM version_files "
            "WHERE version_id=? AND relative_path LIKE 'dist/%'", (trial["version_id"],)
        )
        for path, body, mime, digest in files:
            if hashlib.sha256(body.encode("utf-8")).hexdigest() != digest:
                raise ValueError(f"Digest mismatch for {path}")
            digests[path] = digest
            name = path.removeprefix("dist/")
            if name == "index.html":
                project = UUID(trial["project_id"]).hex
                body = body.replace('="/assets/', '="./assets/').replace(
                    "<head>", f'<head><meta name="myatom-project-id" content="{project}">', 1
                )
                name = ""
            assets[base + name] = {"body": body, "mime": mime}
    if base not in assets:
        raise ValueError("Missing committed index.html")
    start = time.monotonic()
    process = subprocess.run(
        ["node", str(Path(__file__).with_name("native_preview.mjs"))],
        input=json.dumps({"url": "http://127.0.0.1" + base, "task": trial["task"], "replayAssets": assets}),
        capture_output=True, text=True, encoding="utf-8", check=True, timeout=80
    )
    result = {"trial": trial["trial"], "version_id": trial["version_id"],
              "method": "offline Chromium replay of saved dist", "sha256": digests,
              "additional_model_calls": 0, "seconds": round(time.monotonic()-start, 2),
              "browser": json.loads(process.stdout)}
    record.with_suffix(".recheck.json").write_text(json.dumps(result, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")
    print(json.dumps(result["browser"], ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("database", type=Path)
    parser.add_argument("record", type=Path)
    args = parser.parse_args()
    replay(args.database, args.record)
