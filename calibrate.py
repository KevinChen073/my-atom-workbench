"""Falsification checks. These fixtures never count toward the model score."""
from pathlib import Path
import argparse
import json
import subprocess
from bench import ROOT,read_cases,baseline,dump

def controls(out):
    cases=read_cases("main")
    for c in cases:
        files=baseline(c)
        pkg=json.loads(files["package.json"])
        if c.get("upgrade"):
            u=c["upgrade"]
            section="devDependencies" if c["category"]=="typescript" else "dependencies"
            pkg[section][u["pkg"]]=u["to"]
            if c.get("profile")=="react19":pkg[section]["react"]="19.0.0"
        elif c.get("build"):
            pkg["scripts"]={"build":"vite build"};pkg["devDependencies"]={"vite":"5.4.21"}
        dump(out/(c["id"]+".json"),{"id":c["id"],"status":"candidate","agent_seconds":0,
            "candidate":{"package.json":json.dumps(pkg)},"control":"unchanged source / dependency-only bump"})
    subprocess.run(["node",str(ROOT/"verify.mjs"),str(out.resolve()),"main"],check=True)
    summary=[{"id":c["id"],"rejected":not json.loads((out/(c["id"]+".json")).read_text("utf-8"))["verdict"]["passed"]} for c in cases]
    return summary
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--out",type=Path,default=ROOT/".cache"/"controls");a=ap.parse_args()
    if not a.out.resolve().is_relative_to((ROOT/".cache").resolve()):ap.error("Control fixtures belong under .cache/")
    summary=controls(a.out);dump(ROOT/"results"/"calibration.json",summary)
    print("Rejected",sum(s["rejected"] for s in summary),"/",len(summary))
