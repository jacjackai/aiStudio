#!/usr/bin/env python3
"""Tests for collab_schema (config v3 validation + v2 compatibility) and
collab_init example/check paths (NUC-COLLAB-SKILL-001, issue #7).

Run: python3 test_collab_config.py   (stdlib unittest, no network)
"""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL_ROOT = HERE.parent


def load(name):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


schema = load("collab_schema")

EXAMPLES = sorted((SKILL_ROOT / "references" / "examples").glob("collab_*seat.json"))

VALID_V2 = {
    "version": 2,
    "repo": "OWNER/NAME",
    "repo_path": "/tmp/x",
    "planner_kind": "web",
    "planner_seat": "chatgpt",
    "planner_url": "https://chatgpt.com/c/abc",
    "builder_kind": "self",
}


def seat(sid, roles, **over):
    base = {
        "id": sid, "roles": roles, "kind": "cli_agent",
        "address": {"type": "github_inbox", "value": "issues:plan_label"},
        "wakeup": {"type": "github_comment"},
        "status": "unverified",
    }
    base.update(over)
    return base


class V2Compat(unittest.TestCase):
    def test_valid_v2_passes(self):
        errors, warnings = schema.validate_config(dict(VALID_V2))
        self.assertEqual(errors, [])

    def test_v2_partial_seat_declaration_warns(self):
        cfg = {k: v for k, v in VALID_V2.items() if k != "builder_kind"}
        errors, warnings = schema.validate_config(cfg)
        self.assertEqual(errors, [])
        self.assertTrue(any("PARTIAL-SEAT" in w for w in warnings))

    def test_v2_seatless_rejected(self):
        cfg = {k: v for k, v in VALID_V2.items()
               if k not in ("planner_kind", "builder_kind", "planner_seat")}
        errors, _ = schema.validate_config(cfg)
        self.assertTrue(any("缺座位声明" in e for e in errors))

    def test_v2_unknown_keys_warn_not_error(self):
        cfg = dict(VALID_V2, some_future_key=1)
        errors, warnings = schema.validate_config(cfg)
        self.assertEqual(errors, [])
        self.assertTrue(any("UNKNOWN-KEY" in w for w in warnings))

    def test_v2_seats_key_ignored_with_warning(self):
        errors, warnings = schema.validate_config(dict(VALID_V2, seats=[seat("s", ["executor"])]))
        self.assertEqual(errors, [])
        self.assertTrue(any("MIXED" in w for w in warnings))

    def test_v2_non_url_planner_url_rejected(self):
        errors, _ = schema.validate_config(dict(VALID_V2, planner_url="4e2655ce-3e81-4da7-beae-42cd2ff7e79e"))
        self.assertTrue(any("planner_url 必须是 URL" in e for e in errors))


class V3Examples(unittest.TestCase):
    def test_examples_exist_for_3_to_6(self):
        names = {p.name for p in EXAMPLES}
        for n in (3, 4, 5, 6):
            self.assertIn(f"collab_{n}seat.json", names)

    def test_all_examples_validate_clean(self):
        for path in EXAMPLES:
            cfg = json.loads(path.read_text(encoding="utf-8"))
            errors, warnings = schema.validate_config(cfg)
            self.assertEqual(errors, [], f"{path.name}: {errors}")
            hard = [w for w in warnings if "MULTI-PLANNER" in w or "ACTIVE-NO-EVIDENCE" in w]
            self.assertEqual(hard, [], f"{path.name}: {warnings}")

    def test_examples_have_disjoint_required_roles(self):
        for path in EXAMPLES:
            cfg = json.loads(path.read_text(encoding="utf-8"))
            roles = {r for s in cfg["seats"] for r in s["roles"]}
            self.assertIn("planner", roles, path.name)
            self.assertIn("executor", roles, path.name)

    def test_example_comment_keys_ignored(self):
        cfg = json.loads(EXAMPLES[0].read_text(encoding="utf-8"))
        self.assertTrue(any(k.startswith("_") for k in cfg))
        errors, _ = schema.validate_config(cfg)
        self.assertEqual(errors, [])


