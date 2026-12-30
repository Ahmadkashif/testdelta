"""The visual map: one self-contained HTML page."""

import json
from importlib import resources

from .match import Delta


def to_dict(delta: Delta, name: str, url: str = "", note: str = "") -> dict:
    linked = {l.claim for v in delta.verdicts for l in v.links}
    untested, unclear = {c.id for c in delta.untested}, {c.id for c in delta.unclear}
    statements = [
        {"id": c.id, "quote": c.quote, "line": c.line, "kind": c.kind,
         "state": "untested" if c.id in untested else "unclear" if c.id in unclear else "linked" if c.id in linked else "context"}
        for c in sorted([*delta.claims, *(b for b in delta.background if b.id in linked)], key=lambda c: (c.line, c.id))
    ]
    checks = [
        {"id": v.check.id, "group": v.group, "file": v.check.file, "line": v.check.line, "test": v.check.test, "source": v.check.source,
         "reasons": v.reasons, "notes": v.notes, "key": v.key, "confirmed": v.confirmed,
         "links": [{"to": l.claim, "score": l.score, "shared": l.shared} for l in v.links]}
        for v in delta.verdicts
    ]
    return {"name": name, "url": url, "note": note, "statements": statements, "checks": checks,
            "empty": [{"file": f, "line": n, "test": t} for f, n, t in delta.suite.empty], "skipped": delta.suite.skipped}


def page(cases: list[dict], demo: bool = False) -> str:
    template = resources.files("testdelta").joinpath("page.html").read_text(encoding="utf-8")
    data = json.dumps({"demo": demo, "cases": cases}, ensure_ascii=False).replace("<", "\\u003c")
    return template.replace("/*DATA*/null", data.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))
