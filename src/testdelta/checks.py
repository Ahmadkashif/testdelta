"""Reading Python tests: every assertion, what it is about and what it demands.

Works on whole files and on diffs. Diffs show broken pieces of files, so code is read one
statement at a time instead of one file at a time. Test code is parsed, never run.
"""

import ast
import re
import warnings
from dataclasses import dataclass, field

from .text import call_name

BLOCK = re.compile(r"\s*(async\s+)?(def|class|with|for|while|if|elif|else|try|except|finally|match|case)\b.*:\s*(#.*)?$", re.S)
RAISES = {"raises", "assertRaises", "assertRaisesMessage", "assertRaisesRegex", "assertRaisesRegexp", "assert_raises",
          "assert_raises_regex", "assert_raises_message", "raises_regex", "deprecated_call"}
WARNS = {"warns", "assertWarns", "assertWarnsMessage", "assertWarnsRegex", "assert_warns", "assert_warns_message"}
EQUAL = {"assertEqual", "assertEquals", "assertIs", "assertListEqual", "assertDictEqual", "assertTupleEqual", "assertSetEqual",
         "assertAlmostEqual", "assertSequenceEqual", "assertCountEqual", "assertQuerysetEqual", "assertQuerySetEqual",
         "assertHTMLEqual", "assertJSONEqual", "assertMultiLineEqual", "assertXMLEqual", "assert_equal", "assert_allclose",
         "assert_array_equal", "assert_almost_equal", "assert_array_almost_equal", "assert_identical", "assert_quantity_allclose",
         "assert_frame_equal", "assert_series_equal", "eq_", "assertSQLEqual"}
BOOLEAN = {"assertTrue": "True", "assertFalse": "False", "assertIsNone": "None", "assert_": "True"}
warnings.filterwarnings("ignore", category=SyntaxWarning)  # odd escapes in other people's code



# Places where a test reads back what an error, warning or log message said.
SAID = re.compile(r"\b(exc|excinfo|err|error|e|cm|ctx|exc_info|exception|caplog|record\w*|warning\w*|stderr|captured|message)\b")


@dataclass
class Check:
    id: str
    file: str
    line: int
    test: str
    kind: str  # equal, true, raises, warns, contains, compare, row, helper
    source: str
    subject: str = ""
    expected: str = ""
    error: str = ""
    message: str = ""
    negated: bool = False
    context: list[str] = field(default_factory=list)
    rows: list[str] = field(default_factory=list)


@dataclass
class Suite:
    checks: list[Check] = field(default_factory=list)
    empty: list[tuple[str, int, str]] = field(default_factory=list)  # tests that run but check nothing
    skipped: list[str] = field(default_factory=list)  # files that are not Python
    for_request: bool = False  # true for a diff: the tests were written together with this change


@dataclass
class Line:
    number: int
    text: str
    added: bool = True


@dataclass
class Statement:
    lines: list[Line]
    node: ast.stmt | None

    @property
    def text(self):
        return "\n".join(l.text for l in self.lines)

    @property
    def indent(self):
        first = self.lines[0].text
        return len(first) - len(first.lstrip())

    @property
    def added(self):
        return any(l.added for l in self.lines)


def _depth(text: str) -> tuple[int, bool]:
    """Open bracket count and whether a triple-quoted string or line continuation is still open."""
    depth, i, quote = 0, 0, ""
    while i < len(text):
        c = text[i]
        if quote:
            if c == "\\":
                i += 2
                continue
            if text.startswith(quote, i):
                i += len(quote)
                quote = ""
                continue
            if c == "\n" and len(quote) == 1:
                quote = ""
            i += 1
            continue
        if text.startswith(('"""', "'''"), i):
            quote = text[i:i + 3]
            i += 3
            continue
        if c in "\"'":
            quote = c
        elif c == "#":
            i = text.find("\n", i)
            if i < 0:
                break
        elif c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        i += 1
    return depth, len(quote) == 3 or text.rstrip(" ").endswith("\\")


