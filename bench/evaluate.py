"""Held-out results. Usage: python bench/evaluate.py link|overask|contradict|audit

Repositories in common.TUNING were used to pick the matching formula and threshold. They are left out here.
"""

import csv
import json
import random
import sys
from pathlib import Path

from audit_sheet import audit_cases
from common import DATA, TUNING, auc, human_labels, rebench, repo, swebench
from planted import plant
from testdelta.checks import introduced_names, read_diff
from testdelta.match import LINK, _conflict, check_tokens, compare, similarity
from testdelta.request import read_background, read_request
from testdelta.text import call_name, tokens

OUT = Path(__file__).parent / "results"
WORD_LINK = 0.079  # plain word overlap at the same 10% false-link rate on the tuning repositories


def word_overlap(a: set, b) -> float:
    b = set(b)
    return len(a & b) / len(a | b) if a | b else 0.0


def statements(request: str) -> list:
    claims = read_request(request)
    return claims + read_background(request, claims)


def link():
    """Can it tell an issue's own tests from tests written for nine other issues in the same project?"""
    data = {i: r for i, r in swebench("verified").items() if repo(i) not in TUNING}
    claims = {i: [c.tokens for c in statements(r["problem_statement"])] for i, r in data.items()}
    checks = {i: [check_tokens(c) for c in read_diff(r["test_patch"]).checks][:12] for i, r in data.items()}
    usable = [i for i in data if claims[i] and checks[i]]
    groups = {}
    for i in usable:
        groups.setdefault(repo(i), []).append(i)
    out = {"issues": 0, "own_checks": 0, "other_checks": 0}
    methods = {"testdelta": (lambda c, k: similarity(c, k)[0], LINK), "word_overlap": (word_overlap, WORD_LINK)}
    for name, (score, cut) in methods.items():
        rng, own, other, wins, n = random.Random(1), [], [], 0, 0
        for i in usable:
            rivals = [j for j in groups[repo(i)] if j != i]
            if len(rivals) < 9:
                continue
            best = lambda j: [max(score(c, k) for c in claims[i]) for k in checks[j]]
            mine, theirs = best(i), [best(j) for j in rng.sample(rivals, 9)]
            own += mine
            other += [s for t in theirs for s in t]
            wins += max(mine) > max(max(t) for t in theirs)
            n += 1
        out.update(issues=n, own_checks=len(own), other_checks=len(other))
        out[name] = {"picks_right_issue_of_10": round(wins / n, 3), "auc": round(auc(own + other, [True] * len(own) + [False] * len(other)), 3),
                     "own_linked": round(sum(s >= cut for s in own) / len(own), 3), "other_linked": round(sum(s >= cut for s in other) / len(other), 3)}
    return out


def overask():
    """Does counting unasked demands agree with people who judged whether tests reject reasonable solutions?"""
    data, labels = swebench(), human_labels()
    ids = [i for i in labels if repo(i) not in TUNING]
    columns, truth, kept = {}, [], []
    for i in ids:
        r = data[i]
        q = r["problem_statement"]
        d = compare(q, read_request(q), read_diff(r["test_patch"]), introduced_names(r["patch"]))
        if not d.verdicts:
            continue
        demands = {x for v in d.group("unasked") for x in v.reasons} | {x for v in d.verdicts for x in v.notes}
        untraced = len(d.group("unasked")) + len(d.group("unplaced"))
        words, asked = set().union(*(check_tokens(v.check) for v in d.verdicts)), tokens(q)
        row = {"testdelta": len(demands) + untraced / len(d.verdicts), "test_length": len(r["test_patch"]),
               "number_of_checks": len(d.verdicts), "word_overlap": -word_overlap(asked, words)}
        for k, v in row.items():
            columns.setdefault(k, []).append(v)
        truth.append(labels[i] >= 2)
        kept.append(i)
    out = {"issues": len(truth), "issues_without_readable_checks": len(ids) - len(truth), "judged_too_specific": sum(truth),
           "auc": {k: round(auc(v, truth), 3) for k, v in columns.items()}}
    rng, gaps = random.Random(0), []
    for _ in range(1000):
        pick = [rng.randrange(len(truth)) for _ in truth]
        t = [truth[p] for p in pick]
        gaps.append(auc([columns["testdelta"][p] for p in pick], t) - auc([columns["test_length"][p] for p in pick], t))
    gaps.sort()
    out["gain_over_test_length_95pct"] = [round(gaps[25], 3), round(gaps[974], 3)]
    people = {}
    with open(DATA / "oai" / "samples_with_3_annotations_public.csv", newline="") as f:
        for r in csv.DictReader(f):
            if r["false_negative"]:
                people.setdefault(r["instance_id"], []).append(float(r["false_negative"]))
    one, rest = [], []
    for i in kept:
        if len(people.get(i, [])) == 3:
            one.append(people[i][0])
            rest.append(min(people[i][1:]) >= 2)
    out["one_person_against_two_others_auc"] = round(auc(one, rest), 3)
    return out


