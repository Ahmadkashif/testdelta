"""Reading a request: splitting it into quoted statements that ask for something."""

import json
import re
from dataclasses import dataclass, field

from .text import call_key, call_name, tokens, value_key

ASK = re.compile(
    r"\b(should|must|ought|shall|expect(?:s|ed|ing)?|need(?:s|ed)? to|want(?:s|ed)? to|would like|would be|"
    r"instead of|rather than|allow|support|add|fix|remove|rename|make|ensure|return|raise|handle|accept|reject|"
    r"when|if|always|never|only)\b", re.I)
STRONG = re.compile(
    r"\b(should|shouldn't|must|mustn't|ought|expect(?:s|ed)?|need(?:s|ed)? to|would like|would be (?:nice|good|great|"
    r"useful|helpful)|instead of|rather than|(?:add|allow|support|make|ensure|fix|remove|rename|provide|implement|"
    r"include|let|return|raise|reject|accept|change|use|keep|show|print|hide|skip|ignore|validate)\b(?=.{8,}))", re.I)
ORDER = re.compile(
    r"^(?:(?:please|also|then|and|next|finally)[, ]+)*(?:apply|build|cache|call|check|compute|convert|count|create|delete|disable|display|"
    r"drop|enable|export|expose|filter|format|generate|give|group|import|let|limit|link|list|load|log|merge|move|parse|pass|"
    r"prevent|put|read|record|refuse|replace|report|reset|retry|round|run|save|send|set|sort|split|start|stop|store|switch|"
    r"trim|turn|update|verify|wrap|write)\s", re.I)
COMPLAINT = re.compile(
    r"\b(fail(?:s|ed|ing|ure)?|rais(?:es|ed|ing)|throws?|crash(?:es|ed)?|wrong(?:ly)?|incorrect(?:ly)?|broken|breaks?|"
    r"missing|ignor(?:es|ed)|los(?:es|t)|inconsistent|unexpected(?:ly)?|invalid|error|bug|regression|"
    r"(?:does|do|is|are|can|did|was|will)(?:n't| not)|cannot|unable|no longer|never)\b", re.I)
SKIP_SECTION = re.compile(
    r"environment|version|system|additional|context|related|screenshot|checklist|platform|installed|"
    r"reproduc|steps|dependenc|python|operating|logs?\b|traceback|describe alternatives|before submitting|search", re.I)
EXPECTED = re.compile(r"expect|desired|should|correct|proposed|want|solution|feature", re.I)
WANTED = re.compile(r"\b(expect\w*|should|desired|want\w*|supposed to)\b", re.I)
ACTUAL = re.compile(r"actual|current|observed|instead|got\b|wrong|incorrect|happens|(?<!to )\bbug", re.I)
NOISE = re.compile(
    r"^(?:https?://\S+|[-=*_#\s]+|\W*|(?:os|python|version|platform|browser)\b.{0,60}|"
    r"(?:file|traceback|during handling|the above exception)\b.*|(?:hi|hello|hey|thanks|thank you|cheers)\b.{0,40}|"
    r"_?no response_?)$", re.I)
TRACE = re.compile(r"^\s*(Traceback \(most|File \"|During handling|The above exception|\^+$|~+)|^\s*\w*(Error|Exception): ")

LITERAL = r"(?:`[^`\n]+`|\"[^\"\n]+\"|'[^'\n]+'|\bTrue\b|\bFalse\b|\bNone\b|-?\b\d+(?:\.\d+)?\b|\[[^\]\n]*\]|\{[^}\n]*\}|\b[A-Z]\w*(?:Error|Exception|Warning)\b)"
VERB = r"(?:return(?:s|ed|ing)?|be|give(?:s|n)?|equal(?:s)?|evaluate(?:s|d)? to|yield(?:s|ed)?|output(?:s)?|print(?:s|ed)?|produce(?:s|d)?|is|was|raise(?:s|d)?|get|got|throw(?:s|n)?)"
SHOULD = re.compile(rf"\b(?:should|must|expect\w*(?: \w+)? to|would expect(?: \w+)?|expected?)\b(?P<neg>\s+(?:not|never)|n't)?(?:\s+\w+)?\s*:?\s*{VERB}?\s+(?:an?\s+|the\s+)?(?P<v>{LITERAL})", re.I)
SWAP = re.compile(rf"\b{VERB}\s+(?:an?\s+|the\s+)?(?P<bad>{LITERAL})\s*,?\s*(?:instead of|rather than|when it should be|but should be|, expected)\s+(?:an?\s+|the\s+)?(?P<good>{LITERAL})", re.I)
SHOULD_SWAP = re.compile(rf"\b(?:should|must|expected)\b\s*(?:\w+\s+)?(?:an?\s+|the\s+)?(?P<good>{LITERAL})\s*,?\s*(?:instead of|rather than|not|but got|but)\s+(?:an?\s+|the\s+)?(?P<bad>{LITERAL})", re.I)


