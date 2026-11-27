#!/usr/bin/env python3
"""Regression tests for collab_check (T0 + T0-R2).

Run: python3 test_collab_check.py   (stdlib unittest, no network, no gh)
Covers:
  T0 (issue #1 verdict 6203307443):
    1. protocol §6 verdicts (REWORK/HOLD) must not be silently dropped;
    2. two consecutive scans over identical content must not re-trigger.
  T0-R2 (issue #1 verdict 6207551248):
    3. only a TERMINAL normalized VERDICT/MERGE pair is a formal verdict;
       restated markers in prose/quotes/fenced blocks produce no events.
"""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("collab_check", HERE / "collab_check.py")
cc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cc)


def scan(items, seen=None):
    seen = seen if seen is not None else set()
    plans, verdicts = cc.scan_items(items, seen)
    return plans, verdicts, seen


PLAN_BODY = "QODER_PLAN_BEGIN\ntask_id: T-1\nbase_commit: abc\nQODER_PLAN_END"
VERDICT_HOLD = "理由略。\n\nVERDICT: HOLD\nMERGE: HOLD\n"
VERDICT_REWORK = "判词\nVERDICT: REWORK\nMERGE: HOLD"


class VerdictVocabulary(unittest.TestCase):
    def test_protocol_verdicts_are_detected(self):
        for word in ("PASS", "REWORK", "HOLD", "UNCERTAIN"):
            _, vs, _ = scan([("planner", f"理由。\n\nVERDICT: {word}\nMERGE: HOLD", {"id": "k-" + word, "_issue": 1})])
            self.assertEqual(len(vs), 1, word)
            self.assertEqual(vs[0]["verdict"], word)

    def test_legacy_fail_alias_normalizes_to_rework(self):
        _, vs, _ = scan([("planner", "VERDICT: FAIL\nMERGE: HOLD", {"id": "k-fail", "_issue": 1})])
        self.assertEqual(vs[0]["verdict"], "REWORK")
        self.assertEqual(vs[0]["raw_verdict"], "FAIL")

    def test_case_insensitive(self):
        _, vs, _ = scan([("planner", "verdict: hold\nmerge: hold", {"id": "k-lc", "_issue": 1})])
        self.assertEqual(vs[0]["verdict"], "HOLD")

    def test_merge_authorized_recorded(self):
        _, vs, _ = scan([("planner", "VERDICT: PASS\nMERGE: AUTHORIZED", {"id": "k-auth", "_issue": 1})])
        self.assertEqual(vs[0]["merge"], "AUTHORIZED")

    def test_inline_mention_is_not_a_verdict(self):
        for body in ("VERDICT: REWORKED", "判词不是 VERDICT: PASS 行", "见 VERDICT: HOLD 说明"):
            _, vs, _ = scan([("someone", body, {"id": "k-x", "_issue": 1})])
            self.assertEqual(vs, [], body)


