"""Meter fixed handoff payloads using reported input usage. No agent quality scoring."""
import argparse,json,sqlite3,sys,tempfile,uuid
from dataclasses import replace
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

def main():
 p=argparse.ArgumentParser();p.add_argument('source',type=Path);p.add_argument('history',type=Path);p.add_argument('out',type=Path);a=p.parse_args()
 sys.path.insert(0,str(a.source.resolve()))
 from backend.store import Store
 from backend.settings import Settings
 from backend.model import ModelGateway
 from backend.model_credentials import ModelCredentials
 store=Store(Path(tempfile.mkdtemp(prefix='atom-context-'))/'meter.sqlite3');cfg=replace(Settings(),model_reasoning_effort='none')
 gw=ModelGateway(cfg,store);creds=ModelCredentials('deepseek',cfg.model_api_key,cfg.model_base_url,cfg.model_name)
 js=lambda v:json.dumps(v,ensure_ascii=False,separators=(',',':'))
 jobs=[]
 with sqlite3.connect(a.history.resolve().as_uri()+'?mode=ro',uri=True) as db:
  for n,task in [(7,'bulletin'),(10,'book-search')]:
   rid,req,plan=db.execute('select r.id,r.request_text,r.plan_json from runs r join projects p on p.id=r.project_id where p.title=?',(f'命令行试跑 {n} {task}',)).fetchone()
   def lookup(node,k):
    return json.loads(db.execute('select payload_json from node_outputs where run_id=? and node=? and cache_key=?',(rid,node,k)).fetchone()[0])
   qa=lookup('clarify','card1-rev0-c0');draft=lookup('code_loop','candidate-1-draft')['files'];plan=json.loads(plan)
   request={'request':req};spec={'approved_plan':plan};candidate={'candidate':draft}
   lean=[request,dict(**request,**spec),dict(**request,acceptance=plan['acceptance'],**candidate)]
   history=[{},dict(clarification=qa,plan_transcript=plan),dict(clarification=qa,plan_transcript=plan,coder_input=lean[1])]
   for arm,wide,extra in [('single_lean',False,False),('multi_lean',False,False),('multi_wide',True,False),('multi_extra',False,True),('multi_both',True,True)]:
    for i,role in enumerate(['planner','coder','reviewer']):
     context=dict(lean[i])
     if wide and i:context['previous_transcript']=history[i]
     jobs.append((rid,n,arm,role,('delivery' if arm=='single_lean' else role),js(context)))
     if extra and i:
      jobs.append((rid,n,arm,'relay_before_'+role,'coordinator',js(context)))
 def test(job):
  source,n,arm,stage,role,payload=job
  pid=store.create_project('eval','payload meter')['id'];rid=store.create_run(pid,'payload meter',str(uuid.uuid4()))[0]['id'];gw.configure_run(rid,creds)
  try:
   gw.generate(rid,'payload_meter','one','你的角色为 '+role+'。本次为冻结输入的计量测试，仅读取材料，返回 JSON {"ok":true}。',payload,max_tokens=512)
  finally:gw.release_run_credentials(rid)
  with sqlite3.connect(store.path) as c:
   es=[json.loads(s) for s, in c.execute("select payload_json from events where run_id=? and type='model_response' order by seq",(rid,))]
  return dict(source_run=source,case_id=f'N{n:02}',arm=arm,stage=stage,run_id=rid,calls=len(es),input=sum(e['prompt_tokens'] for e in es),output=sum(e['completion_tokens'] for e in es))
 with ThreadPoolExecutor(max_workers=5) as pool:rows=list(pool.map(test,jobs))
 a.out.write_text(''.join(js(r)+'\n' for r in rows),'utf8')
 print({arm:sum(r['input'] for r in rows if r['arm']==arm) for arm in sorted({r['arm'] for r in rows})})
if __name__=='__main__':main()