@dataclass
class Outcome:
    """A concrete value the request ties to an expression."""

    subject: str
    value: str
    role: str  # "good": the request wants it. "bad": the request reports it as wrong. "shown": unclear.


CONTAIN = re.compile(r"\b(?:should|must|expect\w* to)\s*(?P<neg>not\s+|never\s+|n't\s+)?(?:contain|include|have|show|list|print|output)\s+(?:an?\s+|the\s+)?(?:\w+\s+)?(?P<v>`[^`\n]+`|\"[^\"\n]+\"|'[^'\n]+')", re.I)
APPEAR = re.compile(r"(?P<v>`[^`\n]+`|\"[^\"\n]+\"|'[^'\n]+')\s+(?:should|must)\s*(?P<neg>not\s+|never\s+|n't\s+)?(?:be (?:in|included|present|shown|listed|removed|part)|appear|exist)", re.I)
ACCEPT = re.compile(r"^(?:\W|please\b|should\b|must\b|add support for\b|feature request:?)*(?:accept|allow|support(?: for)?|permit)\s+(?P<v>(?:[^.,;:()\n]|\.(?=\w)){3,60})", re.I)
RAISING = re.compile(r"\b(?:should|must)\s*(?:not\s+|never\s+|n't\s+)(?:\w+\s+)?(?:raise|throw|give|cause)\s+(?:an?\s+|the\s+)?`?(?P<v>\w+(?:Error|Exception|Warning))\b", re.I)


@dataclass
class Claim:
    id: str
    quote: str
    line: int
    kind: str  # title, ask, complaint or example
    section: str = ""
    outcomes: list[Outcome] = field(default_factory=list)
    also: list[str] = field(default_factory=list)

    @property
    def is_ask(self) -> bool:
        """Symptoms and wrong output are evidence about a bug. Only the rest can be called untested."""
        return self.kind in ("title", "ask") or any(o.role == "good" for o in self.outcomes)

    @property
    def tokens(self) -> set[str]:
        return tokens(self.quote + " " + " ".join(self.also))


def from_session(text: str) -> str:
    """Pull what the person typed out of a coding-session log (JSON lines), leaving tool output behind."""
    said = []
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict) or row.get("isMeta") or row.get("isSidechain"):
            continue
        message = row.get("message") if isinstance(row.get("message"), dict) else row
        if (message.get("role") or row.get("type")) != "user":
            continue
        content = message.get("content")
        if isinstance(content, list):
            content = "\n".join(p.get("text", "") for p in content if isinstance(p, dict) and p.get("type") == "text")
        if not isinstance(content, str):
            continue
        content = re.sub(r"<(system-reminder|command-[\w-]+|local-command-\w+)>.*?</\1>", "", content, flags=re.S)
        if content.strip():
            said.append(content.strip())
    return "\n\n".join(said)


def _strip(value: str) -> str:
    return value.strip().strip("`").strip()


CHATTER = re.compile(
    r"\b(?:happy to|glad to|willing to|submit a|send a|open a|provide a|would a) (?:pr\b|pull request|patch|provide|submit|help|work)|"
    r"\b(?:my|this|a small|first) pr\b|\bI(?: have a fix| propose adding|'ve got a fix)\b|"
    r"\b(?:the following|this|like this|as follows|for example|e\.g\.?)\s*:$|^(?:looks like you|let me know|any (?:thoughts|ideas))", re.I)


