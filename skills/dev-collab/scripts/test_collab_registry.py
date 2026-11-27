#!/usr/bin/env python3
"""Tests for collab_registry state machine + registry table parser
(Session Registry semantics per D1/D3, NUC-COLLAB-SKILL-001 issue #7,
generation-bound ACK evidence per NUC-COLLAB-SKILL-002 issue #8).

Run: python3 test_collab_registry.py   (stdlib unittest, no network)
"""
import importlib.util
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent

spec = importlib.util.spec_from_file_location("collab_registry", HERE / "collab_registry.py")
reg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reg)


GEN1 = {"role": "QODER_EXECUTOR", "session_id": "sess-gen1", "generation": "1",
        "status": "SUPERSEDED"}
GEN1_STALE = {"role": "QODER_EXECUTOR", "session_id": "sess-gen1-stale", "generation": "1",
              "status": "CANDIDATE"}
GEN2 = {"role": "QODER_EXECUTOR", "session_id": "sess-gen2", "generation": "2",
        "status": "CANDIDATE"}
ROWS = [GEN1, GEN2,
        {"role": "CHATGPT_PLANNER", "session_id": "plan-uuid", "generation": "1",
         "status": "ACTIVE"}]


def mk_ev(generation=2, session_id="sess-gen2", event_id="EVT-7",
          ack_event_id="EVT-7", comment_id="6210000000",
          url="https://github.com/jacjackai/novelUni/issues/3#issuecomment-6210000000",
          role="QODER_EXECUTOR"):
    ev = {"event_id": event_id, "ack_event_id": ack_event_id,
          "readback_comment_id": comment_id, "readback_url": url,
          "role": role, "session_id": session_id, "generation": generation}
    return {k: v for k, v in ev.items() if v is not None}


def ack(status="candidate", row=GEN2, rows=ROWS, ev=None, **kw):
    return reg.transition(status, "challenge_acked",
                          evidence=mk_ev(**kw) if ev is None else ev, row=row, rows=rows)


def reg_evt(status="candidate", row=None, rows=None):
    return reg.transition(status, "register", row=row, rows=rows)


def mk_recovery_ev(generation=2, session_id="sess-gen2", role="QODER_EXECUTOR",
                   event_id="RECOVERY-1", delivery_status="DELIVERED",
                   delivery_evidence_url="https://github.com/jacjackai/novelUni/issues/3#issuecomment-6210000000"):
    return {"event_id": event_id, "delivery_status": delivery_status,
            "delivery_evidence_url": delivery_evidence_url, "role": role,
            "session_id": session_id, "generation": generation}


