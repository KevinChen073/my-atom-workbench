"""Diagnostic only: exercise persisted drafts from first-repeat reviewer truncations without regeneration."""
import argparse,hashlib,json,mimetypes,shutil,sqlite3,sys,tempfile
from dataclasses import replace
from pathlib import Path
from uuid import UUID
from calibrate import NEW,probe

def main():
 p=argparse.ArgumentParser();p.add_argument('source',type=Path);p.add_argument('work',type=Path);p.add_argument('data',type=Path);p.add_argument('npm_cache',type=Path);p.add_argument('output',type=Path)
 p.add_argument('--deployment-review',action='store_true',help='Audit all failed multi-role runs ending with a complete review response')
 a=p.parse_args()
 sys.path.insert(0,str(a.source.resolve()))
 from backend.runner import LocalRunner
 from backend.settings import Settings
 from backend.store import Store
 from backend.workflow import inspect_business_data
 res=[]
 pattern='multi-r?-g?/[0-9][0-9].json' if a.deployment_review else '*-r1-g?/[0-9][0-9].json'
 for f in sorted(a.work.glob(pattern)):
  trial=json.loads(f.read_text('utf8'));i=trial['trial'];rid=trial.get('run_id')
  if trial.get('native_status')!='failed' or (not a.deployment_review and i not in (1,3,4,5)):continue
  with sqlite3.connect((a.data/f.parent.name/'myatom.sqlite3').resolve().as_uri()+'?mode=ro',uri=True) as c:
   last=c.execute("select payload_json from events where run_id=? and type='model_response' order by seq desc limit 1",(rid,)).fetchone()
   if not last:continue
   meta=json.loads(last[0])
   if (meta['node'],meta['finish_reason'])!=('review','stop' if a.deployment_review else 'length'):continue
   files=json.loads(c.execute("select payload_json from node_outputs where run_id=? and node='code_loop' and cache_key='candidate-1-draft'",(rid,)).fetchone()[0])['files']
   plan=json.loads(c.execute("select plan_json from runs where id=?",(rid,)).fetchone()[0])
   if a.deployment_review:
    verdict=json.loads(c.execute("select payload_json from node_outputs where run_id=? and node='review' and cache_key='first'",(rid,)).fetchone()[0])
  row={'lane':f.parent.name,'case_id':f'N{i:02}','original_run':rid,'additional_model_calls':0,'source_sha256':hashlib.sha256(json.dumps(files,sort_keys=True,ensure_ascii=False).encode()).hexdigest(),'stage':'source'};res.append(row)
  if a.deployment_review:
   row.update(review_fields=sorted(verdict),action=verdict.get('action'),target=verdict.get('file'),issue=verdict.get('issue'))
  with tempfile.TemporaryDirectory(prefix='at-r-',ignore_cleanup_errors=True) as tmp:
   root=Path(tmp);settings=replace(Settings(),data_dir=root,app_env='local');store=Store(root/'myatom.sqlite3');runner=LocalRunner(settings,store)
   issues=runner.inspect_generated(files)
   if issues:row['issue_codes']=[v['code'] for v in issues];continue
   row['stage']='business_data';business=inspect_business_data(files,plan)
   if not business['ok']:row['issue_codes']=[v['code'] for v in business['issues']];continue
   shutil.copytree(a.npm_cache,root/'npm-cache/_cacache')
   project=store.create_project('eval','frozen candidate')['id'];run=store.create_run(project,'验证冻结候选','review-replay')[0]['id']
   runner.write_generated(project,run,files,1);b=runner.build(project,run);row.update(stage='build',build=b['ok'])
   if not b['ok']:continue
   candidate=runner.package_candidate(project,run,b);row['native_preview']=runner.probe_candidate(project,run,candidate['digest'])['ok']
   if not row['native_preview']:continue
   dist=runner.candidate(project,run,candidate['digest'])/'dist';assets={}
   for path in dist.rglob('*'):
    if not path.is_file():continue
    relative=path.relative_to(dist).as_posix();body=path.read_text('utf8')
    if relative=='index.html':
     relative='';body=body.replace('="/assets/','="./assets/').replace('<head>',f'<head><meta name="myatom-project-id" content="{UUID(project).hex}">',1)
    assets['/preview/replay/'+relative]={'body':body,'mime':mimetypes.guess_type(path.name)[0] or 'text/plain'}
   browser=probe(NEW,trial['task'],assets);row.update(stage='browser',browser=browser['status'],stop=browser.get('stopped_at'))
 a.output.write_text(json.dumps(res,ensure_ascii=False,indent=2)+'\n','utf8')
if __name__=='__main__':main()
