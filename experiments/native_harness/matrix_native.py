"""Paired local MYATOM experiment. Each lane owns one native HTTP service and SQLite store."""
import argparse, hashlib, json, os, shutil, sqlite3, subprocess, sys, tempfile, time, uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
import httpx
from dotenv import dotenv_values
from harness import install_plan,install_read,install_clarity,install_roles

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
GROUPS=((1,2,7,10,14,17,20),(3,6,8,11,13,16,19),(4,5,9,12,15,18))
def serve(a):
    sys.path.insert(0,str(a.source.resolve()))
    install_plan(True,True);install_read()
    if a.intent:install_clarity()
    if a.deployment:
        from deployment_roles import install
        install(a.arm)
    else:
        install_roles(a.arm)
    import uvicorn
    uvicorn.run('backend.api:app',host='127.0.0.1',port=a.port,access_log=False,loop='asyncio',http='h11',ws='none',log_level='error')
def seed_project(http,source_db,local_db):
    from backend.store import Store
    vid='ea29b86b-c3d3-41ae-ae0f-ee9471143802'
    with sqlite3.connect(source_db.resolve().as_uri()+'?mode=ro',uri=True) as c:
        manifest=json.loads(c.execute('select manifest_json from versions where id=?',(vid,)).fetchone()[0])
        files=[dict(zip(('path','content','utf8_bytes','sha256','kind','mime_type'),r)) for r in c.execute('select relative_path,text_content,utf8_bytes,sha256,kind,mime_type from version_files where version_id=?',(vid,))]
    assert files and all(hashlib.sha256(f['content'].encode()).hexdigest()==f['sha256'] for f in files)
    response=http.post('/api/projects',json={'title':'N02 frozen counter'});response.raise_for_status();project=response.json()['id']
    db=Store(local_db);fixture,_=db.create_run(project,'导入冻结版本','seed-baseline',mode='create')
    saved,_=db.commit_version_with_files(project,fixture['id'],manifest,files);db.update_run(fixture['id'],status='completed',phase='Done')
    return project,{'source_version':vid,'restored':saved['id'],'fixture_run':fixture['id'],'files':len(files)}
def lane(a,job):
    arm,rep,g,index=job;key=f'{arm}-r{rep}-g{g}';port=a.port+index
    folder=a.work/key;data=a.data/key;folder.mkdir(parents=True,exist_ok=True);data.mkdir(parents=True,exist_ok=True)
    cache=data/'npm-cache'/'_cacache'
    if not cache.exists():shutil.copytree(a.npm_cache,cache)
    url=f'http://127.0.0.1:{port}'
    env={**os.environ,'MYATOM_DATA_DIR':str(data),'WORKBENCH_ORIGIN':url,'APP_ENV':'local','PYTHONDONTWRITEBYTECODE':'1','BENCH_HOST_ISOLATED':'1','PYTHONUTF8':'1'}
    command=[sys.executable,str(Path(__file__).resolve()),str(a.source),'--serve','--port',str(port),'--arm',arm]
    if a.intent:command.append('--intent')
    if a.deployment:
        command.append('--deployment')
        env.update(MODEL_REASONING_EFFORT='none', MODEL_CODE_REASONING_EFFORT='none')
    with (folder/'service.log').open('a',encoding='utf8') as log:
        server=subprocess.Popen(command,env=env,stdout=log,stderr=log)
        try:
            with httpx.Client(base_url=url,trust_env=False,timeout=30) as h:
                for _ in range(80):
                    if server.poll() is not None:raise RuntimeError(key+' service startup failed')
                    try:
                        if h.get('/api/health',timeout=2).is_success:break
                    except httpx.HTTPError:pass
                    time.sleep(1)
                else:raise RuntimeError(key+' unhealthy')
                from native_smoke import run
                from tests.live_examples_smoke import plan_gaps
                for i in GROUPS[g]:
                    file=folder/f'{i:02}.json'
                    if file.exists():continue
                    case=a.cases[i-1];task=case['task'];project=None
                    if i==2:
                        project,seed=seed_project(h,a.seed_db,data/'myatom.sqlite3')
                        (folder/'fixture.json').write_text(json.dumps(seed),'utf8')
                    def gate(plan):
                        if i in (3,4,5):return plan_gaps(task,plan)
                        return [w for w in (case.get('plan_terms') or (['撤销'] if i==2 else ['计数'])) if w not in json.dumps(plan,ensure_ascii=False)]
                    trial=run(SimpleNamespace(base=url,out=folder,timeout=940),a.cfg,h,i,task,case['prompt'],gate,project,preview_script=HERE/'preview.mjs')
                    print('RESULT',key,i,trial.get('native_status'),trial.get('browser',{}).get('status'),trial.get('tokens'),flush=True)
                    if trial.get('run_id') and trial.get('project_id'):
                        work=(data/'projects'/str(uuid.UUID(trial['project_id']))/'runs'/str(uuid.UUID(trial['run_id']))/'workspace')
                        deps=work/'node_modules'
                        if deps.is_dir() and not deps.is_symlink() and deps.resolve()==deps.absolute() and deps.resolve().is_relative_to(data.resolve()/'projects'):shutil.rmtree(deps,ignore_errors=True)
        finally:
            server.terminate();server.wait(timeout=25)
def main():
    tmp=Path(tempfile.gettempdir())
    p=argparse.ArgumentParser();p.add_argument('source',type=Path);p.add_argument('--serve',action='store_true');p.add_argument('--arm',choices=['single','multi']);p.add_argument('--intent',action='store_true');p.add_argument('--port',type=int,default=18740)
    p.add_argument('--work',type=Path,default=ROOT/'.work/dec04-matrix');p.add_argument('--data',type=Path,default=tmp/'myatom-native-dec04-matrix');p.add_argument('--npm-cache',type=Path,default=tmp/'myatom-native-batch-dec03-v1/npm-cache/_cacache');p.add_argument('--seed-db',type=Path,default=tmp/'myatom-native-dec03-20x3/r1-lane0/myatom.sqlite3');p.add_argument('--jobs',type=int,default=9)
    p.add_argument('--deployment',action='store_true',help='Use isolated role workers and sender handoffs vs a staged actor')
    a=p.parse_args();sys.path[:0]=[str(a.source.resolve()),str(ROOT)]
    sys.path.append(str(a.source/'.venv/Lib/site-packages'))
    if a.serve:serve(a);return
    if a.deployment and (a.work.resolve()==(ROOT/'.work/dec04-matrix').resolve() or a.data.resolve()==(tmp/'myatom-native-dec04-matrix').resolve()):
        p.error('--deployment requires separate --work and --data directories')
    if a.deployment:
        os.environ['MYATOM_DATA_DIR']=str((a.data/'controller').resolve())
        from tests.live_examples_smoke import plan_gaps  # Initialize the upstream app before launching lane threads.
    a.cfg=dotenv_values(a.source/'.env');a.cases=[json.loads(l) for l in (ROOT/'dataset/myatom/v2/cases.jsonl').read_text('utf8').splitlines()]
    jobs=[]
    for rep in (1,2,3):
        for g in (0,1,2):
            order=('single','multi') if (rep+g)%2 else ('multi','single')
            for arm in order:jobs.append((arm,rep,g,len(jobs)))
    with ThreadPoolExecutor(max_workers=a.jobs) as pool:list(pool.map(lambda job:lane(a,job),jobs))
if __name__=='__main__':main()
