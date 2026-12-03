"""Five real runs against a local MYATOM HTTP server, using its native decisions API."""
import argparse
import concurrent.futures
import json
from pathlib import Path
import subprocess
import sys
import time
import uuid
from urllib.parse import urlsplit

import httpx
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent
COUNTER = "做一个中文单页计数器。初始显示「当前计数：0」，整数可以为负，三个按钮的文字分别为「加一」「减一」「归零」。计数用项目内置存储保存，刷新后仍保留。无外部接口，无登录，按钮可用键盘操作。"
ITERATE = "迭代当前版本：新增「撤销」按钮，撤销上一次加一、减一或归零。仅支持一步撤销，用完禁用；旧版计数仍可读取，保留原按钮名称和原有功能。"
FALLBACK = "做一个中文太阳能仪表页，显示发电量，点「日」显示 4 kWh，点「周」显示 28 kWh，再点「日」还原。初始为日视图，无需持久化，不使用网络。"

def save(file, value):
    file.write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n",encoding="utf8")

def run(a, cfg, http, number, name, request, plan_check, project=None):
    start=time.monotonic()
    result={"trial":number,"task":name,"mode":"iterate" if project else "create","decisions":[],"calls":[]}
    rid=None
    def post(url,data,**kw):
        response=http.post(url,json=data,**kw);response.raise_for_status();return response.json()
    def get(url):
        response=http.get(url);response.raise_for_status();return response.json()
    try:
        if not project: project=post("/api/projects",{"title":f"命令行试跑 {number} {name}"})["id"]
        result["project_id"]=project
        header=json.dumps({"provider":"deepseek","model_name":cfg["MODEL_NAME"],"base_url":cfg["MODEL_BASE_URL"],"api_key":cfg["MODEL_API_KEY"]})
        rid=post(f"/api/projects/{project}/runs",{"request_text":request,"mode":result["mode"]},
                 headers={"X-Myatom-Model-Config":header,"Idempotency-Key":str(uuid.uuid4())})["run"]["id"]
        result["run_id"]=rid;print("started",number,name,rid,flush=True)
        cards=set();revisions=0;previous=None
        while time.monotonic()-start<a.timeout:
            r=get(f"/api/runs/{rid}");status=r["status"]
            if status!=previous:
                print(number,status,r.get("model_calls"),r.get("tokens_used"),flush=True);previous=status
            if status in {"completed","failed","cancelled","budget_exceeded","awaiting_repair","awaiting_budget"}:break
            if status in {"awaiting_clarification","awaiting_plan"} and r["card_id"] not in cards:
                body={"card_id":r["card_id"],"spec_version":r["spec_version"]}
                if status=="awaiting_clarification":
                    questions=r["card"]["payload"]["questions"]
                    body.update(action="confirm_clarification",answers={q["id"]:q.get("default") or "按原始需求实现" for q in questions})
                else:
                    gaps=plan_check(r["plan"])
                    if gaps and revisions:
                        result["stop_reason"]="plan_rejected";result["gaps"]=gaps;break
                    if gaps:
                        body.update(action="revise_plan",feedback="请补足原需求的验收项："+"，".join(gaps));revisions+=1
                    else:body["action"]="approve_plan"
                post(f"/api/runs/{rid}/decisions",body,headers={"Idempotency-Key":str(uuid.uuid4())})
                cards.add(body["card_id"]);result["decisions"].append(body["action"])
            time.sleep(.5)
        else:result["stop_reason"]="driver_timeout"
        result.update(native_status=r["status"],tokens=r["tokens_used"],attempts=r["model_calls"],fix_rounds=r["fix_rounds"],
                      native_error=r.get("error"),elapsed_seconds=round(time.monotonic()-start,2))
        events=get(f"/api/runs/{rid}/events")["events"]
        for e in events:
            data=e["payload"] or {}
            if e["type"]=="model_response":
                result["calls"].append({k:data.get(k) for k in ["node","attempt","prompt_tokens","completion_tokens","finish_reason"]})
        result["events"]=[{"type":e["type"],"code":e["payload"].get("reason_code")} for e in events if e["type"] in
                          {"source_validation_failed","budget_exceeded","model_output_issue","model_error","build_failed"}]
        if r["status"]=="completed":
            version=get(f"/api/projects/{project}")["versions"][0]
            result["version_id"]=version["id"];result["build_ok"]=version["manifest"]["build"]["ok"]
            url=get(f"/api/versions/{version['id']}/preview")["url"]
            assert urlsplit(url).netloc==urlsplit(a.base).netloc
            proc=subprocess.run(["node",str(ROOT/"native_preview.mjs")],input=json.dumps({"url":url,"task":name}),text=True,
                                encoding="utf8",capture_output=True,timeout=80)
            result["browser"]=json.loads(proc.stdout) if proc.stdout.strip() else {"status":"harness_error"}
    except Exception as exc:
        result["driver_error"]=type(exc).__name__
        if isinstance(exc,httpx.HTTPStatusError):result["http_status"]=exc.response.status_code
    result["wall_seconds"]=round(time.monotonic()-start,2)
    save(a.out/f"{number:02d}.json",result)
    return result

def main():
    p=argparse.ArgumentParser();p.add_argument("--myatom",type=Path,required=True);p.add_argument("--base",required=True)
    p.add_argument("--out",type=Path,required=True);p.add_argument("--timeout",type=int,default=940)
    a=p.parse_args()
    if urlsplit(a.base).hostname not in {"127.0.0.1","localhost","::1"}:p.error("Use a loopback MYATOM server.")
    a.out.mkdir(parents=True,exist_ok=True)
    if list(a.out.glob("[0-9][0-9].json")):p.error("Use a new results directory.")
    cfg=dotenv_values(a.myatom/".env")
    sys.path.insert(0,str(a.myatom))
    from tests.live_examples_smoke import plan_gaps
    catalog={item["id"]:item for item in json.loads((a.myatom/"examples/catalog.json").read_text("utf8"))["examples"]}
    examples=[catalog[key] for key in ("pomodoro_todo","elder_clicker","mobile_ordering")]
    client=lambda:httpx.Client(base_url=a.base,trust_env=False,timeout=30)
    def check(words):
        return lambda plan:[w for w in words if w not in json.dumps(plan,ensure_ascii=False)]
    def example(n,item):
        with client() as http:
            return run(a,cfg,http,n,item["id"],item["request_text"],lambda plan:plan_gaps(item["id"],plan))
    with client() as http:
        health=http.get("/api/health");health.raise_for_status()
        first=run(a,cfg,http,1,"counter",COUNTER,check(["计数","加一","归零"]))
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(example,n,item) for n,item in enumerate(examples,3)]
            if first.get("native_status")=="completed":
                run(a,cfg,http,2,"counter_undo",ITERATE,check(["撤销"]),first["project_id"])
            else:run(a,cfg,http,2,"solar",FALLBACK,check(["kWh"]))
            for f in futures:f.result()
if __name__=="__main__":main()
