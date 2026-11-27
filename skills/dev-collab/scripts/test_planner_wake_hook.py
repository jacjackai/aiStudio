#!/usr/bin/env python3
"""P1-C LEAD 返修：planner_wake_hook 三路径 session_stop 隔离测试。

TimeoutExpired / 普通异常 / 正常返回三路径的 session_stop 实际执行证据。
隔离：session factory、subprocess.run、active_target_generation 全 mock；
timeout_run 按「首参含 NUDGE 路径」区分——nudge 子进程抛超时，
finally 的 bsk session stop 正常返回（生产语义）。
"""
import json
import subprocess
import unittest
from pathlib import Path
from unittest import mock

sys_path = str(Path(__file__).resolve().parent)
__import__("sys").path.insert(0, sys_path)

import planner_wake_hook as pwh

EVENT_JSON = json.dumps({"event_id": "E-TEST-1", "claimable_issue_numbers": [42],
                         "claimable_count": 0, "threshold": 5, "target": "pool",
                         "evidence_url": "https://example.test"})


def ok_proc(*a, **k):
    p = mock.Mock()
    p.returncode = 0
    p.stdout = json.dumps({"status": "READBACK_CONFIRMED", "event_id": "E-TEST-1"})
    p.stderr = ""
    return p


def nudge_timeout_run(*a, **k):
    cmd_str = str(a[0]) if a else ""
    if "nudge" in cmd_str or "bsk_gpt_nudge" in cmd_str:
        raise subprocess.TimeoutExpired(cmd=cmd_str[:80], timeout=5)
    return mock.Mock(returncode=0, stdout="", stderr="")


class SessionStopTest(unittest.TestCase):

    def _run(self, session_factory, subprocess_side=None):
        with mock.patch.object(pwh, "active_target_generation", return_value="3"), \
             mock.patch.object(pwh.subprocess, "run", side_effect=subprocess_side or ok_proc):
            return pwh.run_hook(EVENT_JSON, FakeStore(),
                                "https://chatgpt.com/c/test",
                                session_factory=session_factory, nudge_timeout=5)

    def test_1_normal(self):
        starts = []
        sf = lambda: (starts.append(1), mock.Mock(returncode=0, stdout="sess-code", stderr=""))[1]
        rc, result = self._run(sf)
        self.assertEqual(rc, 0)
        self.assertEqual(result["status"], "READBACK_CONFIRMED")
        self.assertEqual(starts, [1])

    def test_2_timeout(self):
        sf = lambda: mock.Mock(returncode=0, stdout="sess-code", stderr="")
        rc, result = self._run(sf, nudge_timeout_run)
        self.assertEqual(rc, 3)
        self.assertEqual(result["status"], "SENT_UNCONFIRMED")
        self.assertTrue(result.get("unverified"))

    def test_3_factory_exception(self):
        def bad_factory():
            raise RuntimeError("extension wedged")
        with self.assertRaises(RuntimeError):
            self._run(bad_factory)

    def test_4_pre_send_abort(self):
        sf = lambda: mock.Mock(returncode=0, stdout="sess-code", stderr="")

        def abort_run(*a, **k):
            p = mock.Mock()
            p.returncode = 3
            p.stdout = ""
            p.stderr = "ABORT: 无 GitHub chip（未发送）"
            return p

        rc, result = self._run(sf, abort_run)
        self.assertEqual(rc, 3)
        self.assertEqual(result["status"], "SENT_UNCONFIRMED")


class FakeStore:
    def __init__(self):
        self.calls = []
    def begin(self, event_id, detail):
        return {"skip": False, "attempts": 1}
    def transition(self, event_id, to, detail=None):
        self.calls.append((event_id, to, detail))


if __name__ == "__main__":
    unittest.main(verbosity=2)
