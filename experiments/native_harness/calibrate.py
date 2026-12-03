"""Replay both browser judges on controls and committed MYATOM versions."""
import argparse, hashlib, json, os, sqlite3, subprocess, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import UUID
ROOT=Path(__file__).resolve().parents[2]
NEW=Path(__file__).with_name('preview.mjs')
def probe(script,task,assets):
    request={'url':'http://127.0.0.1/preview/replay/','task':task,'replayAssets':assets}
    proc=subprocess.run(['node',str(script)],input=json.dumps(request),encoding='utf8',capture_output=True,timeout=85,check=True)
    return json.loads(proc.stdout)
def assets_for(record,db):
    assets={}; hashes={}
    with sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True) as c:
        entries=c.execute("select relative_path,text_content,mime_type,sha256 from version_files where version_id=? and relative_path like 'dist/%'",(record['version_id'],)).fetchall()
    for path,body,mime,digest in entries:
        assert hashlib.sha256(body.encode()).hexdigest()==digest
        hashes[path]=digest
        name=path[5:]
        if name=='index.html':
            name='';body=body.replace('="/assets/','="./assets/').replace('<head>',f'<head><meta name="myatom-project-id" content="{UUID(record["project_id"]).hex}">',1)
        assets['/preview/replay/'+name]={'body':body,'mime':mime}
    assert '/preview/replay/' in assets
    return assets,hashes
def fixture(task,broken):
    if task=='bulletin':
        html="""<button onclick="document.getElementById('draftPanel').hidden=false">新建公告</button><section id="draftPanel" hidden><label>标题<input id="titleBox"></label><label>正文<textarea id="bodyBox"></textarea></label><button onclick="notice.textContent=titleBox.value;detail.textContent=bodyBox.value;closeForm()">发布</button><button onclick="cancelForm()">取消</button></section><article id="notice"></article><article id="detail"></article><script>function closeForm(){document.getElementById('draftPanel').hidden=true;titleBox.value='';bodyBox.value=''}function cancelForm(){ACTION}</script>""".replace('ACTION',"document.getElementById('draftPanel').hidden=true" if broken else 'closeForm()')
    elif task=='insert-row':
        html="""<table><tbody><tr><td>1</td><td>早班</td></tr><tr><td>2</td><td>晚班</td></tr></tbody></table><button onclick="document.querySelector('tbody').insertRow(POS).innerHTML='<td>2</td><td>机动班</td>';note.textContent='顺序 早班、机动班、晚班'">在晚班前插行</button><p id="note"></p>""".replace('POS','2' if broken else '1')
    elif task=='elder_clicker':
        html="""<button onclick="target.hidden=false">10 秒演示</button><button id="target" hidden onclick="score.textContent='本轮得分 SCORE';setTimeout(()=>end.textContent='本轮结束，得分 SCORE',10000)">点击老爷爷</button><p id="score">本轮得分 0</p><p id="end"></p>""".replace('SCORE','0' if broken else '1')
    else:
        html="""<button onclick="total.textContent='合计 ¥24'">增加 牛肉面</button><p id="total">合计 ¥0</p><label>取餐姓名<input id="pickup"></label><button onclick="SAVE;note.textContent='下单成功'">提交订单</button><button onclick="note.textContent=localStorage.getItem('order')||'暂无订单'">我的订单</button><p id="note"></p>""".replace('SAVE','void 0' if broken else "localStorage.setItem('order',pickup.value)")
    return {'/preview/replay/':{'mime':'text/html','body':'<meta charset="utf-8"><main id="root">'+html+'</main>'}}
def main():
    ap=argparse.ArgumentParser();ap.add_argument('history',type=Path);ap.add_argument('dbroot',type=Path);ap.add_argument('output',type=Path);a=ap.parse_args()
    jobs=[]
    for task in ('bulletin','insert-row','elder_clicker','mobile_ordering'):
        for broken in (False,True):jobs.append(('control',task,broken,None,None))
    for p in sorted(a.history.glob('r?-lane?/[0-9][0-9].json')):
        t=json.loads(p.read_text('utf8'))
        if t.get('version_id'):jobs.append(('frozen',t['task'],None,p,t))
    def test(job):
        kind,task,broken,p,t=job
        if kind=='control':
            assets=fixture(task,broken)
            base=probe(ROOT/'native_preview.mjs',task,assets)
            info={'expected_pass':not broken,'control':'defective' if broken else 'conforming'}
        else:
            assets,hashes=assets_for(t,a.dbroot/p.parent.name/'myatom.sqlite3')
            base=t['browser'];info={'version_id':t['version_id'],'lane':p.parent.name,'case_id':f'N{t["trial"]:02}','sha256':hashes}
        new=probe(NEW,task,assets)
        return {'kind':kind,'task':task,**info,'old':base['status'],'new':new['status'],'stop':new.get('stopped_at')}
    with ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(test,jobs))
    a.output.parent.mkdir(exist_ok=True,parents=True);a.output.write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in results),'utf8')
    assert all((x['new']=='sample_checks_passed')==x['expected_pass'] for x in results if x['kind']=='control')
    print('Calibrated',len(results),flush=True)
if __name__=='__main__':main()
