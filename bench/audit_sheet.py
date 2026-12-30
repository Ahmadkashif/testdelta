"""Print a blind labelling sheet: the request, its statements and the checks, with no verdicts."""

import json
from pathlib import Path

from common import rebench
from testdelta.checks import introduced_names, read_diff
from testdelta.request import read_request


def audit_cases():
    """23 short cases drawn at random from the part of SWE-bench-extra kept apart from tuning.

    An earlier draw of 24 showed that the first version was poor, so those became tuning data. This is the second
    draw. One case that appeared in both draws was dropped.
    """
    rows = {r["instance_id"]: r for r in rebench()}
    for name in json.loads((Path(__file__).parent / "audit_labels.json").read_text())["cases"]:
        r = rows[name]
        yield r, read_request(r["problem_statement"]), read_diff(r["test_patch"]), introduced_names(r["patch"])


if __name__ == "__main__":
    for r, claims, suite, new in audit_cases():
        print(f"\n######## {r['instance_id']}\n{r['problem_statement'].strip()[:1000]}\n--- statements")
        for c in claims:
            if c.is_ask:
                print(f"{c.id}: {c.quote[:110]}")
        print("--- checks")
        for c in suite.checks:
            print(f"{c.id} [{c.test}] {c.source[:300]}\n     about: {c.subject[:160]}  rows: {str(c.rows[:3])[:120] if c.kind != 'row' else ''}\n     setup: {' | '.join(c.context)[-260:]}")
