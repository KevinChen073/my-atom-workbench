"""Read-only checks of first full code candidates; no build and no new model call."""
import argparse,json,sqlite3,sys
from pathlib import Path
def main():
 p=argparse.ArgumentParser();p.add_argument('source',type=Path);p.add_argument('work',type=Path);p.add_argument('data',type=Path);p.add_argument('out',type=Path);a=p.parse_args()
 sys.path.insert(0,str(a.source.resolve()))
 from backend.runner import LocalRunner
 from backend.workflow import inspect_business_data
 runner=LocalRunner(None,None);rows=[]
 for f in sorted(a.work.glob('*-r?-g?/[0-9][0-9].json')):
  rec=json.loads(f.read_text('utf8'));rid=rec.get('run_id')
  if not rid or rec.get('mode')=='iterate':continue
  db=a.data/f.parent.name/'myatom.sqlite3'
  with sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True) as c:
   row=c.execute("select payload_json from node_outputs where run_id=? and node='code_loop' and cache_key='candidate-1-draft'",(rid,)).fetchone()
   if not row:continue
   plan=json.loads(c.execute('select plan_json from runs where id=?',(rid,)).fetchone()[0])
   draft=json.loads(row[0]).get('files')
   last=c.execute("select payload_json from events where run_id=? and type='model_response' order by seq desc limit 1",(rid,)).fetchone()
   final=json.loads(last[0])
   issues=runner.inspect_generated(draft);business=inspect_business_data(draft,plan) if not issues else {}
   rows.append({'lane':f.parent.name,'case_id':f'N{rec["trial"]:02}','run_id':rid,'last_node':final['node'],'last_finish':final['finish_reason'],'terminal':rec.get('native_status'),'has_review_decision':bool(c.execute("select 1 from events where type='experiment_review' and run_id=?",(rid,)).fetchone()),'source_ok':not issues,'issue_codes':[x['code'] for x in issues],'persistence_ok':business.get('ok')})
 a.out.write_text(''.join(json.dumps(r)+'\n' for r in rows),'utf8')
if __name__=='__main__':main()
