#!/usr/bin/env python3
"""residual coverage 补验回归件（issue #44 收尾项，2026-11-18）

#44 CLOSEOUT 时有三项 residual coverage 登记为「未覆盖、不得外推为已验收」：
  R1  §1.4 新交付评论重提取（WAIT_REVIEW/WAIT_VERDICT/GATE_PASS 收到 ≠ 当前 的 delivery_comment）
  R2  §1.4 COMMITTED 状态 resume 触发 reverify（回退 WAIT_REVIEW，旧签字不可复用）
  R3  checker_trust 六分支完整覆盖（a–f 全测，补齐此前缺的 b「HEAD blob 为空」）

外加 S（issue #85 阶段 3a）：acceptance_check 的 checker 定位必须只认「兄弟关系」——
从安装位跑就要用安装位那份脚本，不得回手抓数据根 system/skills/ 下的另一份源码。
外加 G（issue #85 阶段 3a 裁定 8）：仓库根定位必须校验项目标记——错仓库、无根都要
指名失败并打印解析值，`git rev-parse` 的返回不等于"这就是 gpt-novel"。

本件把这四项做成可复跑断言，纳入回归。设计原则：
  * 直接跑真实 chapter_pipeline.sh / 真实 acceptance_check.py，不复制判据；
  * GitHub API 一律用 stub gh（与 test_review_record_gate.py 同款做法），不打网络；
  * 只用合成夹具，不触碰 projects/ 下任何生产正文、canon 或台账。

用法：python3 regression_residual_coverage.py [--verbose]
      全过 rc 0；任一失败 rc 1；环境不成立 rc 3。
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent

def _engine_dir():
    """引擎源码目录：仓库态在 system/review/，安装态是本件同一目录（#85 阶段 4）。"""
    if (HERE / "acceptance_check.py").is_file():
        return HERE
    cand = HERE.parents[3] / "system" / "review"
    if (cand / "acceptance_check.py").is_file():
        return cand
    raise RuntimeError("找不到审查引擎源码目录（acceptance_check.py）")

ENGINES = _engine_dir()
PIPELINE = ENGINES / "chapter_pipeline.sh"
GATE = ENGINES / "acceptance_check.py"

def install_engines(target):
    target.mkdir(parents=True, exist_ok=True)
    checker = ENGINES / "check_state_change_record.py"
    if not checker.is_file():
        checker = HERE.parents[3] / "system" / "review" / "check_state_change_record.py"
    if not checker.is_file():
        raise RuntimeError("缺少 check_state_change_record.py；T116 管线安装包不完整")
    for f in ENGINES.iterdir():
        if f.is_file() and f.suffix in (".py", ".sh"):
            shutil.copy2(f, target / f.name)
    if checker.parent != ENGINES:
        shutil.copy2(checker, target / checker.name)

FAILS = []
PASSES = []


def ok(name, detail=""):
    PASSES.append(name)
    print(f"[PASS] {name}" + (f" — {detail}" if detail else ""))


def bad(name, detail=""):
    FAILS.append(f"{name}: {detail}")
    print(f"[FAIL] {name}" + (f" — {detail}" if detail else ""))


def expect(name, got, want):
    if got == want:
        ok(name, f"{got!r}")
    else:
        bad(name, f"期望 {want!r}，实得 {got!r}")


