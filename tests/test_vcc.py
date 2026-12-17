import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import vcc  # noqa: E402


def report(claims):
    return "## Summary\ntext\n\n## Claims To Verify\n```json\n" + json.dumps(claims) + "\n```\n"


def test_timestamps():
    assert vcc.secs("01:05") == 65 and vcc.secs("1:00:01") == 3601
    assert vcc.stamp(3601) == "60:01" and vcc.secs(vcc.stamp(3601)) == 3601
    with pytest.raises(ValueError):
        vcc.secs("12")


def test_split_claims_shifts_piece_time_and_removes_the_list():
    text, claims = vcc.split_claims(report([{"ts": "00:10", "value": "v1.2"}, {"ts": "00:11"}, "junk"]), 300)
    assert claims == [{"ts": "05:10", "value": "v1.2"}]
    assert "Claims To Verify" not in text and "## Summary" in text


@pytest.mark.parametrize("text", ["## Summary\nonly this", "## Claims To Verify\nnone",
                                  "## Claims To Verify\n```json\n[{broken\n```"])
def test_a_report_without_usable_claims_is_an_error(text):
    with pytest.raises(ValueError):
        vcc.split_claims(text)


def test_cluster_groups_close_claims_in_time_order():
    cl = vcc.cluster([{"ts": "00:20", "value": "c"}, {"ts": "00:05", "value": "a"}, {"ts": "00:07", "value": "b"}])
    assert [[c["_i"] for c in x["claims"]] for x in cl] == [[1, 2], [0]]


def test_check_verdicts_finds_skipped_invented_and_repeated_claims():
    batch = [{"cluster": 0, "claims": [{"_i": 0}, {"_i": 1}]}]
    ok = [{"_i": 0, "verdict": "confirmed"}, {"_i": 1, "verdict": "corrected"}, {"_i": None, "verdict": "missing_item"}]
    assert vcc.check_verdicts(batch, ok) == []
    assert "no verdict for [1]" in vcc.check_verdicts(batch, ok[:1])[0]
    assert "unknown claims [9]" in vcc.check_verdicts(batch, ok + [{"_i": 9, "verdict": "confirmed"}])[0]
    assert "judged twice" in vcc.check_verdicts(batch, ok + ok[:1])[0]
    assert "unknown verdicts" in vcc.check_verdicts([{"_i": 0}], [{"_i": 0, "verdict": "probably"}])[0]


def test_fold_never_confirms_what_no_frame_settled():
    claims = [{"ts": "00:01", "value": x} for x in "abcde"]
    p1 = {0: {"verdict": "confirmed"}, 1: {"verdict": "not_in_frame"}, 2: {"verdict": "unreadable"}, 3: {"verdict": "not_in_frame"}}
    p2 = {0: {"verdict": "corrected"}, 1: {"verdict": "corrected", "observed": "B"}, 3: {"verdict": "not_in_frames"}}
    rows = vcc.fold(claims, p1, p2)
    assert [r["verdict"] for r in rows] == ["confirmed", "corrected", "unreadable", "unverified", "unverified"]
    assert rows[1]["observed"] == "B"


def test_corrections_escapes_table_pipes():
    rows = vcc.fold([{"ts": "00:01", "value": "a|b"}], {0: {"verdict": "corrected", "observed": "a|c"}}, {})
    assert "a\\|b | a\\|c" in vcc.corrections(rows, [])
