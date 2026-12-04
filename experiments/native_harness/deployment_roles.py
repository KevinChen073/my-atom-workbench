"""Deployment comparison: one staged actor or role workers with model-mediated handoffs.

Each multi-role activation gets a fresh local worker over private JSON-lines pipes.
Only its host broker has access to the run's native model gateway.
"""
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

HISTORY_LIMIT = 4000
ROLES = {
    "clarification": "确认需求、审批范围和验收条件。",
    "location": "依据批准计划和当前工作区的文件名定位变更区域。",
    "coding": "按批准范围实现或修复候选。",
    "verification": "独立核对需求与候选代码。",
}
HANDOFF = (
    "你负责将上游工作交接给指定接收者。从材料中提取该角色要保留的约束、"
    "验收依据和未决问题。返回 JSON 对象，字段 brief 为一段简短说明。"
    "不得新增用户需求或改变批准范围。"
)


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def enact(job, request):
    """The receiving role consumes the actual handoff, alongside legacy excerpts."""
    context = job["user"]
    if job.get("sender"):
        packet = encode({"from": job["sender"], "to": job["role"],
                         "upstream": job["history"], "receiving_context": context})
        receipt = request("handoff", HANDOFF, packet, 512)
        brief = receipt.get("brief")
        if not isinstance(brief, str) or not brief.strip():
            raise ValueError("invalid deployment handoff")
        context += "\n上游交付记录：" + encode(job["history"]) + "\n交接摘要：" + brief
    identity = "你是同一位交付负责人。" if job["arm"] == "single" else "你是独立的" + job["role"] + "角色。"
    return request("work", identity + ROLES[job["role"]] + "\n" + job["system"], context, job["limit"])


def stdio_worker():
    def request(kind, system, user, limit):
        print(encode({"kind": kind, "system": system, "user": user, "limit": limit}), flush=True)
        return json.loads(input())
    result = enact(json.loads(input()), request)
    print(encode({"kind": "done", "result": result}), flush=True)


def run_worker(job, request):
    with subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--worker"],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf8",
                          env=worker_env()) as child:
        def send(value):
            child.stdin.write(encode(value) + "\n")
            child.stdin.flush()
        try:
            send(job)
            for line in child.stdout:
                msg = json.loads(line)
                if msg["kind"] == "done":
                    return msg["result"]
                if msg["kind"] not in ("work", "handoff"):
                    raise ValueError("unknown broker request")
                send(request(msg["kind"], msg["system"], msg["user"], msg["limit"]))
            raise RuntimeError("deployment worker exited before returning a result")
        finally:
            if child.poll() is None:
                child.kill()


