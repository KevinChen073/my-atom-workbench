"""Positive and mutated browser controls for the v3 selector changes."""
import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from calibrate import fixture, probe, NEW

SCRIPT = NEW.with_name("preview_v3.mjs")

def run(job):
    task, label, good, body = job
    result = probe(SCRIPT, task, {"/preview/replay/":{"mime":"text/html","body":body}})
    passed = result["status"] == "sample_checks_passed"
    return {"task":task,"control":label,"expected":good,"passed":passed,
            "correct":passed == good,"stop": result.get("stopped_at")}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    jobs = []
    for task in ("bulletin","elder_clicker","insert-row","mobile_ordering"):
        for bad in (False, True):
            body = fixture(task,bad)["/preview/replay/"]["body"]
            if task == "elder_clicker":
                body = body.replace("点击老爷爷","点击田园爷爷得分")
            if task == "insert-row":
                body = body.replace("<td>早班</td>",'<td><input value="早班"></td>')
            jobs.append((task,"mutation" if bad else "valid",not bad,body))
    for bad in (False, True):
        amount = "50" if bad else "n"
        memory = """<label>金额<input id="v"></label><button onclick="n+=Number(v.value);out.textContent=VALUE">累加</button><button onclick="n=0;out.textContent=0">清空记忆</button><p><span>记忆</span><span id="out">0</span></p><script>let n=0</script>""".replace("VALUE",amount)
        column = """<table><thead><tr><th>品名</th><th>数量</th></tr></thead><tbody><tr><td>铅笔</td><td><input value="8"></td></tr></tbody></table><button onclick="document.querySelector('thead tr').children[1].insertAdjacentHTML('beforebegin','<th>单位</th>');document.querySelector('tbody tr').insertCell(1).innerHTML='<input value=UNIT>'">在数量前插列</button>""".replace("UNIT","盒" if bad else "支")
        for task, html in (("memory-total",memory),("insert-column",column)):
            jobs.append((task,"wrong_value" if bad else "alternative_DOM",not bad,
                         '<meta charset="utf-8"><main id="root">'+html+'</main>'))
    with ThreadPoolExecutor(max_workers=3) as pool:
        rows = list(pool.map(run,jobs))
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(rows,ensure_ascii=False,indent=2),"utf8")
    print(sum(row["correct"] for row in rows), "/",len(rows),flush=True)
    if not all(row["correct"] for row in rows):
        raise SystemExit(1)
if __name__ == "__main__":
    main()
