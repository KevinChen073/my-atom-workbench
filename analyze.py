"""Aggregate a completed run. No model calls. Timings exclude scheduling queues."""
import argparse
import csv
import json
import math
from pathlib import Path
from statistics import mean, median
from bench import ROOT,read_cases,dump

def summarize(folder,split):
    rows=[]
    for c in read_cases(split):
        file=folder/(c["id"]+".json")
        if not file.exists(): raise SystemExit("Missing run: "+c["id"])
        r=json.loads(file.read_text("utf-8"))
        v=r["verdict"];loc=r.get("location",{})
        app=(loc.get("app") or "").strip("/").removeprefix("apps/")
        rows.append(dict(id=c["id"],category=c["category"],status=r["status"],passed=v["passed"],
                         app_correct=app==c["app"],entity_exact=bool(r["entity_metrics"].get("entity")),
                         target_file_selected=bool(r["entity_metrics"].get("file_recall")),
                         sibling_selected=bool(r["entity_metrics"].get("sibling_selected")),
                         write_gate=r.get("gate","unreached"),steps=r["steps"],tokens=r["tokens"],
                         input_tokens=sum(e["input_tokens"] for e in r["calls"] if e.get("input_tokens") is not None),
                         output_tokens=sum(e["output_tokens"] for e in r["calls"] if e.get("output_tokens") is not None),
                         agent_seconds=r["agent_seconds"],verify_seconds=v["verify_seconds"],total_seconds=r["total_seconds"],
                         stage=v["stage"],error=v["error"] or ""))
    with (folder/"tasks.csv").open("w",encoding="utf-8-sig",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=rows[0]);writer.writeheader();writer.writerows(rows)
    def stats(rs):
        tokens=[r["tokens"] for r in rs if r["tokens"] is not None]
        timing=sorted(r["total_seconds"] for r in rs)
        return {"n":len(rs),"passed":sum(r["passed"] for r in rs),"mean_steps":mean(r["steps"] for r in rs),
            "steps_total":sum(r["steps"] for r in rs),"usage_coverage":len(tokens),"tokens_total":sum(tokens),
            "tokens_mean":round(mean(tokens),2) if tokens else None,"mean_agent_seconds":round(mean(r["agent_seconds"] for r in rs),3),
            "mean_total_seconds":round(mean(timing),3),"p50_total_seconds":median(timing),
            "p95_total_seconds":timing[math.ceil(len(timing)*.95)-1]}
    result={"overall":stats(rows),"groups":{g:stats([r for r in rows if r["category"]==g]) for g in sorted({r["category"] for r in rows})},
            "counts":{field:sum(r[field] for r in rows) for field in ["app_correct","entity_exact","target_file_selected","sibling_selected"]},
            "approved_candidates":sum(r["write_gate"]=="accepted" for r in rows),
            "failed_ids":[r["id"] for r in rows if not r["passed"]],
            "input_tokens":sum(r["input_tokens"] for r in rows),"output_tokens":sum(r["output_tokens"] for r in rows)}
    dump(folder/"summary.json",result)
    return result
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path,default=ROOT/"results"/"deepseek-single-r1")
    p.add_argument("--split",choices=["main","holdout"],default="main");a=p.parse_args()
    print(json.dumps(summarize(a.out,a.split),indent=2))
