# Status: done

- Tests: `============================== 37 passed in 0.14s ==============================` (from a clean copy, 2026-12-30)
- Demo: `uv run testdelta demo`, offline, under one second, writes `demo/index.html`

| Criterion | Evidence |
|---|---|
| 1. Every check and ask lands in a group | `test_the_four_groups`, `test_adding_the_missing_test_clears_the_gap`, `test_request_with_nothing_to_match_is_left_unplaced`, `test_diff_with_unplaced_checks_makes_gaps_unsure` |
| 2. Exact words beside the exact assertion | `test_links_quote_the_request_word_for_word`, the demo page |
| 3. Contradictions need the same call | `test_contradiction_needs_the_same_call` (9 cases), and the tests on expected blocks, refusals, settings and ambiguous results |
| 4. Reads files, tables and diffs, never runs code | `test_reads_unittest_pytest_and_tables`, `test_diff_counts_only_added_checks`, `test_test_code_is_never_run`, `test_broken_code_does_not_crash` |
| 5. Session logs | `test_session_log`. Tested on a made-up log only |
| 6. Decisions | `test_command_line_and_decisions` |
| 7. Offline demo, one page, phone width | `test_demo_is_offline_and_self_contained`, page viewed at 1280 and 375 pixels wide |

## Known gaps

- "Asked and tested" agreed with our labels 29 times out of 55, no better than plain word overlap. "No check found" was right 2 times out of 13.
- Contradictions are rarely triggered on real bug reports, and none of the planted ones were caught.
- The gain over test length on the human labels may be zero.
- The audit labels were made by an AI agent and not checked by a person.
- Not tested on tests written by AI.
