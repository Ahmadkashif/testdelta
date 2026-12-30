"""Linking checks to statements in the request, and sorting both into four groups."""

import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from functools import cache
from importlib import resources

from .checks import Check, Suite
from .request import ACCEPT, APPEAR, CONTAIN, RAISING, Claim, Outcome, read_background
from .text import call_key, call_name, is_literal, same_value, tokens, value_key

# On the tuning repositories, 10% of checks taken from an unrelated issue in the same project score above this.
LINK = 0.12
STRINGS = re.compile(r"['\"]([^'\"]+)['\"]")
BUILTIN_ERRORS = {"Exception", "AssertionError", "SystemExit"}


@dataclass
class Link:
    claim: str
    check: str
    score: float
    shared: list[str]


@dataclass
class Verdict:
    check: Check
    group: str  # asked, unasked, contradicts or unplaced
    reasons: list[str] = field(default_factory=list)
    links: list[Link] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    key: str = ""
    confirmed: bool | None = None


@dataclass
class Delta:
    claims: list[Claim]
    verdicts: list[Verdict]
    untested: list[Claim]
    suite: Suite
    unclear: list[Claim] = field(default_factory=list)  # asks we could not match, while some checks are unplaced
    background: list[Claim] = field(default_factory=list)

    def statement(self, id: str) -> Claim:
        return next(c for c in [*self.claims, *self.background] if c.id == id)

    def group(self, name: str) -> list[Verdict]:
        return [v for v in self.verdicts if v.group == name]


@cache
def _weights() -> tuple[int, dict[str, int]]:
    data = json.loads(resources.files("testdelta").joinpath("wordcounts.json").read_text())
    return data["requests"], data["counts"]


def weight(token: str) -> float:
    total, counts = _weights()
    return math.log((total + 1) / (counts.get(token, 0) + 1)) * (1.3 if token.startswith("=") else 1.0)


def check_tokens(check: Check) -> dict[str, float]:
    """Tokens of a check, weighted by how close they sit to the assertion itself."""
    out: dict[str, float] = {}
    layers = [(" ".join(check.context), 0.5), (check.test, 0.7),
              (" ".join([check.source, check.subject, check.expected, check.error, check.message, *check.rows]), 1.0)]
    for text, strength in layers:
        for token in tokens(text):
            out[token] = strength
    return out


def similarity(claim_words: set[str], check_words: dict[str, float]) -> tuple[float, list[str]]:
    """Weighted word overlap. Rare words count most, and a long test is not punished much for its length."""
    shared = [t for t in claim_words if t in check_words]
    if not shared:
        return 0.0, []
    overlap = sum(weight(t) * check_words[t] for t in shared)
    claim_size = sum(weight(t) for t in claim_words)
    check_size = sum(weight(t) * s for t, s in check_words.items())
    score = overlap / (claim_size**0.7 * check_size**0.3 + 4)
    shared.sort(key=lambda t: -weight(t) * check_words[t])
    return score, shared


def _readable(shared: list[str], quote: str) -> list[str]:
    """The shared words as the request spells them, longest first when one contains another."""
    spelled = []
    for word in dict.fromkeys(re.findall(r"\w+", quote)):
        if tokens(word) & set(shared):
            spelled.append((min(shared.index(t) for t in tokens(word) if t in shared), word))
    words = [w for _, w in sorted(spelled)]
    return [w for w in words if not any(w != o and w.lower() in o.lower() for o in words)][:6]


def _unasked(check: Check, request: str, request_words: set[str]) -> list[str]:
    """Specific things the check insists on that the request never mentions."""
    reasons = []
    if check.message:
        words = tokens(check.message)
        size = sum(map(weight, words))
        if words and sum(weight(w) for w in words if w in request_words) < 0.6 * size:
            reasons.append(f"demands the wording \"{' '.join(check.message.split())[:120]}\"")
    if check.error and check.kind in ("raises", "warns"):
        names = [n.split(".")[-1] for n in re.findall(r"[\w.]+", check.error)]
        missing = [n for n in names if n not in BUILTIN_ERRORS and n.lower() not in request.lower()]
        if names and len(missing) == len(names):
            reasons.append(f"demands {'a warning' if check.kind == 'warns' else 'an error'} of type {missing[0]}")
    return reasons


