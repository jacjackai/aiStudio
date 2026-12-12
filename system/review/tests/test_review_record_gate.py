#!/usr/bin/env python3
"""R1-R9 + lifecycle regression tests for reviewer verdict gate."""
import hashlib, importlib.util, json, os, pathlib, shutil, subprocess, sys, tempfile, unittest

HERE = pathlib.Path(__file__).resolve().parent
GATE = HERE.parent / "check_review_record.py"
PIPELINE = HERE.parent / "chapter_pipeline.sh"
DEP_GATE = HERE.parent / "check_planning_dependencies.py"
RECORDER = HERE.parent / "record_review.py"
PREFILL = HERE.parent / "prefill_card_constants.py"
REGISTRY_GATE = HERE.parent / "check_emergence_registry.py"
SYNC = HERE.parent / "sync_emergence_registry.py"
# 派工闸新增的两道只读核对与 make_card 共用同一实现，夹具卡不手抄常量行。
_spec = importlib.util.spec_from_file_location("prefill_card_constants", PREFILL)
prefill = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(prefill)
REVIEWER = "novel-chapter-review"
REPO = "fixture/repo"
TICKET = 101
SOURCE_ID = 123
SOURCE_URL = f"https://github.com/{REPO}/issues/{TICKET}#issuecomment-{SOURCE_ID}"
# 夹具卡「全书常驻」行的内容；由 setup_fixture 按夹具配置生成（版本号取配置文件哈希），不手抄。
CONSTANTS_LINE = ""

def digest(data):
    return hashlib.sha256(data).hexdigest()

