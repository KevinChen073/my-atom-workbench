"""Experiment-only ingress adapters. Installed in isolated MYATOM service processes."""
import json
import re
from dataclasses import dataclass
from functools import wraps

def canonical_plan(raw, *, shape, negation):
    plan=dict(raw)
    model=plan.get("data_model")
    if shape and isinstance(model,dict):
        # Preserve every key and value, decline oversized inputs before native truncation.
        items=[f"{key}: {json.dumps(value,ensure_ascii=False,sort_keys=True)}" for key,value in model.items()]
        if not items or len(items)>32 or any(len(s)>300 for s in items):
            raise ValueError("data_model 应为最多 32 项的字符串数组，每项不超过 300 字；请展开字段并重试")
        plan["data_model"]=items
    if negation and isinstance(plan.get("limitations"),list):
        nouns=r"(?:服务端业务\s*CRUD|服务端存储|数据库|SQL|SQLite|缓存|外部接口|第三方库)"
        pattern=rf"^(不包含|不设计)({nouns}(?:(?:、|或|和){nouns})*)[。.]?$"
        plan["limitations"]=[''.join(re.sub(pattern,r"不使用\2",part.strip(),flags=re.I) for part in re.split(r"([，,。；;\n])",s)) if isinstance(s,str) else s for s in plan["limitations"]]
    return plan

def install_plan(shape,negation):
    from backend import workflow
    original=workflow.normalize_plan
    @wraps(original)
    def normalize(raw):
        return original(canonical_plan(raw,shape=shape,negation=negation))
    workflow.normalize_plan=normalize
    return original

@dataclass(frozen=True)
class Role:
    name:str
    instruction:str
    def act(self,call,run_id,node,key,system,user,limit):
        return call(run_id,node,key,self.instruction+"\n"+system,user,max_tokens=limit)

def install_roles(arm):
    from backend.model import ModelGateway
    if arm not in ("single","multi"):raise ValueError(arm)
    solo=Role("delivery","你是同一位交付负责人，按当前阶段履行工作。")
    planner=Role("planner","你是规划 Agent，形成可交接的需求与批准计划。")
    coder=Role("coder","你是实现 Agent，根据交接的需求、批准计划及反馈交付代码。")
    reviewer=Role("reviewer","你是独立评审 Agent，检查交接的候选实现并决定是否返工。")
    original=ModelGateway.generate
    def generate(self,rid,node,key,system,user,*,max_tokens=4000):
        call=original.__get__(self)
        role=solo if arm=="single" else coder if node=="code_loop" else planner
        # Compact private stage memory. Approved plans and original requests also travel
        # through the native workflow identically in both arms.
        def previous(agent):
            return {stage:m for stage in ("clarify","plan","review") if (m:=self.store.operation_get(rid,"experiment_memory_"+agent.name+"_"+stage))}
        def remember(agent,stage,value):
            info=json.dumps(value,ensure_ascii=False)[:1400]
            self.store.operation_set(rid,"experiment_memory_"+agent.name+"_"+stage,{"stage":stage,"excerpt":info})
        def act(agent,stage,k,prompt,context,limit):
            memo=previous(agent)
            if memo:context+="\n你此前阶段的摘要："+json.dumps(memo,ensure_ascii=False)
            return agent.act(call,rid,stage,k,prompt,context,limit)
        if node!="code_loop" or key!="candidate-1":
            result=act(role,node,key,system,user,max_tokens)
            if node in ("clarify","plan"):remember(role,node,result)
            return result
        cached=self.store.cache_get(rid,node,key)
        if cached is not None:return cached
        draft=act(role,node,key+"-draft",system,user,max_tokens)
        review_role=solo if arm=="single" else reviewer
        brief="检查需求、批准计划与候选源码。只指出可定位的交互或持久化错误。输出 JSON，action 为 accept 或 repair；repair 必须给出 file 和 issue，无确定缺陷则 accept。"
        files=draft.get("files",{})
        review_input=user+"\n候选代码（按文件顺序，最多 24000 字）："+json.dumps(files,ensure_ascii=False)[:24000]
        judgment=act(review_role,"review","first-review",brief,review_input,1200)
        file=judgment.get("file");issue=judgment.get("issue")
        repair=(judgment.get("action")=="repair" and isinstance(files,dict) and isinstance(file,str) and file in files and isinstance(issue,str) and 0<len(issue.strip())<=1000)
        self.store.update_run(rid,event_type="experiment_review",event_payload={"arm":arm,"reviewer":review_role.name,"decision":str(judgment.get("action"))[:12],"repair":repair,"file":file if repair else None})
        remember(review_role,"review",{"repair":repair,"file":file if repair else None,"issue":issue if repair else None})
        if repair:
            draft=act(role,node,key+"-revision",system,user+"\n请返回符合当前输出契约的完整候选。评审指出："+file+" "+issue+"\n前稿："+json.dumps(files,ensure_ascii=False)[:24000],max_tokens)
        self.store.cache_set(rid,node,key,draft)
        return draft
    ModelGateway.generate=generate

def install_clarity():
    from backend.model import ModelGateway
    original=ModelGateway.generate
    @wraps(original)
    def constrained(self,rid,node,key,system,user,*,max_tokens=4000):
        if node=="clarity_gate":
            system+="\n区分已确认事实和默认猜测。检查操作、目标实体、基线、互斥行为。要求依赖未提供的既有规则、目标无法唯一确定或约束互相冲突且会改变可验收行为时，complete=false，missing 只写待确认的一至三个关键点。行为已明确时 complete=true，missing=[]。仅返回这两个字段，不解释。"
        return original(self,rid,node,key,system,user,max_tokens=max_tokens)
    ModelGateway.generate=constrained

def version_read(read, version_id):
    """One retry of an immutable version read on timeout or SQLite lock contention."""
    import sqlite3
    try:
        return read(version_id)
    except (TimeoutError,sqlite3.OperationalError) as exc:
        if not isinstance(exc,TimeoutError) and getattr(exc,"sqlite_errorcode",None) not in (sqlite3.SQLITE_BUSY,sqlite3.SQLITE_LOCKED):
            raise
        return read(version_id)

def install_read():
    from backend.store import Store
    original=Store.get_version
    @wraps(original)
    def bounded(self,version_id):
        return version_read(original.__get__(self),version_id)
    Store.get_version=bounded
