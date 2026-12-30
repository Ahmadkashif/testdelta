"""Turning prose and code into comparable tokens."""

import ast
import re

STOP = set(
    """a an the this that these those it its is are was were be been being am i we you he she they me my our your
    of to in on at by for from with without as and or but if then else so than there here have has had do does did
    not no can could will would should must may might shall just also only very really some any all each both other
    when while where which who what how why because about into onto over under after before between up down out off
    use used using get got make made like see want need please thank thanks hi hello issue bug problem expected actual
    behavior behaviour result following example self assert test tests def return import true false none class
    e g ie eg etc vs via s t ve re ll d m one two e.g i.e""".split()
)
WORD = re.compile(r"\d+\.\d+|[A-Za-z0-9_]+")
CAMEL = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+")
SAME = {"throw": "rais", "thrown": "rais", "rais": "rais", "exception": "error", "null": "none", "crash": "error",
        "colour": "color", "behaviour": "behavior"}


def stem(word: str) -> str:
    for end in ("ies", "ing", "ed", "es", "s", "e"):
        if word.endswith(end) and len(word) - len(end) >= 3 and not word.endswith("ss"):
            word = word[: -len(end)] + ("y" if end == "ies" else "")
            break
    if len(word) > 3 and word[-1] == word[-2] and word[-1] not in "sl":
        word = word[:-1]
    return SAME.get(word, word)


def tokens(text: str) -> set[str]:
    """Stemmed words, plus whole identifiers written as `=name` when they look like code."""
    found = set()
    for raw in WORD.findall(re.sub(r"\\[nrt](?=\W|[A-Z])", " ", text)):
        parts = CAMEL.findall(raw)
        if len(parts) > 1 and not raw.isdigit():
            found.add("=" + raw.strip("_").lower())
        for part in parts or [raw]:
            low = part.lower()
            if low not in STOP and (len(low) > 1 or low.isdigit()):
                found.add(stem(low))
    return found


def value_key(source: str) -> str:
    """A comparison key: literals by value, anything else by its normalised source."""
    source = source.strip()
    try:
        tree = ast.parse(source, mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return re.sub(r"\s+", "", source).strip("'\"")
    try:
        value = ast.literal_eval(tree)
        return value if isinstance(value, str) else repr(value)
    except (ValueError, TypeError, SyntaxError, RecursionError, MemoryError):
        return re.sub(r"\s+", "", ast.unparse(tree))


def same_value(a: str, b: str) -> bool:
    if is_literal(a) and is_literal(b):
        return ast.literal_eval(a.strip()) == ast.literal_eval(b.strip())
    return value_key(a) == value_key(b)


def is_literal(source: str) -> bool:
    try:
        ast.literal_eval(source.strip())
        return True
    except (ValueError, TypeError, SyntaxError, RecursionError, MemoryError):
        return False


def call_name(source: str) -> str:
    """The last name being called in an expression: `a.b(c)` gives `b`."""
    try:
        node = ast.parse(source.strip(), mode="eval").body
    except (SyntaxError, ValueError):
        found = re.findall(r"([A-Za-z_]\w*)\s*\(", source)
        return found[0] if found else ""
    while isinstance(node, (ast.Subscript, ast.Attribute, ast.Await)):
        node = node.value
    if isinstance(node, ast.Call):
        return node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
    return ""


def call_key(source: str) -> str:
    """The call with module prefixes dropped, so `np.f(1)` and `f(1)` compare equal."""
    try:
        node = ast.parse(source.strip(), mode="eval").body
    except (SyntaxError, ValueError):
        return re.sub(r"\s+", "", source)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        root = node.func.value
        while isinstance(root, ast.Attribute):
            root = root.value
        if isinstance(root, ast.Name):
            node.func = ast.Name(node.func.attr)
    return re.sub(r"\s+", "", ast.unparse(node))
