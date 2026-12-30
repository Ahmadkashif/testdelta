"""Count how many requests each word appears in. Uses SWE-bench-extra only, never the benchmark data."""

import collections
import json
from pathlib import Path

from common import rebench, repo, swebench
from testdelta.text import tokens

seen = {repo(i) for i in swebench()}
rows = [r for r in rebench() if repo(r["instance_id"]) not in seen]
counts = collections.Counter(t for r in rows for t in tokens(r["problem_statement"]))
kept = {t: n for t, n in sorted(counts.items()) if n >= 5}
out = Path(__file__).resolve().parent.parent / "src/testdelta/wordcounts.json"
out.write_text(json.dumps({"source": "nebius/SWE-bench-extra, CC BY 4.0, word counts only", "requests": len(rows), "counts": kept}, separators=(",", ":")))
print(len(rows), "requests", len(kept), "words", out.stat().st_size, "bytes")
