"""Inject faults at the local immutable version-read boundary; verify returned ID and side effects."""
import argparse,json,sqlite3,sys,tempfile
from pathlib import Path
from harness import version_read
def main():
 p=argparse.ArgumentParser();p.add_argument('source',type=Path);p.add_argument('historical_db',type=Path);p.add_argument('output',type=Path);a=p.parse_args()
 sys.path.insert(0,str(a.source.resolve()))
 from backend.store import Store,NotFound
 db=Path(tempfile.mkdtemp())/'snapshot.sqlite3'
 with sqlite3.connect(a.historical_db.resolve().as_uri()+'?mode=ro',uri=True) as orig,sqlite3.connect(db) as target:orig.backup(target)
 store=Store(db)
 with sqlite3.connect(db) as c:version=c.execute('select id from versions limit 1').fetchone()[0]
 def counts():
  with sqlite3.connect(db) as c:return [c.execute('select count(*) from '+table).fetchone()[0] for table in ('versions','version_files','events')]
 jobs=[('healthy',[],'ok',1),('timeout_once',['timeout'],'ok',2),('busy_once',['busy'],'ok',2),('missing',[],'missing',1),('persistent_timeout',['timeout','timeout'],'TimeoutError',2),('other_sql_error',['other'],'OperationalError',1)]
 rows=[]
 for arm in ('original','bounded'):
  for name,pattern,want,limit in jobs:
   attempts=[];before=counts();key='missing' if name=='missing' else version
   def tool(v):
    attempts.append(v);i=len(attempts)-1
    if i<len(pattern):
     if pattern[i]=='timeout':raise TimeoutError()
     error=sqlite3.OperationalError('injected');error.sqlite_errorcode=sqlite3.SQLITE_BUSY if pattern[i]=='busy' else sqlite3.SQLITE_ERROR;raise error
    return store.get_version(v)
   try:
    result=tool(key) if arm=='original' else version_read(tool,key);actual='ok' if result['id']==key else 'wrong_version'
   except NotFound:actual='missing'
   except (TimeoutError,sqlite3.OperationalError) as e:actual=type(e).__name__
   changed=counts()!=before
   rows.append(dict(arm=arm,case=name,expected=want,actual=actual,attempts=len(attempts),side_effect=changed,correct=actual==want and len(attempts)==limit and not changed))
 a.output.write_text(json.dumps(rows,indent=2)+'\n','utf8');print([(arm,sum(r['correct'] for r in rows if r['arm']==arm)) for arm in ('original','bounded')])
if __name__=='__main__':main()