class StateMachine(unittest.TestCase):
    def test_register_new_row_is_candidate(self):
        self.assertEqual(reg.transition("unverified", "register"), "candidate")

    def test_active_requires_evidence(self):
        with self.assertRaises(reg.RegistryError):
            reg.transition("candidate", "challenge_acked", row=GEN2, rows=ROWS)

    def test_boolean_evidence_is_not_accepted(self):
        """SKILL-002: no weak compatibility path may let a bare bool promote."""
        for bare in (True, False, "yes", 1, 0, [], ()):
            with self.assertRaises(reg.RegistryError, msg=repr(bare)):
                reg.transition("candidate", "challenge_acked", evidence=bare,
                               row=GEN2, rows=ROWS)

    def test_active_with_evidence(self):
        self.assertEqual(ack(), "active")

    def test_planner_recovery_direct_delivery_can_promote_candidate(self):
        planner = {"role": "CHATGPT_PLANNER", "session_id": "plan-gen2",
                   "generation": "2", "status": "CANDIDATE"}
        rows = [
            {"role": "CHATGPT_PLANNER", "session_id": "plan-gen1",
             "generation": "1", "status": "SUPERSEDED"},
            planner,
        ]
        ev = mk_recovery_ev(generation=2, session_id="plan-gen2", role="CHATGPT_PLANNER")
        self.assertEqual(reg.transition("candidate", "recovery_delivered",
                                        evidence=ev, row=planner, rows=rows), "active")

    def test_recovery_delivery_rejects_bare_boolean_or_unconfirmed_status(self):
        planner = {"role": "CHATGPT_PLANNER", "session_id": "plan-gen2",
                   "generation": "2", "status": "CANDIDATE"}
        rows = [{"role": "CHATGPT_PLANNER", "session_id": "plan-gen1",
                 "generation": "1", "status": "SUPERSEDED"}, planner]
        for evidence in (True, False, {**mk_recovery_ev(), "delivery_status": "SENT_UNCONFIRMED"}):
            with self.assertRaises(reg.RegistryError):
                reg.transition("candidate", "recovery_delivered", evidence=evidence,
                               row=planner, rows=rows)

    def test_recovery_delivery_rejects_non_planner_role(self):
        ev = mk_recovery_ev(role="QODER_EXECUTOR")
        with self.assertRaises(reg.RegistryError):
            reg.transition("candidate", "recovery_delivered", evidence=ev,
                           row=GEN2, rows=ROWS)

    def test_recovery_delivery_rejects_stale_generation(self):
        old = {"role": "CHATGPT_PLANNER", "session_id": "plan-gen1",
               "generation": "1", "status": "CANDIDATE"}
        rows = [old, {"role": "CHATGPT_PLANNER", "session_id": "plan-gen2",
                      "generation": "2", "status": "CANDIDATE"}]
        ev = mk_recovery_ev(generation=1, session_id="plan-gen1", role="CHATGPT_PLANNER")
        with self.assertRaises(reg.RegistryError):
            reg.transition("candidate", "recovery_delivered", evidence=ev, row=old, rows=rows)

    def test_challenge_failed_downgrades_to_unverified(self):
        self.assertEqual(reg.transition("active", "challenge_failed"), "unverified")
        self.assertEqual(reg.transition("candidate", "challenge_failed"), "unverified")

    def test_supersede(self):
        self.assertEqual(reg.transition("active", "supersede"), "superseded")

    def test_superseded_row_rejects_every_inplace_event(self):
        """Including `register`: an in-place status transition can never revive a row."""
        for event in ("challenge_acked", "challenge_failed", "supersede", "register"):
            with self.assertRaises(reg.RegistryError, msg=event):
                reg.transition("superseded", event, evidence=mk_ev(generation=1),
                               row=GEN1, rows=ROWS)

    def test_superseded_rejects_inplace_register_even_with_valid_evidence(self):
        with self.assertRaises(reg.RegistryError) as ctx:
            reg.transition("superseded", "register", evidence=mk_ev(generation=1),
                           row=GEN1, rows=ROWS)
        self.assertIn("register_replacement", str(ctx.exception))

    def test_illegal_status_rejected(self):
        with self.assertRaises(reg.RegistryError):
            reg.transition("online", "register")

    def test_illegal_event_rejected(self):
        with self.assertRaises(reg.RegistryError):
            reg.transition("candidate", "promote")