def _parse(text: str) -> ast.stmt | None:
    lines = text.split("\n")
    pad = len(lines[0]) - len(lines[0].lstrip())
    code = "\n".join([lines[0][pad:]] + [l[pad:] if not l[:pad].strip() else l for l in lines[1:]])
    if code.startswith("@"):
        code += "\ndef _(): pass"
    elif BLOCK.match(code):
        code = {"elif": "if x: pass\n", "else": "if x: pass\n", "except": "try: pass\n", "finally": "try: pass\n"}.get(
            re.match(r"\w+", code).group(), "") + code + " pass" if "#" not in lines[-1] else code + "\n    pass"
    try:
        return ast.parse(code).body[0]
    except (SyntaxError, ValueError, IndexError, RecursionError, MemoryError):
        return None


def statements(lines: list[Line], limit: int = 400) -> list[Statement]:
    out, i = [], 0
    while i < len(lines):
        if not lines[i].text.strip() or lines[i].text.lstrip().startswith("#"):
            i += 1
            continue
        end, text = i, lines[i].text
        depth, still_open = _depth(text)
        while (depth > 0 or still_open) and end + 1 < len(lines) and end - i < limit:
            end += 1
            text += "\n" + lines[end].text
            depth, still_open = _depth(text) if end - i < 40 or end % 8 == 0 or end + 1 == len(lines) else (depth, still_open)
        node = _parse(text)
        if node is None and end > i:
            end = i
            node = _parse(lines[i].text)
        out.append(Statement(lines[i:end + 1], node))
        i = end + 1
    return out


def _src(node) -> str:
    try:
        return ast.unparse(node)
    except (AttributeError, RecursionError):
        return ""


def _func(call: ast.Call) -> str:
    return call.func.attr if isinstance(call.func, ast.Attribute) else getattr(call.func, "id", "")


def _text_of(node, names: dict) -> str:
    """The fixed text in a string expression, following variables. Formatted parts become gaps."""
    if isinstance(node, ast.Name) and node.id in names:
        names = {k: v for k, v in names.items() if k != node.id} | {"": names[node.id]}  # never follow a name twice
        node = names[""]
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return " ".join(v.value for v in node.values if isinstance(v, ast.Constant) and isinstance(v.value, str))
    if isinstance(node, ast.BinOp):
        return (_text_of(node.left, names) + " " + _text_of(node.right, names)).strip()
    if isinstance(node, ast.Call):
        inner = node.func.value if isinstance(node.func, ast.Attribute) and _func(node) in ("format", "strip", "join") else None
        if inner is not None:
            return _text_of(inner, names)
        if _func(node) in ("escape", "compile", "dedent", "_", "str") and node.args:
            return _text_of(node.args[0], names)
    return ""


def _resolve(node, names: dict):
    seen = 0
    while isinstance(node, ast.Name) and node.id in names and seen < 3:
        node, seen = names[node.id], seen + 1
    return node


def _raising(call: ast.Call, names: dict) -> dict | None:
    name = _func(call)
    if name not in RAISES | WARNS or not call.args and name != "deprecated_call":
        return None
    error = _src(call.args[0]) if call.args else "DeprecationWarning"
    message = next((_text_of(k.value, names) for k in call.keywords if k.arg in ("match", "msg", "expected_message", "expected_regex", "message")), "")
    if not message and len(call.args) > 1 and re.search("Message|Regex|regex|message|deprecated", name):
        message = _text_of(call.args[1], names)
    subject = ""
    if not message and len(call.args) > 1 and not re.search("Message|Regex|regex|message", name):
        subject = f"{_src(call.args[1])}({', '.join(map(_src, call.args[2:]))})"
    elif re.search("Message|Regex|regex|message", name) and len(call.args) > 2:
        subject = f"{_src(call.args[2])}({', '.join(map(_src, call.args[3:]))})"
    return dict(kind="warns" if name in WARNS or "Warning" in error else "raises", error=error, message=message, subject=subject)