def _blocks(text: str):
    """Yield (kind, first line number, lines, heading) for prose and code, in order."""
    text = re.sub(r"<!--.*?-->", lambda m: "\n" * m.group().count("\n"), text.replace("\r\n", "\n"), flags=re.S)
    heading, buf, start, fence, kind = "", [], 1, "", "prose"
    for number, line in enumerate(text.split("\n"), 1):
        mark = re.match(r"\s*(```+|~~~+)", line)
        if fence:
            if mark and mark.group(1).startswith(fence):
                yield "code", start, buf, heading
                fence, buf = "", []
            else:
                buf.append(line)
            continue
        if mark:
            if buf:
                yield kind, start, buf, heading
            fence, buf, start, kind = mark.group(1), [], number + 1, "prose"
            continue
        head = re.match(r"\s*#{1,6}\s+(.+)|\s*\*\*([^*]{3,70})\*\*:?\s*$|(?:-{0,3}\s*)?([A-Z][\w ]{3,28}):\s*$", line)
        code = bool(re.match(r"(    |\t)\S|\s*(>>>|\.\.\.) ", line)) or (kind == "code" and buf and _doctest_output(buf, line))
        if head and not code:
            if buf:
                yield kind, start, buf, heading
            heading, buf, kind = next(g for g in head.groups() if g).strip(" *#:"), [], "prose"
            continue
        want = "code" if code else "prose"
        if want != kind or not buf:
            if buf:
                yield kind, start, buf, heading
            buf, start, kind = [], number, want
        buf.append(line)
    if buf:
        yield "code" if fence else kind, start, buf, heading


def _doctest_output(buf: list[str], line: str) -> bool:
    return bool(line.strip()) and any(">>>" in b for b in buf)


def _sentences(lines: list[str], start: int):
    """Sentences with their line numbers. List items and blank lines always break."""
    para, first = [], start
    groups = []
    for offset, line in enumerate(lines):
        item = re.match(r"\s*(?:[-*+]|\d+[.)])\s+(?:\[[ xX]\]\s*)?", line)
        if not line.strip() or item or line.lstrip().startswith("|"):
            if para:
                groups.append((first, para))
            para = []
            if not line.strip():
                continue
            line = line[item.end():] if item else line
        if not para:
            first = start + offset
        para.append(line.strip())
    if para:
        groups.append((first, para))
    for first, para in groups:
        text = " ".join(para)
        for piece in re.split(r"(?<=[.!?])\s+(?=[A-Z`\"'(])", text):
            yield first, piece.strip()


def _prose_outcomes(sentence: str) -> list[Outcome]:
    calls = [c for c in re.findall(r"`([^`]+)`", sentence) if call_name(c)]
    calls += re.findall(r"(?<![`\w.])([A-Za-z_][\w.]*\([^()]*\))", sentence)
    subject = calls[0] if calls else ""
    out = []

    def put(value, role):
        value = _strip(value)
        if value and value != subject and not any(o.value == value for o in out):
            out.append(Outcome(subject, value, role))

    for m in SWAP.finditer(sentence):
        put(m["good"], "good")
        put(m["bad"], "bad")
    for m in SHOULD_SWAP.finditer(sentence):
        put(m["good"], "good")
        put(m["bad"], "bad")
    for m in SHOULD.finditer(sentence):
        put(m["v"], "bad" if m["neg"] else "good")
    return out


