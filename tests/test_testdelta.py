import json
import re
import socket
import textwrap

import pytest

from testdelta.checks import introduced_names, read_diff, read_files
from testdelta.cli import build, main
from testdelta.request import from_session, read_request

REQUEST = """\
Rounding helper gives wrong totals

`round_total(2.5)` returns 2 but it should return 3.

- `round_total` must raise a `ValueError` when the amount is negative.
- Export the totals to a CSV file named `totals.csv`.
"""


def suite(code):
    return read_files({"tests/test_total.py": textwrap.dedent(code)})


def groups(request, code, **kw):
    delta = build(request, suite(code), **kw)
    return delta, [v.group for v in delta.verdicts]


# 1. Every check and every ask lands in a group, with the request's own words beside it.

def test_the_four_groups():
    delta, got = groups(REQUEST, """
        def test_negative_amount_raises():
            with pytest.raises(ValueError):
                round_total(-1)

        def test_log_message():
            with pytest.raises(LedgerLockedError, match="ledger is locked by another clerk"):
                round_total(5)

        def test_round_half():
            assert round_total(2.5) == 2
    """)
    assert got == ["asked", "unasked", "contradicts"]
    assert [c.quote for c in delta.untested] == ["Export the totals to a CSV file named `totals.csv`."]


def test_links_quote_the_request_word_for_word():
    delta, _ = groups(REQUEST, """
        def test_negative_amount_raises():
            with pytest.raises(ValueError):
                round_total(-1)
    """)
    quote = delta.statement(delta.verdicts[0].links[0].claim).quote
    assert quote in REQUEST and "ValueError" in quote


def test_adding_the_missing_test_clears_the_gap():
    code = """
        def test_export():
            export_totals([1, 2])
            assert Path("totals.csv").read_text() == "1,2"
    """
    assert not any("totals.csv" in c.quote for c in build(REQUEST, suite(code)).untested)


# 2. Contradictions need the same call. Near misses must stay quiet.

@pytest.mark.parametrize("line, clash", [
    ("assert round_total(2.5) == 2", True),
    ("assert 2 == round_total(2.5)", True),
    ("assert billing.round_total(2.5) == 2", True),
    ("assert round_total(2.5) == 3", False),
    ("assert round_total(2.5) == 3.0", False),
    ("assert round_total(2.4) == 2", False),
    ("assert round_total(2.5, digits=1) == 2", False),
    ("assert round_total(2.5) != 2", False),
    ("assert other(2.5) == 2", False),
])
def test_contradiction_needs_the_same_call(line, clash):
    _, got = groups(REQUEST, f"""
        def test_it():
            {line}
    """)
    assert (got == ["contradicts"]) is clash


def test_expected_and_actual_blocks():
    request = "Merge drops keys\n\n```python\nmerge({'a': 1}, {'b': 2})\n```\n\n### Expected\n\n```\n{'a': 1, 'b': 2}\n```\n\n### Actual\n\n```\n{'b': 2}\n```\n"
    _, bad = groups(request, "def test_m():\n    assert merge({'a': 1}, {'b': 2}) == {'b': 2}\n")
    _, good = groups(request, "def test_m():\n    assert merge({'a': 1}, {'b': 2}) == {'b': 2, 'a': 1}\n")
    assert bad == ["contradicts"] and good != ["contradicts"]


def test_refusing_what_was_asked_for():
    request = "Accept robots.txt as bytes\n"
    code = """
        def test_bytes():
            with self.assertRaises({0}) as ctx:
                parse(b"x")
            self.assertEqual("{1}", str(ctx.exception))
    """
    assert groups(request, code.format("ValueError", "expects str, got bytes"))[1] == ["contradicts", "contradicts"]
    assert "contradicts" not in groups(request, code.format("ValueError", "bytes were empty"))[1]