def _looks_literal(node) -> bool:
    try:
        ast.literal_eval(node)
        return True
    except (ValueError, TypeError, SyntaxError, RecursionError, MemoryError):
        return isinstance(node, ast.Name) and bool(re.match(r"expect|want|correct|answer|result$|exp$", node.id))


def _test(node, names: dict) -> dict:
    """What a bare `assert` demands."""
    negated = False
    while isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        node, negated = node.operand, not negated
    if isinstance(node, ast.Compare) and len(node.ops) == 1:
        op, left, right = node.ops[0], node.left, node.comparators[0]
        if isinstance(op, (ast.Eq, ast.Is, ast.NotEq, ast.IsNot)):
            if _looks_literal(left) and not _looks_literal(right):
                left, right = right, left
            return dict(kind="equal", subject=_src(_resolve(left, names)), expected=_src(_resolve(right, names)),
                        negated=negated ^ isinstance(op, (ast.NotEq, ast.IsNot)))
        if isinstance(op, (ast.In, ast.NotIn)):
            found = dict(kind="contains", subject=_src(_resolve(right, names)), expected=_src(_resolve(left, names)),
                         negated=negated ^ isinstance(op, ast.NotIn))
            if SAID.search(_src(right)):
                found["message"] = _text_of(left, names)
            return found
        return dict(kind="compare", subject=_src(left), expected=_src(right), negated=negated)
    return dict(kind="equal", subject=_src(_resolve(node, names)), expected="False" if negated else "True")


def _call(call: ast.Call, names: dict) -> dict | None:
    if found := _raising(call, names):
        return found
    name, args = _func(call), call.args
    if name in EQUAL and len(args) >= 2:
        left, right = args[0], args[1]
        if _looks_literal(left) and not _looks_literal(right):
            left, right = right, left
        return dict(kind="equal", subject=_src(_resolve(left, names)), expected=_src(_resolve(right, names)))
    if name in BOOLEAN and args:
        inner = _test(args[0], names) if name != "assertIsNone" else dict(kind="equal", subject=_src(args[0]), expected="None")
        if name == "assertFalse":
            if inner["kind"] == "equal" and inner["expected"] == "True" and not inner.get("negated"):
                inner["expected"] = "False"
            else:
                inner["negated"] = not inner.get("negated", False)
        return inner
    if name in ("assertIn", "assertNotIn") and len(args) >= 2:
        return _test(ast.Compare(args[0], [ast.In() if name == "assertIn" else ast.NotIn()], [args[1]]), names)
    if name in ("assertNotEqual", "assertIsNot", "assertIsNotNone") and args:
        return dict(kind="equal", subject=_src(args[0]), expected=_src(args[1]) if len(args) > 1 else "None", negated=True)
    if name.startswith("assert") or re.match(r"_?(assert|check|verify)_\w+|_assert\w*|_?check[A-Z]?\w*$", name):
        return dict(kind="helper", subject=", ".join(map(_src, args))[:600], expected="")
    if name == "fail":
        return dict(kind="helper", subject="", expected="")
    return None


def _demand(statement: Statement, names: dict) -> tuple[dict | None, ast.AST | None]:
    node = statement.node
    if isinstance(node, ast.Assert):
        return _test(node.test, names), node
    if isinstance(node, (ast.With, ast.AsyncWith)):
        for item in node.items:
            if isinstance(item.context_expr, ast.Call) and (found := _raising(item.context_expr, names)):
                return found, node
    if isinstance(node, ast.Expr):
        value = node.value.value if isinstance(node.value, ast.Await) else node.value
        if isinstance(value, ast.Call):
            return _call(value, names), node
    return None, None


