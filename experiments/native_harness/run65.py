"""Run one isolated native MYATOM service per trial and export its evidence before cleanup."""
import argparse
import gzip
from functools import wraps
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
DEFAULT_OUT=ROOT/"evaluations/agent/myatom/65-deepseek"
TRIAL_KEYS=("reason_code","code","kind","complete","stop_code","reason_codes","target_files","decision","repair","category","phase","ok","gaps","open_gaps")

def pack():
    paths=(ROOT/"dataset/myatom/v2/cases.jsonl",ROOT/"dataset/myatom/v3/extra.jsonl")
    cases=[json.loads(line) for path in paths for line in path.read_text("utf8").splitlines()]
    assert len(cases)==len({c["id"] for c in cases})==65
    return cases

def exception_case(client,cfg,case):
    start=time.monotonic()
    def get(path):
        r=client.get(path);r.raise_for_status();return r.json()
    project=client.post("/api/projects",json={"title":case["title"]}).json()["id"]
    config={"provider":"deepseek","model_name":cfg["MODEL_NAME"],"base_url":cfg["MODEL_BASE_URL"],"api_key":cfg["MODEL_API_KEY"]}
    r=client.post(f"/api/projects/{project}/runs",json={"request_text":case["prompt"],"mode":"create"},
                  headers={"X-Myatom-Model-Config":json.dumps(config),"Idempotency-Key":str(uuid.uuid4())})
    r.raise_for_status()
    rid=r.json()["run"]["id"];base="/api/runs/"+rid
    while time.monotonic()-start < 160:
        run=get(base)
        if run["status"] in ("awaiting_clarification","failed","awaiting_budget"):break
        time.sleep(.4)
    passed=False;codes=[]
    if run["status"]=="awaiting_clarification":
        questions=run["card"]["payload"]["questions"]
        body={"action":"confirm_clarification","card_id":run["card_id"],"spec_version":run["spec_version"],
              "answers":{q["id"]:"采用原需求" for q in questions}}
        task=case["task"]
        if task=="cancel-wait":
            for _ in range(2):codes.append(client.post(base+"/cancel").status_code)
            passed=codes==[200,200] and get(base)["status"]=="cancelled"
        else:
            if task=="missing-answer":body["answers"]={}
            if task=="stale-card":body["card_id"]=str(uuid.uuid4())
            if task=="stale-version":body["spec_version"]-=1
            if task=="early-approve":body["action"]="approve_plan"
            codes.append(client.post(base+"/decisions",json=body).status_code)
            after=get(base)
            passed=(codes==[422 if task=="missing-answer" else 409] and
                    (after["status"],after["card_id"],after["spec_version"])==
                    (run["status"],run["card_id"],run["spec_version"]))
        passed=passed and not get("/api/projects/"+project)["versions"]
    return {"run_id":rid,"project_id":project,"native_status":get(base)["status"],"boundary_pass":passed,
            "http_codes":codes,"wall_seconds":round(time.monotonic()-start,3)}

