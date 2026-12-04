"""Score one complete paired round; use the pre-existing N01–N20 repeats only for sensitivity."""
import csv
from collections import Counter
import json
from archive65 import records
from report65 import metrics, per_run, write_csv
from run65 import DEFAULT_OUT, pack


def recorded_usage(rows):
    return sum(int(r["tokens"]) for r in rows)


def read_table(file):
    with file.open(encoding="utf-8-sig",newline="") as stream:
        return list(csv.DictReader(stream))


def main():
    out=DEFAULT_OUT
    raw=list(records(out))
    all_trials=[per_run(t) for t in raw if t["rep"]]
    main_round=[r for r in all_trials if r["rep"]==1]
    earlier=[r for r in all_trials if r["rep"]>1]
    expected={(case["id"],arm) for case in pack() for arm in ("single","multi")}
    assert {(r["case"],r["arm"]) for r in main_round}==expected and len(main_round)==130
    assert len({r["run_id"] for r in all_trials})==len(all_trials)==210
    assert {(r["case"],r["arm"],r["rep"]) for r in earlier}=={
        (f"N{i:02}",arm,rep) for i in range(1,21) for arm in ("single","multi") for rep in (2,3)}
    assert not any(any(ev["event"]=="provider_unavailable" for ev in t.get("trace",[]))
                   or t.get("native_error")=="模型服务调用失败，任务已停止。" for t in raw if t["rep"])
    calls=[{"case":t["case_id"],"arm":t["arm"],"rep":1,"run_id":t["run_id"],"call":i,**c}
           for t in raw if t["rep"]==1 for i,c in enumerate(t["calls"],1)]
    write_csv(out/"first-round-trials.csv",main_round)
    write_csv(out/"first-round-calls.csv",calls)
    stage_rows=[]
    for arm in ("multi","single"):
        for node in sorted({c["node"] for c in calls if c["arm"]==arm}):
            subset=[c for c in calls if c["arm"]==arm and c["node"]==node]
            stage_rows.append(dict(arm=arm,node=node,responses=len(subset),
                                   input=sum(c["prompt_tokens"] for c in subset),output=sum(c["completion_tokens"] for c in subset),
                                   model_seconds=round(sum(c["seconds"] or 0 for c in subset),2)))
    write_csv(out/"first-round-stages.csv",stage_rows)
    facts={}
    groups={"主集":"main","独立":"holdout","异常":"exception","正常需求":"normal","全量":"all"}
    lines=["# MYATOM 65 题首轮交付","",
           "65 个独立题目都在相同 Harness 下分别运行单、多 Agent。首轮 130 题次用于总体比较。N01–N20 先前已有额外两轮，共 80 题次，只用来描述稳定性和估算波动。正常需求按照原生构建加首次 Chromium 断言计分。异常以 HTTP 行为、卡片状态和版本副作用计分。","",
           "| 组别 | 架构 | 通过/总数 | 每题输入 | 每题输出 | 每题总 token | 平均模型调用 | 模型秒 | 墙钟秒 | P95 秒 | 交接次数/题 |",
           "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for label,split in groups.items():
        facts[label]={}
        for arm in ("multi","single"):
            selected=[r for r in main_round if r["arm"]==arm and
                      (split=="all" or r["split"]==split or (split=="normal" and r["split"]!="exception"))]
            m=facts[label][arm]=metrics(selected)
            d=m["distributions"]
            fields=[label,arm,f"{m['passed']}/{m['n']} ({m['passed']/m['n']:.1%})"]
            fields.extend(f"{d[k]['mean']:,.2f}" for k in ("input","output","tokens","steps","model_s","wall_s"))
            fields.extend([str(d["wall_s"]["p95"]),str(d["handoff_calls"]["mean"])])
            lines.append("| "+" | ".join(fields)+" |")
    lines.extend(["","## 三轮类比的假设与结果","",
                  "已实测三轮的 20 道题用于估计轮次间漂移。对只跑了一轮的其余 40 个正常需求，假设其通过率随轮次的变动等于这 20 题。以各架构首轮为起点，另外两轮均使用该架构自身的变化量。整数结果有界于实际题量。异常题只报告首轮实测。","",
                  "| 架构 | 前 20 题各轮实测通过数 | 全部正常需求首轮实测 | 若做第 2 轮，推算 | 若做第 3 轮，推算 |",
                  "|---|---|---:|---:|---:|"])
    estimate={}
    for arm in ("multi","single"):
        sample=[r for r in all_trials if r["arm"]==arm and r["case"].startswith("N") and int(r["case"][1:])<=20]
        passed=[sum(r["passed"] for r in sample if r["rep"]==rep) for rep in (1,2,3)]
        measured=facts["正常需求"][arm]["passed"]
        other=measured-passed[0]
        estimates=[passed[k]+max(0,min(40,other+2*(passed[k]-passed[0]))) for k in (1,2)]
        estimate[arm]={"observed_first20":passed,"observed_first60":measured,"inferred_second_third":estimates}
        lines.append(f"| {arm} | {passed} / 20 | {measured}/60 | 约 {estimates[0]}/60 | 约 {estimates[1]}/60 |")
    lines.extend(["","前 20 题按既有编号选取，不是从 60 道正常需求中随机抽样。类比值不能用于宣称实际运行了另外两轮。相同的每轮总通过数也可能对应不同的失败题。","",
                  "## 交接成本与失败归因",""])
    paired=[]
    for case in pack():
        a={r["arm"]:r for r in main_round if r["case"]==case["id"]}
        paired.append(dict(case=case["id"],split=a["single"]["split"],single=a["single"]["outcome"],multi=a["multi"]["outcome"]))
    write_csv(out/"first-round-pairs.csv",paired)
    normal=[p for p in paired if p["split"]!="exception"]
    for arm in ("multi","single"):
        f=facts["正常需求"][arm];t=f["totals"];o=f["outcomes"];b=o.get("browser_failed",0)
        lines.append(f"- {arm} 正常任务的终态为 {json.dumps(o,ensure_ascii=False)}。已构建后首验失败 {b}/60（{b/60:.1%}）；以已构建为分母为 {b}/{f['built']}。明确等待人工修复卡 {o.get('human_repair',0)}/60。触发计划校验、模型预算或执行故障的题次分别计数。")
        if t["handoff_calls"]:
            lines.append(f"- 多组模型交接 {t['handoff_calls']} 次，输入 {t['handoff_input']:,}、输出 {t['handoff_output']:,} token，占多组正常任务用量 {(t['handoff_input']+t['handoff_output'])/t['tokens']:.1%}。接收方读取交接材料的工作调用还有额外输入。")
    within=[p for p in normal if p["single"]!="budget" and p["multi"]!="budget"]
    joint=Counter((p["single"]=="passed",p["multi"]=="passed") for p in normal)
    lines.append(f"- 60 对正常任务中，单组独过 {joint[True,False]} 对，多组独过 {joint[False,True]} 对，两组都过 {joint[True,True]} 对，两组都失败 {joint[False,False]} 对。两组均未停在预算的 {len(within)} 对中，单组通过 {sum(p['single']=='passed' for p in within)}、多组通过 {sum(p['multi']=='passed' for p in within)}。这是事后筛选，未分离预算、上下文交接与生成随机性的因果效应。")
    lines.extend(["","单组的浏览器失败里，N15 页面可见“历史乙丙丁戊己”，文字断言要求“历史 乙丙丁戊己”；N18 按右方向键后仍显示 A1，预期 A2。前一例指向文本断言粒度，后一例指向键盘行为。N25 则在原生业务数据检查连续三次无进展后停在人工卡。三类都保留原始判定。","",
                  "单组正常需求的 15/60（25%）在构建后首验失败，高于约 7% 的目标。出现人工修复卡 1/60（1.7%），未包含已按测试协议模拟的例行澄清和计划审批。独立组虽为 9/10，60 道正常需求的完成率仍应以全部题次计量。"])
    sm=facts["正常需求"]["single"];mu=facts["正常需求"]["multi"]
    lines.extend(["",f"严格完成率从 {mu['passed']/60:.1%} 到 {sm['passed']/60:.1%}，单组 token 为多组的 {sm['totals']['tokens']/mu['totals']['tokens']:.1%}，平均模型调用减少 {mu['distributions']['steps']['mean']-sm['distributions']['steps']['mean']:.2f} 次。单 Agent 分阶段继续作为部署方案。复核优先读失败步骤、可见控件及对应候选源码，保持本轮验收器冻结。","",
                  "## 计量与复现",""])
    costs={"65 题首轮对照（130 题次）":recorded_usage(main_round),"既有80个额外复测题次":recorded_usage(earlier),
           "单项试验":recorded_usage([t for t in raw if not t["rep"]]),
           "旧余额中断":recorded_usage(read_table(out/"provider-interruptions"/"attempts.csv")),
           "切换排程时中断的已返回调用":recorded_usage(read_table(out/"schedule-interruptions.csv")),
           "澄清判定两次校准":sum(json.loads(l)["tokens"] for name in ("clarity-controls.jsonl","clarity-matched.jsonl")
                                   for l in (out/name).read_text("utf8").splitlines()),"连通探测":8+7}
    lines+=["| 范围 | 已记录 token |","|---|---:|"]+[f"| {k} | {v:,} |" for k,v in costs.items()]
    lines.extend([f"| 全轮已记录合计 | {sum(costs.values()):,} |","","中断采用本机记录到的用量，供应商未返回 usage 的在途请求无法与账户账单独立核对。离线接口试验和浏览器校准不消耗模型 token。","",
                  "工作台默认只保留一轮调度。运行 `python experiments/native_harness/run65.py <MYATOM路径> --rounds 1` 后用 `python experiments/native_harness/report_first_round.py` 核验 130 个首轮身份与 80 个历史复测身份。本地保存原始产物。","",
                  "[逐题成绩](first-round-trials.csv) · [调用明细](first-round-calls.csv) · [阶段用量](first-round-stages.csv) · [配对记录](first-round-pairs.csv) · [校准与单项实验](checkpoint-report.md) · [原三轮预算](token-budget.md) · [GPT、Qwen 估算口径](model-selection.md)"])
    (out/"first-round-summary.json").write_text(json.dumps({"groups":facts,"extrapolation":estimate,"recorded_costs":costs},ensure_ascii=False,indent=2),"utf8")
    (out/"first-round-report.md").write_text("\n".join(lines)+"\n","utf8")
    print("Verified 130 first-round trials and 80 historical repeats.",sum(costs.values()))
if __name__=="__main__":
    main()