def _parametrize(node: ast.stmt) -> tuple[list[str], list[ast.AST]]:
    """Argument names and rows of a pytest.mark.parametrize decorator."""
    if not isinstance(node, ast.FunctionDef) or not node.decorator_list:
        return [], []
    call = node.decorator_list[0]
    if not isinstance(call, ast.Call) or _func(call) not in ("parametrize", "expand", "parameterized") or not call.args:
        return [], []
    table = call.args[1] if len(call.args) > 1 else call.args[0]
    names = []
    try:
        value = ast.literal_eval(call.args[0]) if len(call.args) > 1 else ""
        names = [n.strip() for n in value.split(",")] if isinstance(value, str) else [str(v) for v in value]
    except (ValueError, TypeError):
        pass
    return names, list(table.elts) if isinstance(table, (ast.List, ast.Tuple)) else []


def read_lines(path: str, lines: list[Line], where: str = "") -> Suite:
    """Read the checks in one file, or one piece of a file. Only added lines count as checks."""
    suite, stack, names = Suite(), [], {}
    params: list[str] = []
    rows: list[tuple[str, bool]] = []
    body: list[Statement] = []
    counts: dict[str, list] = {}
    if where:
        stack.append((0 if where.startswith("def") else -1, re.sub(r"\W.*", "", re.sub(r"^\s*(async )?(def|class) ", "", where)), "def" in where.split()[:2]))
    all_statements = statements(lines)
    per_test: list[tuple[Check, int]] = []

    def test_name():
        return ".".join(n for _, n, _ in stack) or "(module level)"

    contexts: dict[str, list[str]] = {}
    for index, st in enumerate(all_statements):
        node, indent = st.node, st.indent
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "_" and st.text.lstrip().startswith("@"):
            found_names, elts = _parametrize(node)
            if elts:
                params = params or found_names
                for elt in elts:
                    at = min(getattr(elt, "lineno", 1) - 1, len(st.lines) - 1)
                    until = min(getattr(elt, "end_lineno", at + 1), len(st.lines))
                    rows.append((_src(elt), any(l.added for l in st.lines[at:until])))
            continue
        while stack and indent <= stack[-1][0]:
            stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            is_def = not isinstance(node, ast.ClassDef)
            stack.append((indent, node.name, is_def))
            if is_def:
                names = {}
                if node.name.startswith("test") and not any(d for _, _, d in stack[:-1]):
                    counts[test_name()] = [0, st.lines[0].number, st.lines[0].added]
                fresh = [r for r, new in rows if new]
                contexts[test_name()] = ["\n".join(fresh)] if fresh else []
                if fresh and not st.added:
                    per_test.append((Check("", path, st.lines[0].number, test_name(), "row", "\n".join(fresh), subject=fresh[0], rows=fresh), index))
                current_rows, rows, current_params, params = fresh, [], params, []
                counts.setdefault(test_name(), [0, st.lines[0].number, False]).append((current_params, current_rows))
            continue
        name = test_name()
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            names[node.targets[0].id] = node.value
        demand, _ = _demand(st, names)
        if demand is None:
            if st.added and node is not None and isinstance(node, ast.Expr) and isinstance(node.value, (ast.Tuple, ast.List, ast.Dict)) \
                    and len(st.text.strip()) > 8:
                per_test.append((Check("", path, st.lines[0].number, name, "row", st.text.strip().rstrip(","), subject=_src(node.value), rows=[_src(node.value)]), index))
            if not isinstance(node, (ast.Import, ast.ImportFrom)):
                contexts.setdefault(name, []).append(st.text.strip()[:800])
            continue
        if name in counts:
            counts[name][0] += 1
        inner = []
        if demand["kind"] in ("raises", "warns"):
            for later in all_statements[index + 1:index + 8]:
                if later.indent <= indent:
                    break
                inner.append(later.text.strip())
            demand["subject"] = demand["subject"] or "\n".join(inner)
        if not (st.added or any(l.added for l in st.lines)):
            continue
        if len(st.text) > 6000:
            continue
        dedented = "\n".join(l.text[indent:] if not l.text[:indent].strip() else l.text for l in st.lines)
        shown = dedented + "".join("\n    " + i for i in inner[:3])
        check = Check("", path, st.lines[0].number, name, source=shown.strip(), **demand)
        if check.kind == "equal" and not check.message and SAID.search(check.subject):
            check.message = _text_of(ast.parse(check.expected, mode="eval").body, names) if check.expected else ""
        info = counts.get(name, [0])[-1]
        if isinstance(info, tuple):
            check.rows = info[1]
            if check.expected in info[0] and len(info[0]) > 1:
                check.expected = "each row's " + check.expected
        per_test.append((check, index))
    for check, _ in per_test:
        check.context = contexts.get(check.test, [])
        suite.checks.append(check)
    for name, info in counts.items():
        if info[0] == 0 and len(info) > 2 and info[2] is True and not any(c.test == name for c, _ in per_test):
            suite.empty.append((path, info[1], name))
    return suite


