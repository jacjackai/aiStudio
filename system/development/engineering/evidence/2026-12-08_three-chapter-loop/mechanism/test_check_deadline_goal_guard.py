#!/usr/bin/env python3
"""check_deadline_goal_guard.py 负测试：锁死 COLLAB.md §7 第 11 条不变量。

全程纯函数 + 临时目录，零副作用、零写手负担、不接派工链。
"""
import datetime as dt
import importlib.util
import pathlib
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location(
    "guard", HERE / "check_deadline_goal_guard.py")
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)

NOW = dt.datetime.fromisoformat("2026-12-09T07:06:00+08:00")       # 未到点
AT = dt.datetime.fromisoformat("2026-12-09T09:00:00+08:00")          # 到点
DEADLINE = AT


def ev(**kw):
    base = dict(now=NOW, deadline=DEADLINE, hook_override=False,
                deadline_evidence=False, automations_active=True,
                watchers_alive=True, closeout_section_written=False)
    base.update(kw)
    return guard.evaluate(**base)


class TestDeadlineGoalGuard(unittest.TestCase):

    def test_01_plain_stop_message_is_never_override(self):
        """06:41 事故根因：普通中途消息不能清除目标。"""
        r = ev(plain_message_requests_stop=True)
        self.assertFalse(r["plain_message_is_override"])
        self.assertFalse(r["may_teardown_watch"])
        self.assertEqual(r["verdict"], "KEEP_WATCHING")
        self.assertEqual(r["reason"], "before_deadline_no_override")

    def test_02_before_deadline_no_override_keeps_watching(self):
        r = ev()
        self.assertTrue(r["before_deadline"])
        self.assertIn("keep_watchers_alive", r["required_actions"])
        self.assertIn("no_early_closeout_section", r["required_actions"])
        self.assertIn("no_exit_true", r["required_actions"])

    def test_03_early_closeout_section_is_violation(self):
        r = ev(closeout_section_written=True)
        self.assertEqual(r["violation"], "EARLY_CLOSEOUT_SECTION_BEFORE_DEADLINE")

    def test_04_torn_down_watch_is_violation(self):
        r = ev(watchers_alive=False)
        self.assertEqual(r["violation"], "WATCH_TORN_DOWN_WHILE_GOAL_ACTIVE")

    def test_05_deleted_automations_is_violation(self):
        r = ev(automations_active=False)
        self.assertEqual(r["violation"], "AUTOMATIONS_DELETED_WHILE_GOAL_ACTIVE")

    def test_06_hook_override_allows_teardown(self):
        r = ev(hook_override=True)
        self.assertTrue(r["may_teardown_watch"])
        self.assertEqual(r["verdict"], "MAY_TEARDOWN")
        self.assertEqual(r["reason"], "hook_override")
        self.assertIsNone(r["violation"])

    def test_07_at_deadline_without_evidence_still_keeps_watching(self):
        r = ev(now=AT)
        self.assertFalse(r["may_teardown_watch"])
        self.assertEqual(r["reason"], "at_deadline_but_no_evidence")

    def test_08_at_deadline_with_evidence_allows_teardown(self):
        r = ev(now=AT, deadline_evidence=True)
        self.assertTrue(r["may_teardown_watch"])
        self.assertEqual(r["verdict"], "MAY_TEARDOWN")
        self.assertEqual(r["reason"], "deadline_reached_with_evidence")

    def test_09_evidence_before_deadline_does_not_teardown(self):
        """提前伪造到点证据也不得提前拆值守。"""
        r = ev(deadline_evidence=True)
        self.assertFalse(r["may_teardown_watch"])
        self.assertEqual(r["verdict"], "KEEP_WATCHING")

    def test_10_non_blocking_contract_and_zero_side_effect(self):
        """advisory：恒 rc 0 / non_blocking True；跑 evaluate 不写任何文件。"""
        with tempfile.TemporaryDirectory() as d:
            before = sorted(str(p) for p in pathlib.Path(d).rglob("*"))
            r = ev()
            after = sorted(str(p) for p in pathlib.Path(d).rglob("*"))
            self.assertEqual(before, after)
        self.assertTrue(r["non_blocking"])
        # CLI 恒 0
        import subprocess
        p = subprocess.run(
            ["python3", str(HERE / "check_deadline_goal_guard.py"),
             "--now", "2026-12-09T07:06:00+08:00",
             "--deadline", "2026-12-09T09:00:00+08:00"],
            capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn('"verdict": "KEEP_WATCHING"', p.stdout)

    def test_11_restored_state_after_resume_is_clean(self):
        """07:0x 恢复后：未到点、无 override、链路存活、未预写收口段 → 无 violation。"""
        r = ev(now=NOW, automations_active=True, watchers_alive=True,
               closeout_section_written=False,
               plain_message_requests_stop=True)
        self.assertIsNone(r["violation"])
        self.assertEqual(r["verdict"], "KEEP_WATCHING")

    def test_12_four_states_subtest(self):
        """四态：未到点/到点 × 有/无证据，逐态独立断言。"""
        cases = [
            (NOW, False, "KEEP_WATCHING"),
            (NOW, True, "KEEP_WATCHING"),
            (AT, False, "KEEP_WATCHING"),
            (AT, True, "MAY_TEARDOWN"),
        ]
        for now, evidence, want in cases:
            with self.subTest(now=now.isoformat(), evidence=evidence):
                r = guard.evaluate(
                    now=now, deadline=DEADLINE, hook_override=False,
                    deadline_evidence=evidence, automations_active=True,
                    watchers_alive=True, closeout_section_written=False)
                self.assertEqual(r["verdict"], want)


if __name__ == "__main__":
    unittest.main()
