# Data sources and licences

The MIT licence in `LICENSE` covers this project's own code only. All data was fetched on 2026-12-30.

| Dataset | Used for | Licence or terms | In this repo? |
|---|---|---|---|
| [SWE-bench Verified](https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified) | Held-out matching and false alarm tests | The dataset card states no licence. (The separate [SWE-bench code repository](https://github.com/SWE-bench/SWE-bench/blob/main/LICENSE) is MIT.) | No. Summary figures only |
| [SWE-bench](https://huggingface.co/datasets/princeton-nlp/SWE-bench) | Issues and tests that the human labels refer to | The dataset card states no licence | No. Summary figures only |
| [SWE-bench Verified annotations](https://cdn.openai.com/introducing-swe-bench-verified/swe-bench-annotation-results.zip), published by OpenAI | Human judgement of whether tests reject reasonable solutions | The archive contains no licence or terms file | No. Summary figures only |
| [SWE-bench-extra](https://huggingface.co/datasets/nebius/SWE-bench-extra), by Nebius | Demo cases, word counts, tuning, the hand-labelled audit | Card metadata: "license: cc-by-4.0". The card of its successor, [SWE-rebench](https://huggingface.co/datasets/nebius/SWE-rebench), adds: "please respect the license of each specific repository on which a particular instance is based" | Four cases, word counts, and issue ids with our own labels |

`python bench/download.py` fetches all four into `data/`, which git ignores.

## What is copied from SWE-bench-extra

[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), credit: Nebius, SWE-bench-extra.

- `src/testdelta/demo_data/cases.json`: issue text, tests and code change for four cases. Changes made: fields renamed, a one-line note added. `demo/index.html` shows parts of these.
- `src/testdelta/wordcounts.json`: how many issues each word appears in. No issue text.
- `bench/results/contradict.json`: short test lines that were flagged.

The code in the four cases belongs to these projects. Their licence texts are in `src/testdelta/demo_data/licenses/`.

| Case | Licence recorded in the dataset |
|---|---|
| [scrapy/protego 27](https://github.com/scrapy/protego/pull/27) | BSD-3-Clause |
| [horejsek/python-fastjsonschema 126](https://github.com/horejsek/python-fastjsonschema/pull/126) | BSD-3-Clause |
| [fronzbot/blinkpy 274](https://github.com/fronzbot/blinkpy/pull/274) | MIT |
| [algorand/pyteal 45](https://github.com/algorand/pyteal/pull/45) | MIT |