def _join(suites: list[Suite]) -> Suite:
    whole = Suite()
    for s in suites:
        whole.checks += s.checks
        whole.empty += s.empty
        whole.skipped += s.skipped
    for number, check in enumerate(whole.checks, 1):
        check.id = f"T{number}"
    return whole


def read_files(files: dict[str, str]) -> Suite:
    return _join([read_lines(p, [Line(n, t) for n, t in enumerate(text.split("\n"), 1)]) if p.endswith(".py")
                  else Suite(skipped=[p]) for p, text in files.items()])


def diff_hunks(diff: str):
    """Yield (path, function shown in the hunk header, new-side lines) for each hunk."""
    path, lines, where, number, left_old, left_new = "", [], "", 0, 0, 0
    for raw in diff.replace("\r\n", "\n").split("\n"):
        if left_old > 0 or left_new > 0:
            mark, text = raw[:1], raw[1:]
            if mark == "\\":
                continue
            if mark == "-":
                left_old -= 1
            elif mark == "+":
                lines.append(Line(number, text, True))
                number, left_new = number + 1, left_new - 1
            else:
                lines.append(Line(number, text, False))
                number, left_old, left_new = number + 1, left_old - 1, left_new - 1
            if left_old <= 0 and left_new <= 0:
                yield path, where, lines
            continue
        if raw.startswith("+++ "):
            path = re.sub(r"^b/", "", raw[4:].split("\t")[0].strip())
        elif m := re.match(r"@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@ ?(.*)", raw):
            left_old, number, left_new = int(m[1] or 1), int(m[2]), int(m[3] or 1)
            where, lines = m[4].strip(), []


def read_diff(diff: str) -> Suite:
    suites, skipped = [], []
    for path, where, lines in diff_hunks(diff):
        if path == "/dev/null":
            continue
        if path.endswith(".py"):
            suites.append(read_lines(path, lines, where if re.match(r"\s*(async )?(def|class) ", where) else ""))
        elif path not in skipped:
            skipped.append(path)
    suite = _join(suites + [Suite(skipped=skipped)])
    suite.for_request = True
    return suite


def introduced_names(diff: str) -> set[str]:
    """Names a code change defines for the first time: functions, classes and arguments."""
    new, old = set(), set()
    for raw in diff.split("\n"):
        names = re.findall(r"\b(?:def|class)\s+(\w+)", raw) + re.findall(r"[(,]\s*(\w+)\s*(?::[^,=)]+)?=", raw if "def " in raw else "")
        if raw.startswith("+") and not raw.startswith("+++"):
            new.update(names)
        else:
            old.update(re.findall(r"\w+", raw))
    common = {n for kind in (dict, list, set, str) for n in dir(kind)}
    return {n for n in new - old - common if len(n) > 2}
