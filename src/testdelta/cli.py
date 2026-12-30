"""Command line entry point."""

import argparse
import json
import sys
import textwrap
import webbrowser
from importlib import resources
from pathlib import Path

from .checks import introduced_names, read_diff, read_files
from .match import Delta, compare
from .render import page, to_dict
from .request import from_session, read_request

TITLES = [
    ("contradicts", "CONTRADICTS THE REQUEST"),
    ("unasked", "TESTED, NEVER ASKED"),
    ("untested", "ASKED, NO CHECK FOUND"),
    ("asked", "ASKED AND TESTED"),
    ("unplaced", "COULD NOT PLACE"),
]


def build(request: str, suite, change: str = "", decisions: dict | None = None) -> Delta:
    return compare(request, read_request(request), suite, introduced_names(change) if change else set(), decisions)


def _short(text: str, width: int = 96) -> str:
    return textwrap.shorten(" ".join(text.split()), width, placeholder=" ...")


def report(delta: Delta, name: str = "") -> str:
    out = [name, "=" * len(name)] if name else []
    for group, title in TITLES:
        if group == "untested":
            missing = [*delta.untested, *delta.unclear]
            if missing:
                out.append(f"\n{title} ({len(missing)})")
            for c in missing:
                out.append(f"  line {c.line}: \"{_short(c.quote)}\"" + ("  [unsure: some checks could not be placed]" if c in delta.unclear else ""))
            continue
        rows = delta.group(group)
        if rows:
            out.append(f"\n{title} ({len(rows)})")
        for v in rows:
            out.append(f"  {v.check.file}:{v.check.line}  {_short(v.check.source.splitlines()[0])}")
            if v.links:
                out.append(f"      request: \"{_short(delta.statement(v.links[0].claim).quote)}\"")
            out += [f"      why: {r}" for r in v.reasons + v.notes]
    for path, line, test in delta.suite.empty:
        out.append(f"\nRUNS BUT CHECKS NOTHING: {test} ({path}:{line})")
    if delta.suite.skipped:
        out.append(f"\nNot read (only Python tests are supported): {', '.join(delta.suite.skipped)}")
    return "\n".join(out).lstrip("\n")


def demo(out: Path) -> int:
    cases = []
    folder = resources.files("testdelta").joinpath("demo_data")
    for row in json.loads(folder.joinpath("cases.json").read_text(encoding="utf-8")):
        delta = build(row["request"], read_diff(row["tests"]), row["change"])
        print(report(delta, f"{row['repo']} #{row['number']}") + "\n")
        cases.append(to_dict(delta, row["repo"], url=row["url"], note=row["note"]))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page(cases, demo=True), encoding="utf-8")
    print(f"Wrote {out}")
    return 0


def _read(path: str) -> str:
    return sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8", errors="replace")


def _collect(paths: list[str]) -> dict[str, str]:
    files = {}
    for given in map(Path, paths):
        if given.is_dir():
            found = sorted(p for p in given.rglob("*.py") if p.name.startswith("test_") or p.name.endswith("_test.py") or p.name == "tests.py")
        else:
            found = [given]
        for p in found:
            files[str(p)] = p.read_text(encoding="utf-8", errors="replace")
    return files


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="testdelta", description="Compare what was asked for with what the tests check.")
    sub = parser.add_subparsers(dest="command", required=True)
    m = sub.add_parser("map", help="compare a request with tests")
    source = m.add_mutually_exclusive_group(required=True)
    source.add_argument("--request", help="text or Markdown file with the request, or - for standard input")
    source.add_argument("--session", help="coding session log in JSON lines; what the person typed becomes the request")
    tests = m.add_mutually_exclusive_group(required=True)
    tests.add_argument("--tests", nargs="+", help="Python test files or folders")
    tests.add_argument("--diff", help="diff that adds the tests; only added checks are read")
    m.add_argument("--change", help="diff of the code change, to spot names it made up")
    m.add_argument("--decisions", help="decisions.json saved from the page")
    m.add_argument("--html", help="write the visual map here")
    m.add_argument("--json", help="write the result as JSON here")
    m.add_argument("--open", action="store_true", help="open the visual map in a browser")
    m.add_argument("--fail-on", default="", help="comma list: contradicts, unasked, untested. Exit 1 if any is found")
    d = sub.add_parser("demo", help="run on real public issues shipped with the tool")
    d.add_argument("--out", default="demo/index.html")
    args = parser.parse_args(argv)
    if args.command == "demo":
        return demo(Path(args.out))

    wanted = {f.strip() for f in args.fail_on.split(",") if f.strip()}
    if wanted - {"contradicts", "unasked", "untested"}:
        parser.error("--fail-on takes contradicts, unasked and untested")
    try:
        request = _read(args.request) if args.request else from_session(_read(args.session))
        suite = read_diff(_read(args.diff)) if args.diff else read_files(_collect(args.tests))
        change = _read(args.change) if args.change else ""
        decisions = json.loads(_read(args.decisions)) if args.decisions else None
    except (OSError, ValueError) as error:
        print(f"testdelta: {error}", file=sys.stderr)
        return 2
    if not request.strip():
        print("testdelta: the request is empty", file=sys.stderr)
        return 2
    if not suite.checks and not suite.empty:
        print("testdelta: no Python checks found", file=sys.stderr)
        return 2
    delta = build(request, suite, change, decisions)
    print(report(delta))
    data = to_dict(delta, args.request or args.session)
    if args.json:
        Path(args.json).write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    if args.html or args.open:
        target = Path(args.html or "testdelta.html")
        target.write_text(page([data]), encoding="utf-8")
        print(f"\nWrote {target}")
        if args.open:
            webbrowser.open(target.resolve().as_uri())
    counts = {"untested": len(delta.untested), **{g: len(delta.group(g)) for g in ("contradicts", "unasked")}}
    return int(any(counts[w] for w in wanted))
