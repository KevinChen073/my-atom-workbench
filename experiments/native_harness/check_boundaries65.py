"""Exercise the five frozen API boundary assertions with an offline clarification fixture."""
import argparse
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch
from run65 import DEFAULT_OUT,exception_case,pack

def main():
    p=argparse.ArgumentParser()
    p.add_argument("source",type=Path)
    a=p.parse_args()
    sys.path.insert(0,str(a.source.resolve()))
    sys.path.append(str(a.source/".venv/Lib/site-packages"))
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        os.environ.update(MYATOM_DATA_DIR=tmp,APP_ENV="local")
        from backend.api import create_app
        from backend.model import ModelGateway
        from fastapi.testclient import TestClient
        def generate(self,rid,node,key,system,user,**options):
            if node!="clarify":raise AssertionError("Unexpected downstream step "+node)
            return {"summary":"确认登记规则","assumptions":[],
                    "questions":[{"text":"归还规则采用哪一种？","default":"归还时关闭记录","required":True}]}
        cfg={"MODEL_NAME":"offline-control","MODEL_BASE_URL":"https://api.deepseek.com","MODEL_API_KEY":"offline-control-placeholder"}
        with patch.object(ModelGateway,"generate",generate),TestClient(create_app()) as client:
            rows=[]
            for case in pack():
                if case["split"]!="exception":continue
                result=exception_case(client,cfg,case)
                rows.append({"case":case["id"],"expected":case["expect"],"fixture":"clarification only",
                             "real_model_calls":0,**result})
            (DEFAULT_OUT/"offline-boundaries.json").write_text(json.dumps(rows,ensure_ascii=False,indent=2),"utf8")
            print([(r["case"],r["boundary_pass"],r["http_codes"]) for r in rows])
            if not all(r["boundary_pass"] for r in rows):raise SystemExit(1)
if __name__=="__main__":
    main()