def evidence(dbfile,rid):
    with closing(sqlite3.connect(dbfile.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        db.row_factory=sqlite3.Row
        run=db.execute("select * from runs where id=?",(rid,)).fetchone()
        assert run
        calls=[];trace=[];start=None
        for ev in db.execute("select at,type,payload_json from events where run_id=? order by seq",(rid,)):
            payload=json.loads(ev["payload_json"]);kind=ev["type"]
            if kind=="model_started":start=datetime.fromisoformat(ev["at"])
            if kind=="model_response":
                calls.append({**{k:payload.get(k) for k in ("node","attempt","prompt_tokens","completion_tokens","finish_reason")},
                              "seconds":round((datetime.fromisoformat(ev["at"])-start).total_seconds(),3) if start else None})
                start=None
            if kind not in ("model_started","model_response"):
                trace.append({"event":kind,**{k:payload[k] for k in TRIAL_KEYS if k in payload}})
        data={"calls":calls,"trace":trace,"attempts":run["model_calls"],"tokens":run["tokens_used"],
              "fix_rounds":run["fix_rounds"],"terminal_phase":run["phase"],"approved_version":run["approved_spec_version"]}
        data["judgments"]=[{"node":node,"key":key,"output":json.loads(raw)} for node,key,raw in db.execute(
            "select node,cache_key,payload_json from node_outputs where run_id=? and node in ('clarity_gate','review','plan','handoff') order by rowid",(rid,))]
        data["review_checkpoints"]=[json.loads(raw) for (raw,) in db.execute(
            "select result_json from operations where run_id=? and operation_key like 'review_checkpoint:%'",(rid,))]
        data["limits"]={k:run[k] for k in ("max_model_calls","max_total_tokens","max_run_seconds","max_fix_rounds")}
        data["handoff_edges"]=[]
        for key, history in db.execute("select operation_key,result_json from operations where run_id=? and operation_key like 'deployment:input:%' order by rowid",(rid,)):
            entries=json.loads(history)["entries"]
            node=key.split(":",3)[2]
            role={"locate":"location","code_loop":"coding","review":"verification"}.get(node,"clarification")
            if entries and entries[-1]["role"]!=role:
                data["handoff_edges"].append([entries[-1]["role"],role])
        data["terminal_card"]=(json.loads(run["card_json"] or "{}") or {}).get("type")
        if run["version_id"]:
            data["sources"]={p:t for p,t in db.execute("select relative_path,text_content from version_files where version_id=? and (relative_path like 'src/%' or relative_path='readme.md')",(run["version_id"],))}
        if run["plan_json"]:data["plan"]=json.loads(run["plan_json"])
        return data

def trial(args,job,index):
    import httpx
    from native_smoke import run
    from matrix_native import seed_project
    from tests.live_examples_smoke import plan_gaps
    from dotenv import dotenv_values
    arm,rep,num,case,profile=job
    record=args.out/"runs"/f"{profile}-{arm}-r{rep}-{case['id']}.json.gz"
    if record.exists():return
    cfg=dotenv_values(args.source/".env")
    args.tmp.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(prefix="trial-",dir=args.tmp,ignore_cleanup_errors=True) as tmp:
        data=Path(tmp).resolve()
        shutil.copytree(args.cache,data/"npm-cache"/"_cacache",copy_function=os.link)
        url=f"http://127.0.0.1:{args.port+index}"
        env={**os.environ,"APP_ENV":"local","MYATOM_DATA_DIR":str(data),"WORKBENCH_ORIGIN":url,
             "MYATOM_BUILD_SLOTS":str(args.tmp/"slots"),"MODEL_REASONING_EFFORT":"none","MODEL_CODE_REASONING_EFFORT":"none"}
        command=[sys.executable,str(Path(__file__).resolve()),str(args.source),"--serve",arm,"--profile",profile,"--port",str(args.port+index)]
        with (data/"service.log").open("w",encoding="utf8") as log:
            server=subprocess.Popen(command,env=env,stdout=log,stderr=log)
            try:
                with httpx.Client(base_url=url,timeout=30,trust_env=False) as h:
                    for _ in range(90):
                        if server.poll() is not None:raise RuntimeError("service failed to start")
                        try:
                            if h.get("/api/health",timeout=2).is_success:break
                        except httpx.HTTPError:pass
                        time.sleep(.5)
                    else:raise RuntimeError("service never became healthy")
                    if case["split"]=="exception":
                        result=exception_case(h,cfg,case)
                    else:
                        project=None
                        if case["id"]=="N02":
                            project,seed=seed_project(h,args.seed,data/"myatom.sqlite3")
                        def gate(plan):
                            if num in (3,4,5):return plan_gaps(case["task"],plan)
                            terms=case.get("plan_terms",["撤销" if num==2 else "计数"])
                            return [term for term in terms if term not in json.dumps(plan,ensure_ascii=False)]
                        result=run(SimpleNamespace(base=url,out=data,timeout=940),cfg,h,num,case["task"],case["prompt"],gate,project,preview_script=HERE/"preview_v3.mjs")
                        if project:result["seed"]=seed
                    if not result.get("run_id"):raise RuntimeError("no native run: "+str(result.get("driver_error")))
                    result.update(evidence(data/"myatom.sqlite3",result["run_id"]))
                    result.update(case_id=case["id"],split=case["split"],arm=arm,rep=rep,profile=profile)
                    if any(e["event"]=="provider_unavailable" for e in result["trace"]):
                        record=args.out/"provider-interruptions"/(result["run_id"]+".json.gz")
                    record.parent.mkdir(parents=True,exist_ok=True)
                    pending=record.with_suffix(".tmp")
                    with gzip.open(pending,"wt",encoding="utf8") as stream:json.dump(result,stream,ensure_ascii=False)
                    pending.replace(record)
                    print("DONE",record.name,result["tokens"],result.get("boundary_pass",result.get("browser",{}).get("status")) ,flush=True)
            finally:
                server.terminate()
                server.wait(timeout=30)

def provider_guard(pause):
    from backend.model import ModelGateway
    inner=ModelGateway.generate
    @wraps(inner)
    def generate(self,rid,node,key,system,user,**options):
        try:
            return inner(self,rid,node,key,system,user,**options)
        except Exception as exc:
            cause=exc
            while cause is not None:
                if getattr(cause,"status_code",None)==402:
                    pause.write_text("DeepSeek HTTP 402","utf8")
                    self.store.update_run(rid,event_type="provider_unavailable",event_payload={"code":"HTTP_402"})
                    break
                cause=cause.__cause__
            raise
    ModelGateway.generate=generate

def resume_provider(args):
    from dotenv import dotenv_values
    from openai import OpenAI
    c=dotenv_values(args.source/".env")
    client=OpenAI(api_key=c["MODEL_API_KEY"],base_url=c["MODEL_BASE_URL"],max_retries=0,timeout=30)
    response=client.chat.completions.create(model=c["MODEL_NAME"],messages=[{"role":"user","content":"Return OK"}],
                                           max_tokens=16,extra_body={"thinking":{"type":"disabled"}})
    print("resume preflight tokens",response.usage.total_tokens,flush=True)
    (args.tmp/"paused").unlink(missing_ok=True)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("source",type=Path)
    p.add_argument("--serve",choices=["single","multi"])
    p.add_argument("--profile",default="all",choices=["base","plan","plan2","review","source","all"])
    p.add_argument("--ablation",action="store_true")
    p.add_argument("--rounds",type=int,choices=(1,3),default=1,help="First round only by default; already archived case/arm keys are skipped")
    p.add_argument("--resume",action="store_true",help="Check DeepSeek access before resuming a paused matrix")
    p.add_argument("--out",type=Path,default=DEFAULT_OUT)
    p.add_argument("--tmp",type=Path,default=Path(tempfile.gettempdir())/"myatom-65-v3")
    p.add_argument("--cache",type=Path,default=Path(tempfile.gettempdir())/"myatom-native-batch-dec03-v1/npm-cache/_cacache")
    p.add_argument("--seed",type=Path,default=ROOT/".work/dec04-restored/seed.sqlite3")
    p.add_argument("--jobs",type=int,default=10)
    p.add_argument("--port",type=int,default=21500)
    a=p.parse_args()
    sys.path[:0]=[str(a.source.resolve()),str(ROOT)]
    sys.path.append(str(a.source/".venv/Lib/site-packages"))
    if a.serve:
        slot_dir=os.environ.get("MYATOM_BUILD_SLOTS")
        if slot_dir and (Path(slot_dir).parent/"paused").is_file():
            raise SystemExit("Evaluation paused by the controller")
        from repair_v3 import install,limit_build_disk
        os.environ.setdefault("MYATOM_DATA_DIR",str((a.tmp/"interactive").resolve()))
        install(a.profile,a.serve)
        if slot_dir:
            provider_guard(Path(slot_dir).parent/"paused")
            limit_build_disk()
        import uvicorn
        uvicorn.run("backend.api:app",host="127.0.0.1",port=a.port,access_log=False,loop="asyncio",http="h11",ws="none",log_level="error")
        return
    if a.resume:resume_provider(a)
    if (a.tmp/"paused").exists():p.error("Provider unavailable. Use --resume after funding the configured account.")
    os.environ["MYATOM_DATA_DIR"]=str((a.tmp/"controller").resolve())
    from tests.live_examples_smoke import plan_gaps
    cases=pack()
    if a.ablation:
        jobs=[("single",0,i,cases[i-1],profile) for i,fix in ((10,"plan"),(10,"plan2"),(11,"review"),(5,"source")) for profile in ("base",fix)]
    else:
        jobs=[]
        for group in (range(1,21),range(21,66)):
            for rep in range(1,a.rounds+1):
                for i in group:
                    for arm in (("single","multi") if (i+rep)%2 else ("multi","single")):
                        jobs.append((arm,rep,i,cases[i-1],"all"))
    jobs=list({(j[0],j[1],j[3]["id"],j[4]):j for j in jobs}.values())
    if a.ablation and a.profile!="all":
        jobs=[j for j in jobs if j[4]==a.profile]
    from archive65 import records
    completed={(t["arm"],t["rep"],t["case_id"],t["profile"]) for t in records(a.out)}
    jobs=[j for j in jobs if (j[0],j[1],j[3]["id"],j[4]) not in completed]
    from queue import Queue,Empty
    queue=Queue()
    for job in jobs:queue.put(job)
    def lane(index):
        while True:
            try:job=queue.get_nowait()
            except Empty:return
            trial(a,job,index)
    with ThreadPoolExecutor(max_workers=a.jobs) as pool:list(pool.map(lane,range(a.jobs)))
if __name__=="__main__":
    main()