def _code_outcomes(lines: list[str], role: str) -> list[tuple[int, str, Outcome]]:
    """Expression and output pairs from doctests and trailing comments."""
    found, i = [], 0
    while i < len(lines):
        line = lines[i]
        prompt = re.match(r"\s*(?:>>>|In \[\d+\]:)\s?(.*)", line)
        if prompt:
            source, at = prompt.group(1), i
            i += 1
            while i < len(lines) and re.match(r"\s*\.\.\. ?", lines[i]):
                source += "\n" + re.sub(r"^\s*\.\.\. ?", "", lines[i])
                i += 1
            output = []
            while i < len(lines) and lines[i].strip() and not re.match(r"\s*(>>>|In \[|-{5}|={5})", lines[i]):
                if output and "Traceback" not in output[0] and re.match(r"[A-Z][a-z]+,? (\w+,? ){4}", lines[i]):
                    break  # prose that follows the output with no blank line
                output.append(re.sub(r"^\s*Out\[\d+\]:\s?", "", lines[i]))
                i += 1
            comment = re.search(r"\s#\s*(.+)$", source)
            source = re.sub(r"\s#\s.*$", "", source)
            if output:
                error = next((m.group(1) for o in output if (m := re.match(r"\s*(?:\w+\.)*(\w+(?:Error|Exception|Warning))\b", o))), "")
                if not error and "Traceback" in output[0]:
                    last = ([output[0]] + [o for o in output if o[:1].strip()])[-1]
                    error = re.split(r"[:\s]", last)[0].split(".")[-1] if last != output[0] else ""
                    if not error:
                        continue
                value = error or "\n".join(output).strip()
                said = comment.group(1) if comment else ""
                stated = _comment_value(said) if said else None
                if stated and stated("shown")[1] == "good":  # `f(x)  # should be 1`, then the wrong output
                    found.append((at, source, Outcome(source, *stated("good"))))
                    if stated("good")[0] != value:
                        found.append((at, source, Outcome(source, value, "bad")))
                    continue
                here = "good" if EXPECTED.search(said) else "bad" if ACTUAL.search(said) else role
                if error and here == "good" and here == role:
                    here = "shown"  # nobody shows a traceback to say they want one
                found.append((at, source, Outcome(source, value, here)))
            elif comment and (value := _comment_value(comment.group(1))):
                found.append((at, source, Outcome(source, *value(role))))
            continue
        comment = re.match(r"(.*?\S)\s+#\s*(.+)$", line)
        if comment and call_name(comment.group(1).split("=")[-1] if " = " in comment.group(1) else comment.group(1)):
            if value := _comment_value(comment.group(2)):
                source = re.sub(r"^(?:print\((.*)\)|assert\s+(.*))$", lambda m: m.group(1) or m.group(2), comment.group(1).strip())
                found.append((i, source, Outcome(source, *value(role))))
        i += 1
    return found


def _comment_value(comment: str):
    m = re.match(rf"\s*(?P<cue>(?:->|=>|=+|returns?|gives?|prints?|should (?:be|return)|expected:?|got:?|actual:?|but got|outputs?)?)\s*:?\s*(?P<v>{LITERAL})\s*(?P<rest>.*)$", comment, re.I)
    if not m or len(m["rest"]) > 60:
        return None
    said = m["cue"] + " " + m["rest"]
    here = "good" if EXPECTED.search(said) else "bad" if ACTUAL.search(said) else None
    return lambda role: (_strip(m["v"]), here or role)


def read_background(text: str, claims: list[Claim]) -> list[Claim]:
    """The rest of the request. A check may be traced here, but nothing here counts as an ask."""
    quoted = {q for c in claims for q in [c.quote, *c.also]}
    out = []
    for kind, start, lines, heading in _blocks(text):
        if kind == "code":
            body = [l for l in lines if l.strip() and not TRACE.match(l)]
            pieces = [(start, "\n".join(body[i:i + 8])) for i in range(0, min(len(body), 40), 8)]
        else:
            pieces = _sentences(lines, start)
        for line, piece in pieces:
            if piece not in quoted and not NOISE.match(piece) and not TRACE.match(piece) and len(piece) < 1500:
                out.append(Claim(f"B{len(out) + 1}", piece, line, "background", heading))
    return out