class EvidenceBinding(unittest.TestCase):
    """NUC-COLLAB-SKILL-002 required behavior 1/2/3/5: evidence must bind the intended
    role/session/generation, carry a concrete read-back record, and fail closed."""

    def test_wrong_event_id_rejected(self):
        with self.assertRaises(reg.RegistryError):
            ack(ack_event_id="EVT-8")

    def test_missing_event_fields_rejected(self):
        for key in ("event_id", "ack_event_id", "role", "session_id", "generation"):
            with self.assertRaises(reg.RegistryError, msg=key):
                ack(**{key: None})

    def test_no_readback_record_rejected(self):
        with self.assertRaises(reg.RegistryError):
            ack(comment_id=None, url=None)

    def test_malformed_readback_rejected(self):
        for bad in ({"comment_id": "abc"}, {"comment_id": "62100 000"},
                    {"url": "chatgpt.com/c/xyz"}):
            kw = {"comment_id": None, "url": None}
            kw.update(bad)
            with self.assertRaises(reg.RegistryError, msg=str(bad)):
                ack(**kw)

    def test_readback_url_conflicts_with_comment_id(self):
        with self.assertRaises(reg.RegistryError):
            ack(comment_id="6210000000",
                url="https://github.com/jacjackai/novelUni/issues/3#issuecomment-9999999999")

    def test_malformed_generation_rejected(self):
        for bad in ("abc", "—", 0, -1, True):
            with self.assertRaises(reg.RegistryError, msg=repr(bad)):
                ack(generation=bad)

    def test_evidence_must_match_target_row(self):
        with self.assertRaises(reg.RegistryError):
            ack(session_id="someone-elses-session")

    def test_row_missing_from_registry_rejected(self):
        ghost = {"role": "QODER_EXECUTOR", "session_id": "sess-gen9",
                 "generation": "9", "status": "CANDIDATE"}
        with self.assertRaises(reg.RegistryError):
            ack(row=ghost)

    def test_old_generation_ack_rejected_when_newer_row_exists(self):
        """D3/G-1: matching EVENT_ID + full read-back still must not promote a stale
        generation. Uses a CANDIDATE stale row so the rejection comes from the generation
        rule itself rather than from the SUPERSEDED defence."""
        stale_rows = [GEN1_STALE, GEN2, ROWS[2]]
        with self.assertRaises(reg.RegistryError) as ctx:
            ack(status="candidate", row=GEN1_STALE, rows=stale_rows,
                generation=1, session_id="sess-gen1-stale")
        self.assertIn("旧代次", str(ctx.exception))

    def test_ambiguous_same_generation_rows_rejected(self):
        dup_rows = [GEN1, GEN2,
                    {"role": "QODER_EXECUTOR", "session_id": "sess-gen2-twin",
                     "generation": "2", "status": "CANDIDATE"}]
        with self.assertRaises(reg.RegistryError):
            ack(rows=dup_rows)

    def test_empty_rows_fail_closed(self):
        for rows in (None, [], ""):
            with self.assertRaises(reg.RegistryError, msg=repr(rows)):
                ack(rows=rows)

    def test_validate_evidence_is_pure_no_network(self):
        """The helper validates supplied evidence; it must not reach the network."""
        real_gh, real_run = reg.gh, reg.subprocess.run
        try:
            def boom(*a, **k):
                raise AssertionError("transition/evidence validation must not do IO")
            reg.gh = boom
            reg.subprocess.run = boom
            self.assertEqual(ack(), "active")
            self.assertEqual(reg.validate_evidence(mk_ev())["generation"], 2)
        finally:
            reg.gh, reg.subprocess.run = real_gh, real_run


