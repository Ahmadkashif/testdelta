"""Fetch the public datasets once into data/, which git ignores."""

import io
import urllib.request
import zipfile
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
HUB = "https://huggingface.co/datasets"
FILES = {
    "verified/test.parquet": f"{HUB}/princeton-nlp/SWE-bench_Verified/resolve/main/data/test-00000-of-00001.parquet",
    "swebench/test.parquet": f"{HUB}/princeton-nlp/SWE-bench/resolve/main/data/test-00000-of-00001.parquet",
    "extra/train.parquet": f"{HUB}/nebius/SWE-bench-extra/resolve/main/data/train-00000-of-00001.parquet",
    "oai/ensembled_annotations_public.csv": "https://cdn.openai.com/introducing-swe-bench-verified/swe-bench-annotation-results.zip",
}

for name, url in FILES.items():
    target = DATA / name
    if target.exists():
        print("have", name)
        continue
    target.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=120) as response:
        body = response.read()
    if url.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(body)) as z:
            for member in ("ensembled_annotations_public.csv", "samples_with_3_annotations_public.csv"):
                (target.parent / member).write_bytes(z.read(member))
    else:
        target.write_bytes(body)
    print("fetched", name)
