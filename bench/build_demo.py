"""Copy four permissively licensed cases from SWE-bench-extra (CC BY 4.0) into the package."""

import json
import re
from pathlib import Path

from common import rebench

CASES = {
    "fronzbot__blinkpy-274": "The tests cover failed requests. No check was found for the sentence about the available property.",
    "scrapy__protego-27": "The title asks for robots.txt to be accepted as bytes. The project settled on refusing them, and its test locks that in.",
    "horejsek__python-fastjsonschema-126": "The behaviour was asked for. The exact error type and wording in the tests were not.",
    "algorand__pyteal-45": "The tests insist on an error type the request never names.",
}
rows = {r["instance_id"]: r for r in rebench()}
out = []
for name, note in CASES.items():
    r = rows[name]
    assert r["license"] in ("mit", "bsd-3-clause")
    number = re.search(r"\d+$", name).group()
    out.append({"repo": r["repo"], "number": number, "url": f"https://github.com/{r['repo']}/pull/{number}", "license": r["license"], "note": note,
                "request": r["problem_statement"], "tests": r["test_patch"], "change": r["patch"]})
target = Path(__file__).resolve().parent.parent / "src/testdelta/demo_data/cases.json"
target.parent.mkdir(exist_ok=True)
target.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
print(target.stat().st_size, "bytes")
