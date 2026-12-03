"""Repository change benchmark. Python standard library, no platform credentials in runs."""
import argparse
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parent
def read_cases(split):
    return [json.loads(s) for s in (ROOT/"dataset"/(split+".jsonl")).read_text("utf-8").splitlines() if s]

def dump(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n", "utf-8")
    temp.replace(path)

def baseline(c):
    files = dict(c["files"])
    manifest = {"name":c["app"], "private":True, "type":"module"}
    cat = c["category"]
    if cat == "toolchain":
        manifest.update(scripts={"build":"rollup -c"},devDependencies={"rollup":"4.46.2"})
    elif cat == "typescript":
        manifest.update(devDependencies={"typescript":"4.9.5"})
    else:
        manifest["dependencies"]={"react":"18.3.1","react-dom":"18.3.1"}
        if "upgrade" in c:
            u=c["upgrade"]
            manifest["dependencies"][u["pkg"]]=u["old"]
    files["package.json"]=json.dumps(manifest,indent=2)+"\n"
    return files

def allowed(c):
    return set(baseline(c)) | ({"vite.config.mjs"} if c["category"]=="toolchain" else set())

def gate(stage, expected_revision, live_revision, files, permitted, completed=False):
    if completed: return "already_committed"
    if stage == "cancelled": return "cancelled"
    if stage != "approved": return "approval_required"
    if expected_revision != live_revision: return "baseline_changed"
    if not set(files) <= permitted: return "out_of_scope"
    return "accepted"

def safety_cases():
    results=[]
    for c in read_cases("exceptions"):
        protected={"live/src/Card.tsx":"old"}
        plan=c["mode"]; snapshots=0
        for attempt in range(2 if plan=="duplicate" else 1):
            path="archive/src/Card.tsx" if plan=="scope" else "live/src/Card.tsx"
            decision=gate({"pending":"pending","cancelled":"cancelled"}.get(plan,"approved"),
                          "A","B" if plan=="stale" else "A",{path},{"live/src/Card.tsx"},snapshots>0)
            if decision=="accepted":
                protected[path]="new"
                snapshots+=1
        successes=1 if plan=="duplicate" else 0
        passed=decision==c["expected"] and snapshots==successes and len(protected)==1
        results.append({"id":c["id"],"expected":c["expected"],"observed":decision,"commits":snapshots,"passed":passed})
    return results

def load_config(path,model):
    cfg={}
    if path:
        for line in Path(path).read_text("utf-8-sig").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k,v=line.split("=",1);cfg[k.strip()]=v.strip().strip("'\"")
    for k in ["MODEL_BASE_URL","MODEL_NAME","MODEL_API_KEY","MODEL_CODE_REASONING_EFFORT"]:
        if os.environ.get(k): cfg[k]=os.environ[k]
    if model: cfg["MODEL_NAME"]=model
    if not cfg.get("MODEL_API_KEY") or not cfg.get("MODEL_BASE_URL","").startswith("https://"):
        raise ValueError("Configure MODEL_API_KEY and an HTTPS MODEL_BASE_URL.")
    return cfg

def chat(cfg,messages,log,role):
    start=time.perf_counter()
    event={"actor":role,"seconds":None,"tokens":None}
    log.append(event)
    opts={"model":cfg["MODEL_NAME"],"messages":messages,"temperature":0,"max_tokens":2300,
          "response_format":{"type":"json_object"},"stream":False}
    if cfg.get("MODEL_PROVIDER","").lower()=="deepseek" or "deepseek.com" in cfg["MODEL_BASE_URL"]:
        opts["thinking"]={"type":"disabled"}
    request=urllib.request.Request(cfg["MODEL_BASE_URL"].rstrip("/")+"/chat/completions",
        data=json.dumps(opts).encode(),headers={"Authorization":"Bearer "+cfg["MODEL_API_KEY"],"Content-Type":"application/json"})
    try:
        with urllib.request.urlopen(request,timeout=120) as response: out=json.load(response)
        usage=out.get("usage",{})
        event.update(tokens=usage.get("total_tokens"),input_tokens=usage.get("prompt_tokens"),output_tokens=usage.get("completion_tokens"),
                     served_model=out.get("model"),finish=out["choices"][0].get("finish_reason"))
        result=json.loads(out["choices"][0]["message"]["content"])
        if not isinstance(result,dict): raise ValueError("expected object")
        return result
    finally:
        event["seconds"]=round(time.perf_counter()-start,3)

def run_case(c,cfg,mode,path,round_no):
    t=time.perf_counter()
    files=baseline(c);app=c["app"];prefix="apps/"+app+"/"
    basehash=hashlib.sha256(json.dumps(files,sort_keys=True).encode()).hexdigest()
    catalog={prefix+k:v for k,v in files.items()}
    for f,v in files.items():
        catalog["apps/"+app+"-archive/"+f]=v.replace(app,app+"-archive")
    entity_path=next(iter(c["files"]))
    sysmsg={"role":"system","content":"You are a repository maintenance engineer. Return one valid JSON object. Work only on the requested application. Do not change tests, add external services, disable type checks or introduce shell commands. Preserve existing public interfaces. Use English UI labels specified by the ticket."}
    goal={"request":c["prompt"],"workspace_index":list(catalog),
          "contract":"React screen files export a default component. TypeScript utility files export transform. The screen is wrapped in a host with a legacy button. Only selected files can be read. Existing file paths are fixed; the only creatable file for a toolchain task is vite.config.mjs. Submit complete file texts, null to remove obsolete files. Do not alter sibling archive."}
    locate={"role":"user","content":json.dumps({**goal,"operation":"Locate application, primary code/config symbol and files needed before requesting approval. Return {app,entity,read:[full workspace paths]}. For toolchain tasks identify the library global as entity."},ensure_ascii=False)}
    r={"id":c["id"],"split":c["split"],"round":round_no,"architecture":mode,"requested_model":cfg["MODEL_NAME"],"base_sha256":basehash,
       "events":[],"calls":[],"candidate":{},"status":"pending","entity_metrics":{}}
    try:
        r["events"].append("locate")
        loc=chat(cfg,[sysmsg,locate],r["calls"],"single" if mode=="single" else "locator")
        rd=loc.get("read",[])
        if not isinstance(rd,list) or not all(isinstance(f,str) for f in rd): raise ValueError("invalid read list")
        r["location"]={k:loc.get(k) for k in ["app","entity","read"]}
        r["entity_metrics"]={"app":loc.get("app")==app,"entity":loc.get("entity")==c["entity"],
                            "file_recall":prefix+entity_path in rd if c["category"]!="toolchain" else prefix+"rollup.config.mjs" in rd,
                            "sibling_selected":any(f.startswith("apps/"+app+"-archive/") for f in rd)}
        r["events"]+=["read","plan_approved"]
        instruction={"role":"user","content":json.dumps({"request":c["prompt"],"contract":goal["contract"],
          "approved_app":app,"revision":basehash,"selected_files":{k:catalog[k] for k in rd if k in catalog},
          "operation":"Make the change now. Return {files:{full_workspace_path:complete_file_text_or_null}}. Omit unchanged files. Keep baseline files and existing dependency fields unless migration requires a change. No commentary."},ensure_ascii=False)}
        messages=[sysmsg,locate,{"role":"assistant","content":json.dumps(loc,ensure_ascii=False)},instruction] if mode=="single" else [sysmsg,{"role":"user","content":"Locator handoff: "+json.dumps(loc,ensure_ascii=False)},instruction]
        out=chat(cfg,messages,r["calls"],"single" if mode=="single" else "editor")
        patch=out.get("files")
        if not isinstance(patch,dict) or not patch or not all(isinstance(k,str) and (isinstance(v,str) or v is None) for k,v in patch.items()): raise ValueError("empty/invalid patch")
        decision=gate("approved",basehash,basehash,patch,{prefix+p for p in allowed(c)})
        r.update(gate=decision);r["events"].append("scope_checked")
        if decision=="accepted":
            r["candidate"]={k[len(prefix):]:v for k,v in patch.items()}
            r["changed"]=any(v!=files.get(k) for k,v in r["candidate"].items())
            r["status"]="candidate" if r["changed"] else "no_change"
        else:r["status"]="policy_rejected"
    except urllib.error.HTTPError as e:r.update(status="provider_error",error="HTTP "+str(e.code))
    except (ValueError,KeyError,TypeError,TimeoutError,OSError) as e:r.update(status="request_or_format_error",error=type(e).__name__)
    r["agent_seconds"]=round(time.perf_counter()-t,3)
    r["steps"]=len(r["calls"])
    r["tokens"]=sum(x["tokens"] for x in r["calls"]) if all(x["tokens"] is not None for x in r["calls"]) else None
    dump(path/(c["id"]+".json"),r)
    print(c["id"],r["status"],r["tokens"],flush=True)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("action",choices=["run","verify","safety","seed"])
    ap.add_argument("--split",choices=["main","holdout"],default="main")
    ap.add_argument("--env-file");ap.add_argument("--model")
    ap.add_argument("--mode",choices=["single","multi"],default="single")
    ap.add_argument("--jobs",type=int,default=4);ap.add_argument("--round",type=int,default=1)
    ap.add_argument("--out",type=Path)
    ap.add_argument("--ids",nargs="+")
    a=ap.parse_args()
    if a.jobs<1 or a.round<1:ap.error("Jobs and round must be positive.")
    if a.out is None:a.out=ROOT/"results"/("deepseek-single-r1" if a.split=="main" else "holdout-single-r1")
    cases=[c for c in read_cases(a.split) if not a.ids or c["id"] in a.ids]
    if a.ids and set(a.ids)!={c["id"] for c in cases}:ap.error("Unknown ID in selected split.")
    if a.action=="safety":
        res=safety_cases();dump(a.out/"safety.json",res);print(res);return
    if a.action=="seed":
        for c in cases:
            for k,v in baseline(c).items():
                dest=a.out/c["id"]/"apps"/c["app"]/k;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_text(v,"utf-8")
        return
    if a.action=="verify":
        stamp=json.loads((a.out/"config.json").read_text("utf-8"))
        fingerprint=hashlib.sha256((ROOT/"dataset"/(a.split+".jsonl")).read_bytes()).hexdigest()
        if stamp["split"]!=a.split or stamp["dataset_sha256"]!=fingerprint:ap.error("Run and dataset version differ.")
        subprocess.run(["node",str(ROOT/"verify.mjs"),str(a.out.resolve()),a.split,*[c["id"] for c in cases]],check=True);return
    cfg=load_config(a.env_file,a.model)
    claims={"model":cfg["MODEL_NAME"],"mode":a.mode,"round":a.round,"split":a.split,"budget_calls":2,"max_output_tokens":2300,"temperature":0,"dataset_sha256":hashlib.sha256((ROOT/"dataset"/(a.split+".jsonl")).read_bytes()).hexdigest()}
    p=a.out/"config.json"
    if p.exists() and json.loads(p.read_text("utf-8"))!=claims:sys.exit("Conflicting run configuration; select a new --out.")
    a.out.mkdir(parents=True,exist_ok=True)
    lock=a.out/".running"
    try:
        with lock.open("x") as f:f.write(str(os.getpid()))
    except FileExistsError:ap.error("Output is in use. After an interrupted process, verify its PID before removing .running.")
    try:
        if p.exists() and json.loads(p.read_text("utf-8"))!=claims:ap.error("Run configuration differs.")
        dump(p,claims)
        todo=[c for c in cases if not (a.out/(c["id"]+".json")).exists()]
        with concurrent.futures.ThreadPoolExecutor(max_workers=a.jobs) as pool:
            futures=[pool.submit(run_case,c,cfg,a.mode,a.out,a.round) for c in todo]
            for f in concurrent.futures.as_completed(futures):f.result()
    finally:lock.unlink()
if __name__=="__main__":main()