class StatusAuthority(unittest.TestCase):
    """SKILL-002 R2 blocking defect: the state that guards SUPERSEDED must come from the
    target row, not from a caller-supplied `status` argument."""

    def test_status_param_cannot_override_superseded_row(self):
        """判词要求的反例：status='candidate' + row.status='SUPERSEDED' + 当前最新代次 +
        其余完全有效的 evidence，必须拒绝。"""
        superseded_latest = {"role": "QODER_EXECUTOR", "session_id": "sess-gen2",
                             "generation": "2", "status": "SUPERSEDED"}
        rows = [GEN1, superseded_latest, ROWS[2]]
        with self.assertRaises(reg.RegistryError) as ctx:
            ack(status="candidate", row=superseded_latest, rows=rows)
        self.assertIn("SUPERSEDED", str(ctx.exception))

    def test_registry_record_superseded_rejects_even_if_row_says_candidate(self):
        """The row dict handed in may be forged; the registry record must veto too."""
        rows = [GEN1, {"role": "QODER_EXECUTOR", "session_id": "sess-gen2",
                       "generation": "2", "status": "SUPERSEDED"}, ROWS[2]]
        forged = dict(GEN2)  # CANDIDATE, contradicts the registry record
        with self.assertRaises(reg.RegistryError):
            ack(status="candidate", row=forged, rows=rows)

    def test_status_must_match_row_status(self):
        active_row = {"role": "QODER_EXECUTOR", "session_id": "sess-gen2",
                      "generation": "2", "status": "ACTIVE"}
        rows = [GEN1, active_row, ROWS[2]]
        with self.assertRaises(reg.RegistryError) as ctx:
            ack(status="candidate", row=active_row, rows=rows)
        self.assertIn("不一致", str(ctx.exception))

    def test_row_without_status_fails_closed(self):
        for bad in ("", None, "—"):
            row = {"role": "QODER_EXECUTOR", "session_id": "sess-gen2",
                   "generation": "2", "status": bad}
            with self.assertRaises(reg.RegistryError, msg=repr(bad)):
                ack(status="candidate", row=row)

    def test_illegal_row_status_rejected(self):
        row = {"role": "QODER_EXECUTOR", "session_id": "sess-gen2",
               "generation": "2", "status": "ONLINE"}
        with self.assertRaises(reg.RegistryError):
            ack(status="candidate", row=row)

    def test_registry_record_without_status_fails_closed(self):
        row = {"role": "QODER_EXECUTOR", "session_id": "sess-gen2",
               "generation": "2", "status": "CANDIDATE"}
        record = {"role": "QODER_EXECUTOR", "session_id": "sess-gen2",
                  "generation": "2", "status": ""}
        rows = [GEN1, record, ROWS[2]]
        with self.assertRaises(reg.RegistryError) as ctx:
            ack(status="candidate", row=row, rows=rows)
        self.assertIn("状态不明", str(ctx.exception))

    def test_legitimate_active_reconfirmation_still_works(self):
        """Positive control: status authority must not break the honest path."""
        active_row = {"role": "QODER_EXECUTOR", "session_id": "sess-gen2",
                      "generation": "2", "status": "ACTIVE"}
        rows = [GEN1, active_row, ROWS[2]]
        self.assertEqual(ack(status="active", row=active_row, rows=rows), "active")


