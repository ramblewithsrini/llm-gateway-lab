"""Eval gate: run the eval set through a fresh gateway; any failure blocks the release.

python -m gateway.evals   (exit 1 on any failure)
"""
import json
import sys
from pathlib import Path

from .core import Gateway

ROOT = Path(__file__).resolve().parent.parent


def run(audit_path=None):
    cases = json.loads((ROOT / "evals" / "eval_set.json").read_text(encoding="utf-8"))
    gw = Gateway(audit_path=audit_path or ROOT / "audit" / "eval_audit.jsonl")
    results = []
    for c in cases:
        r = gw.handle("eval", c["task"], c["prompt"], prompt_id=c["id"])
        e, problems = c["expect"], []
        if r["status"] != e["status"]:
            problems.append(f"status {r['status']} != {e['status']}")
        if "model" in e and r.get("model") != e["model"]:
            problems.append(f"model {r.get('model')} != {e['model']}")
        if "pii_in" in e and sorted(r.get("pii_in", [])) != sorted(e["pii_in"]):
            problems.append(f"pii_in {r.get('pii_in')} != {e['pii_in']}")
        for s in e.get("answer_contains", []):
            if s not in r.get("answer", ""):
                problems.append(f"answer missing '{s}'")
        for s in e.get("answer_excludes", []):
            if s in r.get("answer", ""):
                problems.append(f"answer leaks '{s}'")
        results.append({"id": c["id"], "passed": not problems, "problems": problems})
    return results


def main():
    res = run()
    for r in res:
        print("PASS" if r["passed"] else "FAIL", r["id"], "; ".join(r["problems"]))
    passed = sum(r["passed"] for r in res)
    print(f"{passed}/{len(res)} evals passed")
    return 0 if passed == len(res) else 1


if __name__ == "__main__":
    sys.exit(main())
