"""Independent diagnostic probes withheld from adapter selection; no model traffic."""
import argparse,json,sys
from pathlib import Path
from calibrate import fixture,probe,ROOT,NEW
from harness import canonical_plan
def main():
 p=argparse.ArgumentParser();p.add_argument('source',type=Path);p.add_argument('output',type=Path);a=p.parse_args()
 sys.path.insert(0,str(a.source.resolve()))
 from backend.workflow import normalize_plan
 cases=[('explicit_unsupported',['使用 SQLite 保存公告'],False),('switched_storage',['不使用 SQL 改用数据库保存公告'],False),('supported_only',['通过项目存储适配器保存公告'],True),('negated_list',['明确范围，不包含数据库、外部接口或缓存'],True)]
 rows=[]
 for name,limits,gold in cases:
  raw={'title':'公告','features':['新增公告'],'data_model':['localStorage 保存公告'],'acceptance':['新增后刷新读回'],'limitations':limits}
  for v in ('original','selected'):
   try:normalize_plan(raw if v=='original' else canonical_plan(raw,shape=True,negation=True));actual=True
   except ValueError:actual=False
   rows.append(dict(group='plan',name=name,judge=v,gold=gold,pass_result=actual,correct=actual==gold,limitations=limits))
 # The user requires the previously published announcement to survive a cancelled new draft.
 # A second, unrelated valid implementation uses an explicitly associated accessible label.
 for name,gold in [('cancel_erases_published',False),('alternative_labels',True)]:
  assets=fixture('bulletin',False)
  entry=assets['/preview/replay/']
  if not gold:
   entry['body']=entry['body'].replace('function cancelForm(){closeForm()}',"function cancelForm(){closeForm();notice.textContent='';detail.textContent=''}")
   assert "notice.textContent=''" in entry['body']
  else:
   entry['body']=entry['body'].replace('<label>标题<input id="titleBox"></label>','<label for="titleBox">标题</label><input id="titleBox">')
  for judge,file in [('original',ROOT/'native_preview.mjs'),('selected',NEW)]:
   res=probe(file,'bulletin',assets);actual=res['status']=='sample_checks_passed'
   rows.append(dict(group='browser',name=name,judge=judge,gold=gold,pass_result=actual,correct=actual==gold,stop=res.get('stopped_at')))
 a.output.write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n','utf8')
if __name__=='__main__':main()
