"""Shared loading for the benchmark scripts. Data comes from bench/download.py."""

import csv
import re
from pathlib import Path

import pyarrow.parquet as pq

DATA = Path(__file__).resolve().parent.parent / "data"
# Fixed before any scoring. The matcher was tuned on these; every other repository is held out.
TUNING = {"django__django", "sphinx-doc__sphinx", "pylint-dev__pylint", "pallets__flask", "mwaskom__seaborn"}


def repo(instance_id: str) -> str:
    return re.sub(r"-\d+$", "", instance_id)


def swebench(name: str = "swebench") -> dict[str, dict]:
    cols = ["instance_id", "problem_statement", "test_patch", "patch"]
    return {r["instance_id"]: r for r in pq.read_table(DATA / name / "test.parquet", columns=cols).to_pylist()}


def human_labels() -> dict[str, float]:
    csv.field_size_limit(10**9)
    with open(DATA / "oai" / "ensembled_annotations_public.csv", newline="") as f:
        return {r["instance_id"]: float(r["false_negative"]) for r in csv.DictReader(f)}


def rebench() -> list[dict]:
    cols = ["instance_id", "repo", "problem_statement", "test_patch", "patch", "license"]
    return pq.read_table(DATA / "extra" / "train.parquet", columns=cols).to_pylist()


def auc(scores: list[float], labels: list[bool]) -> float:
    order = sorted(range(len(scores)), key=lambda i: scores[i])
    ranks, i = [0.0] * len(scores), 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and scores[order[j + 1]] == scores[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    pos = sum(labels)
    return (sum(r for r, l in zip(ranks, labels) if l) - pos * (pos + 1) / 2) / (pos * (len(labels) - pos))
