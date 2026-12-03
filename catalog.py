"""Validate split identities and publish a reviewable requirement index."""
import csv
from collections import Counter
from bench import ROOT,read_cases
splits={s:read_cases(s) for s in ("main","holdout","exceptions")}
assert [len(v) for v in splits.values()]==[50,10,5]
rows=sum(splits.values(),[])
assert len({r["id"] for r in rows})==65
assert len({r["prompt"] for r in rows})==65
assert len({r["app"] for r in rows if r["split"]!="exceptions"})==60
for s,total in [("main",10),("holdout",2)]:
    assert len(Counter(r["category"] for r in splits[s]))==5
    assert all(v==total for v in Counter(r["category"] for r in splits[s]).values())
for r in rows:
    assert all("/blob/" in ref["url"] and len(ref["url"].split("/blob/")[1].split("/")[0])==40 for ref in r["references"])
with (ROOT/"dataset"/"catalog.csv").open("w",encoding="utf-8-sig",newline="") as f:
    w=csv.writer(f);w.writerow(["编号","分组","类别","应用","目标实体","需求","验收入口","来源与题号","改编说明"])
    for r in rows:
        check=r.get("expected") or ("Vite 构建及产物消费" if r.get("build") else f'{len(r["checks"])} 个操作或断言；另检查候选范围与构建')
        w.writerow([r["id"],r["split"],r["category"],r["app"],r["entity"],r["prompt"],check,
            "\n".join(ref["url"]+" # "+ref["anchor"] for ref in r["references"]),r["adaptation"]])
print("Validated 50 + 10 + 5 distinct cases.")
