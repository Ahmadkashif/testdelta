# testdelta

When AI writes your tests, you see green checks but not what they demand. testdelta puts your request beside the tests and shows what was checked, what was skipped, what was made up, and what goes against what you asked.

![The map for one real issue: request on the left, checks on the right, lines between them](demo/screenshot.png)

## Quick start

Needs Python 3.12 and [uv](https://docs.astral.sh/uv/).

```sh
uv run testdelta demo          # four real issues, offline, writes demo/index.html
```

On your own work:

```sh
uv run testdelta map --request request.md --tests tests/ --html map.html
uv run testdelta map --request request.md --diff tests.diff --change code.diff
uv run testdelta map --session session.jsonl --tests tests/test_new.py --open
```

- `--session` reads a coding session log in JSON lines and uses only what the person typed.
- `--diff` reads only the checks a diff adds. `--change` also points out names the code change made up.
- On the page, answer "Did you mean this?" for each assumption and save `decisions.json`. Pass it back with `--decisions`.
- `--fail-on contradicts,unasked` makes the command exit with 1, for use in CI.

## The four groups

| Group | Meaning |
|---|---|
| Asked and tested | The check shares enough telling words with a line of the request. The line is quoted. |
| Asked, no check found | A line that asks for something, with no matching check. |
| Tested, never asked | The check insists on an error type or wording that the request never mentions. |
| Contradicts the request | The same call with a different result, or an error where the request wants acceptance. |

Checks with too little evidence go to "could not place" instead of being guessed at.

## How it works

1. **Read the request.** It is split into quoted lines. Titles, "should" sentences, orders and expected examples count as asks. Environment details and tracebacks do not.
2. **Read the tests.** Each assertion is parsed, never run. The tool records what it is about, what it expects, and any error or message it demands.
3. **Match.** Each check is compared with each line by shared words. Rare words and code names count most.
4. **Sort.** Fixed rules pick the group and give the reason.

No language model is used. There are no runtime dependencies and nothing leaves your machine.

## Measured results

Method and threshold were tuned on five projects (django, sphinx, pylint, flask, seaborn), the first 3,000 issues of SWE-bench-extra, and a first set of 24 labelled cases. The results below leave all of those out. We ran the held-out tests several times while fixing bugs, so read small differences with care. An earlier version scored 0.712 on the first table, where the final one scores 0.693. Data: SWE-bench Verified, SWE-bench with OpenAI's published human labels, and SWE-bench-extra.

**Does "never asked" agree with people?** Reviewers rated whether each issue's tests would reject reasonable solutions. On 779 issues, 522 were rated that way. We score each issue by its distinct demands and made-up names, plus its share of checks not traced to the request.

| Score | AUC (0.5 is chance) |
|---|---|
| testdelta | **0.693** |
| Length of the test code | 0.660 |
| Number of checks | 0.622 |
| Plain word overlap | 0.542 |
| One reviewer against the other two | 0.753 |

The gain over test length is small: its 95% range is -0.005 to 0.076, so it may be zero.

**Can it match tests to the right issue?** Each issue's own tests against tests from nine other issues in the same project, 178 issues.

| | testdelta | Plain word overlap |
|---|---|---|
| Picks the right issue out of 10 | **84.3%** | 80.3% |
| Links the issue's own checks | 83.1% | 89.8% |
| Wrongly links another issue's checks | **16.1%** | 36.6% |

**Contradictions.** On 212 human-reviewed issues (851 checks) it raised no false alarm. It also caught nothing when we changed expected values in real tests from 3,588 issues: 0 of 9,346 planted errors. Only 20 of those were on a function whose result the issue states at all. Treat this group as rarely triggered. Across all 8,670 issues we looked at, including the tuning ones, it flagged two: one real (protego, in the demo) and one false (django 13170). The rule that found protego was written after we saw that case.

**How often is each group right?** 75 checks from 23 random short issues, labelled before the verdicts were printed.

| The tool said | Times | Label agreed |
|---|---|---|
| Tested, never asked | 6 | 6 |
| Contradicts the request | 2 | 2 (the protego case above, so not a fair test) |
| Asked and tested | 55 | 29 |
| Could not place | 12 | no claim made |
| Asked, no check found | 13 asks | 2 |

The labels were made by Claude, an AI agent, and no second person checked them. A few rules changed after we saw these results, so they are not a clean held-out score. Of 39 checks labelled as never asked or contradicting, the tool flagged 8.

**What this means.** Trust a "never asked" flag. Read "asked and tested" as "on the same topic", and check the quote, because it was right only about half the time, which is no better than plain word overlap (26 of 55). Use "no check found" as a list of places to look, not as a finding.

To repeat: `uv sync --group bench`, `uv run --group bench python bench/download.py`, then `uv run --group bench python bench/evaluate.py link` (or `overask`, `contradict`, `audit`).

## Limits

- It matches words, not meaning. "Make login faster" and `assert elapsed < 1` will not be linked.
- Only Python tests are read. Other files are listed as not read.
- The benchmark tests were written by people for open source projects. Tests written by AI may behave differently, and we did not measure that.
- Helper functions that hide assertions are shown as one check.
- Error types count as never asked even when they are a sensible choice. That is what the "Did you mean this?" buttons are for.

## Data

See [DATA_LICENSES.md](DATA_LICENSES.md). The demo ships four issues from SWE-bench-extra by Nebius (CC BY 4.0). SWE-bench and the human labels are downloaded, not included. Code is [MIT](LICENSE).
