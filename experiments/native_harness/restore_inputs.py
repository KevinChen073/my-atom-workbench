"""Materialize read-only input tables from portable, credential-free experiment fixtures."""
import argparse,gzip,hashlib,json,sqlite3
from pathlib import Path
def read(name):return json.loads(gzip.decompress((Path(__file__).with_name('fixtures')/name).read_bytes()))
def main():
 p=argparse.ArgumentParser();p.add_argument('destination',type=Path);a=p.parse_args()
 a.destination.mkdir(parents=True,exist_ok=False)
 seed=read('counter-seed.json.gz');vid=seed['version_id']
 with sqlite3.connect(a.destination/'seed.sqlite3') as c:
  c.executescript('create table versions(id text,manifest_json text); create table version_files(version_id text,relative_path text,text_content text,utf8_bytes integer,sha256 text,kind text,mime_type text);')
  c.execute('insert into versions values(?,?)',(vid,json.dumps(seed['manifest'],ensure_ascii=False)))
  for f in seed['files']:
   assert hashlib.sha256(f['content'].encode()).hexdigest()==f['sha256']
   c.execute('insert into version_files values(?,?,?,?,?,?,?)',(vid,f['path'],f['content'],f['utf8_bytes'],f['sha256'],f['kind'],f['mime_type']))
 for record in read('plans.json.gz'):
  folder=a.destination/record['lane'];folder.mkdir(exist_ok=True)
  with sqlite3.connect(folder/'myatom.sqlite3') as c:
   c.executescript("create table if not exists runs(id text,request_text text,base_version_id text,approved_spec_version int);create table if not exists node_outputs(run_id text,node text,cache_key text,payload_json text);create table if not exists decisions(run_id text,action text,created_at int,payload_json text);")
   r=record['run'];rid=r['id']
   c.execute('insert into runs values(?,?,?,?)',(rid,r['request_text'],r['base_version_id'],r['approved_spec_version']))
   plan=record['plan'];c.execute('insert into node_outputs values(?,?,?,?)',(rid,'plan',plan['cache_key'],plan['payload_json']))
   for i,d in enumerate(record['decisions']):c.execute('insert into decisions values(?,?,?,?)',(rid,'confirm_clarification',i,d['payload_json']))
if __name__=='__main__':main()
