"""Paired pre-retrieval router experiment. Only the query and active project hint reach the router."""
import argparse, collections, json, math, re, sys, tempfile, uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

FIXTURE=Path(__file__).with_name('fixtures.json')
INTENTS=('read','edit','create')
APPS=('bulletin','orders','table','timer')
SYSTEM="""你是 MYATOM 的廉价前置路由器。只返回 JSON 对象，字段 ask(boolean),intent(read/edit/create),app(bulletin/orders/table/timer)。read=咨询现有行为；edit=修改现有项目，包括新增字段或功能；create=另建独立应用。app 是公告内容、订单点餐、表格数据、计时或回合游戏。项目提示仅代表当前打开的项目，用户可以另起应用。判断最终请求动作，区分背景、否定和引用。如果缺少关键信息无法唯一确定这两个标签或用户要求先确认，用 ask=true,intent=null,app=null。否则 ask=false。无需解释。"""
def rule(q):
 s=q['query']
 explicit_ask=bool(re.search('还没决定|没有可用|那个功能',s))
 # Only bypass the model for unambiguous, single-action signals plus an app anchor.
 signals={k:bool(re.search(rx,s)) for k,rx in [('read','如何|只想了解|只要解释|先了解|想知道|先讲|功能说明'),('edit','修一下|修成|请直接改|帮我在|给现在|给当前|请给'),('create','从空白|从零|新建一个独立|另起一个|从头搭|全新的|另做一套')]}
 apps=[k for k,rx in [('bulletin','公告|通知'),('orders','点单|点餐|订单|菜单|取餐|购物车|配送'),('table','表格|排班表|库存表|值班表|座位表|报表'),('timer','番茄钟|计时|倒计时|回合|点击游戏')] if re.search(rx,s)]
 app=(apps[0] if len(apps)==1 else None) if apps else q.get('project')
 acts=[k for k,v in signals.items() if v]
 certain=bool(explicit_ask or (len(acts)==1 and app and len(apps)<=1))
 if explicit_ask:return {'ask':True},certain
 intent=next((k for k in ('read','create','edit') if signals[k]),'edit' if q['project'] else 'create')
 return ({'ask':False,'intent':intent,'app':app} if app else {'ask':True}),certain
def tokens(s):
 units=re.findall(r'[a-z0-9]+|[\u4e00-\u9fff]',s.lower())
 return collections.Counter(units+[''.join(t) for t in zip(units,units[1:])])
def ranked(q,docs,route=None):
 if route and route.get('ask'):return []
 keys=tokens(q['query']);docs_t=[tokens(d['text']) for d in docs];N=len(docs)
 df=collections.Counter(w for dt in docs_t for w in dt)
 avg=sum(sum(x.values()) for x in docs_t)/N
 def score(i):
  d=docs[i];t=docs_t[i];norm=1.2*(.25+.75*sum(t.values())/avg)
  bm=sum(math.log(1+(N-df[w]+.5)/(df[w]+.5))*t[w]*2.2/(t[w]+norm) for w in keys if w in t)
  hint=1 if q['project']==d['app'] else 0
  boost=0 if not route else 5*(d['app']==route['app'])+5*(d['intent']==route['intent'])
  return bm+hint+boost
 return [docs[i]['id'] for i in sorted(range(N),key=lambda i:(-score(i),docs[i]['id']))[:2]]
