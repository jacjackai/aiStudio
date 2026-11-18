#!/usr/bin/env python3
"""R1-R9 + lifecycle regression tests for reviewer verdict gate."""
import hashlib, json, os, pathlib, shutil, subprocess, sys, tempfile, unittest

HERE = pathlib.Path(__file__).resolve().parent
GATE = HERE / "check_review_record.py"
PIPELINE = HERE / "chapter_pipeline.sh"
DEP_GATE = HERE / "check_planning_dependencies.py"
RECORDER = HERE / "record_review.py"
REVIEWER = "novel-chapter-review"
REPO = "jacjackai/gpt-novel"
TICKET = 38
SOURCE_ID = 123
SOURCE_URL = f"https://github.com/{REPO}/issues/{TICKET}#issuecomment-{SOURCE_ID}"

def digest(data):
    return hashlib.sha256(data).hexdigest()

def artifact_hash(artifact):
    return digest(json.dumps(artifact, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())

def make_card(title="fixture"):
    meta = {
        "artifact_id": "card-01", "chapter": "01", "plan_version": 1,
        "dependencies_complete": True, "fact_dependencies": [],
        "dependency_audit": {"start_state": True, "core_events": True, "redlines": True,
                             "end_state": True, "reviewed_by": "planner", "source_ref": "card-source"}
    }
    return f"# 第01章 {title}\n\n<!-- planning-dependencies: {json.dumps(meta, ensure_ascii=False)} -->\n"

def setup_fixture(root):
    project = root / "projects" / "fixture"
    ledger = project / "ledger"
    cards = project / "cards"
    manuscript = project / "manuscript"
    scripts = root / "skills" / "novel-chapter-collab" / "scripts"
    for p in (ledger, cards, manuscript, scripts):
        p.mkdir(parents=True, exist_ok=True)
    card = cards / "01.md"
    body = manuscript / "01.md"
    card.write_text(make_card(), encoding="utf-8")
    artifact = {
        "artifact_id": "card-01", "chapter": "01", "status": "active", "plan_version": 1,
        "dependencies_complete": True, "fact_dependencies": [],
        "dependency_audit": {"start_state": True, "core_events": True, "redlines": True,
                             "end_state": True, "reviewed_by": "planner", "source_ref": "card-source"}
    }
    state = {"schema_version": 1, "plan_version": 1, "facts": [], "artifacts": [artifact]}
    (ledger / "planning_state.json").write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    config = {
        "project": "projects/fixture", "repo": REPO, "ticket": TICKET,
        "manuscript_dir": "manuscript", "chapter_file": "{num:02d}.md",
        "card_dir": "cards", "card_file": "{num:02d}.md",
        "reviewer_github_logins": ["jacjackai"]
    }
    config_path = ledger / "pipeline_config.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    shutil.copy2(PIPELINE, scripts / "chapter_pipeline.sh")
    shutil.copy2(DEP_GATE, scripts / "check_planning_dependencies.py")
    shutil.copy2(GATE, scripts / "check_review_record.py")
    shutil.copy2(RECORDER, scripts / "record_review.py")
    # The acceptance checker is reached only after reviewer validation succeeds.
    (scripts / "acceptance_check.py").write_text(
        "import json; print(json.dumps({'verdict':'PASS','run_id':'fixture-run','body_blob':'fixture','checker_sha':'fixture'}))\n",
        encoding="utf-8"
    )
    subprocess.run(["git", "-C", str(root), "init", "-q"], check=True)
    return project, ledger, card, body, config_path, scripts

def reviewer_payload(card, body, state, artifact, scope="dispatch_preflight", verdict="PASS"):
    return {
        "schema_version": 1, "review_id": "review-fixture-001",
        "artifact_id": "card-01", "chapter": "01", "reviewer": REVIEWER,
        "verdict": verdict, "review_scope": scope, "plan_version": state["plan_version"],
        "artifact_state_sha256": artifact_hash(artifact),
        "card_sha256": digest(card.read_bytes()),
        "body_state": "present" if body.is_file() else "absent",
        "body_sha256": digest(body.read_bytes()) if body.is_file() else None,
        "reviewed_at": "2026-11-17T12:00:00Z", "evidence_refs": ["fixture-evidence"]
    }

class ReviewerGateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.project, self.ledger, self.card, self.body, self.config, self.scripts = setup_fixture(self.root)
        self.records = self.ledger / "review_records"
        self.records.mkdir()
        self.record_path = self.records / "card-01.json"
        self.gh_response = self.root / "gh-response.json"
        self.bin = self.root / "bin"
        self.bin.mkdir()
        gh = self.bin / "gh"
        gh.write_text("#!/bin/sh\ncat \"$GH_RESPONSE\"\n", encoding="utf-8")
        gh.chmod(0o755)
        self.env = dict(os.environ, PATH=str(self.bin) + os.pathsep + os.environ.get("PATH", ""),
                        GH_RESPONSE=str(self.gh_response), GPT_NOVEL_ROOT=str(self.root),
                        PIPELINE_CONFIG=str(self.config))
        self.state = json.loads((self.ledger / "planning_state.json").read_text())
        self.artifact = self.state["artifacts"][0]

    def tearDown(self):
        self.tmp.cleanup()

    def write_record(self, scope="dispatch_preflight", verdict="PASS", card_change=None, version=None, reviewer=REVIEWER):
        if card_change is not None:
            self.card.write_text(make_card(card_change), encoding="utf-8")
        if version is not None:
            self.state["plan_version"] = version
            self.artifact["plan_version"] = version
            self.state["artifacts"] = [self.artifact]
            (self.ledger / "planning_state.json").write_text(json.dumps(self.state), encoding="utf-8")
        payload = reviewer_payload(self.card, self.body, self.state, self.artifact, scope, verdict)
        payload["reviewer"] = reviewer
        record = dict(payload, source_comment_id=SOURCE_ID, source_ref=SOURCE_URL, source_actor="jacjackai")
        self.record_path.write_text(json.dumps(record), encoding="utf-8")
        fence = chr(96) * 3
        comment = {
            "issue_url": f"https://api.github.com/repos/{REPO}/issues/{TICKET}",
            "html_url": SOURCE_URL, "user": {"login": "jacjackai"},
            "body": f"{fence}review-record\n{json.dumps(payload, ensure_ascii=False)}\n{fence}"
        }
        self.gh_response.write_text(json.dumps(comment), encoding="utf-8")
        return record

    def gate(self, scope="dispatch_preflight"):
        p = subprocess.run([
            sys.executable, str(GATE), "--state", str(self.ledger / "planning_state.json"),
            "--card", str(self.card), "--body", str(self.body), "--record", str(self.record_path),
            "--config", str(self.config), "--repo", REPO, "--ticket", str(TICKET),
            "--chapter", "01", "--scope", scope
        ], env=self.env, capture_output=True, text=True)
        return p

    def pipeline(self, command):
        return subprocess.run(["bash", str(self.scripts / "chapter_pipeline.sh"), command, "01"],
                              env=self.env, capture_output=True, text=True)

    def test_R1_BLOCKED_record_rejected_before_event(self):
        self.body.write_text("synthetic manuscript", encoding="utf-8")
        ledger_before = b'{"sentinel":"unchanged"}'
        (self.ledger / "ledger.json").write_bytes(ledger_before)
        self.write_record(verdict="REVIEW_BLOCKED")
        p = self.pipeline("start")
        self.assertNotEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual((self.ledger / "events.jsonl").read_bytes(), b"")
        self.assertEqual((self.ledger / "ledger.json").read_bytes(), ledger_before)

    def test_R2_missing_record_rejected_for_existing_body(self):
        self.body.write_text("synthetic manuscript", encoding="utf-8")
        ledger_before = b'{"sentinel":"unchanged"}'
        (self.ledger / "ledger.json").write_bytes(ledger_before)
        p = self.pipeline("start")
        self.assertNotEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual((self.ledger / "events.jsonl").read_bytes(), b"")
        self.assertEqual((self.ledger / "ledger.json").read_bytes(), ledger_before)

    def test_R3_card_hash_mismatch_rejected_before_event(self):
        self.body.write_text("synthetic manuscript", encoding="utf-8")
        ledger_before = b'{"sentinel":"unchanged"}'
        (self.ledger / "ledger.json").write_bytes(ledger_before)
        self.write_record()
        self.card.write_text(make_card("changed"), encoding="utf-8")
        p = self.pipeline("start")
        self.assertNotEqual(p.returncode, 0)
        self.assertEqual((self.ledger / "events.jsonl").read_bytes(), b"")
        self.assertEqual((self.ledger / "ledger.json").read_bytes(), ledger_before)

    def test_R4_plan_version_mismatch_rejected_before_event(self):
        self.body.write_text("synthetic manuscript", encoding="utf-8")
        ledger_before = b'{"sentinel":"unchanged"}'
        (self.ledger / "ledger.json").write_bytes(ledger_before)
        self.write_record()
        record = json.loads(self.record_path.read_text())
        record["plan_version"] = 2
        self.record_path.write_text(json.dumps(record), encoding="utf-8")
        p = self.pipeline("start")
        self.assertNotEqual(p.returncode, 0)
        self.assertEqual((self.ledger / "events.jsonl").read_bytes(), b"")
        self.assertEqual((self.ledger / "ledger.json").read_bytes(), ledger_before)

    def test_R5_unauthorized_reviewer_rejected_before_event(self):
        self.body.write_text("synthetic manuscript", encoding="utf-8")
        ledger_before = b'{"sentinel":"unchanged"}'
        (self.ledger / "ledger.json").write_bytes(ledger_before)
        self.write_record(reviewer="novel-chapter-planner")
        p = self.pipeline("start")
        self.assertNotEqual(p.returncode, 0)
        self.assertEqual((self.ledger / "events.jsonl").read_bytes(), b"")
        self.assertEqual((self.ledger / "ledger.json").read_bytes(), ledger_before)

    def test_R6_current_PASS_allows_existing_body_start(self):
        self.body.write_text("synthetic manuscript", encoding="utf-8")
        self.write_record()
        p = self.pipeline("start")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(len((self.ledger / "events.jsonl").read_text().splitlines()), 1)

    def test_R7_original_reproduction_BLOCKED_fails_before_event(self):
        self.body.write_text("synthetic manuscript", encoding="utf-8")
        ledger_before = b'{"sentinel":"unchanged"}'
        (self.ledger / "ledger.json").write_bytes(ledger_before)
        self.write_record(verdict="REVIEW_BLOCKED")
        p = self.pipeline("start")
        self.assertNotEqual(p.returncode, 0)
        self.assertEqual((self.ledger / "events.jsonl").read_bytes(), b"")
        self.assertEqual((self.ledger / "ledger.json").read_bytes(), ledger_before)

    def test_R8_new_card_new_PASS_allows_start(self):
        self.body.write_text("synthetic manuscript", encoding="utf-8")
        self.write_record(card_change="repaired-card")
        p = self.pipeline("start")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(len((self.ledger / "events.jsonl").read_text().splitlines()), 1)

    def test_R9_old_PASS_does_not_authorize_changed_card(self):
        self.body.write_text("synthetic manuscript", encoding="utf-8")
        ledger_before = b'{"sentinel":"unchanged"}'
        (self.ledger / "ledger.json").write_bytes(ledger_before)
        self.write_record()
        self.card.write_text(make_card("changed-after-review"), encoding="utf-8")
        p = self.pipeline("start")
        self.assertNotEqual(p.returncode, 0)
        self.assertEqual((self.ledger / "events.jsonl").read_bytes(), b"")
        self.assertEqual((self.ledger / "ledger.json").read_bytes(), ledger_before)

    def test_first_start_without_body_missing_preflight_is_blocked(self):
        p = self.pipeline("start")
        self.assertNotEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual((self.ledger / "events.jsonl").read_bytes(), b"")
        self.assertFalse((self.ledger / "ledger.json").exists())

    def test_first_start_without_body_card_only_preflight_passes(self):
        self.write_record(scope="dispatch_preflight")
        p = self.pipeline("start")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(len((self.ledger / "events.jsonl").read_text().splitlines()), 1)
        record = json.loads(self.record_path.read_text(encoding="utf-8"))
        self.assertEqual(record["body_state"], "absent")
        self.assertIsNone(record["body_sha256"])

    def test_check_requires_manuscript_review_before_acceptance_event(self):
        self.body.write_text("synthetic manuscript", encoding="utf-8")
        self.write_record(scope="dispatch_preflight")
        (self.ledger / "ledger.json").write_text(json.dumps({"01":{"stage":"WAIT_REVIEW","delivery_comment":"123"}}))
        (self.ledger / "events.jsonl").write_text("")
        p = self.pipeline("check")
        self.assertNotEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual((self.ledger / "events.jsonl").read_text(), "")
        self.assertEqual(json.loads((self.ledger / "ledger.json").read_text())["01"]["stage"], "WAIT_REVIEW")

    def test_manuscript_review_scope_and_body_hash_required(self):
        self.body.write_text("synthetic manuscript", encoding="utf-8")
        self.write_record(scope="manuscript_review")
        p = self.gate(scope="manuscript_review")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.body.write_text("changed manuscript", encoding="utf-8")
        self.assertNotEqual(self.gate(scope="manuscript_review").returncode, 0)

    def test_artifact_state_change_invalidates_old_record(self):
        self.body.write_text("synthetic manuscript", encoding="utf-8")
        self.write_record()
        self.artifact["status"] = "stale"
        self.state["artifacts"] = [self.artifact]
        (self.ledger / "planning_state.json").write_text(json.dumps(self.state), encoding="utf-8")
        self.assertNotEqual(self.gate().returncode, 0)

    def test_github_source_actor_must_match_allowlist(self):
        self.body.write_text("synthetic manuscript", encoding="utf-8")
        self.write_record()
        comment = json.loads(self.gh_response.read_text())
        comment["user"]["login"] = "unauthorized-user"
        self.gh_response.write_text(json.dumps(comment), encoding="utf-8")
        self.assertNotEqual(self.gate().returncode, 0)

    def test_recorder_persists_reviewer_block_with_verified_source(self):
        self.body.write_text("synthetic manuscript", encoding="utf-8")
        self.write_record(scope="manuscript_review")
        self.record_path.unlink()
        p = subprocess.run([
            sys.executable, str(RECORDER), "--comment-id", str(SOURCE_ID),
            "--repo", REPO, "--ticket", str(TICKET), "--config", str(self.config),
            "--output", str(self.record_path)
        ], env=self.env, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        record = json.loads(self.record_path.read_text())
        self.assertEqual(record["source_comment_id"], SOURCE_ID)
        self.assertEqual(record["source_actor"], "jacjackai")
        self.assertEqual(record["source_ref"], SOURCE_URL)

if __name__ == "__main__":
    unittest.main(verbosity=2)
