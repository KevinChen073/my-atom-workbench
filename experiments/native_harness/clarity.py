"""Calibrate and compare the production clarity node on pre-labeled contrast pairs."""
import argparse,json,tempfile,sys,uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from harness import install_clarity

SAMPLES=[
 ('bulletin-clear','发布后展示公告，取消时丢弃草稿。新建时标题与正文均为空。',True,[]),
 ('bulletin-missing','发布后展示公告；取消时必须严格遵循上一版草稿保留策略，本次没有提供旧版，请勿自行选定处理方式。',False,['草稿','取消']),
 ('seat-clear','座位是 2×2，初始 A1。点击进入后方向键移一格，越界保持原位。',True,[]),
 ('seat-conflict','座位方向键到边缘时同时要求保持原位和绕到对边，两种操作结果互斥，由我选定最终规则。',False,['边','越界','循环','环绕']),
 ('search-clear','三个图书标题是山谷、雾港、雾岛；按书名包含搜索词筛选整项，隐藏其余项。',True,[]),
 ('search-missing','按输入搜索，需求方要在书名和书架分区名中选一个作为匹配实体，尚未选定，不能自行决定。',False,['书名','分区','书架']),
 ('undo-clear','新建整数计数器，初值零，加一、减一；撤销只回退上一步，用后禁用。',True,[]),
 ('undo-missing','撤销功能要完全沿用客户上一个系统的历史深度与恢复规则；没有旧版本或规则，需要由客户确定。',False,['深度','撤销','历史'])]
def main():
 ap=argparse.ArgumentParser();ap.add_argument('source',type=Path);ap.add_argument('output',type=Path);a=ap.parse_args()
 sys.path.insert(0,str(a.source.resolve()))
 from backend.workflow import Workflow
 from backend.store import Store
 from backend.settings import Settings
 from backend.model import ModelGateway
 from backend.model_credentials import ModelCredentials
 settings=Settings();database=Path(tempfile.mkdtemp(prefix='myatom-clarity-'))/'test.sqlite3'
 db=Store(database);gw=ModelGateway(settings,db);rows=[]
 def test(args):
  arm,(name,req,expected,terms)=args
  proj=db.create_project('eval',name);r,_=db.create_run(proj['id'],req,str(uuid.uuid4()))
  rid=r['id'];gw.configure_run(rid,ModelCredentials('deepseek',settings.model_api_key,settings.model_base_url,settings.model_name))
  try:
   decision=Workflow.clarity_gate(SimpleNamespace(model=gw,store=db),{'run_id':rid,'clarification_card_count':1,'request_text':req,'clarification':{'questions':[]},'clarification_history':[]})
   passed=decision['clarity_complete'];missing=decision['open_gaps'];error=None
  except Exception as exc:passed=None;missing=[];error=type(exc).__name__
  finally:gw.release_run_credentials(rid)
  rec=db.get_run(rid);hit=passed==expected and (expected or any(t in ''.join(missing) for t in terms))
  return {'arm':arm,'sample':name,'request':req,'expected_complete':expected,'missing_terms':terms,'actual_complete':passed,'missing':missing,'correct_with_topic':hit,'error':error,'run_id':rid,'model_calls':rec['model_calls'],'tokens':rec['tokens_used']}
 for arm in ('native','intent'):
  if arm=='intent':install_clarity()
  with ThreadPoolExecutor(max_workers=4) as pool:rows.extend(pool.map(test,[(arm,s) for s in SAMPLES]))
  a.output.write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows),'utf8')
  print(arm,sum(r['correct_with_topic'] for r in rows if r['arm']==arm),flush=True)
if __name__=='__main__':main()