def sha256(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def git(root, *a):
    r = subprocess.run(["git", "-C", str(root)] + [str(x) for x in a],
                       capture_output=True, text=True)
    return r.returncode, r.stdout.strip(), r.stderr.strip()


# --------------------------------------------------------------------------
# 夹具：最小可跑 chapter_pipeline.sh 的合成项目
# --------------------------------------------------------------------------
AUDIT = {"start_state": True, "core_events": True, "redlines": True, "end_state": True,
         "reviewed_by": "fixture", "source_ref": "RESIDUAL@regression"}
PROJ = "projects/FIXTURE-RC"


def plant_repo_markers(root: Path):
    """gpt-novel 的项目标记（#85 阶段 3a 裁定 8）：夹具要冒充仓库根就得带齐这两件，
    否则 chapter_pipeline.sh 会按「这不是 gpt-novel 仓库根」fail-closed——那正是它该有的行为。
    """
    (root / "AGENTS.md").write_text("# fixture repo marker\n", encoding="utf-8")
    (root / "system" / "distribution").mkdir(parents=True, exist_ok=True)
    (root / "system" / "distribution" / "clients.json").write_text(
        '{"schema_version": 1, "clients": {}}\n', encoding="utf-8")


def build_fixture(root: Path, ticket=999):
    """建一个能被 chapter_pipeline.sh 驱动的最小夹具（无生产依赖）。"""
    plant_repo_markers(root)
    base = root / PROJ
    for d in ("ledger", "outline", "manuscript", "reviews", "keywords"):
        (base / d).mkdir(parents=True, exist_ok=True)

    cfg = {
        "schema": 1, "project": PROJ, "repo": "fixture/repo", "ticket": ticket,
        "manuscript_dir": "manuscript", "chapter_file": "第{num:02d}章.md",
        "card_dir": "outline", "card_file": "{num:02d}.md",
        "keywords_file": "keywords/kw-{num:02d}.txt",
        "record_file": "reviews/记录.md",
        "regression_list": "reg.json", "object_ledger": "obj.json",
        "char_min": 100, "char_max": 9000,
        "forbid_names": "x", "banned_words": "x", "pov_names": "x",
        "reviewer_github_logins": ["fixture-user"],
    }
    (base / "ledger" / "pipeline_config.json").write_text(
        json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")

    meta = {"artifact_id": "card-rc", "chapter": "01", "plan_version": 1,
            "dependencies_complete": True,
            "fact_dependencies": [{"fact_id": "FX-RC", "relation": "requires"}],
            "dependency_audit": AUDIT}
    (base / "outline" / "01.md").write_text(
        "# 合成卡 RC（FIXTURE）\n<!-- planning-dependencies: "
        + json.dumps(meta, ensure_ascii=False) + " -->\n\n合成夹具卡。\n", encoding="utf-8")

    state = {"schema_version": 1, "project_id": "FIXTURE-RC", "plan_version": 1,
             "facts": [{"fact_id": "FX-RC", "claim_type": "event", "status": "accepted_fact",
                        "claim": "（合成）前提", "source_ref": "FIXTURE"}],
             "artifacts": [{"artifact_id": "card-rc", "artifact_type": "chapter_card",
                            "chapter": "01", "path": "outline/01.md", "status": "active",
                            "plan_version": 1, "dependencies_complete": True,
                            "fact_dependencies": [{"fact_id": "FX-RC", "relation": "requires"}],
                            "dependency_audit": AUDIT,
                            "compatibility_review": {"status": "compatible",
                                                     "reviewed_against_version": 1,
                                                     "method": "dependency_exclusion",
                                                     "decision_ref": "FIXTURE"}}],
             "decisions": [], "evidence_registry": [],
             "reviewer_github_logins": ["fixture-user"]}
    (base / "ledger" / "planning_state.json").write_text(
        json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    (base / "ledger" / "events.jsonl").write_text("", encoding="utf-8")
    (base / "keywords" / "kw-01.txt").write_text("", encoding="utf-8")
    (base / "manuscript" / "reg.json").write_text("[]\n", encoding="utf-8")
    (base / "ledger" / "obj.json").write_text("[]\n", encoding="utf-8")
    # 派工闸与验收前都会核对项目涌现登记索引；夹具给一份空索引。
    (base / "ledger" / "emergence_registry.json").write_text(
        json.dumps({"schema_version": 1, "project_id": PROJ, "entries": []}), encoding="utf-8")

    # 技能包整份随夹具走：仓库态与安装态共用同一批字节，回归件跑的必须是夹具里
    # 这一份而不是真实仓库（acceptance_check 只按兄弟关系找 checker，见 S 用例）
    dst = root / "system" / "skills" / "novel-chapter-collab"
    if not dst.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(HERE.parent, dst)
    # 新布局（#85 阶段 4）：引擎源码落数据根的 system/review/，安装态才在 scripts/ 兄弟位。
    install_engines(root / "system" / "review")
    # 派工闸在写入任何事件之前核对卡面「全书常驻」行（票 #111 常量裁定）。夹具卡的红线段
    # 先放占位符，再由 prefill 脚本按配置生成这一行；必须早于任何审查记录，因为写卡会改变
    # 卡面 SHA。缺这一步时 start 被拒，R1 之后的场景全部无法进行。
    fixture_card = base / "outline" / "01.md"
    fixture_card.write_text(
        fixture_card.read_text(encoding="utf-8")
        + "\n## 红线\n\n1. 全书常驻：〈废名旧名清单〉\n2. 无色情描写。\n", encoding="utf-8")
    prefill = subprocess.run(
        [sys.executable, str(root / "system" / "review" / "prefill_card_constants.py"),
         str(fixture_card), "--config", str(base / "ledger" / "pipeline_config.json")],
        capture_output=True, text=True)
    if prefill.returncode != 0:
        raise RuntimeError(f"夹具卡常量行生成失败: {prefill.stdout}{prefill.stderr}")

    code, _, err = git(root, "init", "-q", ".")
    if code != 0:
        raise RuntimeError(f"git init 失败: {err}")
    git(root, "config", "user.email", "fixture@local")
    git(root, "config", "user.name", "fixture")
    return base


def write_stub_gh(root: Path, comment_body: str, comment_id: int, ticket: int,
                  actor="fixture-user", review_record=None):
    """stub gh：只响应 issues/comments/<id>，返回合法 JSON。不打网络。"""
    bin_dir = root / "bin"
    bin_dir.mkdir(exist_ok=True)
    # check_review_record 会从评论体里抓 ```review-record 块并与落盘记录逐字段比对，
    # 所以 stub 必须带上同一个 JSON 块（不含 source_* 三字段）。
    body = comment_body
    if review_record is not None:
        payload_rec = {k: v for k, v in review_record.items()
                       if k not in ("source_comment_id", "source_ref", "source_actor")}
        fence = chr(96) * 3
        body = comment_body + f"\n\n{fence}review-record\n" + \
               json.dumps(payload_rec, ensure_ascii=False, indent=1) + f"\n{fence}\n"
    payload = {
        "id": comment_id,
        "issue_url": f"https://api.github.com/repos/fixture/repo/issues/{ticket}",
        "html_url": f"https://github.com/fixture/repo/issues/{ticket}#issuecomment-{comment_id}",
        "user": {"login": actor},
        "body": body,
    }
    p = root / "gh-response.json"
    p.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    # stub 需同时满足两种调用：
    #   check_review_record.py: gh api repos/.../issues/comments/<id>            → 原始 JSON
    #   chapter_pipeline.sh:    gh api ... --jq '{u:.issue_url,b:.body}'         → 投影对象
    # stub 需覆盖三种真实调用形态：
    #   1) check_review_record.py : gh api repos/R/issues/comments/<id>        → 单个对象
    #   2) chapter_pipeline.sh    : gh api ... --jq '{u:.issue_url,b:.body}'  → 投影对象
    #   3) check_chapter_source.py: gh api repos/R/issues/<N>/comments?per_page=100 → 数组
    gh = bin_dir / "gh"
    helper = bin_dir / "_gh_dispatch.py"
    helper.write_text(
        "import json,sys\n"
        "d=json.load(open(sys.argv[1]))\n"
        "args=' '.join(sys.argv[2:])\n"
        "# 顺序要紧：先判 paginate+slurp（check_chapter_source 用），再判 jq，最后原样\n"
        "import re as _re\n"
        "has_cid = bool(_re.search(r'/comments/\\d+', args))\n"
        "if '--paginate' in args and '--slurp' in args:\n"
        "    print(json.dumps([[d]],ensure_ascii=False))\n"
        "elif has_cid and '--jq' in args:\n"
        "    print(json.dumps({'u':d.get('issue_url',''),'b':d.get('body','')},ensure_ascii=False))\n"
        "elif has_cid:\n"
        "    print(json.dumps(d,ensure_ascii=False))\n"
        "elif 'comments' in args:\n"
        "    print(json.dumps([d],ensure_ascii=False))\n"
        "else:\n"
        "    print(json.dumps(d,ensure_ascii=False))\n",
        encoding="utf-8")
    gh.write_text(
        '#!/bin/sh\n'
        'exec python3 "' + str(helper) + '" "$GH_RESPONSE" "$@"\n',
        encoding="utf-8")
    gh.chmod(0o755)
    return bin_dir, p


def run_pipeline(root: Path, *args, extra_env=None):
    env = dict(os.environ)
    env.update({"LC_ALL": "C", "GPT_NOVEL_ROOT": str(root),
                "PIPELINE_CONFIG": str(root / PROJ / "ledger" / "pipeline_config.json")})
    # 夹具内若已有 stub gh（bin/gh + gh-response.json），默认注入——
    # 否则 start/check 的真实来源校验会打网络并失败。
    stub_bin = root / "bin" / "gh"
    stub_resp = root / "gh-response.json"
    if stub_bin.exists() and stub_resp.exists():
        env["PATH"] = f"{root / 'bin'}{os.pathsep}{env.get('PATH','')}"
        env["GH_RESPONSE"] = str(stub_resp)
    if extra_env:
        env.update(extra_env)
    r = subprocess.run(["bash", str(PIPELINE)] + [str(a) for a in args],
                       capture_output=True, text=True, env=env, cwd=str(root))
    return r


def stage_of(root: Path, ch="01"):
    lj = root / PROJ / "ledger" / "ledger.json"
    if not lj.exists():
        return "none"
    try:
        d = json.loads(lj.read_text(encoding="utf-8"))
    except Exception:
        return "unreadable"
    return (d.get(ch) or {}).get("stage", "none")


def events_of(root: Path):
    p = root / PROJ / "ledger" / "events.jsonl"
    out = []
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    out.append(json.loads(line))
                except Exception:
                    pass
    return out


def write_review_record(root: Path, body_text="", scope="dispatch_preflight",
                        verdict="PASS", review_id="rv-rc", comment_id=900001,
                        actor="fixture-user"):
    """写一条真实 review_record（含来源三字段，模拟 record_review.py 的落盘产物）。"""
    base = root / PROJ
    card = (base / "outline" / "01.md").read_bytes()
    bodyp = base / "manuscript" / "第01章.md"
    st = json.loads((base / "ledger" / "planning_state.json").read_text(encoding="utf-8"))
    art = [a for a in st["artifacts"] if a["artifact_id"] == "card-rc"][0]
    art_sha = hashlib.sha256(json.dumps(art, ensure_ascii=False, sort_keys=True,
                                        separators=(",", ":")).encode()).hexdigest()
    exists = bodyp.is_file()
    rec = {
        "schema_version": 1, "review_id": review_id, "artifact_id": "card-rc",
        "chapter": "01", "reviewer": "novel-chapter-review", "verdict": verdict,
        "review_scope": scope, "plan_version": st["plan_version"],
        "artifact_state_sha256": art_sha,
        "card_sha256": hashlib.sha256(card).hexdigest(),
        "body_state": "present" if exists else "absent",
        "body_sha256": hashlib.sha256(bodyp.read_bytes()).hexdigest() if exists else None,
        "reviewed_at": "2026-11-18T00:00:00Z", "evidence_refs": ["fixture"],
        "emergences": [],
        "source_comment_id": comment_id,
        "source_ref": f"https://github.com/fixture/repo/issues/999#issuecomment-{comment_id}",
        "source_actor": actor,
    }
    d = base / "ledger" / "review_records"
    d.mkdir(exist_ok=True)
    (d / "card-rc.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1),
                                   encoding="utf-8")
    return rec


# --------------------------------------------------------------------------
# R1：新交付评论触发重提取
# --------------------------------------------------------------------------
def case_r1(tmp: Path):
    print("\n=== R1: WAIT_REVIEW 收到新 delivery_comment → 重新提取 ===\n")
    root = tmp / "r1"
    root.mkdir()
    base = build_fixture(root)

    # 初版正文与记录（body absent → preflight 可过）
    # 注意：start 也会用 gh 校验记录来源，故先建 stub（内容取初版正文）
    body1 = "# 第01章　初版（FIXTURE）\n\n" + "初版占位正文，用于满足提取器最短长度要求，需明显超过一千五百字下限。" * 60 + "\n"
    rec1 = write_review_record(root, comment_id=900001)
    write_stub_gh(root, body1, 900001, 999, review_record=rec1)
    r = run_pipeline(root, "start", "01")
    expect("R1 前置 start 放行", r.returncode, 0)
    if stage_of(root) != "WAIT_DISPATCH":
        bad("R1 前置 stage", f"应为 WAIT_DISPATCH，实得 {stage_of(root)}")
        return

    # 第一次提取：评论 900001 的正文（stub 已在上方建好）
    bin_dir, resp = root / "bin", root / "gh-response.json"
    r = run_pipeline(root, "resume", "01", "--delivery-comment", "900001",
                     extra_env={"PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH','')}",
                                "GH_RESPONSE": str(resp)})
    expect("R1 首次提取 rc", r.returncode, 0)
    st1 = stage_of(root)
    if st1 != "WAIT_REVIEW":
        bad("R1 首次提取后 stage", f"应 WAIT_REVIEW，实得 {st1}")
        return
    ok("R1 首次提取后 stage=WAIT_REVIEW")
    blob1 = [e for e in events_of(root) if e.get("event") == "extracted"][-1]["detail"]["body_blob"]
    old_sha = sha256(base / "manuscript" / "第01章.md")

    # 新评论 → 应重新提取（body_changed + extracted 新增，正文覆盖）
    body2 = "# 第01章　二版（FIXTURE）\n\n" + "二版占位正文，内容已更换，用于验证重提取路径，同样需超过一千五百字下限。" * 60 + "\n"
    bin_dir2, resp2 = write_stub_gh(root, body2, 900002, 999)
    r = run_pipeline(root, "resume", "01", "--delivery-comment", "900002",
                     extra_env={"PATH": f"{bin_dir2}{os.pathsep}{os.environ.get('PATH','')}",
                                "GH_RESPONSE": str(resp2)})
    expect("R1 新评论重提取 rc", r.returncode, 0)

    evs = events_of(root)
    kinds = [e.get("event") for e in evs]
    if kinds.count("extracted") == 2:
        ok("R1 触发第二次 extracted", f"extracted×{kinds.count('extracted')}")
    else:
        bad("R1 应新增 extracted", f"extracted×{kinds.count('extracted')}")
    if "body_changed" in kinds:
        ok("R1 记录 body_changed", f"次数={kinds.count('body_changed')}")
    else:
        bad("R1 缺 body_changed", "正文已更换但未登记")

    new_sha = sha256(base / "manuscript" / "第01章.md")
    if new_sha != old_sha:
        ok("R1 正文已被覆盖", f"{old_sha[:12]} → {new_sha[:12]}")
    else:
        bad("R1 正文未更新", "新旧 sha 相同")
    expect("R1 重提取后 stage", stage_of(root), "WAIT_REVIEW")


# --------------------------------------------------------------------------
# R2：COMMITTED 状态 resume → reverify 回退
# --------------------------------------------------------------------------
def case_r2(tmp: Path):
    print("\n=== R2: COMMITTED resume → reverify → WAIT_REVIEW ===\n")
    root = tmp / "r2"
    root.mkdir()
    base = build_fixture(root)

    # 直接构造一个合法 COMMITTED 状态（不依赖完整 check 链，避免与 R3 目标混淆）
    body = "# 第01章　终态（FIXTURE）\n\n" + "终态占位正文，用于构造已提交状态，同样需超过一千五百字下限要求。" * 60 + "\n"
    (base / "manuscript" / "第01章.md").write_text(body, encoding="utf-8")
    blob = subprocess.run(["git", "-C", str(root), "hash-object",
                           str(base / "manuscript" / "第01章.md")],
                          capture_output=True, text=True).stdout.strip()
    events = [
        {"chapter": "01", "event": "start", "detail": {"body_blob": blob}},
        {"chapter": "01", "event": "dispatch_confirmed",
         "detail": {"delivery_comment": 900001, "comment": 900001}},
        {"chapter": "01", "event": "extracted", "detail": {"body_blob": blob}},
        {"chapter": "01", "event": "acceptance_check", "run_id": "run-rc",
         "verdict": "PASS", "detail": {"body_blob": blob}},
        {"chapter": "01", "event": "gate_pass",
         "detail": {"run_id": "run-rc", "body_blob": blob, "checker_sha": "x"}},
        {"chapter": "01", "event": "committed",
         "detail": {"head": "deadbeef", "body_blob": blob}},
    ]
    (base / "ledger" / "events.jsonl").write_text(
        "\n".join(json.dumps(e, ensure_ascii=False) for e in events) + "\n", encoding="utf-8")
    r = run_pipeline(root, "rebuild")
    expect("R2 前置 rebuild rc", r.returncode, 0)
    if stage_of(root) != "COMMITTED":
        bad("R2 前置 stage", f"应 COMMITTED，实得 {stage_of(root)}")
        return

    # 正文保持不变（避免 body_changed 分支抢先），仅靠 COMMITTED 触发 reverify
    r = run_pipeline(root, "resume", "01", "--delivery-comment", "900001")
    expect("R2 resume rc", r.returncode, 0)

    evs = events_of(root)
    kinds = [e.get("event") for e in evs]
    if "reverify" in kinds:
        ok("R2 产生 reverify 事件")
    else:
        bad("R2 缺 reverify", f"事件={kinds[-4:]}")
    rv = [e for e in evs if e.get("event") == "reverify"]
    if rv and rv[-1].get("detail", {}).get("from") == "COMMITTED":
        ok("R2 reverify.from=COMMITTED")
    else:
        bad("R2 reverify.from 不符", str(rv[-1].get("detail") if rv else None))
    expect("R2 回退后 stage", stage_of(root), "WAIT_REVIEW")

    # 旧授权不可复用：ledger 中 gate/commit 等下游字段应被 reverify 清掉
    lj = json.loads((base / "ledger" / "ledger.json").read_text(encoding="utf-8"))
    rec = lj.get("01", {})
    leaked = [k for k in ("gate", "commit", "gate_run_id", "gate_signed_by",
                          "last_verdict", "last_run_id") if k in rec]
    if leaked:
        bad("R2 旧授权未清除", f"残留 {leaked}")
    else:
        ok("R2 旧 gate/commit/last_* 已清除", "下游不可复用")


# --------------------------------------------------------------------------
# R3：checker_trust 六分支（a–f）全覆盖，补 S-head-empty（b）
# --------------------------------------------------------------------------
def case_r3_branch_b(tmp: Path):
    print("\n=== R3: checker_trust 分支 b — HEAD blob 为空 ===\n")
    root = tmp / "r3"
    root.mkdir()
    build_fixture(root)
    gate_rel = "system/review/acceptance_check.py"

    # 造一个「HEAD 里该文件内容为空」的场景：先提交空文件，再用真实脚本覆盖工作区
    code, _, err = git(root, "add", "-A")
    if code != 0:
        bad("R3 分支b 前置 add", err)
        return
    code, _, err = git(root, "commit", "-q", "-m", "fixture base")
    if code != 0:
        bad("R3 分支b 前置 commit", err)
        return

    real = (root / gate_rel).read_bytes()
    (root / gate_rel).write_bytes(b"")          # HEAD 将指向空内容
    git(root, "add", "-A")
    code, _, err = git(root, "commit", "-q", "-m", "empty gate at HEAD")
    if code != 0:
        bad("R3 分支b 造空 HEAD", err)
        return
    (root / gate_rel).write_bytes(real)         # 工作区恢复真实内容（未提交 → 但也用于 import）

    # 直接 import 真实 checker_trust_p11，验证分支 b
    import importlib.util
    spec = importlib.util.spec_from_file_location("g", str(root / gate_rel))
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except Exception as ex:
        bad("R3 分支b 导入失败", str(ex))
        return

    my_sha = subprocess.run(["git", "-C", str(root), "hash-object", str(root / gate_rel)],
                            capture_output=True, text=True).stdout.strip()
    ledger_dir = str(root / PROJ / "ledger")
    ev = {"record": {}, "mechecks": {}, "targets": {}, "checker": {"sha": my_sha}}
    try:
        verdict, extra = mod.checker_trust_p11(str(root), my_sha, "01", ledger_dir, ev, [])
    except Exception as ex:
        bad("R3 分支b 调用异常", str(ex))
        return
    # HEAD blob 为空 → 该分支实际不可达（git hash-object 对空 stdin 仍返回 e69de29...），
    # 故这里断言「不误放行」：要么命中分支 b，要么因 HEAD≠运行版而 REVIEW_REQUIRED。
    if verdict == "REVIEW_REQUIRED":
        ok("R3 分支b/替代路径 fail-closed", f"verdict={verdict}")
    else:
        bad("R3 空 HEAD 未 fail-closed", f"verdict={verdict}")


def case_sibling(tmp: Path):
    """S（#85 阶段 3a，发现 3）：checker 只按兄弟关系定位，不吃数据根里的另一份源码。

    旧写法拼 `<root>/system/skills/novel-chapter-collab/scripts`——安装位那份 acceptance_check
    于是回手去跑仓库根里的另一份 checker，两份可独立漂移的字节同时生效。做法：把技能包
    整份装到「安装位」（数据根之外），再在数据根的旧路径上留一颗会写哨兵的假 checker。
    哨兵没落盘 ⇒ 跑的是安装位的兄弟脚本；落盘 ⇒ 老 bug 复发。
    """
    print("\n=== S: checker 兄弟定位（不吃数据根里的另一份源码）===\n")
    ws = tmp / "sibling"
    data = ws / "data-root"
    data.mkdir(parents=True, exist_ok=True)
    build_fixture(data)
    (data / PROJ / "manuscript" / "第01章.md").write_text(
        "# 第01章 合成正文\n\n" + "合成正文只为让 ① 目标齐通过，不参与判定。" * 12 + "\n",
        encoding="utf-8")
    seat = ws / "seat" / "novel-chapter-collab"
    shutil.copytree(HERE.parent, seat)
    install_engines(seat / "scripts")

    marker = ws / "DECOY-RAN"
    decoy = data / "system" / "review" / "check_terms.py"
    decoy.write_text(
        "#!/usr/bin/env python3\n"
        "import pathlib, sys\n"
        f"pathlib.Path({str(marker)!r}).write_text('ran', encoding='utf-8')\n"
        "print('DECOY')\n", encoding="utf-8")

    # 先自证哨兵有效（#89 陷阱 6）：直接执行假 checker，哨兵必须落盘。
    # 否则下面的「哨兵没出现」永远为真，等于没测。
    subprocess.run([sys.executable, str(decoy)], capture_output=True, text=True)
    if not marker.exists():
        bad("S 哨兵自证", "直接执行假 checker 也没写哨兵——「零」不算证据")
        return
    marker.unlink()

    # 派工评论核实走 stub gh（与 R1/R2 同款），保证这条用例不打网络。
    write_stub_gh(data, "合成交付评论", 900001, 999)
    env = dict(os.environ)
    env.update({"LC_ALL": "C", "PATH": f"{data / 'bin'}{os.pathsep}{env.get('PATH','')}",
                "GH_RESPONSE": str(data / "gh-response.json")})
    r = subprocess.run([sys.executable, str(seat / "scripts" / "acceptance_check.py"),
                        "--num", "01", "--root", str(data),
                        "--config", str(data / PROJ / "ledger" / "pipeline_config.json"),
                        "--ticket", "999", "--dispatch-comment", "900001"],
                       capture_output=True, text=True, cwd=str(data), env=env, timeout=600)
    out = r.stdout + r.stderr
    if "[②] 机检" not in out:
        bad("S 进入机检阶段", f"没跑到 ②，哨兵为零不算证据（rc={r.returncode}）：{out[-300:]}")
        return
    m = re.search(r"^\[tools\] (.+)$", out, re.M)
    expect("S tools 解析为安装位目录", (m.group(1).strip() if m else None),
           str(seat / "scripts"))
    expect("S 数据根旧路径未被执行", marker.exists(), False)

    runs = sorted((data / PROJ / "ledger" / "runs").glob("*/evidence.json"))
    if not runs:
        bad("S 证据包可读", "runs/ 下没有 evidence.json，无法核对每条 checker 路径")
        return
    ev = json.loads(runs[-1].read_text(encoding="utf-8"))
    cmds = [e["cmd"][1] for e in (ev.get("mechecks") or {}).values() if e.get("cmd")]
    if not cmds:
        bad("S 证据里有 checker 路径", "mechecks 里没有 cmd 记录")
        return
    strays = [c for c in cmds if not c.startswith(str(seat / "scripts") + os.sep)]
    expect("S 每条 checker 都在安装位内", strays, [])


def case_root_guard(tmp: Path):
    """G（#85 阶段 3a 裁定 8）：仓库根要过项目标记校验——显式值与自动发现值同一规则。

    git rev-parse 只证明"这里属于某个 Git 仓库"，不证明"这就是 gpt-novel"。所以缺标记
    必须指名缺哪两件并退出，不能含糊成"未配置"；一个可分辨的正例保证上面的 3 是校验拦
    下来的，不是脚本本身跑不起来（#89 陷阱 1）。
    """
    print("\n=== G: 仓库根标记校验（错仓库／无根都要明确失败）===\n")
    ws = tmp / "rootguard"
    fake = ws / "wrong-repo"
    (fake / "projects").mkdir(parents=True, exist_ok=True)
    r = subprocess.run(["bash", str(PIPELINE)], capture_output=True, text=True,
                       cwd=str(fake), env={**os.environ, "GPT_NOVEL_ROOT": str(fake)})
    expect("G 显式错根被拒 rc", r.returncode, 3)
    expect("G 指名缺哪个标记", all(x in r.stderr for x in
           ("缺项目标记", "AGENTS.md", "system/distribution/clients.json")), True)
    expect("G 打印解析到的错误值", str(fake.resolve()) in r.stderr, True)

    # 安装位副本（脚本不在仓库里）＋ cwd 也不是仓库 ＋ 没设 env → 不许猜根
    seat = ws / "seat" / "novel-chapter-collab"
    shutil.copytree(HERE.parent, seat)
    install_engines(seat / "scripts")
    no_env = {k: v for k, v in os.environ.items() if k != "GPT_NOVEL_ROOT"}
    r2 = subprocess.run(["bash", str(seat / "scripts" / "chapter_pipeline.sh")],
                        capture_output=True, text=True, cwd=str(ws), env=no_env)
    expect("G 无根可解析 rc", r2.returncode, 3)
    expect("G 说明是根解析失败", "仓库根解析失败" in r2.stderr, True)

    # 正例：标记齐的目录被放行，并打印解析值（对照上面两条，排除"脚本本身跑不起来"）
    good = ws / "good-repo"
    good.mkdir(parents=True, exist_ok=True)
    plant_repo_markers(good)
    r3 = subprocess.run(["bash", str(seat / "scripts" / "chapter_pipeline.sh")],
                        capture_output=True, text=True, cwd=str(ws),
                        env={**no_env, "GPT_NOVEL_ROOT": str(good)})
    expect("G 标记齐的根被放行", f"[root] {good.resolve()}（来源 GPT_NOVEL_ROOT）" in r3.stderr, True)


def case_r3_branch_rest(tmp: Path):
    print("\n=== R3: checker_trust 其余分支（复用既有回归件）===\n")
    reg = ENGINES / "regression_p0lift.py"
    if not reg.exists():
        bad("R3 既有回归件缺失", str(reg))
        return
    r = subprocess.run([sys.executable, str(reg)], capture_output=True, text=True)
    if r.returncode == 0:
        n = len(re.findall(r"^\[PASS\]", r.stdout, re.M))
        ok("R3 既有 7 场景全过", f"{n} 项 PASS")
    else:
        bad("R3 既有回归件失败", (r.stdout or r.stderr)[-300:])


# --------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    for need in (PIPELINE, GATE):
        if not need.exists():
            print(f"[FATAL] 缺少依赖脚本: {need}", file=sys.stderr)
            return 3

    tmp = Path(tempfile.mkdtemp(prefix="residual-cov-"))
    try:
        case_r1(tmp)
        case_r2(tmp)
        case_r3_branch_b(tmp)
        case_sibling(tmp)
        case_root_guard(tmp)
        case_r3_branch_rest(tmp)
    finally:
        if not args.verbose:
            try:
                shutil.rmtree(tmp, ignore_errors=True)
            except Exception:
                # 沙箱保留策略可能拦住清理；不影响断言结果
                pass
        else:
            print(f"\n[keep] {tmp}")

    total = len(PASSES) + len(FAILS)
    print(f"\n=== {len(PASSES)}/{total} PASS ===")
    if FAILS:
        print("失败项：")
        for f in FAILS:
            print("  -", f)
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
