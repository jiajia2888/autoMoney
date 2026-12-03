"""Pass encrypted test evidence to an isolated Node process in memory only."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.security import cipher


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", type=Path, required=True)
    args = parser.parse_args()
    plan = args.plan.resolve()
    if not plan.is_relative_to((ROOT / "data/comment-action-probe").resolve()):
        raise ValueError("Expected a local test plan")
    journal = json.loads(cipher(ROOT / "data").decrypt((plan.parent / "journal.enc").read_bytes()))
    envelopes = []
    for operation in ("post", "reply"):
        calls = journal[operation]["response"]["data"]["__comment_test__"]["native_calls"]
        if len(calls) != 1:
            raise ValueError("Expected one acknowledged native call")
        envelopes.append({"operation": operation, "envelope": calls[0]})
    result = subprocess.run(["node", str(ROOT / "scripts/check_independent_comment_runtime.cjs")], input=json.dumps({"source": str(ROOT / ".cache/client-protocol/virtual_svg-icons-register.publishCjCx5HhZH5.js"), "envelopes": envelopes}), capture_output=True, text=True, encoding="utf-8", timeout=15)
    if result.returncode:
        raise RuntimeError("Independent runtime check failed; live parameters suppressed")
    report = json.loads(result.stdout)
    path = plan.parent / "independent-runtime-report.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"report": str(path), **report}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