class RegisterStatusAuthority(unittest.TestCase):
    """SKILL-002 R3 blocking defect F-R2-1: `register` must read row.status too.

    R2 bound the SUPERSEDED guard to the caller's `status` argument, so an honest
    `status="superseded"` was refused while a lying `status="candidate"` revived the
    same row. Same invariant, same authority chain: 参数 → 目标行 → 注册表记录。
    """

    def test_candidate_param_cannot_revive_superseded_row(self):
        """判词反例①：参数报 candidate 但 row.status=SUPERSEDED → 拒。"""
        superseded_latest = {"role": "QODER_EXECUTOR", "session_id": "sess-gen2",
                             "generation": "2", "status": "SUPERSEDED"}
        rows = [GEN1, superseded_latest, ROWS[2]]
        with self.assertRaises(reg.RegistryError) as ctx:
            reg_evt(status="candidate", row=superseded_latest, rows=rows)
        msg = str(ctx.exception)
        self.assertIn("SUPERSEDED", msg)
        self.assertIn("register_replacement", msg)

    def test_row_without_status_fails_closed(self):
        """判词反例②：row 缺状态 → 拒（状态不明的行不得登记）。"""
        for bad in ("", None, "—"):
            row = {"role": "QODER_EXECUTOR", "session_id": "sess-gen2",
                   "generation": "2", "status": bad}
            with self.assertRaises(reg.RegistryError, msg=repr(bad)):
                reg_evt(status="candidate", row=row)

    def test_status_conflicts_with_row_status(self):
        """判词反例③：参数与行状态冲突 → 拒（双向都不放行）。"""
        active_row = {"role": "QODER_EXECUTOR", "session_id": "sess-gen2",
                      "generation": "2", "status": "ACTIVE"}
        rows = [GEN1, active_row, ROWS[2]]
        with self.assertRaises(reg.RegistryError) as ctx:
            reg_evt(status="candidate", row=active_row, rows=rows)
        self.assertIn("不一致", str(ctx.exception))
        with self.assertRaises(reg.RegistryError) as ctx:
            reg_evt(status="unverified", row=GEN2, rows=ROWS)
        self.assertIn("不一致", str(ctx.exception))

    def test_forged_row_contradicts_registry_record(self):
        """交进来的 row dict 可被伪造：注册表同代次记录必须否决。"""
        rows = [GEN1, {"role": "QODER_EXECUTOR", "session_id": "sess-gen2",
                       "generation": "2", "status": "SUPERSEDED"}, ROWS[2]]
        with self.assertRaises(reg.RegistryError) as ctx:
            reg_evt(status="candidate", row=dict(GEN2), rows=rows)
        self.assertIn("SUPERSEDED", str(ctx.exception))

    def test_registry_record_without_status_fails_closed(self):
        row = {"role": "QODER_EXECUTOR", "session_id": "sess-gen2",
               "generation": "2", "status": "CANDIDATE"}
        record = {"role": "QODER_EXECUTOR", "session_id": "sess-gen2",
                  "generation": "2", "status": ""}
        rows = [GEN1, record, ROWS[2]]
        with self.assertRaises(reg.RegistryError) as ctx:
            reg_evt(status="candidate", row=row, rows=rows)
        self.assertIn("状态不明", str(ctx.exception))

    def test_ambiguous_same_generation_record_rejected(self):
        dup_a = {"role": "QODER_EXECUTOR", "session_id": "sess-gen2",
                 "generation": "2", "status": "CANDIDATE"}
        dup_b = {"role": "QODER_EXECUTOR", "session_id": "sess-other",
                 "generation": "2", "status": "ACTIVE"}
        with self.assertRaises(reg.RegistryError):
            reg_evt(status="candidate", row=dup_a, rows=[GEN1, dup_a, dup_b, ROWS[2]])

    def test_new_row_with_rows_present_must_be_in_registry(self):
        """角色已入表但代次缺失 → 不给「无记录可核」的空档，须走 register_replacement。"""
        fresh = {"role": "QODER_EXECUTOR", "session_id": "sess-gen3",
                 "generation": "3", "status": "CANDIDATE"}
        with self.assertRaises(reg.RegistryError) as ctx:
            reg_evt(status="candidate", row=fresh, rows=ROWS)
        self.assertIn("register_replacement", str(ctx.exception))

    def test_brand_new_role_with_rows_still_registers(self):
        """判词护栏①：全新角色带着注册表登记仍须可用（表内无该角色记录=首次登记）。"""
        fresh_role = {"role": "CLAUDE_EXECUTOR", "session_id": "cl-gen1",
                      "generation": "1", "status": "CANDIDATE"}
        self.assertEqual(reg_evt(status="candidate", row=fresh_role, rows=ROWS),
                         "candidate")

    def test_malformed_registry_row_fails_closed(self):
        """注册表里任何畸形行都不得被绕过：状态来源不可解析即拒。"""
        bad = {"role": "QODER_EXECUTOR", "session_id": "", "generation": "9",
               "status": "CANDIDATE"}
        with self.assertRaises(reg.RegistryError) as ctx:
            reg_evt(status="candidate", row=GEN2, rows=[bad])
        self.assertIn("session_id", str(ctx.exception))

    def test_initial_registration_without_row_still_works(self):
        """判词护栏①：新席位初始登记不得被打死。"""
        self.assertEqual(reg_evt(status="unverified"), "candidate")
        self.assertEqual(reg_evt(status="candidate"), "candidate")

    def test_active_cannot_be_minted_without_row(self):
        """无目标行即无状态来源，register 不得凭空铸 ACTIVE。"""
        with self.assertRaises(reg.RegistryError) as ctx:
            reg_evt(status="active")
        self.assertIn("challenge_acked", str(ctx.exception))

    def test_honest_active_row_registration_still_works(self):
        """判词护栏②／正例对照：行与注册表一致记 ACTIVE，参数如实 → 原样保持 active。"""
        active_row = {"role": "QODER_EXECUTOR", "session_id": "sess-gen2",
                      "generation": "2", "status": "ACTIVE"}
        rows = [GEN1, active_row, ROWS[2]]
        self.assertEqual(reg_evt(status="active", row=active_row, rows=rows), "active")
        self.assertEqual(reg_evt(status="candidate", row=GEN2, rows=ROWS), "candidate")

    def test_register_replacement_path_untouched(self):
        """判词护栏③：换代新行路径仍可用（register_replacement 不经本分支）。"""
        new_row = {"role": "QODER_EXECUTOR", "session_id": "sess-gen3",
                   "generation": "3", "status": "CANDIDATE"}
        self.assertEqual(reg.register_replacement(ROWS, new_row), "candidate")


