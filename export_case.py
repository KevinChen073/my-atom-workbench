"""Materialize the exact worktree before or after an individual model run."""
import argparse
from pathlib import Path
import json
import hashlib
from bench import ROOT,read_cases,baseline,allowed

p=argparse.ArgumentParser()
p.add_argument("id");p.add_argument("directory",type=Path);p.add_argument("--run",type=Path)
args=p.parse_args()
cases={c["id"]:c for split in ["main","holdout"] for c in read_cases(split)}
if args.id not in cases:p.error("Unknown code case")
c=cases[args.id];files=baseline(c);directory=args.directory
if directory.exists() and any(directory.iterdir()):p.error("Select a new or empty export directory.")
if args.run:
    r=json.loads((args.run/(c["id"]+".json")).read_text("utf8"))
    sha=hashlib.sha256(json.dumps(files,sort_keys=True).encode()).hexdigest()
    if r["status"]!="candidate" or r["base_sha256"]!=sha or not set(r["candidate"])<=allowed(c):
        p.error("No matching approved candidate")
    files.update(r["candidate"])
for name,content in files.items():
    if content is not None:
        dest=directory/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_text(content,encoding="utf8")
print("Exported",c["id"],"to",directory.resolve())