class V3Validation(unittest.TestCase):
    def base(self, **over):
        cfg = {
            "version": 3,
            "repo": "OWNER/NAME",
            "repo_path": "/tmp/x",
            "seats": [
                seat("planner-1", ["planner"], kind="web_model",
                     address={"type": "url", "value": "https://x.example/c/abc"},
                     wakeup={"type": "web_recruit"}),
                seat("exec-1", ["executor"]),
            ],
            "primary_executor": "exec-1",
        }
        cfg.update(over)
        return cfg

    def test_valid_v3_passes(self):
        errors, _ = schema.validate_config(self.base())
        self.assertEqual(errors, [])

    def test_unknown_top_key_rejected(self):
        errors, _ = schema.validate_config(self.base(seets=[]))
        self.assertTrue(any("UNKNOWN-KEY" in e for e in errors))

    def test_missing_seats_rejected(self):
        errors, _ = schema.validate_config(self.base(seats=[]))
        self.assertTrue(any("非空数组" in e for e in errors))

    def test_zero_planner_rejected(self):
        cfg = self.base()
        cfg["seats"] = [seat("exec-1", ["executor"])]
        errors, _ = schema.validate_config(cfg)
        self.assertTrue(any("缺规划席" in e for e in errors))

    def test_zero_executor_rejected(self):
        cfg = self.base()
        cfg["seats"] = [seat("planner-1", ["planner"], kind="web_model",
                             address={"type": "url", "value": "https://x/c"},
                             wakeup={"type": "web_recruit"})]
        errors, _ = schema.validate_config(cfg)
        self.assertTrue(any("缺执行席" in e for e in errors))

    def test_duplicate_seat_ids_rejected(self):
        cfg = self.base()
        cfg["seats"] = [seat("dup", ["executor"]), seat("dup", ["executor"])]
        errors, _ = schema.validate_config(self.base(seats=cfg["seats"]))
        self.assertTrue(any("重复" in e for e in errors))

    def test_bare_uuid_address_rejected(self):
        errors, _ = schema.validate_config(self.base(seats=[
            seat("exec-1", ["executor"],
                 address={"type": "github_inbox",
                          "value": "4e2655ce-3e81-4da7-beae-42cd2ff7e79e"}),
        ]))
        self.assertTrue(any("UUID-AS-ADDRESS" in e for e in errors))

    def test_url_address_must_look_like_url(self):
        errors, _ = schema.validate_config(self.base(seats=[
            seat("planner-1", ["planner"], kind="web_model",
                 address={"type": "url", "value": "not-a-url"},
                 wakeup={"type": "web_recruit"}),
            seat("exec-1", ["executor"]),
        ]))
        self.assertTrue(any("address.type=url" in e for e in errors))

    def test_planner_without_wakeup_rejected(self):
        planner = seat("planner-1", ["planner"], kind="web_model",
                       address={"type": "url", "value": "https://x/c"})
        del planner["wakeup"]
        errors, _ = schema.validate_config(self.base(seats=[planner,
                                                            seat("exec-1", ["executor"])]))
        self.assertTrue(any("需要 wakeup" in e for e in errors))

    def test_executor_wakeup_none_rejected(self):
        errors, _ = schema.validate_config(self.base(seats=[
            seat("planner-1", ["planner"], kind="web_model",
                 address={"type": "url", "value": "https://x/c"},
                 wakeup={"type": "web_recruit"}),
            seat("exec-1", ["executor"], wakeup={"type": "none"}),
        ]))
        self.assertTrue(any("wakeup=none" in e for e in errors))

    def test_observer_wakeup_none_ok(self):
        errors, _ = schema.validate_config(self.base(seats=[
            seat("planner-1", ["planner"], kind="web_model",
                 address={"type": "url", "value": "https://x/c"},
                 wakeup={"type": "web_recruit"}),
            seat("exec-1", ["executor"]),
            seat("obs-1", ["observer"], kind="other", wakeup={"type": "none"}),
        ]))
        self.assertEqual(errors, [])

    def test_bad_status_rejected(self):
        errors, _ = schema.validate_config(self.base(seats=[
            seat("planner-1", ["planner"], kind="web_model",
                 address={"type": "url", "value": "https://x/c"},
                 wakeup={"type": "web_recruit"}, status="online"),
            seat("exec-1", ["executor"]),
        ]))
        self.assertTrue(any("非法 status" in e for e in errors))

    def test_bad_generation_rejected(self):
        errors, _ = schema.validate_config(self.base(seats=[
            seat("planner-1", ["planner"], kind="web_model",
                 address={"type": "url", "value": "https://x/c"},
                 wakeup={"type": "web_recruit"}, generation=0),
            seat("exec-1", ["executor"]),
        ]))
        self.assertTrue(any("generation" in e for e in errors))

    def test_active_without_evidence_warns(self):
        errors, warnings = schema.validate_config(self.base(seats=[
            seat("planner-1", ["planner"], kind="web_model",
                 address={"type": "url", "value": "https://x/c"},
                 wakeup={"type": "web_recruit"}, status="active"),
            seat("exec-1", ["executor"], status="active", session_id="x"),
        ]))
        self.assertEqual(errors, [])
        self.assertTrue(any("ACTIVE-NO-EVIDENCE" in w for w in warnings))

    def test_primary_executor_must_be_executor(self):
        errors, _ = schema.validate_config(self.base(primary_executor="planner-1"))
        self.assertTrue(any("PRIMARY" in e for e in errors))

    def test_multi_planner_warns(self):
        _, warnings = schema.validate_config(self.base(seats=[
            seat("planner-1", ["planner"], kind="web_model",
                 address={"type": "url", "value": "https://x/c"},
                 wakeup={"type": "web_recruit"}),
            seat("planner-2", ["planner"], kind="web_model",
                 address={"type": "url", "value": "https://y/c"},
                 wakeup={"type": "web_recruit"}),
            seat("exec-1", ["executor"]),
        ]))
        self.assertTrue(any("MULTI-PLANNER" in w for w in warnings))

    def test_registry_bad_issue_rejected(self):
        errors, _ = schema.validate_config(self.base(registry={"issue": "three"}))
        self.assertTrue(any("registry.issue" in e for e in errors))

    def test_seat_unknown_key_rejected(self):
        errors, _ = schema.validate_config(self.base(seats=[
            seat("planner-1", ["planner"], kind="web_model",
                 address={"type": "url", "value": "https://x/c"},
                 wakeup={"type": "web_recruit"}, wakep_typo=1),
            seat("exec-1", ["executor"]),
        ]))
        self.assertTrue(any("UNKNOWN-KEY" in e for e in errors))


class EnvironmentChecks(unittest.TestCase):
    def test_missing_repo_path_flagged(self):
        errors, _ = schema.check_environment({"repo_path": "/nonexistent-xyz-97531"})
        self.assertTrue(any("不存在" in e for e in errors))

    def test_non_git_repo_path_flagged(self):
        with tempfile.TemporaryDirectory() as td:
            errors, _ = schema.check_environment({"repo_path": td})
            self.assertTrue(any("不是 git 仓库" in e for e in errors))


if __name__ == "__main__":
    unittest.main(verbosity=2)