class ReplacementRegistration(unittest.TestCase):
    """Generation N+1 must be a distinct new row, not a status-only revive of row N."""

    def test_replacement_row_higher_generation_is_candidate(self):
        self.assertEqual(
            reg.register_replacement(ROWS, {"role": "QODER_EXECUTOR",
                                            "session_id": "sess-gen3", "generation": 3}),
            "candidate")

    def test_old_superseded_row_untouched_by_replacement(self):
        reg.register_replacement(ROWS, {"role": "QODER_EXECUTOR",
                                        "session_id": "sess-gen3", "generation": 3})
        self.assertEqual(GEN1["status"], "SUPERSEDED")
        self.assertEqual(GEN1["generation"], "1")

    def test_replacement_generation_not_higher_rejected(self):
        for gen in (1, 2):
            with self.assertRaises(reg.RegistryError, msg=gen):
                reg.register_replacement(ROWS, {"role": "QODER_EXECUTOR",
                                                "session_id": f"sess-new-{gen}",
                                                "generation": gen})

    def test_replacement_reusing_session_id_rejected(self):
        with self.assertRaises(reg.RegistryError):
            reg.register_replacement(ROWS, {"role": "QODER_EXECUTOR",
                                            "session_id": "sess-gen2", "generation": 3})

    def test_first_row_for_unknown_role_allowed(self):
        self.assertEqual(
            reg.register_replacement(ROWS, {"role": "DSH_EXECUTOR",
                                            "session_id": "dsh-1", "generation": 1}),
            "candidate")

    def test_replacement_fails_closed_on_malformed_registry_row(self):
        """An absent role must not be inferred from a row the parser cannot read."""
        dirty = [{"role": "QODER_EXECUTOR", "session_id": "sess-gen2",
                  "generation": "—", "status": "CANDIDATE"}]
        with self.assertRaises(reg.RegistryError):
            reg.register_replacement(dirty, {"role": "DSH_EXECUTOR",
                                             "session_id": "dsh-1", "generation": 1})

    def test_replacement_requires_row_list(self):
        for bad in (None, "", {"role": "X"}):
            with self.assertRaises(reg.RegistryError, msg=repr(bad)):
                reg.register_replacement(bad, {"role": "DSH_EXECUTOR",
                                               "session_id": "dsh-1", "generation": 1})

    def test_replacement_rejects_incomplete_new_row(self):
        for miss in ("role", "session_id", "generation"):
            row = {"role": "DSH_EXECUTOR", "session_id": "dsh-1", "generation": 1}
            row[miss] = None
            with self.assertRaises(reg.RegistryError, msg=miss):
                reg.register_replacement([], row)


class AckContract(unittest.TestCase):
    def test_ack_must_match_event_id(self):
        self.assertTrue(reg.ack_matches("EVT-1", "EVT-1"))
        self.assertFalse(reg.ack_matches("EVT-1", "EVT-2"))
        self.assertFalse(reg.ack_matches("EVT-1", ""))
        self.assertFalse(reg.ack_matches("", "EVT-1"))

    def test_event_dedupe(self):
        seen = set()
        self.assertFalse(reg.seen_event("E1", seen))
        self.assertTrue(reg.seen_event("E1", seen))
        self.assertFalse(reg.seen_event("E2", seen))

    def test_latest_generation(self):
        self.assertEqual(reg.latest_generation(ROWS, "QODER_EXECUTOR"), 2)
        self.assertEqual(reg.latest_generation(ROWS, "CHATGPT_PLANNER"), 1)


