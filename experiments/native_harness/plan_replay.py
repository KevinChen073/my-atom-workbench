"""Run native Plan validation on frozen single-agent outputs, swapping one adapter at a time."""
import argparse,json,sqlite3,sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock,patch
from harness import canonical_plan

def main():
    ap=argparse.ArgumentParser();ap.add_argument('source',type=Path);ap.add_argument('dbroot',type=Path);ap.add_argument('output',type=Path);a=ap.parse_args()
    sys.path.insert(0,str(a.source.resolve()))
    from backend import workflow as w
    original=w.normalize_plan
    jobs=[]
    for db in sorted(a.dbroot.glob('r?-lane?/myatom.sqlite3')):
        with sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True) as c:
            for rid,request,base,approved in c.execute("select id,request_text,base_version_id,approved_spec_version from runs"):
                if base:continue
                outputs=c.execute("select cache_key,payload_json from node_outputs where node='plan' and run_id=? order by cache_key desc",(rid,)).fetchall()
                if not outputs:continue
                hist=[{'answer':ans} for row, in c.execute("select payload_json from decisions where run_id=? and action='confirm_clarification' order by created_at",(rid,)) for ans in json.loads(row).get('answers',{}).values()]
                jobs.append((rid,request,hist,json.loads(outputs[0][1]),None, bool(approved)))
    simple={'features':['显示公告'],'acceptance':['发布后刷新读回'],'data_model':['通过 localStorage 保存标题'],'business_data':{'required':True,'fields':['标题']}}
    for name,extra,ok in [('array',{},True),('object',{'data_model':{'store':'localStorage','field':'标题'}},True),('exclude_sql',{'limitations':['不设计服务端业务 CRUD、SQL、缓存、外部接口或第三方库']},True),('use_sql',{'tasks':['使用 SQL 存储']},False),('contrast_sql',{'limitations':['不设计缓存但使用 SQL 存储']},False),('missing_storage',{'data_model':['仅保存在内存']},False),('object_sql',{'data_model':{'storage':'SQL'}},False),('oversize',{'data_model':{'x':'a'*400}},False)]:
        jobs.append((name,'发布后刷新读回保存到 localStorage 的公告',[],dict(simple,**extra),ok,None))
    rows=[]
    for name,shape,negation in [('H0',False,False),('H1',True,False),('H2',False,True),('H12',True,True)]:
        def normalize(raw):return original(canonical_plan(raw,shape=shape,negation=negation))
        with patch.object(w,'normalize_plan',normalize):
            for token,req,hist,raw,gold,approved in jobs:
                f=MagicMock();f.store.get_run.return_value={};f.model.generate.return_value=raw
                try:
                    w.Workflow.plan(f,{'run_id':token,'spec_version':0,'request_text':req,'clarification_history':hist});passed=True;error=None
                except w.PlanValidationError as exc:passed=False;error=str(exc)
                rows.append({'arm':name,'sample':token,'expected':gold,'historical_approved':approved,'pass':passed,'error':error})
    a.output.write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows),'utf8')
    for name in ('H0','H1','H2','H12'):
        s=[r for r in rows if r['arm']==name];print(name,[(kind,sum(r['pass'] for r in s if r['expected']==kind),sum(r['expected']==kind for r in s)) for kind in (True,False,None)])
if __name__=='__main__':main()
