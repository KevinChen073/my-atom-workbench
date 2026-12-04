"""Verify native usage and paired case identities. Export reports only for a complete matrix."""
import csv
import gzip
import json
import math
import random
import statistics
from collections import Counter
from pathlib import Path
from run65 import DEFAULT_OUT, pack
from summarize import dist
from archive65 import records, package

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
    edges=Counter()
    for t in records(out):
        row=per_run(t)
        trials.append(row)
        if row["rep"]:
            if row["arm"]=="multi":
                edges.update(tuple(pair) for pair in t.get("handoff_edges",[]))
            calls.extend(dict(run_id=row["run_id"],case=row["case"],arm=row["arm"],rep=row["rep"],call=i,**c) for i,c in enumerate(t["calls"],1))
    formal=[r for r in trials if r["rep"]]
    ablation=[r for r in trials if not r["rep"]]
    expected={(arm,rep,c["id"]) for arm in ("single","multi") for rep in (1,2,3) for c in pack()}
    keys={(r["arm"],r["rep"],r["case"]) for r in formal}
    assert len(keys)==len(formal)==len({r["run_id"] for r in formal}) and not keys-expected
    if keys!=expected:raise SystemExit(f"Finished {len(keys)}/390. No final report issued.")
    package(out)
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
    pairs=[]
    for rep in (1,2,3):
        for case in pack():
            joint={r["arm"]:r for r in formal if r["case"]==case["id"] and r["rep"]==rep}
            pairs.append(dict(case=case["id"],rep=rep,split=joint["single"]["split"],
                              single=joint["single"]["outcome"],multi=joint["multi"]["outcome"],
                              delta=joint["single"]["passed"]-joint["multi"]["passed"]))
    stages=[]
    for arm in ("multi","single"):
        for node in sorted({c["node"] for c in calls if c["arm"]==arm}):
            subset=[c for c in calls if c["node"]==node and c["arm"]==arm]
            stages.append(dict(arm=arm,node=node,responses=len(subset),input=sum(c["prompt_tokens"] for c in subset),
                               output=sum(c["completion_tokens"] for c in subset),seconds=round(sum(c["seconds"] or 0 for c in subset),2),
                               length_truncations=sum(c["finish_reason"]=="length" for c in subset)))
    write_csv(out/"stages.csv",stages)
    write_csv(out/"handoff-edges.csv",[{"sender":x,"receiver":y,"boundaries":n} for (x,y),n in edges.most_common()])
    write_csv(out/"pairs.csv",pairs)
    normal=[r for r in pairs if r["split"]!="exception"]
    ids=sorted({r["case"] for r in normal})
    per_case=[statistics.mean(r["delta"] for r in normal if r["case"]==cid) for cid in ids]
    rng=random.Random(6503)
    bootstrap=sorted(100*statistics.mean(rng.choices(per_case,k=len(ids))) for _ in range(5000))
    lines.extend(["","## 同题配对与交接成本","",
                  f"180 对正常题次中，只有单组通过 {sum(r['delta']==1 for r in normal)} 对，只有多组通过 {sum(r['delta']==-1 for r in normal)} 对。以 60 道题为重抽样单位，保留每题三次复测，完成率差的描述性 95% 区间为 {bootstrap[124]:.1f} 至 {bootstrap[4874]:.1f} 个百分点。"])
    within=[p for p in normal if p["multi"]!="budget" and p["single"]!="budget"]
    if within:
        sp=sum(p["single"]=="passed" for p in within)
        mp=sum(p["multi"]=="passed" for p in within)
        lines.append(f"两组都未停在预算的 {len(within)} 对中，单组通过 {sp} 对，多组通过 {mp} 对。按终态筛选会改变难度分布；这只能描述剩余差异，不能证明交接丢失导致了所有差异。")
    totals=m["totals"]
    hops=totals["handoff_calls"]
    if hops:
        lines.append(f"每次模型交接平均输入 {totals['handoff_input']/hops:,.0f}、输出 {totals['handoff_output']/hops:,.0f} token。交接直接用量占多组正常任务总量 {(totals['handoff_input']+totals['handoff_output'])/totals['tokens']:.1%}。接收者随后重复阅读历史的成本已计入业务阶段，不能继续全部记为交接成本。")
    lines.extend(["","## 参考目标核对","",
                  "| 正常 60 题，每组 180 题次 | 参考目标 | 本次实测 |",
                  "|---|---|---|",
                  f"| 完成率（多→单） | 约 80%→约 90% | {m['passed']/m['n']:.1%}→{s['passed']/s['n']:.1%} |",
                  f"| 平均模型调用减少 | 10–20 | {m['distributions']['steps']['mean']-s['distributions']['steps']['mean']:.2f} |",
                  f"| 单组/多组 token | 约 40% | {s['totals']['tokens']/m['totals']['tokens']:.1%} |",
                  f"| 单组已构建后首验失败/全部正常题次 | 约 7% | {s['outcomes'].get('browser_failed',0)/s['n']:.1%} |",
                  f"| 单组明确等待人工修复/全部正常题次 | 约 3% | {s['outcomes'].get('human_repair',0)/s['n']:.1%} |",
                  "","已知异常按五种决策 API 契约单列。覆盖 80% 端侧技术治理、300+ 应用复用两项需要生产资产清单、场景权重和上线记录，本轮原生题无法给出这两个指标。N03–N05 的浏览器断言只覆盖选定核心行为，并未穷尽整份需求。","","[模型选型与 GPT/Qwen 估算口径](model-selection.md)"])
    lines.extend(["","## GPT 与 Qwen 的容量估算（零次实测）","",
                  "取单 Agent 正常任务的真实平均输入输出，按相同步数估算一次调用流量，再对调用次数放大 1.5 倍做敏感性分析。两家使用相同假设，没有本地吞吐或分词对齐证据支撑差异化数值。","",
                  "| 估算对象 | 相同步数，输入/输出 token 每题 | 调用次数 1.5 倍，输入/输出 token 每题 |",
                  "|---|---:|---:|"])
    ip=s["distributions"]["input"]["mean"]
    op=s["distributions"]["output"]["mean"]
    for candidate in ("长程 GPT/Codex","Qwen3-Coder"):
        lines.append(f"| {candidate} | {ip:,.0f} / {op:,.0f} | {ip*1.5:,.0f} / {op*1.5:,.0f} |")
    summary["paired_normal"]={"n":len(normal),"single_only":sum(r["delta"]==1 for r in normal),
                              "multi_only":sum(r["delta"]==-1 for r in normal),"case_bootstrap_ci_pp":[bootstrap[124],bootstrap[4874]]}
    (out/"summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),"utf8")
    (out/"report.md").write_text("\n".join(lines)+"\n","utf8")
    print("Verified",len(formal),"trials",len(calls),"responses",flush=True)
if __name__=="__main__":
    main()