class TerminalMarkerRule(unittest.TestCase):
    """T0-R2 counterexamples (issue #1 verdict 6207551248)."""

    def test_real_evidence_comment_shape_produces_no_verdict(self):
        # shape of issue #1 comment 6203321119: fenced quote mid-body, prose after
        body = (
            "### G2 现场实证\n\n规划席判词末两行为：\n\n```\nVERDICT: HOLD\nMERGE: HOLD\n```\n\n"
            "施工席扫描器同一时刻实测：\n\n```\n$ python3 collab_check.py --config .collab/config.json\nrc=0\n```\n"
        )
        _, vs, _ = scan([("builder", body, {"databaseId": 6203321119, "_issue": 1})])
        self.assertEqual(vs, [])

    def test_plain_restated_pair_with_trailing_prose_no_verdict(self):
        body = "他判了：\nVERDICT: HOLD\nMERGE: HOLD\n\n以上是引用，非新判词。"
        _, vs, _ = scan([("someone", body, {"id": "k-q", "_issue": 1})])
        self.assertEqual(vs, [])

    def test_blockquote_pair_not_formal(self):
        body = "> VERDICT: HOLD\n> MERGE: HOLD\n\n（转述）后续讨论正文。"
        _, vs, _ = scan([("someone", body, {"id": "k-bq", "_issue": 1})])
        self.assertEqual(vs, [])

    def test_fenced_pair_at_comment_end_not_formal(self):
        body = "存档如下：\n\n```\nVERDICT: HOLD\nMERGE: HOLD\n```"
        _, vs, _ = scan([("someone", body, {"id": "k-fence", "_issue": 1})])
        self.assertEqual(vs, [])

    def test_pair_followed_by_postscript_not_formal(self):
        body = "结论：\nVERDICT: PASS\nMERGE: HOLD\n\n另：下周同步进度。"
        _, vs, _ = scan([("planner", body, {"id": "k-ps", "_issue": 1})])
        self.assertEqual(vs, [])

    def test_terminal_pair_still_recognized(self):
        body = "## 长判词正文\n\n……逐项裁定……\n\nVERDICT: REWORK\nMERGE: HOLD"
        _, vs, _ = scan([("planner", body, {"databaseId": 6207551248, "_issue": 1})])
        self.assertEqual(len(vs), 1)
        self.assertEqual(vs[0]["verdict"], "REWORK")
        self.assertEqual(vs[0]["merge"], "HOLD")

    def test_terminal_pair_with_trailing_blank_lines_formal(self):
        body = "理由。\n\nVERDICT: PASS\nMERGE: AUTHORIZED\n\n\n   \n"
        _, vs, _ = scan([("planner", body, {"id": "k-tb", "_issue": 1})])
        self.assertEqual(len(vs), 1)
        self.assertEqual(vs[0]["merge"], "AUTHORIZED")

    def test_fenced_pair_closed_before_terminal_pair_formal(self):
        body = "存档：\n```\nVERDICT: HOLD\nMERGE: HOLD\n```\n\n正式判词：\n\nVERDICT: PASS\nMERGE: ALLOW"
        _, vs, _ = scan([("planner", body, {"id": "k-both", "_issue": 1})])
        self.assertEqual(len(vs), 1)
        self.assertEqual(vs[0]["verdict"], "PASS")

    def test_verdict_event_carries_comment_url(self):
        url = "https://github.com/o/r/issues/2#issuecomment-6207500976"
        _, vs, _ = scan([("planner", "VERDICT: PASS\nMERGE: HOLD", {"databaseId": 6207500976, "url": url, "_issue": 2})])
        self.assertEqual(vs[0]["comment_id"], "6207500976")
        self.assertEqual(vs[0]["url"], url)


class Dedupe(unittest.TestCase):
    def test_second_scan_does_not_retrigger(self):
        items = [("t", PLAN_BODY, {"_issue": 2}), ("planner", VERDICT_HOLD, {"id": "c1", "_issue": 1})]
        _, _, seen = scan(items)
        plans, verdicts, _ = scan(items, seen)
        self.assertEqual((plans, verdicts), ([], []))

    def test_key_chain_database_id_wins(self):
        ref = {"databaseId": 6203307443, "id": "IC_x", "url": "https://x#issuecomment-99"}
        self.assertEqual(cc.item_key(ref, "b"), "6203307443")

    def test_key_chain_graphql_id_fallback(self):
        ref = {"databaseId": None, "id": "IC_kwDOVLe6LM8AAAABcbuMLg"}
        self.assertEqual(cc.item_key(ref, "b"), "IC_kwDOVLe6LM8AAAABcbuMLg")

    def test_key_chain_url_tail_fallback(self):
        ref = {"databaseId": None, "id": None, "url": "https://github.com/o/r/issues/1#issuecomment-6203083822"}
        self.assertEqual(cc.item_key(ref, "b"), "url-6203083822")

    def test_key_chain_content_hash_is_last_resort_and_stable(self):
        a = cc.item_key({"_issue": 1}, PLAN_BODY)
        b = cc.item_key({"_issue": 1}, PLAN_BODY)
        self.assertEqual(a, b)
        self.assertTrue(a.startswith("body-1-"))
        self.assertNotEqual(a, cc.item_key({"_issue": 1}, PLAN_BODY + "x"))

    def test_issue_body_resurfaces_once_after_edit(self):
        _, _, seen = scan([("t", PLAN_BODY, {"_issue": 2})])
        plans, _, _ = scan([("t", PLAN_BODY, {"_issue": 2})], seen)
        self.assertEqual(plans, [])
        plans, _, _ = scan([("t", PLAN_BODY + "\nobjective: 修订", {"_issue": 2})], seen)
        self.assertEqual(len(plans), 1)

    def test_state_roundtrip_uses_string_keys(self):
        _, _, seen = scan([("planner", VERDICT_HOLD, {"databaseId": None, "id": "IC_y", "_issue": 1})])
        payload = json.dumps(sorted(seen))
        self.assertIn("IC_y", payload)
        state = {"seen_comment_ids": json.loads(payload)}
        plans, verdicts, _ = scan([("planner", VERDICT_HOLD, {"databaseId": None, "id": "IC_y", "_issue": 1})],
                                  set(state["seen_comment_ids"]))
        self.assertEqual((plans, verdicts), ([], []))

    def test_legacy_numeric_seen_ids_still_match(self):
        seen = {6203307443}
        _, vs, _ = scan([("planner", VERDICT_HOLD, {"databaseId": 6203307443, "_issue": 1})], seen)
        self.assertEqual(vs, [])

    def test_legacy_numeric_state_suppresses_graphql_key_comment(self):
        # gh may return databaseId=null; old state holds the numeric id while
        # the fresh scan keys on the GraphQL id — the url tail must interop
        seen = {"6203307443"}
        _, vs, _ = scan([("planner", VERDICT_HOLD,
                          {"databaseId": None, "id": "IC_a1",
                           "url": "https://github.com/o/r/issues/1#issuecomment-6203307443",
                           "_issue": 1})], seen)
        self.assertEqual(vs, [])

    def test_seen_registration_records_both_key_forms(self):
        _, _, seen = scan([("planner", VERDICT_HOLD,
                            {"databaseId": None, "id": "IC_a2",
                             "url": "https://github.com/o/r/issues/1#issuecomment-6203307443",
                             "_issue": 1})])
        self.assertIn("IC_a2", seen)
        self.assertIn("6203307443", seen)


