"""Plant contradictions in real tests, without looking at the request, and count how many are caught."""

import copy
import re

from testdelta.checks import Check

FLIP = {"True": "False", "False": "True", "None": "0"}


def plant(check: Check) -> Check | None:
    """Change what an equality check expects. The rule never sees the request."""
    if check.kind != "equal" or check.negated:
        return None
    value = check.expected
    if value in FLIP:
        new = FLIP[value]
    elif re.fullmatch(r"-?\d+", value):
        new = str(int(value) + 1)
    elif re.fullmatch(r"-?\d+\.\d+", value):
        new = str(float(value) + 1)
    elif value[:1] in "'\"" and value[-1:] == value[:1]:
        new = value[:-1] + "_x" + value[-1]
    elif value[:1] == "[" and value[-1:] == "]":
        new = "[None]" if value == "[]" else "[]"
    elif value[:1] == "(" and value[-1:] == ")":
        new = "()"
    elif value[:1] == "{" and value[-1:] == "}":
        new = "{}" if value != "{}" else "{'x': 1}"
    else:
        return None
    out = copy.copy(check)
    out.expected, out.source = new, check.source.replace(value, new)
    return out
