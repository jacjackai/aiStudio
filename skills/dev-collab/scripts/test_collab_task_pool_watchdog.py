#!/usr/bin/env python3
"""Offline tests for the task-pool watchdog; no GitHub or BSK access."""
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

import collab_task_pool_watchdog as watch
import collab_schema as schema


def claimable_issue(number=1, **overrides):
    body = """TASK_POOL_STATUS: CLAIMABLE
PRIMARY_EXECUTOR: exec-local
DEPENDENCIES: SATISFIED
BLOCKERS: NONE

## Scope
Implement the scoped behavior.

## Acceptance criteria
- [ ] Required behavior works.

## Evidence
- Unit tests and exit code.
"""
    issue = {
        "number": number,
        "title": f"Task {number}",
        "body": body,
        "assignees": [],
        "labels": [{"name": "qoder-plan"}],
        "url": f"https://github.com/OWNER/NAME/issues/{number}",
        "state": "OPEN",
    }
    issue.update(overrides)
    return issue


def config(planner_wakeup=None):
    return {
        "version": 3,
        "repo": "OWNER/NAME",
        "repo_path": "/tmp/repo",
        "plan_label": "qoder-plan",
        "primary_executor": "exec-local",
        "min_claimable_tasks": 3,
        "task_pool_scan_interval_sec": 300,
        "planner_wake_cooldown_sec": 900,
        # Legacy tests exercise the pre-fix TASK_POOL_LOW / pool-healthy
        # state machine; keep the new pending-authorized ledger off here so
        # those semantics are preserved exactly.
        "pending_task_ledger": False,
        "seats": [
            {"id": "planner", "roles": ["planner"], "kind": "web_model",
             "address": {"type": "url", "value": "https://example.test/chat"},
             "wakeup": planner_wakeup or {"type": "bsk_composer_inject"},
             "status": "active"},
            {"id": "exec-local", "roles": ["executor"], "kind": "cli_agent",
             "address": {"type": "github_inbox", "value": "issues:plan_label"},
             "wakeup": {"type": "github_comment"}},
        ],
    }


class FakeGh:
    def __init__(self, issues=None, error=None):
        self.issues = issues or []
        self.error = error
        self.calls = []

    def __call__(self, args, repo, timeout=60):
        self.calls.append((args, repo))
        if self.error:
            return None, self.error
        return json.dumps(self.issues), None


class TaskPoolWatchdogTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.config_path = Path(self.temp.name) / "config.json"
        self.config_path.write_text(json.dumps(config()), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_gh_resolves_cli_from_home_bin_when_path_is_empty(self):
        home = Path(self.temp.name)
        bin_dir = home / "bin"
        bin_dir.mkdir()
        gh_bin = bin_dir / "gh"
        gh_bin.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        gh_bin.chmod(0o755)

        with patch.dict(os.environ, {"HOME": str(home), "PATH": "", "GH_CLI_PATH": ""}, clear=True):
            with patch.object(
                watch.subprocess, "run",
                return_value=SimpleNamespace(returncode=0, stdout="ok", stderr=""),
            ) as run:
                stdout, error = watch.gh(["api", "user"], "OWNER/NAME")

        self.assertEqual(stdout, "ok")
        self.assertIsNone(error)
        self.assertEqual(
            run.call_args.args[0],
            [str(gh_bin), "api", "user", "-R", "OWNER/NAME"],
        )

    def test_gh_cli_path_override_must_be_absolute_and_executable(self):
        with patch.dict(
            os.environ,
            {"HOME": self.temp.name, "PATH": "", "GH_CLI_PATH": "gh"},
            clear=True,
        ):
            with patch.object(watch.subprocess, "run") as run:
                stdout, error = watch.gh(["api", "user"], "OWNER/NAME")

        self.assertIsNone(stdout)
        self.assertIn("GH_CLI_PATH must be an absolute path", error)
        run.assert_not_called()

    def test_missing_gh_cli_fails_closed_with_actionable_hint(self):
        with patch.dict(
            os.environ,
            {"HOME": self.temp.name, "PATH": "", "GH_CLI_PATH": ""},
            clear=True,
        ):
            with patch.object(watch, "GH_FALLBACK_PATHS", ()):
                stdout, error = watch.gh(["api", "user"], "OWNER/NAME")

        self.assertIsNone(stdout)
        self.assertIn("set GH_CLI_PATH", error)

    def test_valid_unassigned_task_is_claimable(self):
        ok, reasons = watch.issue_is_claimable(claimable_issue(), "exec-local")
        self.assertTrue(ok, reasons)
        self.assertEqual(reasons, [])

    def test_assigned_task_is_not_claimable(self):
        issue = claimable_issue(assignees=[{"login": "someone"}])
        ok, reasons = watch.issue_is_claimable(issue, "exec-local")
        self.assertFalse(ok)
        self.assertIn("already_assigned", reasons)

    def test_missing_acceptance_evidence_and_dependency_status_fail_closed(self):
        issue = claimable_issue(body="TASK_POOL_STATUS: CLAIMABLE\nPRIMARY_EXECUTOR: exec-local\nBLOCKERS: NONE")
        ok, reasons = watch.issue_is_claimable(issue, "exec-local")
        self.assertFalse(ok)
        self.assertIn("dependencies_not_confirmed", reasons)
        self.assertIn("scope_section_missing", reasons)
        self.assertIn("acceptance_section_missing", reasons)
        self.assertIn("evidence_section_missing", reasons)

    def test_wrong_executor_not_claimable(self):
        issue = claimable_issue(body=claimable_issue()["body"].replace(
            "PRIMARY_EXECUTOR: exec-local", "PRIMARY_EXECUTOR: exec-other"))
        ok, reasons = watch.issue_is_claimable(issue, "exec-local")
        self.assertFalse(ok)
        self.assertIn("primary_executor_mismatch", reasons)

    def test_healthy_pool_does_not_wake(self):
        fake = FakeGh([claimable_issue(i) for i in range(1, 4)])
        def forbidden(*args, **kwargs):
            self.fail("healthy pool must not wake planner")
        rc = watch.run_once(self.config_path, now=1000, gh_runner=fake, wake_runner=forbidden)
        self.assertEqual(rc, 0)
        self.assertEqual(len(fake.calls), 1)

    def test_low_pool_wakes_once_then_cooldown_suppresses_duplicate(self):
        fake = FakeGh([claimable_issue(1)])
        wakes = []
        def wake(planner, event):
            wakes.append((planner["id"], event["event_type"]))
            return True, "test hook"
        rc1 = watch.run_once(self.config_path, now=1000, gh_runner=fake, wake_runner=wake)
        rc2 = watch.run_once(self.config_path, now=1100, gh_runner=fake, wake_runner=wake)
        self.assertEqual(rc1, 10)
        self.assertEqual(rc2, 3)
        self.assertEqual(wakes, [("planner", "TASK_POOL_LOW")])

    def test_changed_pool_fingerprint_can_wake_again(self):
        wakes = []
        def wake(planner, event):
            wakes.append(event["claimable_issue_numbers"])
            return True, "test hook"
        first = FakeGh([claimable_issue(1)])
        second = FakeGh([claimable_issue(2)])
        self.assertEqual(watch.run_once(self.config_path, now=1000, gh_runner=first, wake_runner=wake), 10)
        self.assertEqual(watch.run_once(self.config_path, now=1100, gh_runner=second, wake_runner=wake), 10)
        self.assertEqual(wakes, [[1], [2]])

    def test_recovery_resets_cooldown_episode(self):
        wakes = []
        def wake(planner, event):
            wakes.append(event["event_id"])
            return True, "test hook"
        low = FakeGh([claimable_issue(1)])
        healthy = FakeGh([claimable_issue(i) for i in range(1, 4)])
        self.assertEqual(watch.run_once(self.config_path, now=1000, gh_runner=low, wake_runner=wake), 10)
        self.assertEqual(watch.run_once(self.config_path, now=1100, gh_runner=healthy, wake_runner=wake), 0)
        self.assertEqual(watch.run_once(self.config_path, now=1200, gh_runner=low, wake_runner=wake), 10)
        self.assertEqual(len(wakes), 2)
        self.assertNotEqual(wakes[0], wakes[1])  # recovered episode gets a fresh EVENT_ID

    def test_same_second_recovery_gets_distinct_event_id(self):
        wakes = []

        def wake(planner, event):
            wakes.append(event["event_id"])
            return True, "test hook"

        low = FakeGh([claimable_issue(1)])
        healthy = FakeGh([claimable_issue(i) for i in range(1, 4)])
        self.assertEqual(watch.run_once(
            self.config_path, now=1000, gh_runner=low, wake_runner=wake), 10)
        self.assertEqual(watch.run_once(
            self.config_path, now=1000, gh_runner=healthy, wake_runner=wake), 0)
        self.assertEqual(watch.run_once(
            self.config_path, now=1000, gh_runner=low, wake_runner=wake), 10)
        self.assertEqual(len(wakes), 2)
        self.assertNotEqual(wakes[0], wakes[1])

    def test_daemon_scan_json_is_flushed_without_unbuffered_mode(self):
        bin_dir = Path(self.temp.name) / "bin"
        bin_dir.mkdir()
        issues = [claimable_issue(i) for i in range(1, 4)]
        gh_script = bin_dir / "gh"
        gh_script.write_text(
            "#!/usr/bin/env python3" + chr(10) + "import json" + chr(10) +
            "print(" + repr(json.dumps(issues)) + ")" + chr(10),
            encoding="utf-8",
        )
        gh_script.chmod(0o755)
        log_path = Path(self.temp.name) / "daemon.log"
        env = os.environ.copy()
        env["PATH"] = str(bin_dir) + os.pathsep + env.get("PATH", "")
        with log_path.open("w", encoding="utf-8") as log:
            proc = subprocess.Popen(
                [sys.executable, str(watch.__file__), "--config",
                 str(self.config_path), "--daemon", "--interval", "5"],
                stdout=log, stderr=subprocess.STDOUT, env=env,
            )
            try:
                time.sleep(12.2)
            finally:
                proc.terminate()
                proc.wait(timeout=5)
        output = log_path.read_text(encoding="utf-8")
        scan_lines = [line for line in output.splitlines()
                      if '"event_type": "TASK_POOL_LOW"' in line]
        self.assertGreaterEqual(
            len(scan_lines), 2,
            f"expected >=2 flushed scan JSON lines without -u; got {len(scan_lines)}. log={output!r}",
        )
        print(f"DAEMON_SCAN_JSON_LINES={len(scan_lines)}")

    def test_schema_accepts_watchdog_settings_and_hook_argv(self):
        cfg = config({"type": "hook_command", "params": {"argv": ["python3", "wake.py", "{event_json}"]}})
        cfg.update({"task_pool_label": "qoder-plan", "min_claimable_tasks": 3,
                    "task_pool_scan_interval_sec": 300, "planner_wake_cooldown_sec": 900})
        errors, _ = schema.validate_config(cfg)
        self.assertEqual(errors, [])

    def test_schema_rejects_invalid_watchdog_threshold(self):
        cfg = config()
        cfg["min_claimable_tasks"] = 0
        errors, _ = schema.validate_config(cfg)
        self.assertTrue(any("min_claimable_tasks" in error for error in errors))

    def test_schema_rejects_hook_command_without_argv(self):
        cfg = config({"type": "hook_command", "params": {"command": "unsafe shell"}})
        errors, _ = schema.validate_config(cfg)
        self.assertTrue(any("hook_command" in error and "argv" in error for error in errors))

    def test_github_error_is_not_reported_as_healthy(self):
        with self.assertRaises(RuntimeError):
            watch.scan_pool(config(), "exec-local", gh_runner=FakeGh(error="not logged in"))

    def test_non_hook_wakeup_is_explicitly_unsupported(self):
        planner = config()["seats"][0]
        ok, detail = watch.dispatch_wake(planner, {"event_type": "TASK_POOL_LOW"})
        self.assertFalse(ok)
        self.assertIn("UNSUPPORTED_WAKEUP_ADAPTER", detail)

    def test_unverified_planner_never_receives_wakeup(self):
        planner = config()["seats"][0]
        planner["status"] = "unverified"
        ok, detail = watch.dispatch_wake(planner, {"event_type": "TASK_POOL_LOW"})
        self.assertFalse(ok)
        self.assertIn("未验证为 ACTIVE", detail)

    def test_hook_command_uses_argv_not_shell(self):
        planner = config({"type": "hook_command", "params": {
            "argv": ["python3", "/tmp/wake.py", "{event_json}"]}})
        event = {"event_type": "TASK_POOL_LOW", "repo": "OWNER/NAME"}
        with patch.object(watch.subprocess, "run",
                          return_value=SimpleNamespace(returncode=0, stdout="accepted", stderr="")) as run:
            ok, detail = watch.dispatch_wake(planner["seats"][0], event)
        self.assertTrue(ok)
        self.assertEqual(detail, "accepted")
        kwargs = run.call_args.kwargs
        self.assertNotIn("shell", kwargs)
        self.assertEqual(run.call_args.args[0][:2], ["python3", "/tmp/wake.py"])
        self.assertEqual(json.loads(run.call_args.args[0][2]), event)


    def test_hook_timeout_uses_configurable_default_and_override(self):
        planner = config({"type": "hook_command", "params": {
            "argv": ["python3", "wake.py", "{event_json}"]}})["seats"][0]
        event = {"event_type": "TASK_POOL_LOW", "event_id": "E-1"}
        with patch.object(watch.subprocess, "run",
                          return_value=SimpleNamespace(returncode=0, stdout="ok", stderr="")) as run:
            ok, _ = watch.dispatch_wake(planner, event)
        self.assertTrue(ok)
        self.assertEqual(run.call_args.kwargs["timeout"], 330)
        planner["_hook_timeout_seconds"] = 420
        with patch.object(watch.subprocess, "run",
                          return_value=SimpleNamespace(returncode=0, stdout="ok", stderr="")) as run:
            ok, _ = watch.dispatch_wake(planner, event)
        self.assertTrue(ok)
        self.assertEqual(run.call_args.kwargs["timeout"], 420)

    def test_schema_rejects_invalid_planner_wake_timeout(self):
        for value in (0, -1, 901, True, "330"):
            cfg = config({"type": "hook_command", "params": {"argv": ["wake", "{event_json}"]}})
            cfg["planner_wake_timeout_sec"] = value
            errors, _ = schema.validate_config(cfg)
            self.assertTrue(any("planner_wake_timeout_sec" in error for error in errors),
                            f"value unexpectedly accepted: {value!r}")

    def test_nonzero_wake_does_not_set_last_wake_and_retries_same_event_id(self):
        fake = FakeGh([claimable_issue(1)])
        seen = []
        def failed_then_success(planner, event):
            seen.append(event["event_id"])
            return (len(seen) > 1), "simulated failure" if len(seen) == 1 else "confirmed"
        self.assertEqual(watch.run_once(
            self.config_path, now=1000, gh_runner=fake, wake_runner=failed_then_success), 3)
        state_path = Path(self.temp.name) / "task_pool_watchdog_state.json"
        after_failure = json.loads(state_path.read_text(encoding="utf-8"))
        self.assertNotIn("last_wake", after_failure)
        self.assertIn("pending_event", after_failure)
        self.assertEqual(watch.run_once(
            self.config_path, now=1001, gh_runner=fake, wake_runner=failed_then_success), 10)
        after_success = json.loads(state_path.read_text(encoding="utf-8"))
        self.assertIn("last_wake", after_success)
        self.assertNotIn("pending_event", after_success)
        self.assertEqual(len(seen), 2)
        self.assertEqual(seen[0], seen[1])

    def test_schema_invalid_config_fails_before_scan(self):
        cfg = config()
        cfg["unexpected_key"] = True
        self.config_path.write_text(json.dumps(cfg), encoding="utf-8")
        with self.assertRaises(ValueError):
            watch.load_config(self.config_path)

    def test_corrupt_state_fails_closed(self):
        state_path = Path(self.temp.name) / "task_pool_watchdog_state.json"
        state_path.write_text("{", encoding="utf-8")
        with self.assertRaises(ValueError):
            watch.load_state(state_path)


    def test_gh_reads_protected_token_file_and_injects_only_into_child_env(self):
        home = Path(self.temp.name)
        bin_dir = home / "bin"
        bin_dir.mkdir()
        gh_bin = bin_dir / "gh"
        gh_bin.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        gh_bin.chmod(0o755)
        token_file = home / "gh-token"
        token_file.write_text("fine_grained_test_token\n", encoding="utf-8")
        token_file.chmod(0o600)

        with patch.dict(os.environ, {
            "HOME": str(home), "PATH": "", "GH_CLI_PATH": "",
            "GH_TOKEN": "", "GH_TOKEN_FILE": str(token_file),
        }, clear=True):
            with patch.object(
                watch.subprocess, "run",
                return_value=SimpleNamespace(returncode=0, stdout="ok", stderr=""),
            ) as run:
                stdout, error = watch.gh(["api", "user"], "OWNER/NAME")

        self.assertEqual(stdout, "ok")
        self.assertIsNone(error)
        self.assertEqual(run.call_args.kwargs["env"]["GH_TOKEN"], "fine_grained_test_token")
        self.assertNotIn("fine_grained_test_token", run.call_args.args[0])

    def test_gh_rejects_token_file_with_group_or_other_permissions(self):
        home = Path(self.temp.name)
        token_file = home / "gh-token"
        token_file.write_text("do_not_use", encoding="utf-8")
        token_file.chmod(0o644)

        with patch.dict(os.environ, {
            "HOME": str(home), "PATH": "", "GH_CLI_PATH": "",
            "GH_TOKEN": "", "GH_TOKEN_FILE": str(token_file),
        }, clear=True):
            with patch.object(watch.subprocess, "run") as run:
                stdout, error = watch.gh(["api", "user"], "OWNER/NAME")

        self.assertIsNone(stdout)
        self.assertIn("permissions are too broad", error)
        run.assert_not_called()

    def test_gh_token_file_missing_fails_closed_without_falling_back_to_keyring(self):
        home = Path(self.temp.name)
        missing = home / "missing-token"
        with patch.dict(os.environ, {
            "HOME": str(home), "PATH": "", "GH_CLI_PATH": "",
            "GH_TOKEN": "", "GH_TOKEN_FILE": str(missing),
        }, clear=True):
            with patch.object(watch.subprocess, "run") as run:
                stdout, error = watch.gh(["api", "user"], "OWNER/NAME")

        self.assertIsNone(stdout)
        self.assertIn("GH_TOKEN_FILE must point to a regular non-symlink file", error)
        run.assert_not_called()

    # ---- NUC-REMOVE-QODER-PLAN-FILTER-001 regression tests ----
    # Discovery is pinned to the "task-pool" label; the label is discovery-only,
    # NOT authorization. Authorization still comes from the fail-closed
    # issue_is_claimable() checks (TASK_POOL_STATUS / PRIMARY_EXECUTOR /
    # DEPENDENCIES / BLOCKERS / Scope / Acceptance / Evidence).
    #
    # A label-aware FakeGh inspects which --label was requested and only
    # returns the issues that carry it, so a test that a task-pool issue is
    # discovered without qoder-plan is meaningful (the old qoder-plan code
    # path would have returned the wrong set).

    class LabelAwareFakeGh:
        """Return only the issues whose labels include the requested --label."""
        def __init__(self, issues_by_label):
            # issues_by_label: dict label -> list[issue]
            self.issues_by_label = issues_by_label
            self.requested_labels = []

        def __call__(self, args, repo, timeout=60):
            # args = ["issue", "list", "--state", "open", "--label", "<label>", ...]
            label = args[args.index("--label") + 1] if "--label" in args else None
            self.requested_labels.append(label)
            issues = self.issues_by_label.get(label, [])
            return json.dumps(issues), None

    def _task_pool_issue(self, **over):
        """A minimal issue carrying the task-pool label and a valid claimable body."""
        body = textwrap.dedent("""
            TASK_POOL_STATUS: CLAIMABLE
            PRIMARY_EXECUTOR: exec-local
            DEPENDENCIES: NONE
            BLOCKERS: NONE

            ## Scope
            Scoped work.

            ## Acceptance criteria
            - [ ] works.

            ## Evidence
            - exit 0.
        """)
        issue = {
            "number": 900,
            "title": "task-pool card",
            "body": body,
            "assignees": [],
            "labels": [{"name": "task-pool"}],
            "url": "https://github.com/OWNER/NAME/issues/900",
            "state": "OPEN",
        }
        issue.update(over)
        return issue

    def _qoder_plan_issue(self, **over):
        """An issue that carries ONLY qoder-plan (legacy label) plus a valid body."""
        issue = self._task_pool_issue(**over)
        issue["number"] = 901
        issue["labels"] = [{"name": "qoder-plan"}]
        issue["url"] = "https://github.com/OWNER/NAME/issues/901"
        return issue

    def test_taskpool_issue_discovered_without_qoder_plan(self):
        """(a) open task-pool + valid authorized DSH event is discovered without qoder-plan."""
        issue = self._task_pool_issue()
        fake = self.LabelAwareFakeGh({"task-pool": [issue]})
        cfg = json.loads(self.config_path.read_text(encoding="utf-8"))
        claimable, rejected, scanned = watch.scan_pool(cfg, "exec-local", gh_runner=fake)
        # Only the task-pool label is requested; qoder-plan is never a discovery label.
        self.assertEqual(fake.requested_labels, ["task-pool"])
        self.assertEqual([i["number"] for i in claimable], [900])
        self.assertEqual(rejected, [])
        self.assertEqual(scanned, 1)

    def test_missing_taskpool_label_not_discovered(self):
        """(b) an issue without the task-pool label is not discovered as a task."""
        # An issue that has only qoder-plan is NOT returned when we scan task-pool.
        issue = self._qoder_plan_issue()
        fake = self.LabelAwareFakeGh({"task-pool": []})  # task-pool pool is empty
        cfg = json.loads(self.config_path.read_text(encoding="utf-8"))
        claimable, rejected, scanned = watch.scan_pool(cfg, "exec-local", gh_runner=fake)
        # We requested the task-pool label; nothing came back -> nothing claimable.
        self.assertEqual(fake.requested_labels, ["task-pool"])
        self.assertEqual(claimable, [])
        self.assertEqual(scanned, 0)
        # And the qoder-plan-labelled issue is not in the discovered set at all.
        self.assertNotIn(issue["number"], [i["number"] for i in claimable])

    def test_qoder_plan_alone_does_not_authorize_discovery(self):
        """(c) qoder-plan alone does not authorize discovery (it is not the discovery label)."""
        issue = self._qoder_plan_issue()
        fake = self.LabelAwareFakeGh({"task-pool": []})  # task-pool has no issues
        cfg = json.loads(self.config_path.read_text(encoding="utf-8"))
        claimable, _rejected, _scanned = watch.scan_pool(cfg, "exec-local", gh_runner=fake)
        # Even though a qoder-plan issue exists, it is never returned because
        # discovery is pinned to task-pool; qoder-plan carries no discovery authority.
        self.assertEqual(claimable, [])
        self.assertNotIn("qoder-plan", fake.requested_labels)

    def test_unauthorized_and_malformed_taskpool_issues_rejected(self):
        """(d) unauthorized / malformed / wrong-recipient / closed tasks are not executable,
        even when they carry the task-pool label (fail-closed authorization)."""
        good = self._task_pool_issue(number=910)
        # wrong recipient (PRIMARY_EXECUTOR mismatch)
        wrong_exec = self._task_pool_issue(number=911)
        wrong_exec["body"] = wrong_exec["body"].replace("PRIMARY_EXECUTOR: exec-local",
                                                        "PRIMARY_EXECUTOR: someone-else")
        # not explicitly claimable (TASK_POOL_STATUS missing / not CLAIMABLE)
        not_claimable = self._task_pool_issue(number=912)
        not_claimable["body"] = not_claimable["body"].replace("TASK_POOL_STATUS: CLAIMABLE",
                                                              "TASK_POOL_STATUS: IN_PROGRESS")
        # closed state
        closed = self._task_pool_issue(number=913, state="CLOSED")
        # missing a required section (Evidence)
        no_evidence = self._task_pool_issue(number=914)
        no_evidence["body"] = no_evidence["body"].replace("## Evidence\n- exit 0.", "")
        fake = self.LabelAwareFakeGh({
            "task-pool": [good, wrong_exec, not_claimable, closed, no_evidence],
        })
        cfg = json.loads(self.config_path.read_text(encoding="utf-8"))
        claimable, rejected, scanned = watch.scan_pool(cfg, "exec-local", gh_runner=fake)
        # Only the fully-valid authorized card is claimable.
        self.assertEqual([i["number"] for i in claimable], [910])
        # Every invalid variant was rejected for a specific fail-closed reason.
        rejected_by_number = {r["number"]: r["reasons"] for r in rejected}
        self.assertIn("primary_executor_mismatch", rejected_by_number[911])
        self.assertIn("status_not_explicitly_claimable", rejected_by_number[912])
        self.assertIn("issue_not_open", rejected_by_number[913])
        self.assertIn("evidence_section_missing", rejected_by_number[914])
        self.assertEqual(scanned, 5)

    # ---- Issue #77: role normalization tests ----

    def test_normalize_role_maps_known_aliases(self):
        """Config slug and protocol uppercase must resolve to the same canonical."""
        self.assertEqual(watch.normalize_role("dsh-executor"), "DSH_EXECUTOR")
        self.assertEqual(watch.normalize_role("DSH_EXECUTOR"), "DSH_EXECUTOR")
        self.assertEqual(watch.normalize_role("chatgpt-planner"), "CHATGPT_PLANNER")
        self.assertEqual(watch.normalize_role("CHATGPT_PLANNER"), "CHATGPT_PLANNER")

    def test_normalize_role_unknown_passes_through_fail_closed(self):
        """Unknown roles must NOT be silently coerced to a known seat."""
        self.assertEqual(watch.normalize_role("bogus-role"), "bogus-role")
        self.assertEqual(watch.normalize_role(""), "")
        self.assertEqual(watch.normalize_role(None), "")

    def test_normalize_role_strips_whitespace(self):
        self.assertEqual(watch.normalize_role("  dsh-executor  "), "DSH_EXECUTOR")
        self.assertEqual(watch.normalize_role("  DSH_EXECUTOR\n"), "DSH_EXECUTOR")

    def test_legacy_path_claimable_when_config_slug_matches_card_uppercase(self):
        """Config has 'dsh-executor', card has 'DSH_EXECUTOR' → must be claimable."""
        body = """TASK_POOL_STATUS: CLAIMABLE
PRIMARY_EXECUTOR: DSH_EXECUTOR
DEPENDENCIES: NONE
BLOCKERS: NONE

## Scope
Scoped work.

## Acceptance criteria
- [ ] works.

## Evidence
- exit 0.
"""
        issue = {
            "number": 770,
            "title": "Task 770",
            "body": body,
            "assignees": [],
            "labels": [{"name": "task-pool"}],
            "url": "https://github.com/OWNER/NAME/issues/770",
            "state": "OPEN",
        }
        ok, reasons = watch.issue_is_claimable(issue, "dsh-executor")
        self.assertTrue(ok, f"expected claimable but got reasons={reasons}")
        self.assertEqual(reasons, [])

    def test_legacy_path_rejects_truly_different_executor(self):
        """Config has 'dsh-executor', card has 'QODER_EXECUTOR' → must NOT match."""
        body = """TASK_POOL_STATUS: CLAIMABLE
PRIMARY_EXECUTOR: QODER_EXECUTOR
DEPENDENCIES: NONE
BLOCKERS: NONE

## Scope
Scoped work.

## Acceptance criteria
- [ ] works.

## Evidence
- exit 0.
"""
        issue = {
            "number": 771,
            "title": "Task 771",
            "body": body,
            "assignees": [],
            "labels": [{"name": "task-pool"}],
            "url": "https://github.com/OWNER/NAME/issues/771",
            "state": "OPEN",
        }
        ok, reasons = watch.issue_is_claimable(issue, "dsh-executor")
        self.assertFalse(ok)
        self.assertIn("primary_executor_mismatch", reasons)

    def test_v1_event_block_claimable_when_config_slug_matches_card_uppercase(self):
        """Contract v1 event block: config 'dsh-executor', card 'DSH_EXECUTOR' → claimable."""
        body = textwrap.dedent("""\
            Some preamble.

            [NOVELUNI_GITHUB_EVENT]
            EVENT_ID: evt-770-abc
            TASK_ID: TASK-770
            RECIPIENT_ROLE: DSH_EXECUTOR
            STATUS: AUTHORIZED
            [/NOVELUNI_GITHUB_EVENT]
        """)
        issue = {
            "number": 772,
            "title": "Task 772",
            "body": body,
            "assignees": [],
            "labels": [{"name": "task-pool"}],
            "url": "https://github.com/OWNER/NAME/issues/772",
            "state": "OPEN",
        }
        ok, reasons = watch.issue_is_claimable(issue, "dsh-executor")
        self.assertTrue(ok, f"expected claimable but got reasons={reasons}")

    def test_v1_event_block_rejects_unknown_recipient_role(self):
        """Unknown RECIPIENT_ROLE must fail closed, not silently match."""
        body = textwrap.dedent("""\
            [NOVELUNI_GITHUB_EVENT]
            EVENT_ID: evt-771-abc
            TASK_ID: TASK-771
            RECIPIENT_ROLE: UNKNOWN_ROLE
            STATUS: AUTHORIZED
            [/NOVELUNI_GITHUB_EVENT]
        """)
        issue = {
            "number": 773,
            "title": "Task 773",
            "body": body,
            "assignees": [],
            "labels": [{"name": "task-pool"}],
            "url": "https://github.com/OWNER/NAME/issues/773",
            "state": "OPEN",
        }
        ok, reasons = watch.issue_is_claimable(issue, "dsh-executor")
        self.assertFalse(ok)
        self.assertIn("v1_recipient_mismatch", reasons)


if __name__ == "__main__":
    unittest.main(verbosity=2)