def read_request(text: str) -> list[Claim]:
    """Every statement in the request that asks for, or complains about, a behaviour."""
    claims: list[Claim] = []
    near_call, last_prose, last_heading = "", "", ""
    blocks = list(_blocks(text))
    first_text = next((n for n, l in enumerate(text.replace("\r\n", "\n").split("\n"), 1) if l.strip()), 0)

    def add(quote, line, kind, section="", outcomes=()):
        quote = quote.strip()
        claims.append(Claim("", quote, line, kind, section, list(outcomes)))

    for kind, start, lines, heading in blocks:
        if heading != last_heading:
            last_prose, last_heading = "", heading
        skip = bool(SKIP_SECTION.search(heading)) and not EXPECTED.search(heading)
        if kind == "code":
            cue = last_prose[-160:] or heading
            role = "good" if WANTED.search(cue) and not re.search(r"\bbut\b|instead", cue, re.I) else "bad" if ACTUAL.search(cue) else "shown"
            if re.search(r"expect|desired", heading, re.I):
                role = "good"
            elif re.search(r"actual|observed|current", heading, re.I):
                role = "bad"
            pairs = [] if skip else _code_outcomes(lines, role)
            for at, source, outcome in pairs:
                shown = "\n".join([lines[at].strip()] + ([outcome.value] if outcome.value not in lines[at] else []))
                if outcome.role != "shown":
                    add(shown[:400], start + at, "example", heading, [outcome])
            body = [l for l in lines if l.strip() and not TRACE.match(l)]
            if not pairs and role in ("good", "bad") and 0 < len(body) <= 6 and near_call and not skip:
                value = "\n".join(body).strip()
                if len(value) < 300 and re.search(r"expect|desired|actual|observed", heading + " " + cue, re.I):
                    add(value, start, "example", heading, [Outcome(near_call, value, role)])
            for line in lines:
                name = call_name(re.sub(r"^\s*(>>>\s*)?(?:\w+\s*=\s*)?(?:print\((?=.*\)\)))?", "", line))
                if name and name not in ("print", "import"):
                    near_call = re.sub(r"^\s*(>>>\s*)?(?:\w+\s*=\s*)?", "", line).strip()
            continue
        pieces = _sentences(lines, start)
        if start <= first_text < start + len(lines) and not claims:  # the first line is the title
            cut = first_text - start + 1
            pieces = [(first_text, lines[cut - 1].strip())] + list(_sentences(lines[cut:], start + cut))
        for line, sentence in pieces:
            if line == first_text and not claims:
                add(sentence, line, "title", heading, _prose_outcomes(sentence))
                continue
            last_prose = sentence
            if skip or NOISE.match(sentence) or CHATTER.search(sentence) or TRACE.match(sentence) or len(sentence) < 12 or len(sentence) > 700:
                continue
            outcomes = _prose_outcomes(sentence)
            wanted = re.search(r"expect|desired|proposed|describe the solution|feature", heading, re.I)
            if sentence.endswith("?") and not outcomes and not re.search(r"\bshould", sentence, re.I):
                continue
            if STRONG.search(sentence) or ORDER.match(sentence) or outcomes or (wanted and ASK.search(sentence)):
                add(sentence, line, "ask", heading, outcomes)
            elif COMPLAINT.search(sentence):
                add(sentence, line, "complaint", heading)
    _drop_ambiguous(claims)
    return _merge(claims)


def _drop_ambiguous(claims: list[Claim]) -> None:
    """If one call is shown giving two different results, neither can be held against a test."""
    seen: dict[tuple[str, str], set[str]] = {}
    for o in (o for c in claims for o in c.outcomes):
        seen.setdefault((o.role, call_key(o.subject)), set()).add(value_key(o.value))
    for o in (o for c in claims for o in c.outcomes):
        if len(seen[o.role, call_key(o.subject)]) > 1:
            o.role = "shown"


def _merge(claims: list[Claim]) -> list[Claim]:
    """Fold restatements of the same thing into the first statement that said it."""
    kept: list[Claim] = []
    for claim in claims:
        words = tokens(claim.quote)
        for other in kept:
            seen = tokens(other.quote)
            if claim.kind != "example" and other.kind != "example" and words and seen:
                shared = len(words & seen)
                if shared / min(len(words), len(seen)) >= 0.8 and shared >= 3 or words == seen:
                    other.also.append(claim.quote)
                    other.outcomes += claim.outcomes
                    break
            elif claim.quote == other.quote:
                break
        else:
            kept.append(claim)
    for number, claim in enumerate(kept, 1):
        claim.id = f"R{number}"
    return kept