def test_presence_and_absence_under_different_settings_is_not_a_clash():
    request = "Hidden path\n\nThe JSON result should include the 'artpath' value but does not.\n"
    absent = "def test_off():\n    self.assertNotIn('artpath', res_json)\n"
    present = "def test_on():\n    self.assertEqual(res_json['artpath'], '/x')\n"
    assert groups(request, absent)[1] == ["contradicts"]
    assert "contradicts" not in groups(request, absent + present)[1]


def test_one_call_shown_with_two_results_is_not_held_against_a_test():
    request = "Calling max twice changes it\n\nI get this but should not:\n\n>>> top(x)\n9\n>>> top(x)\n0\n"
    assert "contradicts" not in groups(request, "def test_t():\n    assert top(x) == 9\n    assert top(x) == 0\n")[1]


# 3. Reading tests: styles, broken diffs, and code that must never run.

def test_reads_unittest_pytest_and_tables():
    found = suite("""
        import pytest

        @pytest.mark.parametrize("value, expected", [(1, "a"), (2, "b")])
        def test_table(value, expected):
            assert name(value) == expected

        class TestX(unittest.TestCase):
            def test_y(self):
                msg = "no such file"
                with self.assertRaisesMessage(OSError, msg):
                    load("x")
                self.assertFalse(is_open())
                self.assertNotIn("k", d)
    """).checks
    assert [c.kind for c in found] == ["equal", "raises", "equal", "contains"]
    assert found[0].rows == ["(1, 'a')", "(2, 'b')"]
    assert (found[1].message, found[1].test) == ("no such file", "TestX.test_y")
    assert found[2].expected == "False" and found[3].negated


def test_a_test_with_no_assertion_is_reported():
    found = suite("def test_runs():\n    build()\n")
    assert found.checks == [] and found.empty[0][2] == "test_runs"


def test_diff_counts_only_added_checks():
    diff = textwrap.dedent('''\
        diff --git a/tests/test_a.py b/tests/test_a.py
        --- a/tests/test_a.py
        +++ b/tests/test_a.py
        @@ -10,4 +10,6 @@ def test_old():
                 "tail of a call that began above"),
             assert old() == 1
        -    assert gone() == 2
        +    assert new() == 3
        +    assert newer(
        +        1) == 4
             done()
        diff --git a/notes.txt b/notes.txt
        --- a/notes.txt
        +++ b/notes.txt
        @@ -0,0 +1 @@
        +assert nothing
        ''')
    found = read_diff(diff)
    assert [(c.subject, c.expected, c.line, c.test) for c in found.checks] == [("new()", "3", 12, "test_old"), ("newer(1)", "4", 13, "test_old")]
    assert found.skipped == ["notes.txt"]


def test_test_code_is_never_run(tmp_path):
    flag = tmp_path / "ran"
    suite(f"open({str(flag)!r}, 'w').close()\ndef test_a():\n    assert open({str(flag)!r}, 'w')\n")
    assert not flag.exists()


@pytest.mark.parametrize("text", ["", "def test_(:\n  assert (((", "assert '''open", "x" * 5000, "\x00", "    assert a == [1,\n", "msg = msg\nassert str(e) == msg\n",
                                  "def test_a():\n    msg = str(msg)\n    assert str(e) == msg\n"])
def test_broken_code_does_not_crash(text):
    suite(text)


def test_request_with_nothing_to_match_is_left_unplaced():
    delta, got = groups("Please make login faster\n", "def test_z():\n    assert zebra(4) == 'q'\n")
    assert got == ["unplaced"] and delta.verdicts[0].links == []


def test_diff_with_unplaced_checks_makes_gaps_unsure():
    diff = "--- a/tests/test_a.py\n+++ b/tests/test_a.py\n@@ -0,0 +1,2 @@\n+def test_z():\n+    assert zebra(4) == 'q'\n"
    delta = build(REQUEST, read_diff(diff))
    assert delta.untested == [] and delta.unclear


