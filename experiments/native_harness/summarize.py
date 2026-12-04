"""Verify the paired matrix against native store events and generate reviewable results."""
import argparse,csv,json,math,random,sqlite3,statistics
from collections import Counter
from datetime import datetime
from pathlib import Path
def dump(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n','utf8')
def lines(p,items):p.write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in items),'utf8')
def table(p,rows):
 with p.open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def dist(values):
 a=sorted(values);return {'mean':round(statistics.mean(a),2),'median':round(statistics.median(a),2),'p95':a[math.ceil(len(a)*.95)-1]}
def aggregate(rows):
 return {'n':len(rows),**{k:sum(r[k] for r in rows) for k in ('passed','built','tokens','calls','responses','input_tokens','output_tokens','fix_rounds','reviewed','review_rework')},
 'cost_per_pass':round(sum(r['tokens'] for r in rows)/sum(r['passed'] for r in rows),1) if any(r['passed'] for r in rows) else None,
 'outcomes':dict(Counter(r['outcome'] for r in rows)),'stages':{stage:sum(r[stage] for r in rows) for stage in ('clarify','clarity_gate','plan','code_loop','review','locate','handoff') if stage in rows[0]},
 'timing':{k:dist([r[k] for r in rows]) for k in ('wall_seconds','native_seconds','model_seconds','calls','tokens')}}
