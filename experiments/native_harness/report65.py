"""Verify native usage and paired case identities. Export reports only for a complete matrix."""
import csv
import gzip
import json
import math
import statistics
from collections import Counter
from pathlib import Path
from run65 import DEFAULT_OUT, pack
from summarize import dist

def write_csv(path,rows):
    with path.open("w",newline="",encoding="utf-8-sig") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

def interpret(t):
    if t.get("driver_error") or t.get("stop_reason")=="driver_timeout":return "driver_error"
    if t["split"]=="exception":return "boundary_ok" if t["boundary_pass"] else "boundary_fail"
    browser=t.get("browser",{})
    if browser.get("status")=="sample_checks_passed":
        assert t["version_id"] and t["build_ok"]
        return "passed"
    if browser.get("error_type")=="Error" and browser.get("stopped_at")=="launch":return "browser_infra"
    if t.get("build_ok"):return "browser_failed"
    if t["native_status"]=="awaiting_repair":return "human_repair"
    if t["native_status"] in ("awaiting_budget","budget_exceeded"):return "budget"
    if t.get("stop_reason"):return t["stop_reason"]
    if t["native_status"]=="failed":
        causal=next((e for e in reversed(t["trace"]) if e["event"] in
            ("source_validation_failed","plan_validation_failed","model_output_issue","model_error","build_failed")),None)
        return "failed_"+(causal["event"] if causal else (t["calls"][-1]["node"] if t["calls"] else "unclassified"))
    return t["native_status"]

def per_run(t):
    calls=t["calls"]
    total_in=sum(c["prompt_tokens"] or 0 for c in calls)
    total_out=sum(c["completion_tokens"] or 0 for c in calls)
    assert total_in+total_out==t["tokens"]
    hops=[c for c in calls if c["node"]=="handoff"]
    outcome=interpret(t)
    return dict(case=t["case_id"],split="main" if t["split"]=="smoke" else t["split"],arm=t["arm"],rep=t["rep"],
                profile=t["profile"],run_id=t["run_id"],version_id=t.get("version_id"),status=t["native_status"],
                outcome=outcome,passed=int(outcome in ("passed","boundary_ok")),built=int(bool(t.get("build_ok"))),
                browser_stop=(t.get("browser") or {}).get("stopped_at"),http=json.dumps(t.get("http_codes",[])),input=total_in,
                output=total_out,tokens=t["tokens"],steps=t["attempts"],model_s=round(sum(c["seconds"] or 0 for c in calls),2),
                wall_s=t["wall_seconds"],handoff_calls=len(hops),handoff_input=sum(c["prompt_tokens"] for c in hops),
                handoff_output=sum(c["completion_tokens"] for c in hops),fix_rounds=t["fix_rounds"])

def metrics(rows):
    return dict(n=len(rows),passed=sum(r["passed"] for r in rows),built=sum(r["built"] for r in rows),
                outcomes=dict(Counter(r["outcome"] for r in rows)),
                totals={k:sum(r[k] for r in rows) for k in ("steps","tokens","input","output","handoff_calls","handoff_input","handoff_output")},
                distributions={k:dist([r[k] for r in rows]) for k in ("steps","model_s","wall_s","tokens","input","output","handoff_calls")})

