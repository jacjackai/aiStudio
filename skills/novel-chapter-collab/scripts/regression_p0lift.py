#!/usr/bin/env python3
"""P0LIFT ③ 可复跑回归件（GPT #37 判词 2026-11-16：两处 fail-open 分支改 fail-closed 后，三类反例须可复跑）。

直接 import 真 acceptance_check.py 的 checker_trust_p11()（快照进 scratch git 仓，保证 __file__/checker_rel
正确、测的是真实逻辑不复制判据），逐场景断言 verdict：

  S-empty-mysa   运行版 SHA 为空            → BLOCKED（rc 1）
  S-uncommitted  闸有未提交修改（HEAD≠工作区）→ REVIEW_REQUIRED（rc 2）
  S-untracked    闸未跟踪（git show HEAD: 失败）→ REVIEW_REQUIRED（rc 2）【原 fail-open：静默跳过】
  S-event-nosha  本章最近 gate 事件缺 checker_sha → REVIEW_REQUIRED（rc 2）【原 fail-open：回退用更早事件 SHA】
  S-event-oldsha 最近 gate 事件 checker_sha ≠ 运行版且未重签 → REVIEW_REQUIRED（rc 2）
  S-clean        HEAD==工作区＋无 gate 事件（或 sha 匹配）→ 干净（None，继续后续）

rc 映射在 finish()：PASS 0／BLOCKED 1／REVIEW_REQUIRED 2。管线级端到端（经 chapter_pipeline.sh check 收 rc=2）
待 manuscript v4 正文齐、机检转绿后在派工轮验证；本回归件在闸逻辑层证明 fail-closed 已闭合。

用法：python3 regression_p0lift.py；全过 rc 0，任一失败 rc 1。
"""
import importlib.util
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
GATE_REL = "skills/novel-chapter-collab/scripts/acceptance_check.py"


def sh(repo, *a):
    r = subprocess.run(["git", "-C", str(repo)] + [str(x) for x in a], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"git {a} rc={r.returncode}: {r.stderr.strip()}")
    return r.stdout


def build_scratch(tmp):
    root = tmp / "root"
    gate = root / GATE_REL
    gate.parent.mkdir(parents=True)
    shutil.copy(HERE / "acceptance_check.py", gate)          # 快照当前真模块
    sh(root, "init", "-q")
    sh(root, "config", "user.email", "t@t.local")
    sh(root, "config", "user.name", "t")
    sh(root, "add", "-A")
    sh(root, "commit", "-qm", "init")
    ledger = root / "ledger"
    ledger.mkdir()
    return root, gate, ledger


def load_mod(gate):
    spec = importlib.util.spec_from_file_location("ac_sandbox", str(gate))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def write_events(ledger, lines):
    p = ledger / "events.jsonl"
    p.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in lines), encoding="utf-8")
    return p


def main():
    tmp = tempfile.mkdtemp(prefix="p0lift_regr_")
    root, gate, ledger = build_scratch(pathlib.Path(tmp))
    mod = load_mod(gate)
    ct = mod.checker_trust_p11
    my_sha = mod.blob_sha(str(root), str(gate))              # 工作区闸 blob（== HEAD，干净态）
    num, ev0 = "01", {}
    results = []

    def check(name, got, want, extra=""):
        ok = got == want
        results.append(ok)
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: verdict={got!r}（期望 {want!r}）{extra}")

    # S-clean：HEAD==工作区，无 gate 事件 → 干净
    write_events(ledger, [])
    check("S-clean", ct(str(root), my_sha, num, str(ledger), ev0, [])[0], None)

    # S-clean-match：最近 gate 事件 checker_sha==运行版 → 干净
    write_events(ledger, [{"chapter": num, "event": "gate_pass", "detail": {"checker_sha": my_sha}}])
    check("S-clean-match", ct(str(root), my_sha, num, str(ledger), ev0, [])[0], None)

    # S-empty-mysha：运行版 SHA 为空 → BLOCKED
    write_events(ledger, [])
    check("S-empty-mysha", ct(str(root), "", num, str(ledger), ev0, [])[0], "BLOCKED")

    # S-uncommitted：改闸不提交（HEAD≠工作区）→ REVIEW_REQUIRED
    write_events(ledger, [])
    gate.write_text(gate.read_text() + "\n# uncommitted\n", encoding="utf-8")
    new_sha = mod.blob_sha(str(root), str(gate))
    check("S-uncommitted", ct(str(root), new_sha, num, str(ledger), ev0, [])[0], "REVIEW_REQUIRED")
    # 还原工作区（不影响后续 untracked 场景的 HEAD 判定）
    gate.write_text(gate.read_text().replace("\n# uncommitted\n", "\n"), encoding="utf-8")

    # S-untracked：git rm --cached 后提交 → git show HEAD: 失败 → REVIEW_REQUIRED【原 fail-open】
    sh(root, "rm", "--cached", "-q", GATE_REL)
    sh(root, "commit", "-qm", "untrack gate")
    my_sha_ut = mod.blob_sha(str(root), str(gate))           # 文件仍在，工作区 blob 可算
    write_events(ledger, [])
    check("S-untracked", ct(str(root), my_sha_ut or "", num, str(ledger), ev0, [])[0], "REVIEW_REQUIRED")
    # 还原跟踪（文件加回 index＋提交），恢复干净跟踪态供后续场景
    sh(root, "add", "-A")
    sh(root, "commit", "-qm", "retrack gate")
    my_sha = mod.blob_sha(str(root), str(gate))

    # S-event-nosha：最近 gate 事件缺 checker_sha（前面有一条带 SHA 的更早事件，不得回退）→ REVIEW_REQUIRED【原 fail-open】
    write_events(ledger, [
        {"chapter": num, "event": "gate_pass", "detail": {"checker_sha": "000000000000"}},
        {"chapter": num, "event": "gate_pass", "detail": {}},
    ])
    check("S-event-nosha", ct(str(root), my_sha, num, str(ledger), ev0, [])[0], "REVIEW_REQUIRED")

    # S-event-oldsha：最近 gate 事件 checker_sha≠运行版且未重签 → REVIEW_REQUIRED
    write_events(ledger, [
        {"chapter": num, "event": "gate_pass", "detail": {"checker_sha": "ffffffffffff"}},
    ])
    check("S-event-oldsha", ct(str(root), my_sha, num, str(ledger), ev0, [])[0], "REVIEW_REQUIRED")

    print("\n=== rc 映射（finish）：PASS 0 / BLOCKED 1 / REVIEW_REQUIRED 2 ===")
    shutil.rmtree(tmp, ignore_errors=True)
    if all(results):
        print(f"ALL {len(results)} SCENARIOS PASS")
        return 0
    print(f"FAIL: {results.count(False)} of {len(results)}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