def artifact_hash(artifact):
    return digest(json.dumps(artifact, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())

def make_card(title="fixture", constants_line=None):
    meta = {
        "artifact_id": "card-01", "chapter": "01", "plan_version": 1,
        "dependencies_complete": True, "fact_dependencies": [],
        "dependency_audit": {"start_state": True, "core_events": True, "redlines": True,
                             "end_state": True, "reviewed_by": "planner", "source_ref": "card-source"}
    }
    return (f"# 第01章 {title}\n\n"
            f"<!-- planning-dependencies: {json.dumps(meta, ensure_ascii=False)} -->\n\n"
            f"## 红线\n\n1. 全书常驻：{CONSTANTS_LINE if constants_line is None else constants_line}\n"
            f"2. 无色情描写。\n")

def write_registry(ledger, project_id="projects/fixture"):
    (ledger / "emergence_registry.json").write_text(
        json.dumps({"schema_version": 1, "project_id": project_id, "entries": []}), encoding="utf-8")


def write_state_change_record(ledger, body, card, chapter="01", dispositions=""):
    directory = ledger / "state_changes"
    directory.mkdir(parents=True, exist_ok=True)
    body_sha = hashlib.sha256(body.read_bytes()).hexdigest()
    card_sha = hashlib.sha256(card.read_bytes()).hexdigest()
    audit = ("双向核对结果：正文→记录齐全；记录→正文有据\n"
             "依据正文 SHA-256：" + body_sha + "\n"
             "核对时刻：2026-12-10T00:00:00Z\n核对人：fixture-acceptance\n结论：已核实\n有争议条目及理由：无\n")
    text = ("<!-- state-change-metadata\n" +
            json.dumps({"format_version": 1, "chapter_id": chapter,
                        "prose_path": "manuscript/01.md", "prose_sha256": body_sha, "card_path": "cards/01.md",
                        "card_sha256": card_sha, "record_version": 1,
                        "content_review_status": "passed", "record_check_status": "verified"}) +
            "\n-->\n\n## 状态类别逐项判定\n\n| 类别 | 状态 |\n|---|---|\n" +
            "".join("| %s | 无变化 |\n" % key for key in
                    ("knowledge", "beliefs", "relationships", "objects_resources",
                     "commitments_secrets", "place_time", "rules_facts")) +
            "\n## 变化条目\n\n| id | 类别 | 变化 | 正文行号 | 核对结果 |\n|---|---|---|---|---|\n" +
            "\n## 规划裁定\n\n| 变化条目 | 裁定 | 下一章原计划是否仍成立 | 受影响 artifact_id | 理由 |\n|---|---|---|---|---|\n" +
            "\n## 涌现处置\n\n| emergence_id | 处置 | 对应条目／裁定 | 理由 | 卡点责任人 |\n|---|---|---|---|---|\n" +
            dispositions + "\n## 验收核对\n\n" + audit)
    (directory / ("chapter-" + chapter + ".md")).write_text(text, encoding="utf-8")

def setup_fixture(root):
    global CONSTANTS_LINE
    project = root / "projects" / "fixture"
    ledger = project / "ledger"
    cards = project / "cards"
    manuscript = project / "manuscript"
    scripts = root / "skills" / "novel-chapter-collab" / "scripts"
    for p in (ledger, cards, manuscript, scripts):
        p.mkdir(parents=True, exist_ok=True)
    # 夹具冒充项目仓库根，就得带齐项目标记——chapter_pipeline.sh 现在
    # 对 GPT_NOVEL_ROOT 的显式值也校验标记（历史出处见 archive），缺则 rc=3。
    (root / "AGENTS.md").write_text("# fixture repo marker\n", encoding="utf-8")
    (root / "system" / "distribution").mkdir(parents=True, exist_ok=True)
    (root / "system" / "distribution" / "clients.json").write_text(
        '{"schema_version": 1, "clients": {}}\n', encoding="utf-8")
    # 配置须先落盘：夹具卡的「全书常驻」行由 prefill 自这份配置生成（版本号取配置文件哈希）。
    config = {
        "project": "projects/fixture", "repo": REPO, "ticket": TICKET,
        "manuscript_dir": "manuscript", "chapter_file": "{num:02d}.md",
        "card_dir": "cards", "card_file": "{num:02d}.md",
        "reviewer_github_logins": ["fixture-user"],
        "forbid_names": "废名甲,废名乙", "banned_words": "禁词甲",
    }
    config_path = ledger / "pipeline_config.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    names, words, version = prefill.load_config(config_path)
    CONSTANTS_LINE = prefill.build(names, words, version)
    card = cards / "01.md"
    body = manuscript / "01.md"
    card.write_text(make_card(), encoding="utf-8")
    write_registry(ledger)
    artifact = {
        "artifact_id": "card-01", "chapter": "01", "status": "active", "plan_version": 1,
        "dependencies_complete": True, "fact_dependencies": [],
        "dependency_audit": {"start_state": True, "core_events": True, "redlines": True,
                             "end_state": True, "reviewed_by": "planner", "source_ref": "card-source"}
    }
    state = {"schema_version": 1, "plan_version": 1, "facts": [], "artifacts": [artifact]}
    (ledger / "planning_state.json").write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    shutil.copy2(PIPELINE, scripts / "chapter_pipeline.sh")
    shutil.copy2(DEP_GATE, scripts / "check_planning_dependencies.py")
    shutil.copy2(PREFILL, scripts / "prefill_card_constants.py")
    shutil.copy2(REGISTRY_GATE, scripts / "check_emergence_registry.py")
    shutil.copy2(SYNC, scripts / "sync_emergence_registry.py")
    shutil.copy2(HERE.parent / "check_state_change_record.py", scripts / "check_state_change_record.py")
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
        "reviewed_at": "2026-11-17T12:00:00Z", "evidence_refs": ["fixture-evidence"],
        "emergences": []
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

    def write_record(self, scope="dispatch_preflight", verdict="PASS", card_change=None, version=None, reviewer=REVIEWER,
                     emergences=()):
        if card_change is not None:
            self.card.write_text(make_card(card_change), encoding="utf-8")
        if version is not None:
            self.state["plan_version"] = version
            self.artifact["plan_version"] = version
            self.state["artifacts"] = [self.artifact]
            (self.ledger / "planning_state.json").write_text(json.dumps(self.state), encoding="utf-8")
        payload = reviewer_payload(self.card, self.body, self.state, self.artifact, scope, verdict)
        payload["reviewer"] = reviewer
        payload["emergences"] = list(emergences)
        record = dict(payload, source_comment_id=SOURCE_ID, source_ref=SOURCE_URL, source_actor="fixture-user")
        self.record_path.write_text(json.dumps(record), encoding="utf-8")
        fence = chr(96) * 3
        comment = {
            "issue_url": f"https://api.github.com/repos/{REPO}/issues/{TICKET}",
            "html_url": SOURCE_URL, "user": {"login": "fixture-user"},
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

    def test_start_second_chapter_requires_previous_state_record_before_event(self):
        previous_body = self.project / "manuscript" / "01.md"
        previous_body.write_text("previous accepted manuscript\\n", encoding="utf-8")
        previous_blob = subprocess.run(
            ["git", "-C", str(self.root), "hash-object", str(previous_body)],
            capture_output=True, text=True, check=True).stdout.strip()
        (self.ledger / "ledger.json").write_text(json.dumps({
            "01": {"last_verdict": "PASS", "body_blob": previous_blob}
        }), encoding="utf-8")
        card2 = self.project / "cards" / "02.md"
        card2.write_text(
            make_card().replace('"artifact_id": "card-01"', '"artifact_id": "card-02"')
                       .replace('"chapter": "01"', '"chapter": "02"')
                       .replace("# 第01章", "# 第02章"),
            encoding="utf-8")
        artifact2 = dict(self.artifact)
        artifact2["artifact_id"] = "card-02"
        artifact2["chapter"] = "02"
        self.state["artifacts"].append(artifact2)
        (self.ledger / "planning_state.json").write_text(
            json.dumps(self.state, ensure_ascii=False), encoding="utf-8")
        p = subprocess.run(
            ["bash", str(self.scripts / "chapter_pipeline.sh"), "start", "02"],
            env=self.env, capture_output=True, text=True)
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn("上一章人物状态变化记录", p.stderr)
        self.assertEqual((self.ledger / "events.jsonl").read_text(encoding="utf-8"), "")

    def prepare_second_chapter(self):
        self.body.write_text("previous accepted manuscript\n", encoding="utf-8")
        previous_blob = subprocess.run(
            ["git", "-C", str(self.root), "hash-object", str(self.body)],
            capture_output=True, text=True, check=True).stdout.strip()
        (self.ledger / "ledger.json").write_text(json.dumps({
            "01": {"last_verdict": "PASS", "body_blob": previous_blob}
        }), encoding="utf-8")
        write_state_change_record(self.ledger, self.body, self.card, chapter="01")
        card2 = self.project / "cards" / "02.md"
        card2.write_text(make_card().replace('"artifact_id": "card-01"', '"artifact_id": "card-02"')
                         .replace('"chapter": "01"', '"chapter": "02"')
                         .replace("# 第01章", "# 第02章"), encoding="utf-8")
        artifact2 = dict(self.artifact)
        artifact2["artifact_id"] = "card-02"
        artifact2["chapter"] = "02"
        self.state["artifacts"].append(artifact2)
        (self.ledger / "planning_state.json").write_text(
            json.dumps(self.state, ensure_ascii=False), encoding="utf-8")
        payload = {
            "schema_version": 1, "review_id": "review-fixture-002",
            "artifact_id": "card-02", "chapter": "02", "reviewer": REVIEWER,
            "verdict": "PASS", "review_scope": "dispatch_preflight",
            "plan_version": self.state["plan_version"],
            "artifact_state_sha256": artifact_hash(artifact2),
            "card_sha256": digest(card2.read_bytes()), "body_state": "absent",
            "body_sha256": None, "reviewed_at": "2026-12-10T00:00:00Z",
            "evidence_refs": ["fixture-evidence"], "emergences": []
        }
        path2 = self.records / "card-02.json"
        path2.write_text(json.dumps(dict(payload, source_comment_id=SOURCE_ID,
            source_ref=SOURCE_URL, source_actor="fixture-user")), encoding="utf-8")
        fence = chr(96) * 3
        self.gh_response.write_text(json.dumps({
            "issue_url": "https://api.github.com/repos/%s/issues/%s" % (REPO, TICKET),
            "html_url": SOURCE_URL, "user": {"login": "fixture-user"},
            "body": "%sreview-record\n%s\n%s" % (fence, json.dumps(payload), fence)
        }), encoding="utf-8")
        return previous_blob

    def test_check_missing_state_record_blocks_without_acceptance_event(self):
        self.body.write_text("synthetic manuscript", encoding="utf-8")
        self.write_record(scope="manuscript_review")
        (self.ledger / "ledger.json").write_text(json.dumps({
            "01": {"stage": "WAIT_REVIEW", "delivery_comment": "123"}
        }), encoding="utf-8")
        (self.ledger / "events.jsonl").write_text("", encoding="utf-8")
        p = self.pipeline("check")
        self.assertNotEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("本章人物状态变化记录", p.stderr)
        self.assertEqual((self.ledger / "events.jsonl").read_text(encoding="utf-8"), "")

    def test_start_02_with_valid_previous_record_passes_state_record_gate(self):
        self.prepare_second_chapter()
        p = subprocess.run(["bash", str(self.scripts / "chapter_pipeline.sh"), "start", "02"],
            env=self.env, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(len((self.ledger / "events.jsonl").read_text(encoding="utf-8").splitlines()), 1)

    def test_start_02_stale_previous_body_record_is_blocked(self):
        self.prepare_second_chapter()
        self.body.write_text("edited previous accepted manuscript\n", encoding="utf-8")
        p = subprocess.run(["bash", str(self.scripts / "chapter_pipeline.sh"), "start", "02"],
            env=self.env, capture_output=True, text=True)
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn("上一章尚无当前正文版本", p.stderr)
        self.assertEqual((self.ledger / "events.jsonl").read_text(encoding="utf-8"), "")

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
        self.assertEqual(record["source_actor"], "fixture-user")
        self.assertEqual(record["source_ref"], SOURCE_URL)


class DispatchGateWiringTests(unittest.TestCase):
    """2026-12-10：卡面常量核对与涌现登记索引核对接入 chapter_pipeline.sh start。"""
    # 与 ReviewerGateTests 共用同一套夹具，不继承它，避免把既有用例重跑一遍。
    setUp = ReviewerGateTests.setUp
    tearDown = ReviewerGateTests.tearDown
    write_record = ReviewerGateTests.write_record
    pipeline = ReviewerGateTests.pipeline

    def assert_blocked_without_event(self):
        p = self.pipeline("start")
        self.assertNotEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("[BLOCKED]", p.stderr)
        self.assertEqual((self.ledger / "events.jsonl").read_bytes() if (self.ledger / "events.jsonl").exists() else b"", b"")
        self.assertFalse((self.ledger / "ledger.json").exists())
        return p

    def test_both_gates_are_called_before_any_event_write_in_start(self):
        text = PIPELINE.read_text(encoding="utf-8")
        start = text.split("\n_start)")[1].split("\n  resume)")[0]
        first_write = min(i for i in (start.find("append_event"), start.find("project_ledger")) if i >= 0)
        for needle in ('"$SCRIPTS/prefill_card_constants.py" "$CARD_PATH" --config "$CFG_PATH" --check',
                       '"$SCRIPTS/check_emergence_registry.py" --registry "$LEDGER/emergence_registry.json"'):
            self.assertGreater(start.find(needle), 0, needle)
            self.assertLess(start.find(needle), first_write, needle)

    def test_hand_copied_constants_blocked_and_card_untouched(self):
        self.body.write_text("synthetic manuscript", encoding="utf-8")
        self.card.write_text(make_card("hand-copied", constants_line="废名旧名＝废名甲、废名乙"), encoding="utf-8")
        self.write_record()
        before = self.card.read_bytes()
        p = self.assert_blocked_without_event()
        self.assertIn("全书常驻", p.stderr)
        self.assertEqual(self.card.read_bytes(), before)  # 派工闸只核对，不改卡

    def test_unrecognized_constants_line_blocked(self):
        self.body.write_text("synthetic manuscript", encoding="utf-8")
        self.card.write_text(make_card("mixed", constants_line="废名甲、废名乙；无色情描写"), encoding="utf-8")
        self.write_record()
        p = self.assert_blocked_without_event()
        self.assertIn("全书常驻", p.stderr)

    def test_missing_registry_blocked_before_event(self):
        self.body.write_text("synthetic manuscript", encoding="utf-8")
        self.write_record()
        (self.ledger / "emergence_registry.json").unlink()
        p = self.assert_blocked_without_event()
        self.assertIn("涌现登记索引", p.stderr)

    def test_inconsistent_registry_blocked_before_event(self):
        self.body.write_text("synthetic manuscript", encoding="utf-8")
        self.write_record()
        (self.ledger / "emergence_registry.json").write_text(
            json.dumps({"schema_version": 1, "project_id": "projects/fixture", "entries": {}}), encoding="utf-8")
        p = self.assert_blocked_without_event()
        self.assertIn("涌现登记索引", p.stderr)

    def test_config_without_forbid_names_blocked_before_event(self):
        self.body.write_text("synthetic manuscript", encoding="utf-8")
        config = json.loads(self.config.read_text(encoding="utf-8"))
        del config["forbid_names"]
        self.config.write_text(json.dumps(config), encoding="utf-8")
        self.write_record()
        self.assert_blocked_without_event()


EMERGENCE = {
    "emergence_id": "EM-CH01-001", "summary": "角色甲把旧帆布袋留在了货栈。",
    "source_locator": "L42「箱子放下后，袋子还挂在门边」", "impact_scope": "chapter",
    "initial_suggestion": None,
}


class EmergenceRegistrationTests(unittest.TestCase):
    """2026-12-10：审稿记录里列出的涌现，必须在验收前登记进项目涌现索引。"""
    setUp = ReviewerGateTests.setUp
    tearDown = ReviewerGateTests.tearDown
    write_record = ReviewerGateTests.write_record
    pipeline = ReviewerGateTests.pipeline

    def ready_for_check(self, emergences=(EMERGENCE,)):
        self.body.write_text("synthetic manuscript with an emergence", encoding="utf-8")
        self.write_record(scope="manuscript_review", emergences=emergences)
        disposition_rows = "".join(
            "| %s | 已评估不影响 | - | 夹具验证仅检查登记闭环 | - |\n" % item["emergence_id"]
            for item in emergences)
        write_state_change_record(self.ledger, self.body, self.card, dispositions=disposition_rows)
        (self.ledger / "ledger.json").write_text(
            json.dumps({"01": {"stage": "WAIT_REVIEW", "delivery_comment": "123"}}))
        (self.ledger / "events.jsonl").write_text("")

    def registry(self):
        return json.loads((self.ledger / "emergence_registry.json").read_text(encoding="utf-8"))

    def events(self):
        return (self.ledger / "events.jsonl").read_text(encoding="utf-8")

    def test_check_registers_listed_emergence_before_acceptance(self):
        self.ready_for_check()
        p = self.pipeline("check")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        entries = self.registry()["entries"]
        self.assertEqual([e["emergence_id"] for e in entries], ["EM-CH01-001"])
        entry = entries[0]
        self.assertEqual(entry["lifecycle_status"], "draft_candidate")
        self.assertIsNone(entry["verdict"])
        self.assertEqual(entry["chapter_id"], "01")
        self.assertEqual(entry["prose_ref"], "manuscript/01.md")
        self.assertEqual(entry["prose_version"], digest(self.body.read_bytes()))
        self.assertEqual(entry["summary"], EMERGENCE["summary"])
        # 夹具的验收闸只打印结果，所以状态事件是 gate_pass；它出现在登记之后即说明登记先于验收。
        self.assertIn("gate_pass", self.events())

    def sync(self):
        return subprocess.run([
            sys.executable, str(SYNC), "--record", str(self.record_path),
            "--registry", str(self.ledger / "emergence_registry.json"),
            "--project-root", str(self.project), "--prose", str(self.body), "--chapter", "01"],
            env=self.env, capture_output=True, text=True)

    def test_sync_twice_does_not_duplicate_entries(self):
        # 同一份审稿记录重复登记两次，索引里仍只有一条。
        self.ready_for_check()
        first = self.sync()
        second = self.sync()
        self.assertEqual((first.returncode, second.returncode), (0, 0), first.stdout + second.stderr)
        self.assertEqual(len(self.registry()["entries"]), 1)

    def test_sync_refuses_record_bound_to_other_body(self):
        self.ready_for_check()
        self.body.write_text("changed after review", encoding="utf-8")
        p = self.sync()
        self.assertNotEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.registry()["entries"], [])

    def test_sync_refuses_reused_id_from_another_chapter(self):
        self.ready_for_check()
        # 预先放一条同编号、但属于另一章的条目
        registry = self.registry()
        registry["entries"].append({
            "emergence_id": EMERGENCE["emergence_id"], "project_id": registry["project_id"],
            "chapter_id": "02", "prose_ref": "manuscript/02.md", "prose_version": "0" * 64,
            "source_locator": "x", "assessment_record_path": None, "assessment_record_version": None,
            "lifecycle_status": "draft_candidate", "verdict": None, "impact_scope": "chapter",
            "related_fact_ids": [], "related_entities": [], "review_status": "not_reviewed",
            "recheck_trigger": None, "evidence_needed": None, "summary": "另一章的条目",
            "discovery_review_id": "other"})
        (self.ledger / "emergence_registry.json").write_text(json.dumps(registry, ensure_ascii=False), encoding="utf-8")
        p = self.sync()
        self.assertNotEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(len(self.registry()["entries"]), 1)

    def test_record_without_emergences_field_rejected_before_event(self):
        self.ready_for_check()
        record = json.loads(self.record_path.read_text(encoding="utf-8"))
        del record["emergences"]
        self.record_path.write_text(json.dumps(record), encoding="utf-8")
        p = self.pipeline("check")
        self.assertNotEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.events(), "")
        self.assertEqual(self.registry()["entries"], [])

    def test_malformed_emergence_item_rejected_before_event(self):
        broken = dict(EMERGENCE, impact_scope="huge")
        self.ready_for_check(emergences=(broken,))
        p = self.pipeline("check")
        self.assertNotEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.events(), "")
        self.assertEqual(self.registry()["entries"], [])

    def test_dispatch_preflight_record_cannot_carry_emergences(self):
        self.body.write_text("synthetic manuscript", encoding="utf-8")
        self.write_record(emergences=(EMERGENCE,))
        p = self.pipeline("start")
        self.assertNotEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual((self.ledger / "events.jsonl").read_text(encoding="utf-8"), "")
        self.assertEqual(self.registry()["entries"], [])

    def test_unwritable_registry_blocks_before_acceptance_event(self):
        self.ready_for_check()
        (self.ledger / "emergence_registry.json").unlink()
        p = self.pipeline("check")
        self.assertNotEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("[BLOCKED]", p.stderr)
        self.assertEqual(self.events(), "")

if __name__ == "__main__":
    unittest.main(verbosity=2)