# 4. The person's own words come out of a session log, and nothing else does.

def test_session_log():
    rows = [
        {"type": "user", "message": {"role": "user", "content": "Add a retry to the uploader"}},
        {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "I will also add caching"}]}},
        {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "content": "secret tool output"}]}},
        {"type": "user", "isMeta": True, "message": {"role": "user", "content": "meta"}},
        {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": "It must stop after 3 tries<system-reminder>hidden</system-reminder>"}]}},
    ]
    text = "\n".join(json.dumps(r) for r in rows) + "\nnot json\n"
    assert from_session(text) == "Add a retry to the uploader\n\nIt must stop after 3 tries"


def test_names_the_change_made_up():
    change = "--- a/x.py\n+++ b/x.py\n@@ -1 +1,3 @@\n def old_one(): pass\n+def brand_new(limit=3): pass\n+def old_one(): pass\n"
    assert introduced_names(change) == {"brand_new", "limit"}
    delta = build(REQUEST, suite("def test_b():\n    assert brand_new(1) == round_total(1)\n"), change)
    assert any("brand_new" in n for n in delta.verdicts[0].notes)


def test_environment_and_tracebacks_are_not_asks():
    text = "Crash on save\n\n### Environment\n\nPython should be 3.9\n\n### Expected\n\nSaving should keep the file.\n\nTraceback (most recent call last):\n  File \"a.py\", line 1\nValueError: should not matter\n"
    assert [c.quote for c in read_request(text)] == ["Crash on save", "Saving should keep the file."]


# 5. Command line, decisions and the page.

@pytest.fixture
def files(tmp_path):
    (tmp_path / "request.md").write_text(REQUEST)
    (tmp_path / "test_total.py").write_text("def test_a():\n    with pytest.raises(LedgerLockedError):\n        round_total(5)\n")
    return tmp_path


def test_command_line_and_decisions(files, capsys):
    base = ["map", "--request", str(files / "request.md"), "--tests", str(files)]
    assert main([*base, "--fail-on", "unasked", "--json", str(files / "o.json")]) == 1
    assert "LedgerLockedError" in capsys.readouterr().out
    key = json.loads((files / "o.json").read_text())["checks"][0]["key"]
    (files / "d.json").write_text(json.dumps({key: True}))
    assert main([*base, "--fail-on", "unasked", "--decisions", str(files / "d.json")]) == 0


def test_bad_input_is_refused(files, capsys):
    (files / "empty.md").write_text(" \n")
    assert main(["map", "--request", str(files / "empty.md"), "--tests", str(files)]) == 2
    assert main(["map", "--request", str(files / "missing.md"), "--tests", str(files)]) == 2
    assert main(["map", "--request", str(files / "request.md"), "--tests", str(files / "request.md")]) == 2


def test_page_cannot_be_broken_by_its_input(files):
    (files / "request.md").write_text("Show </script><script>alert(1)</script> as text\n")
    (files / "test_total.py").write_text("def test_a():\n    assert show('</script><img src=x onerror=alert(1)>') == 1\n")
    main(["map", "--request", str(files / "request.md"), "--tests", str(files), "--html", str(files / "o.html")])
    html = (files / "o.html").read_text()
    assert html.count("</script>") == 1 and "innerHTML" not in html


def test_demo_is_offline_and_self_contained(tmp_path, capsys, monkeypatch):
    def blocked(*_):
        raise AssertionError("the demo used the network")
    monkeypatch.setattr(socket.socket, "connect", blocked)
    out = tmp_path / "demo" / "index.html"
    assert main(["demo", "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    for title in ("CONTRADICTS THE REQUEST", "TESTED, NEVER ASKED", "ASKED, NO CHECK FOUND", "ASKED AND TESTED"):
        assert title in printed
    html = out.read_text()
    assert not re.search(r"<(script|link|img|iframe)[^>]+(src|href)=", html) and "@import" not in html