def main():
 ap=argparse.ArgumentParser();ap.add_argument('work',type=Path);ap.add_argument('data',type=Path);ap.add_argument('out',type=Path);ap.add_argument('--deployment',action='store_true');a=ap.parse_args();out=a.out;out.mkdir(parents=True,exist_ok=True)
 stages=('clarify','clarity_gate','plan','code_loop','review')+(('locate','handoff') if a.deployment else ())
 dataset=[json.loads(s) for s in (Path(__file__).resolve().parents[2]/'dataset/myatom/v2/cases.jsonl').read_text('utf8').splitlines()]
 rows=[];calls=[];traces=[];seeds=[];started=[];ended=[];handoffs=[]
 for p in sorted(a.work.glob('*-r?-g?/[0-9][0-9].json')):
  arm,rep,group=p.parent.name.split('-');rep=int(rep[1:]);t=json.loads(p.read_text('utf8'));n=t['trial'];key={'arm':arm,'rep':rep,'case_id':f'N{n:02}'}
  with sqlite3.connect((a.data/p.parent.name/'myatom.sqlite3').resolve().as_uri()+'?mode=ro',uri=True) as db:
   db.row_factory=sqlite3.Row;r=db.execute('select * from runs where id=?',(t['run_id'],)).fetchone()
   assert r and r['tokens_used']==t['tokens'] and r['model_calls']==t['attempts']
   if a.deployment and arm=='multi':
    envelopes=db.execute("select operation_key,result_json from operations where run_id=? and operation_key glob 'deployment:input:*' order by rowid",(r['id'],))
    for op,raw in envelopes:
     _,_,stage,step=op.split(':',3)
     history=json.loads(raw)['entries']
     role={'locate':'location','review':'verification','code_loop':'coding'}.get(stage,'clarification')
     if not history or history[-1]['role']==role:continue
     received=db.execute("select 1 from node_outputs where run_id=? and node='handoff' and cache_key=?",(r['id'],stage+':'+step)).fetchone()
     completed=db.execute("select 1 from operations where run_id=? and operation_key=?",(r['id'],'deployment:output:'+stage+':'+step)).fetchone()
     handoffs.append({**key,'run_id':r['id'],'from_role':history[-1]['role'],'to_role':role,'step':step,
                      'history_stages':','.join(h['stage'] for h in history),
                      'history_chars':sum(len(h['input'])+len(h['output']) for h in history),
                      'handoff_json_cached':int(bool(received)),'receiving_work_completed':int(bool(completed))})
   start=None;secs=0;usage=Counter();trace=[];reviewed=rework=0;inp=answer=0;responses=0;terminal_node=''
   for ev in db.execute('select seq,at,type,payload_json from events where run_id=? order by seq',(r['id'],)):
    payload=json.loads(ev['payload_json']);typ=ev['type'];ts=datetime.fromisoformat(ev['at'])
    if typ=='model_started':start=ts
    if typ=='model_response':
     responses+=1;node=terminal_node=payload['node'];ip=payload['prompt_tokens'];op=payload['completion_tokens'];duration=(ts-start).total_seconds() if start else 0
     calls.append({**key,'call':responses,'node':node,'role':('single' if arm=='single' else 'reviewer' if node=='review' else 'coder' if node=='code_loop' else 'planner'),'input':ip,'output':op,'total':ip+op,'seconds':round(duration,3),'finish':payload.get('finish_reason')})
     if a.deployment and arm=='multi':
      calls[-1]['role']={'handoff':'handoff','locate':'location','code_loop':'coding','review':'verification'}.get(node,'clarification')
     inp+=ip;answer+=op;usage[node]+=ip+op;secs+=duration;start=None
    if typ=='experiment_review':reviewed+=1;rework+=int(payload.get('repair',False))
    if a.deployment and typ=='budget_exceeded':
     trace.append({'seq':ev['seq'],'event':typ,'kind':payload.get('kind')})
    if typ in ('plan_validation_failed','source_validation_failed','model_error','model_output_issue','experiment_review','business_data_check','build_harness','failed','version_saved','build_diagnosis','clarity_result'):
     trace.append({'seq':ev['seq'],'event':typ,**{k:payload[k] for k in ('reason_code','category','decision','repair','file','ok','complete','stop_code') if k in payload}})
   assert sum(usage.values())==r['tokens_used'] and 'unknown' not in usage
   if n==2:
    seed=json.loads((p.parent/'fixture.json').read_text('utf8'));fr=db.execute('select model_calls,tokens_used,version_id from runs where id=?',(seed['fixture_run'],)).fetchone()
    assert r['base_version_id']==seed['restored']==fr['version_id'] and not(fr['model_calls'] or fr['tokens_used'])
    seeds.append({**key,**seed})
   browser=t.get('browser') or {};built=bool(t.get('build_ok') and t.get('version_id')==r['version_id'] and r['version_id'])
   passed=browser.get('status')=='sample_checks_passed';assert not passed or built
   outcome='passed' if passed else 'browser' if built else t.get('stop_reason') or r['status']
   if outcome=='failed':outcome='failed:'+terminal_node
   if outcome=='awaiting_repair':
    last=next((x for x in reversed(trace) if x['event'] in ('source_validation_failed','business_data_check','build_diagnosis')),None)
    if last:outcome+=':'+last['event']
   if t.get('driver_error'):outcome='driver:'+t['driver_error']
   rows.append({**key,'title':dataset[n-1].get('title') or dataset[n-1]['task'],'run_id':r['id'],'version_id':r['version_id'],'outcome':outcome,'built':int(built),'passed':int(passed),'browser_stop':browser.get('stopped_at'),'calls':r['model_calls'],'responses':responses,'tokens':r['tokens_used'],'input_tokens':inp,'output_tokens':answer,**{k:usage[k] for k in ('clarify','clarity_gate','plan','code_loop','review')},'fix_rounds':r['fix_rounds'],'reviewed':reviewed,'review_rework':rework,'model_seconds':round(secs,2),'native_seconds':t['elapsed_seconds'],'wall_seconds':t['wall_seconds']})
   started.append(datetime.fromisoformat(r['created_at']));ended.append(datetime.fromisoformat(r['updated_at']))
   if a.deployment:
    rows[-1].update({k:usage[k] for k in stages})
    assert sum(rows[-1][k] for k in stages)==r['tokens_used']
   traces.append({**key,'run_id':r['id'],'version_id':r['version_id'],'decisions':t.get('decisions'),'native_error':t.get('native_error'),'browser':{k:browser[k] for k in ('status','checks','http','stopped_at','error_type') if k in browser},'events':trace})
 assert len(rows)==120 and len({r['run_id'] for r in rows})==120 and len(seeds)==6
 pairs={};summary={};rounds={}
 for arm in ('single','multi'):
  subset=[r for r in rows if r['arm']==arm];assert len(subset)==60
  summary[arm]=aggregate(subset)
  rounds[arm]={rep:aggregate([r for r in subset if r['rep']==rep]) for rep in (1,2,3)}
  for r in subset:pairs.setdefault((r['rep'],r['case_id']),{})[arm]=r
 assert len(pairs)==60
 by_case=[];categories=Counter();deltas=[];perpair=[]
 for i in range(1,21):
  cid=f'N{i:02}';q=[pairs[(rep,cid)] for rep in (1,2,3)]
  S=[p['single'] for p in q];M=[p['multi'] for p in q]
  for j,(s,m) in enumerate(zip(S,M),1):
   k={(1,1):'both',(1,0):'single_only',(0,1):'multi_only',(0,0):'neither'}[(s['passed'],m['passed'])];categories[k]+=1
   perpair.append({'case_id':cid,'rep':j,'single':s['outcome'],'multi':m['outcome'],'joint':k})
  by_case.append({'case_id':cid,'title':S[0]['title'],'single_pass':sum(x['passed'] for x in S),'multi_pass':sum(x['passed'] for x in M),'single_tokens':sum(x['tokens'] for x in S),'multi_tokens':sum(x['tokens'] for x in M)})
  deltas.append((by_case[-1]['multi_pass']-by_case[-1]['single_pass'])/3)
 rng=random.Random(20261204);boot=sorted(100*statistics.mean(rng.choices(deltas,k=20)) for _ in range(10000))
 table(out/'trials.csv',rows);table(out/'calls.csv',calls);table(out/'by-case.csv',by_case);table(out/'pairs.csv',perpair);lines(out/'traces.jsonl',traces);dump(out/'fixtures.json',seeds)
 dump(out/'summary.json',{'arms':summary,'rounds':rounds,'paired':categories,'multi_minus_single_pp':round(100*statistics.mean(deltas),2),'paired_case_bootstrap_95_pp':[round(boot[249],2),round(boot[9749],2)],'native_batch_span_seconds':round((max(ended)-min(started)).total_seconds(),2)})
 print('verified',len(rows),'runs',len(calls),'responses',dict(categories))
 if a.deployment:table(out/'handoffs.csv',handoffs)
if __name__=='__main__':main()