def main():
 ap=argparse.ArgumentParser();ap.add_argument('source',type=Path);ap.add_argument('out',type=Path);a=ap.parse_args();a.out.mkdir(parents=True,exist_ok=True)
 sys.path.insert(0,str(a.source.resolve()))
 from backend.store import Store
 from backend.settings import Settings
 from backend.model import ModelGateway
 from backend.model_credentials import ModelCredentials
 ds=json.loads(FIXTURE.read_text('utf8'));queries=ds['cases'];docs=ds['docs']
 db=Store(Path(tempfile.mkdtemp(prefix='myatom-router-'))/'router.sqlite3');settings=replace(Settings(),model_reasoning_effort='none')
 gw=ModelGateway(settings,db);cred=ModelCredentials('deepseek',settings.model_api_key,settings.model_base_url,settings.model_name)
 def call(args):
  rep,q=args;project=db.create_project('experiment','router');rid=db.create_run(project['id'],q['query'],str(uuid.uuid4()))[0]['id'];gw.configure_run(rid,cred)
  e=None;pred=None
  try:
   raw=gw.generate(rid,'intent_route','v1',SYSTEM,json.dumps({'request':q['query'],'active_project_type':q['project']},ensure_ascii=False),max_tokens=512)
   if raw.get('ask') is True:pred={'ask':True}
   elif raw.get('ask') is False and raw.get('intent') in INTENTS and raw.get('app') in APPS:pred={k:raw[k] for k in ('ask','intent','app')}
   else:e='invalid_schema'
  except Exception as exc:e=type(exc).__name__
  finally:gw.release_run_credentials(rid)
  r=db.get_run(rid)
  return {'rep':rep,'id':q['id'],'run_id':rid,'prediction':pred,'error':e,'tokens':r['tokens_used'],'calls':r['model_calls']}
 rows=[]
 for rep in (1,2,3):
  with ThreadPoolExecutor(max_workers=6) as pool:rows.extend(pool.map(call,[(rep,q) for q in queries]))
  (a.out/'model.jsonl').write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in rows),'utf8')
  print(rep,len(rows),sum(x['tokens'] for x in rows),flush=True)
 assert len(rows)==84
 Q={q['id']:q for q in queries};items=[]
 for m in rows:
  q=Q[m['id']];gold=q['gold'];rule_pred,certain=rule(q)
  for arm in ['direct','rule','model','hybrid']:
   paid=arm=='model' or (arm=='hybrid' and not certain)
   pred=m['prediction'] if paid else rule_pred if arm in ('rule','hybrid') else None
   hits=[] if paid and not pred else ranked(q,docs,pred)
   correct=None if arm=='direct' else pred=={k:v for k,v in gold.items() if k!='doc'}
   items.append({'rep':m['rep'],'id':q['id'],'arm':arm,'pred':pred,'route_correct':correct,'gold_ask':gold['ask'],'top2':hits,'top1_correct':None if gold['ask'] else hits[:1]==[gold['doc']],'top2_correct':None if gold['ask'] else gold['doc'] in hits,'correct_action':(pred=={'ask':True} if gold['ask'] else hits[:1]==[gold['doc']]),'tokens':m['tokens'] if paid else 0,'calls':m['calls'] if paid else 0})
 (a.out/'paired.jsonl').write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in items),'utf8')
 def summarize(rs):
  ready=[r for r in rs if not r['gold_ask']];amb=[r for r in rs if r['gold_ask']]
  return {'n':len(rs),'ready':len(ready),'amb':len(amb),'route':sum(bool(r['route_correct']) for r in rs) if rs[0]['arm']!='direct' else None,'top1':sum(r['top1_correct'] for r in ready),'top2':sum(r['top2_correct'] for r in ready),'abstain_ok':sum(bool(r['correct_action']) for r in amb),'actions':sum(bool(r['correct_action']) for r in rs),'calls':sum(r['calls'] for r in rs),'tokens':sum(r['tokens'] for r in rs)}
 stats={k:summarize([r for r in items if r['arm']==k]) for k in ['direct','rule','model','hybrid']}
 per_rep={rep:{k:summarize([r for r in items if r['arm']==k and r['rep']==rep]) for k in stats} for rep in (1,2,3)}
 summary={'model':settings.model_name,'effort':settings.model_reasoning_effort,'arms':stats,'reps':per_rep,'model_errors':sum(bool(r['error']) for r in rows),'actual_billed_tokens':sum(r['tokens'] for r in rows)}
 (a.out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n','utf8');print(stats)
if __name__=='__main__':main()