def worker_env():
    import os
    return {**{k: os.environ[k] for k in ("SystemRoot", "WINDIR", "TEMP", "TMP", "PATH") if k in os.environ},
            "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}


def recent_outputs(store, rid):
    # Native operation keys are write-once. Each completed business call has its own key.
    with sqlite3.connect(Path(store.path).resolve().as_uri() + "?mode=ro", uri=True) as db:
        rows = db.execute(
            "select result_json from operations where run_id=? and operation_key glob 'deployment:output:*' "
            "order by rowid desc limit 2", (rid,)
        ).fetchall()
    return [json.loads(row[0]) for row in reversed(rows)]


def review_candidate(store, rid, act, context, files):
    instruction = ("逐项核对候选和验收。已有模板文件无需重复提交。输出 action=accept 或 repair。"
                   "repair 应指出 candidate_files 中的责任文件及具体可复验问题。")
    for attempt in range(2):
        try:
            result = act("verification", "review", "first" if attempt == 0 else "resume-contract",
                         instruction, context, 1200)
        except RuntimeError as exc:
            from backend.model import ModelOutputError
            if not isinstance(exc.__cause__, ModelOutputError):
                raise
            reason = exc.__cause__.reason_code
        else:
            if result.get("action") == "accept":
                return result
            if (result.get("action") == "repair" and isinstance(result.get("file"), str)
                    and result["file"] in files and isinstance(result.get("issue"), str)
                    and result["issue"].strip()):
                return result
            reason = "invalid_review_contract"
        store.operation_set(rid, f"review_checkpoint:{attempt}", {"draft_key":"candidate-1-draft","reason":reason})
        instruction += " 上次输出无法执行，请用候选文件的完整相对路径，重新核对；仅输出所需字段。"
    # The deterministic pipeline and external judge still have to verify the same draft.
    return {"action":"pending_native_checks"}


def install(arm, *, repair_review=False, repair_source=False):
    from backend.model import ModelGateway
    original = ModelGateway.generate

    def generate(self, rid, node, key, system, user, *, max_tokens=4000):
        store = self.store

        def act(role, stage, step, prompt, context, limit):
            envelope_key = "deployment:input:" + stage + ":" + step
            history = store.operation_get(rid, envelope_key)
            if history is None:
                history = {"entries": recent_outputs(store, rid)}
                store.operation_set(rid, envelope_key, history)
            entries = history["entries"]
            sender = entries[-1]["role"] if entries and entries[-1]["role"] != role else None

            def request(kind, instruction, material, bound):
                handoff = kind == "handoff"
                return original(self, rid, "handoff" if handoff else stage,
                                stage + ":" + step if handoff else step,
                                instruction, material, max_tokens=bound)

            job = {"arm": arm, "role": role, "system": prompt, "user": context, "limit": limit}
            if sender and arm == "multi":
                job.update(sender=sender, history=entries)
            result = run_worker(job, request) if arm == "multi" else enact(job, request)
            entry = {"role": role, "stage": stage, "input": context[:HISTORY_LIMIT],
                     "output": encode(result)[:HISTORY_LIMIT]}
            store.operation_set(rid, "deployment:output:" + stage + ":" + step, entry)
            return result

        cached = store.cache_get(rid, node, key)
        if cached is not None:
            return cached
        if node != "code_loop":
            return act("clarification", node, key, system, user, max_tokens)
        run = store.get_run(rid)
        workspace = self.settings.data_dir / "projects" / run["project_id"] / "runs" / rid / "workspace" / "src"
        source = workspace if workspace.is_dir() else self.settings.template_dir / "src"
        names = sorted(p.relative_to(source).as_posix() for p in source.rglob("*") if p.is_file())
        # Source text is already provided by the native repair prompt where available.
        loc = act("location", "locate", key, "指出待改文件或建议新文件、对应验收点。输出 JSON，字段 targets 和 reason。",
                  encode({"request": run["request_text"], "plan": run["plan"], "source_paths_under_src": names,
                          "repair_context": user if key != "candidate-1" else None}), 900)
        if repair_source:
            from backend.runner import REQUIRED_FILES, TEMPLATE_STORAGE_FILE, MAX_COMPONENTS, MAX_HOOKS
            user += ("\n生成文件契约：" + encode({"required_full_candidate":sorted(REQUIRED_FILES),
                     "template_owned_do_not_emit": TEMPLATE_STORAGE_FILE, "max_components":MAX_COMPONENTS,
                     "max_hooks":MAX_HOOKS}) +
                     "。全量输出须包含必需文件；局部修复仅返回本轮指定目标。"
                     "App.tsx 须导入 ./app.css。对照源码校验明细逐项修复，保留已有功能。")
        implement = user + "\n定位建议：" + encode(loc)
        if key != "candidate-1":
            return act("coding", node, key, system, implement, max_tokens)
        draft = act("coding", node, key + "-draft", system, implement, max_tokens)
        files = draft.get("files")
        if not isinstance(files, dict):
            raise ValueError("candidate has no reviewable files")
        review_input = encode({"request": run["request_text"], "acceptance": run["plan"].get("acceptance", []),
                               "files": files})
        if repair_review:
            review_input = encode({"request":run["request_text"],"acceptance":run["plan"].get("acceptance",[]),
                                   "existing_src_paths":["src/"+name for name in names], "candidate_files":files})
            decision = review_candidate(store, rid, act, review_input, files)
        else:
            decision = act("verification", "review", "first", "核对源码与验收条件。返回 action=accept 或 repair。"
                           "repair 必须含实际文件路径 file 和具体问题 issue。", review_input, 1200)
        action = decision.get("action")
        if action == "repair":
            target, issue = decision.get("file"), decision.get("issue")
            if not isinstance(target, str) or target not in files or not isinstance(issue, str) or not issue.strip():
                raise ValueError("invalid review repair")
            draft = act("coding", node, key + "-revision", system,
                        implement + "\n前稿：" + encode(files) + "\n评审意见：" + encode(decision), max_tokens)
        elif action not in (("accept", "pending_native_checks") if repair_review else ("accept",)):
            raise ValueError("invalid review decision")
        store.update_run(rid, event_type="experiment_review", event_payload={"arm": arm, "decision": action,
                                                                            "repair": action == "repair"})
        store.cache_set(rid, node, key, draft)
        return draft
    ModelGateway.generate = generate


if __name__ == "__main__" and sys.argv[1:] == ["--worker"]:
    stdio_worker()

