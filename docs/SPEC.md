# testdelta: spec

**User.** Someone who asked for a change, often from a coding agent, and got back a set of passing tests they did not write.

**Job.** Show what those tests check compared with what was asked, with the evidence for every claim.

## Acceptance criteria

1. Given a request and Python tests, every check and every ask lands in a group: asked and tested, asked with no check found, tested but never asked, or contradicts the request. Checks with too little evidence go to a separate "could not place" list.
2. Every link shows the request's exact words beside the exact assertion. A "never asked" or "contradicts" result states its reason.
3. A contradiction based on a value is reported only when the test makes the same call the request describes. Different arguments, equal values and negated checks stay quiet.
4. It reads pytest and unittest files, parametrized tables and partial diffs. It never runs test code, and broken code does not crash it.
5. A coding session log can replace the request file. Only what the person typed is used.
6. A person can mark an assumption as meant or not meant, save the answers, and have the command line respect them.
7. `testdelta demo` runs offline on real public issues and writes one self-contained page that works at phone width.

## Out of scope

- Tests in languages other than Python.
- Judging whether the code is right, or running the tests.
- Understanding paraphrase. Matching uses words, names and values. No language model is used.