def _notes(check: Check, request: str, new_names: set[str]) -> list[str]:
    """Names the change made up. Worth seeing, but not proof that the check strays from the request."""
    code = " ".join([check.source, check.subject, *check.context])
    return [f"relies on the name {n}, which the change made up" for n in sorted(new_names)
            if re.search(rf"\b{re.escape(n)}\b", code) and not re.search(rf"\b{re.escape(n)}\b", request)]


def _error_name(value: str) -> str:
    if re.fullmatch(r"[A-Z]\w*[a-z]\w*", value) and value not in ("True", "False", "None"):
        return value
    m = re.match(r"(?:\w+\.)*(\w+(?:Error|Exception|Warning))\b", value.strip("`'\" "))
    return m.group(1) if m else ""


def _conflict(outcome: Outcome, peers: list[Outcome], check: Check) -> str:
    """Why a check cannot hold if the request gets what it asked for. Empty when it can."""
    if check.negated or outcome.role == "shown" or not outcome.subject or not check.subject:
        return ""
    name = call_name(outcome.subject)
    if not name or not re.search(rf"\b{re.escape(name)}\b", check.subject):
        return ""
    if re.search(r"\(\)$", outcome.subject.strip()):
        return ""  # a call with no arguments depends on state we cannot see
    same_call = call_key(outcome.subject) in re.sub(r"\s+", "", check.subject) or call_key(outcome.subject) == call_key(check.subject)
    error = _error_name(outcome.value)
    if check.kind == "raises":
        wanted = check.error.split(".")[-1]
        if error and outcome.role == "bad" and error == wanted and same_call:
            return f"expects {wanted}, which the request reports as the bug"
        if not error and outcome.role == "good" and same_call and check.subject.count("\n") == 0:
            return f"expects {wanted}, but the request wants {outcome.value[:80]}"
        return ""
    if check.kind != "equal" or check.expected.startswith("each row's") or not same_call:
        return ""
    if call_key(outcome.subject) != call_key(check.subject):
        return ""
    if error:
        return f"expects a value, but the request wants {error}" if outcome.role == "good" else ""
    same = same_value(outcome.value, check.expected)
    if not is_literal(check.expected) or not is_literal(outcome.value):
        return ""
    if outcome.role == "bad" and same:
        if any(o.role == "good" and same_value(o.value, check.expected) for o in peers):
            return ""
        return f"expects {check.expected[:80]}, the result the request reports as wrong"
    if outcome.role == "good" and not same:
        return f"expects {check.expected[:80]}, but the request asks for {outcome.value[:80]}"
    return ""


def _refusal(claim: Claim, check: Check, suite: Suite) -> str:
    """The request opens with "accept bytes" and the only error test on it says bytes are refused."""
    m = ACCEPT.search(claim.quote)
    if claim.kind != "title" or not m or check.kind != "raises":
        return ""
    wanted = {t for t in tokens(re.split(r"\b(?:as|in|for|to|when|with|from)\b", m["v"])[-1]) if not t.startswith("=")}
    said = " ".join([check.message, *(c.message for c in suite.checks if c.test == check.test)])
    refused = re.search(r"\b(?:got|not|unsupported|invalid|unexpected)\b((?:\W+\w+){1,4})", said, re.I)
    if wanted and refused and wanted <= tokens(refused.group(1)):
        return f"expects {check.error}, a refusal of what the request wants accepted"
    return ""


def _wording_conflict(claim: Claim, check: Check, score: float, threshold: float, suite: Suite) -> str:
    """Clashes stated in words: "should not contain `x`", "should not raise KeyError"."""
    if why := _refusal(claim, check, suite):
        return why
    if score < threshold:
        return ""
    if check.kind == "raises" and (m := RAISING.search(claim.quote)) and m["v"] == check.error.split(".")[-1]:
        return f"expects {m['v']}, which the request says should not happen"
    if check.kind == "contains":
        for m in [*CONTAIN.finditer(claim.quote), *APPEAR.finditer(claim.quote)]:
            unwanted = bool(m["neg"]) != bool(re.search(r"be removed$", m.group()))
            if value_key(m["v"].strip("`")) == value_key(check.expected) and unwanted != check.negated:
                # If another check does hold the request's side, this one most likely covers a different condition.
                if any(value_key(m["v"].strip("`")) in (value_key(c.expected), *STRINGS.findall(c.subject)) and c.negated == unwanted
                       for c in suite.checks if c is not check):
                    return ""
                return f"{'expects' if unwanted else 'forbids'} {check.expected[:80]}, the opposite of what the request says"
    return ""