def contradict():
    """False alarms on tests people accepted, and planted contradictions caught."""
    out = {}
    verified = [r for i, r in swebench("verified").items() if repo(i) not in TUNING]
    for name, rows in (("verified", verified), ("extra", rebench()[3000:])):
        flags, checks, flippable, reachable, caught = [], 0, 0, 0, 0
        for r in rows:
            q = r["problem_statement"]
            claims, suite = read_request(q), read_diff(r["test_patch"])
            checks += len(suite.checks)
            flags += [[r["instance_id"], v.check.source[:160], v.reasons] for v in compare(q, claims, suite).group("contradicts")]
            stated = [(o, c) for c in claims for o in c.outcomes if o.role != "shown" and call_name(o.subject)]
            for check in suite.checks:
                if bad := plant(check):
                    flippable += 1
                    reachable += any(call_name(o.subject) == call_name(bad.subject) for o, _ in stated)
                    caught += any(_conflict(o, c.outcomes, bad) for o, c in stated)
        out[name] = {"issues": len(rows), "checks": checks, "flagged": flags, "planted": flippable,
                     "planted_where_request_states_a_result_for_that_function": reachable, "planted_caught": caught}
    return out


def audit():
    """Agreement with blind labels on held-out cases, group by group."""
    labels = json.loads((Path(__file__).parent / "audit_labels.json").read_text())["cases"]
    truth_total, called = {}, {}
    baseline = {"asked_called": 0, "asked_right": 0}
    asks = {"statements": 0, "not_really_requests": 0, "labelled_untested": 0, "called_untested": 0, "untested_right": 0, "called_unclear": 0}
    for r, claims, suite, new in audit_cases():
        want = labels[r["instance_id"]]
        d = compare(r["problem_statement"], claims, suite, new)
        everything = [c.tokens for c in statements(r["problem_statement"])]
        assert len(want["checks"]) == len(d.verdicts), r["instance_id"]
        for truth, v in zip(want["checks"], d.verdicts):
            truth_total[truth] = truth_total.get(truth, 0) + 1
            row = called.setdefault(v.group, {"called": 0, "a": 0, "u": 0, "c": 0})
            row["called"] += 1
            row[truth] += 1
            words = check_tokens(v.check)
            if any(word_overlap(c, words) >= WORD_LINK for c in everything):
                baseline["asked_called"] += 1
                baseline["asked_right"] += truth == "a"
        mine = [c for c in claims if c.is_ask]
        assert len(mine) == len(want["statements"]), r["instance_id"]
        for truth, c in zip(want["statements"], mine):
            asks["statements"] += 1
            asks["not_really_requests"] += truth == "x"
            asks["labelled_untested"] += truth == "n"
            asks["called_untested"] += c in d.untested
            asks["untested_right"] += c in d.untested and truth == "n"
            asks["called_unclear"] += c in d.unclear
    return {"cases": len(labels), "checks": sum(truth_total.values()), "labels": truth_total, "called": called,
            "word_overlap": baseline, "asks": asks}


if __name__ == "__main__":
    name = sys.argv[1]
    result = {"link": link, "overask": overask, "contradict": contradict, "audit": audit}[name]()
    OUT.mkdir(exist_ok=True)
    (OUT / f"{name}.json").write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps(result, indent=1))