def main():
    out=DEFAULT_OUT
    trials=[]
    calls=[]
    for file in sorted((out/"runs").glob("*.json.gz")):
        with gzip.open(file,"rt",encoding="utf8") as f:t=json.load(f)
        row=per_run(t)
        trials.append(row)
        if row["rep"]:
            calls.extend(dict(run_id=row["run_id"],case=row["case"],arm=row["arm"],rep=row["rep"],call=i,**c) for i,c in enumerate(t["calls"],1))
    formal=[r for r in trials if r["rep"]]
    ablation=[r for r in trials if not r["rep"]]
    expected={(arm,rep,c["id"]) for arm in ("single","multi") for rep in (1,2,3) for c in pack()}
    keys={(r["arm"],r["rep"],r["case"]) for r in formal}
    assert len(keys)==len(formal)==len({r["run_id"] for r in formal}) and not keys-expected
    if keys!=expected:raise SystemExit(f"Finished {len(keys)}/390. No final report issued.")
    write_csv(out/"trials.csv",formal);write_csv(out/"calls.csv",calls);write_csv(out/"ablation.csv",ablation)
    summary={}
    groups={"主集":lambda r:r["split"]=="main","独立":lambda r:r["split"]=="holdout",
            "异常":lambda r:r["split"]=="exception","正常合计":lambda r:r["split"]!="exception",
            "前20配对":lambda r:r["case"].startswith("N") and int(r["case"][1:])<=20,
            "全量":lambda r:True}
    lines=["# MYATOM 65 题 DeepSeek 实测","",
           "同一题、同一轮在两种架构下各执行一次。共 390 个唯一原生 run。前 20 题的 120 题次已包含在内。正常需求以首次 Chromium 行为断言通过为完成，异常题按原生决策接口与副作用单独计分。","",
           "| 题组 | 架构 | 通过/题次 | 输入/题 | 输出/题 | 总 token/题 | step/题 | 模型秒/题 | 墙钟秒/题 | 墙钟 P95 秒 | 交接调用/题 |",
           "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for name,select in groups.items():
        summary[name]={}
        for arm in ("multi","single"):
            sub=[r for r in formal if r["arm"]==arm and select(r)]
            m=summary[name][arm]=metrics(sub);d=m["distributions"]
            cols=[f"{d[k]['mean']:,.2f}" for k in ("input","output","tokens","steps","model_s","wall_s")]
            lines.append("| "+" | ".join([name,arm,f"{m['passed']}/{m['n']}",*cols,str(d["wall_s"]["p95"]),str(d["handoff_calls"]["mean"])])+" |")
    lines.extend(["","## 三轮结果","","| 轮次 | 架构 | 主集通过/50 | 独立通过/10 | 异常通过/5 | 总 token |","|---|---|---:|---:|---:|---:|"])
    for rep in (1,2,3):
        for arm in ("multi","single"):
            rs=[r for r in formal if r["arm"]==arm and r["rep"]==rep]
            nums=[sum(r["passed"] for r in rs if r["split"]==s) for s in ("main","holdout","exception")]
            lines.append(f"| {rep} | {arm} | {nums[0]} | {nums[1]} | {nums[2]} | {sum(r['tokens'] for r in rs):,} |")
    lines.extend(["","## 各项修复的单题实测","","| 题号 | 单项 | 结果 | token | step |","|---|---|---|---:|---:|"])
    for r in sorted(ablation,key=lambda r:(r["case"],r["profile"])):
        lines.append(f"| {r['case']} | {r['profile']} | {r['outcome']} | {r['tokens']:,} | {r['steps']} |")
    lines.extend(["","## 首验失败与停机归因",""])
    m,s=[summary["正常合计"][a] for a in ("multi","single")]
    for arm,v in (("多 Agent",m),("单 Agent",s)):
        b=v["outcomes"].get("browser_failed",0);h=v["outcomes"].get("human_repair",0)
        lines.append(f"- {arm}在 {v['n']} 个正常题次中，已构建后首验失败 {b} 次（{b/v['n']:.1%}），占已构建的 {b/max(1,v['built']):.1%}。明确停在人工修复卡 {h} 次（{h/v['n']:.1%}）。各终态数量为 {json.dumps(v['outcomes'],ensure_ascii=False)}。")
    lines.extend(["",f"正常任务完成率从多 Agent 的 {m['passed']/m['n']:.1%} 到单 Agent 的 {s['passed']/s['n']:.1%}。每题少 {m['distributions']['steps']['mean']-s['distributions']['steps']['mean']:.2f} 次模型调用，token 为多 Agent 的 {s['totals']['tokens']/m['totals']['tokens']:.1%}。多 Agent 额外交接 {m['totals']['handoff_calls']} 次，输入 {m['totals']['handoff_input']:,}，输出 {m['totals']['handoff_output']:,}。预算及计划失败按所见终态单列。因果解释限于该工作流、重叠上下文与跨角色调用组合。","","[运行口径和分母](protocol.md) · [逐题结果](trials.csv) · [模型调用明细](calls.csv) · [原生快照](runs/)"])
    (out/"summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),"utf8")
    (out/"report.md").write_text("\n".join(lines)+"\n","utf8")
    print("Verified",len(formal),"trials",len(calls),"responses",flush=True)
if __name__=="__main__":
    main()