def verdict_key(check: Check) -> str:
    return hashlib.sha1(f"{check.file}\0{check.test}\0{check.source}".encode()).hexdigest()[:12]


def compare(request: str, claims: list[Claim], suite: Suite, new_names: set[str] = frozenset(),
            decisions: dict[str, bool] | None = None, threshold: float = LINK) -> Delta:
    request_words = tokens(request)
    background = read_background(request, claims)
    everything = [*claims, *background]
    words = {c.id: c.tokens for c in everything}
    verdicts, tested = [], set()
    for check in suite.checks:
        weighted = check_tokens(check)
        links = []
        for claim in everything:
            score, shared = similarity(words[claim.id], weighted)
            links.append(Link(claim.id, check.id, round(score, 3), _readable(shared, claim.quote)))
        scores = {l.claim: l.score for l in links}
        links.sort(key=lambda l: (-l.score, l.claim[0] == "B"))
        clash = [(claim.id, why) for claim in claims for o in claim.outcomes if (why := _conflict(o, claim.outcomes, check))]
        clash += [(c.id, why) for c in claims if (why := _wording_conflict(c, check, scores[c.id], threshold, suite))]
        near = [l for l in links if l.score >= threshold]
        near_claims = [l for l in near if l.claim[0] == "R"]
        reasons = _unasked(check, request, request_words)
        key = verdict_key(check)
        verdict = Verdict(check, "", notes=_notes(check, request, new_names), key=key, confirmed=(decisions or {}).get(key))
        if clash:
            verdict.group, verdict.reasons = "contradicts", list(dict.fromkeys(w for _, w in clash))
            verdict.links = [l for l in links if l.claim == clash[0][0]]
        elif verdict.confirmed:
            verdict.group, verdict.links, verdict.reasons = "asked", near[:3] or links[:1], ["you confirmed this"]
        elif reasons or verdict.confirmed is False:
            verdict.group, verdict.links = "unasked", near[:1]
            verdict.reasons = reasons + (["you said you did not mean this"] if verdict.confirmed is False else [])
        elif near:
            verdict.group, verdict.links = "asked", (near_claims or near)[:3]
        else:
            verdict.group, verdict.links = "unplaced", []
            verdict.reasons = ["shares too few words with the request to place"]
        verdicts.append(verdict)
        tested.update(l.claim for l in near_claims)
        if near or clash or verdict.confirmed:
            tested.update(c.id for c in claims[:1])  # the title sums up the request, so any related check touches it
    # A check that reads the message of an error the request rules out belongs with that error.
    refused = {(v.check.file, v.check.test): v for v in verdicts if v.group == "contradicts" and v.check.kind == "raises"}
    for v in verdicts:
        first = refused.get((v.check.file, v.check.test))
        if first and v.check.message and v.group != "contradicts" and v.check.kind != "raises":
            v.group, v.reasons, v.links = "contradicts", ["checks the message of that same error"], first.links
    # An ask that names things in backticks is not covered by a check that shares only its ordinary words.
    seen = set().union(*(check_tokens(c) for c in suite.checks)) if suite.checks else set()
    for claim in claims[1:]:
        named = [tokens(n) for n in re.findall(r"`([^`]+)`", claim.quote)]
        if any(named) and not any(n and n <= seen for n in named):
            tested.discard(claim.id)
    missing = [c for c in claims if c.id not in tested and c.is_ask]
    # A test written for this request that we could not place may well cover a missing ask, so do not claim it is untested.
    doubt = suite.for_request and any(v.group == "unplaced" for v in verdicts)
    return Delta(claims, verdicts, [] if doubt else missing, suite, missing if doubt else [], background)
