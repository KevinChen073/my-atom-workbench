"""Explain fresh matrix plan rejections by replaying the last actual JSON and confirmed answers."""
import argparse,json,sqlite3,sys
from pathlib import Path
from unittest.mock import MagicMock,patch
from harness import install_plan
def main():
 p=argparse.ArgumentParser();p.add_argument('source',type=Path);p.add_argument('work',type=Path);p.add_argument('data',type=Path);p.add_argument('output',type=Path);a=p.parse_args()
 sys.path.insert(0,str(a.source.resolve()));from backend import workflow as w
 install_plan(True,True);classify=w.plan_validation_error_code;rows=[]
 for f in sorted(a.work.glob('*-r?-g?/[0-9][0-9].json')):
  t=json.loads(f.read_text('utf8'));calls=t.get('calls',[])
  if t.get('native_status')!='failed' or not calls or calls[-1]['node']!='plan' or calls[-1]['finish_reason']!='stop':continue
  rid=t['run_id']
  with sqlite3.connect((a.data/f.parent.name/'myatom.sqlite3').resolve().as_uri()+'?mode=ro',uri=True) as c:
   r=c.execute('select request_text,base_version_id,base_spec_json,spec_version from runs where id=?',(rid,)).fetchone()
   pr=c.execute("select payload_json from node_outputs where run_id=? and node='plan' order by cache_key desc limit 1",(rid,)).fetchone()
   if not pr:continue
   hist=[{'answer':v} for d, in c.execute("select payload_json from decisions where run_id=? and action='confirm_clarification' order by created_at",(rid,)) for v in json.loads(d).get('answers',{}).values()]
   captured=[]
   def observe(exc):captured.append(str(exc));return classify(exc)
   fake=MagicMock();fake.model.generate.return_value=json.loads(pr[0]);fake.store.get_run.return_value={'base_version_id':r[1],'base_spec':json.loads(r[2] or '{}')}
   try:
    with patch.object(w,'plan_validation_error_code',side_effect=observe):
     w.Workflow.plan(fake,{'run_id':rid,'request_text':r[0],'spec_version':r[3],'clarification_history':hist})
   except w.PlanValidationError:pass
   rows.append({'run_id':rid,'lane':f.parent.name,'case_id':f'N{t["trial"]:02}','reason':captured[-1] if captured else 'unresolved'})
 a.output.write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n','utf8')
if __name__=='__main__':main()
