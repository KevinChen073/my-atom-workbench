"""Validate split identities and publish a reviewable requirement index."""
import csv
import json
from skill_input import load_cases, packet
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
def topic(category):
    if category in {"ui-library", "typescript", "toolchain"}:
        return "技术改造"
    return "错误异常流程" if category=="process-safety" else "功能与交互"


entries=[]
for r in rows:
    check=r.get("expected") or ("Vite 构建及产物消费" if r.get("build") else f'{len(r["checks"])} 个操作或断言；另检查候选范围与构建')
    entries.append([r["id"],r["split"],r["category"],r["app"],r["entity"],r["prompt"],check,
                    "\n".join(ref["url"]+" # "+ref["anchor"] for ref in r["references"]),r["adaptation"],
                    "Agent","repo-change/v1",topic(r["category"])])
for line in (ROOT/"dataset/myatom/v2/cases.jsonl").read_text("utf8").splitlines():
    r=json.loads(line)
    entries.append([r["id"],r["split"],r["category"],r["task"],"",r["prompt"],"原生版本与浏览器抽检",
                    r["source"]+(" "+r["upstream_id"] if "upstream_id" in r else ""),r.get("adaptation","原生场景快照"),"Agent","myatom/v2",topic(r["category"])])
for line in (ROOT/"dataset/myatom/v3/extra.jsonl").read_text("utf8").splitlines():
    r=json.loads(line)
    category="process-safety" if r["split"]=="exception" else "app-generation"
    check=r.get("expect") or f'{len(r["checks"])} 个浏览器操作或断言'
    entries.append(["MYATOM-"+r["id"],r["split"],category,r["task"],"",r["prompt"],check,
                    r["source"],"原生独立需求或决策接口异常","Agent","myatom/v3",topic(category)])
for r in load_cases():
    entries.append([r["id"],r["split"],r["category"],"","",packet(r)["request"],"两份文档及独立评分",
                    r["source"],"复用基线或自建流程题","Skill","design-skill/v2",topic(r["category"])])
native_ids = [r[0] for r in entries if r[10]=="myatom/v2"]
skill_ids = [r[0] for r in entries if r[10]=="design-skill/v2"]
if native_ids != [f"N{i:02d}" for i in range(1,51)] or skill_ids != [f"S{i:02d}" for i in range(1,51)]:
    raise ValueError("v2 requires N01–N50 and S01–S50")
if Counter(c["split"] for c in load_cases()) != {"main":35,"holdout":10,"exceptions":5}:
    raise ValueError("Unexpected design-skill/v2 splits")
ids=[r[0] for r in entries]
if len(set(ids))!=len(ids):
    raise ValueError("Duplicate case IDs")
with (ROOT/"dataset/catalog.csv").open("w",encoding="utf-8-sig",newline="") as file:
    writer=csv.writer(file)
    writer.writerow(["编号","分组","类别","应用","目标实体","需求","验收入口","来源与题号","改编说明","面向对象","题包","主题"])
    writer.writerows(entries)
print(f"Indexed {len(entries)} cases.")
