"""Exercise plan polarity and review reentry without spending model tokens."""
import argparse
import os
import sys
import tempfile
from pathlib import Path
from deployment_roles import review_candidate

class MemoryStore:
    def __init__(self):
        self.entries={}
    def operation_set(self,rid,key,value):
        self.entries.setdefault((rid,key),value)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("source",type=Path)
    a=p.parse_args()
    sys.path.insert(0,str(a.source.resolve()))
    sys.path.append(str(a.source/".venv/Lib/site-packages"))
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["MYATOM_DATA_DIR"]=tmp
        from repair_v3 import install,derived_plan
        install("all","single")
        from backend.workflow import requests_persistence
        from backend.model import ModelOutputError
        for text,expected in [
            ("不持久化业务数据",False),("仅只读，不写入 localStorage",False),
            ("刷新后不保留",False),("不保存到 localStorage",False),("使用 localStorage 保存",True),
            ("不保存到外部服务，但刷新后仍能读回",True),("姓名不需要持久化，订单需要持久化",True),
        ]:assert requests_persistence(text)==expected,text
        raw={"data_model":[],"business_data":{"required":True,"fields":["箱号"]}}
        assert derived_plan(raw)["data_model"]==["项目存储适配器 localStorage 保存 箱号"]
        store=MemoryStore()
        files={"src/App.tsx":"example"}
        calls=[]
        def recover(role,stage,key,*_):
            calls.append(key)
            if key=="first":
                try:raise ModelOutputError("truncated",reason_code="length")
                except ModelOutputError as error:raise RuntimeError("model output") from error
            return {"action":"repair","file":"src/App.tsx","issue":"button does not commit"}
        assert review_candidate(store,"same-run",recover,"",files)["file"]=="src/App.tsx"
        assert calls==["first","resume-contract"] and ("same-run","review_checkpoint:0") in store.entries
        def missing(*_):return {"action":"repair","file":"not-in-candidate","issue":"unknown"}
        assert review_candidate(store,"other-run",missing,"",files)["action"]=="pending_native_checks"
        def transport(*_):raise RuntimeError("provider unavailable")
        try:review_candidate(store,"infra",transport,"",files)
        except RuntimeError as e:assert str(e)=="provider unavailable"
        else:raise AssertionError("provider failure swallowed")
        print("7 persistence controls; field derivation; review resume, unresolved review and transport checks passed")
if __name__=="__main__":
    main()
