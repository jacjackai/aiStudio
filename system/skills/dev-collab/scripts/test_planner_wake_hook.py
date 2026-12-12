#!/usr/bin/env python3
"""planner_wake_hook：session 生命周期的 finally 验收测试。

LEAD 2026-11-28 复核（PR #64）的要求：
- 正常返回／超时／session 创建后的普通异常，三种情形分别断言 session stop **恰好执行一次**；
- session 创建之前的异常另作测试——此时没有 session 可停，不得调用 stop；
  这条不得拿来替代 finally 验证。

本文件的前一版名为「三路径 session_stop 隔离测试」，但三条用例都没有断言 stop 被调用，
其中一条还在 session 创建之前就抛了异常；另有一条把「未发送」的 rc=3 结果断言成
SENT_UNCONFIRMED。这些已按复核意见改写／移除：「未发送」结果的状态分类属于 P1-C 适配层
阶段分类的修订范围，不在本测试里当作验收证据。

隔离：active_target_generation、subprocess.run、_bsk 全部 mock，不启动 bsk、不发送任何消息。
"""
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import planner_wake_hook as pwh

EVENT_JSON = json.dumps({"event_id": "E-TEST-1", "claimable_issue_numbers": [42],
                         "claimable_count": 0, "threshold": 5, "target": "pool",
                         "evidence_url": "https://example.test"})
TARGET_URL = "https://chatgpt.com/c/test"
SESSION_CODE = "sess-code"
STOP_ONCE = [mock.call("session", "stop", SESSION_CODE)]


def ok_proc(*a, **k):
    """nudge 子进程的正常返回：末行 JSON，读回已确认。"""
    p = mock.Mock()
    p.returncode = 0
    p.stdout = json.dumps({"status": "READBACK_CONFIRMED", "event_id": "E-TEST-1"})
    p.stderr = ""
    return p


def rc2_proc(*a, **k):
    """nudge 子进程以 rc=2 结束、无状态 JSON。"""
    p = mock.Mock()
    p.returncode = 2
    p.stdout = ""
    p.stderr = "WATCH_TIMEOUT"
    return p


def session_ok():
    """session factory 的正常返回：stdout 末行是会话短码。"""
    return mock.Mock(returncode=0, stdout=SESSION_CODE + "\n", stderr="")


def session_fail():
    return mock.Mock(returncode=1, stdout="", stderr="extension wedged")


class FakeStore:
    def __init__(self):
        self.calls = []

    def begin(self, event_id, detail):
        return {"skip": False, "attempts": 1}

    def transition(self, event_id, to, detail=None):
        self.calls.append((event_id, to, detail))


class SessionLifecycleTest(unittest.TestCase):
    """每个用例自带 mock 边界；stop_calls() 只统计 session stop，别的东西不算。"""

    def setUp(self):
        self.store = FakeStore()
        patches = [mock.patch.object(pwh, "active_target_generation", return_value="3"),
                   mock.patch.object(pwh, "_bsk")]
        self.gen, self.bsk = (p.start() for p in patches)
        for p in patches:
            self.addCleanup(p.stop)

    def stop_calls(self):
        return [c for c in self.bsk.call_args_list if c.args[:2] == ("session", "stop")]

    def run_hook(self, session_factory, run_side_effect):
        with mock.patch.object(pwh.subprocess, "run", side_effect=run_side_effect):
            return pwh.run_hook(EVENT_JSON, self.store, TARGET_URL,
                                session_factory=session_factory, nudge_timeout=5)

    # —— session 已创建的三种情形：stop 必须恰好执行一次 ——

    def test_1_normal_return_stops_session_exactly_once(self):
        rc, result = self.run_hook(session_ok, ok_proc)
        self.assertEqual((rc, result["status"]), (0, "READBACK_CONFIRMED"))
        self.assertEqual(self.stop_calls(), STOP_ONCE)

    def test_2_timeout_stops_session_exactly_once(self):
        rc, result = self.run_hook(session_ok, subprocess.TimeoutExpired(cmd="nudge", timeout=5))
        self.assertEqual(rc, 3)
        self.assertEqual(result["status"], "SENT_UNCONFIRMED")
        self.assertTrue(result["unverified"])
        self.assertEqual(self.stop_calls(), STOP_ONCE)

    def test_3_exception_after_session_start_stops_session_exactly_once(self):
        # 非超时的普通异常：run_hook 不吞它，但它向外传播之前 finally 必须已经停过 session
        with self.assertRaises(RuntimeError):
            self.run_hook(session_ok, RuntimeError("os-level failure"))
        self.assertEqual(self.stop_calls(), STOP_ONCE)

    def test_4_nudge_nonzero_exit_stops_session_exactly_once(self):
        rc, result = self.run_hook(session_ok, rc2_proc)
        self.assertEqual(rc, 2)
        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(self.stop_calls(), STOP_ONCE)

    # —— session 尚不存在：没有东西可停 ——

    def test_5_factory_raises_before_session_exists_never_calls_stop(self):
        def bad_factory():
            raise RuntimeError("extension wedged")

        with self.assertRaises(RuntimeError):
            self.run_hook(bad_factory, ok_proc)
        self.assertEqual(self.stop_calls(), [])

    def test_6_session_start_fails_never_calls_stop(self):
        rc, result = self.run_hook(session_fail, ok_proc)
        self.assertEqual(rc, 2)
        self.assertEqual(result["status"], "CHANNEL_ERROR")
        self.assertEqual(self.stop_calls(), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