class IncrementalScan(unittest.TestCase):
    """updatedAt cache: unchanged issues skip the per-issue fetch."""

    def test_unchanged_issue_skipped(self):
        issues = [{"number": 1, "updatedAt": "2026-10-26T00:00:00Z"}]
        to_scan, skipped, cache = cc.select_issues_to_scan(
            issues, {"1": "2026-10-26T00:00:00Z"})
        self.assertEqual(to_scan, [])
        self.assertEqual(skipped, 1)
        self.assertEqual(cache, {"1": "2026-10-26T00:00:00Z"})

    def test_changed_issue_scanned(self):
        issues = [{"number": 1, "updatedAt": "2026-10-26T01:00:00Z"}]
        to_scan, skipped, _ = cc.select_issues_to_scan(
            issues, {"1": "2026-10-26T00:00:00Z"})
        self.assertEqual(len(to_scan), 1)
        self.assertEqual(skipped, 0)

    def test_full_ignores_cache(self):
        issues = [{"number": 1, "updatedAt": "same"}]
        to_scan, skipped, _ = cc.select_issues_to_scan(issues, {"1": "same"}, full=True)
        self.assertEqual(len(to_scan), 1)
        self.assertEqual(skipped, 0)

    def test_missing_timestamp_fails_open(self):
        issues = [{"number": 1}]
        to_scan, skipped, _ = cc.select_issues_to_scan(issues, {"1": ""})
        self.assertEqual(len(to_scan), 1)
        self.assertEqual(skipped, 0)

    def test_new_issue_scanned_and_cache_pruned(self):
        issues = [{"number": 2, "updatedAt": "t2"}]
        to_scan, _, cache = cc.select_issues_to_scan(issues, {"1": "t1"})
        self.assertEqual(len(to_scan), 1)
        self.assertEqual(cache, {"2": "t2"})


class PlanParsing(unittest.TestCase):
    def test_plan_fields_extracted(self):
        plans, _, _ = scan([("t", PLAN_BODY, {"_issue": 2})])
        self.assertEqual(plans[0]["task_id"], "T-1")
        self.assertEqual(plans[0]["issue"], 2)

    def test_two_scans_two_issues(self):
        _, _, seen = scan([("t", PLAN_BODY, {"_issue": 2})])
        plans, _, _ = scan([("t", PLAN_BODY, {"_issue": 3})], seen)
        self.assertEqual(plans[0]["issue"], 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
