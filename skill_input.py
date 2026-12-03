"""Export only the inputs authorized for a document-design trial."""
import argparse
import json
from pathlib import Path
from bench import ROOT, baseline, read_cases

SKILL_CASES = ROOT / "dataset" / "design-skill" / "v1"


def load_cases():
    return [json.loads(line) for line in (SKILL_CASES / "cases.jsonl").read_text("utf-8").splitlines()]


def packet(case):
    source = case["baseline"]
    data = {"case_id": case["id"], "deliverables": ["requirements.md", "technical-change.md"]}
    if source == "counter-baseline.json":
        fixture = json.loads((SKILL_CASES / source).read_text("utf-8"))
        data.update(request=case["prompt"], project="已有计数器", version=fixture["version"], files=fixture["files"])
    elif source:
        original = next(row for row in read_cases(case["split"]) if row["id"] == source)
        data.update(request=original["prompt"], project=original["app"], version="repo-change/v1",
                    files=baseline(original))
    else:
        data.update(request=case["prompt"], files={})
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case_id", choices=[case["id"] for case in load_cases()])
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    case = next(row for row in load_cases() if row["id"] == args.case_id)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(packet(case), stream, ensure_ascii=False, indent=2)
        stream.write("\n")