SAMPLE_TABLE = """
## Session Registry (bootstrap required)

Do not guess. UNVERIFIED is acceptable until evidence exists.

| ROLE | SESSION_ID | SESSION_ADDRESS | GENERATION | STATUS | LAST_PROBE_EVENT_ID | EVIDENCE |
|---|---|---|---|---|---|---|
| CHATGPT_PLANNER | abc-uuid | https://chatgpt.com/c/xyz | 2 | ACTIVE | EVT-9 | url |
| DSH_EXECUTOR | UNKNOWN | GitHub issue comments inbox | 1 | UNVERIFIED | — | — |
| QODER_EXECUTOR | 4e2655ce-3e81-4da7-beae-42cd2ff7e79e | GitHub issue comments inbox | 1 | CANDIDATE | EVT-1 | comment |
| OLD_BUILDER | dead-uuid | UNKNOWN | 1 | SUPERSEDED | — | — |
"""


TWO_TABLES = SAMPLE_TABLE + """
## Jack owner-decision queue

| DECISION_ID | TASK_ID | QUESTION | CHATGPT RECOMMENDATION | OWNER STATUS | EVIDENCE |
|---|---|---|---|---|---|
| NONE | — | No pending decision | — | — | — |
"""


class TableParser(unittest.TestCase):
    def test_second_table_does_not_leak_rows(self):
        rows = reg.parse_registry_table(TWO_TABLES)
        self.assertEqual(len(rows), 4)
        self.assertFalse(any(r["role"] in ("DECISION_ID", "NONE") for r in rows))

    def test_parse_rows(self):
        rows = reg.parse_registry_table(SAMPLE_TABLE)
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0]["role"], "CHATGPT_PLANNER")
        self.assertEqual(rows[0]["status"], "ACTIVE")
        self.assertEqual(rows[0]["generation"], "2")

    def test_parse_ignores_non_table_text(self):
        rows = reg.parse_registry_table(SAMPLE_TABLE)
        self.assertTrue(all(r.get("role") for r in rows))
        self.assertFalse(any("Do not guess" in r.get("role", "") for r in rows))

    def test_empty_body(self):
        self.assertEqual(reg.parse_registry_table(""), [])
        self.assertEqual(reg.parse_registry_table(None), [])

    def test_needs_action_text(self):
        rows = reg.parse_registry_table(SAMPLE_TABLE)
        by_role = {r["role"]: reg.needs_action(r) for r in rows}
        self.assertIn("待本席自注册", by_role["DSH_EXECUTOR"])
        self.assertIn("挑战已发待 ACK", by_role["QODER_EXECUTOR"])
        self.assertIn("路由可用", by_role["CHATGPT_PLANNER"])
        self.assertIn("不得投递", by_role["OLD_BUILDER"])
        self.assertIn("不得原地复活", by_role["OLD_BUILDER"])

    def test_parsed_rows_drive_generation_checks(self):
        """Real parsed rows (string generations) feed the same fail-closed logic."""
        rows = reg.parse_registry_table(SAMPLE_TABLE)
        self.assertEqual(reg.latest_generation(rows, "CHATGPT_PLANNER"), 2)
        with self.assertRaises(reg.RegistryError):
            reg.transition("candidate", "challenge_acked",
                           evidence=mk_ev(role="CHATGPT_PLANNER", session_id="abc-uuid",
                                             generation=1, comment_id=None,
                                             url="https://x/issuecomment-1"),
                           row=rows[0], rows=rows)


if __name__ == "__main__":
    unittest.main(verbosity=2)
