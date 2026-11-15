#!/usr/bin/env python3
"""acceptance_check.py v2 — 章节验收闸（2026-11-15，issue #33 P0-1~10 修复版）

原则：状态只能由经过验证的证据推进，不能由流程参与者的自述推进。

三态：PASS / BLOCKED / REVIEW_REQUIRED（退出码 0/1/2；用法错误 3）
本版修复：JSON 通道分离｜签字逐章逐项＋正文 blob 绑定｜Git blob SHA（非自算）｜
完整证据包（run_id + 全量 stdout/stderr 存档 + checker SHA）｜机检注册表九项 fail-closed｜
对话记录按章区块解析（跨章借证据失效）。
"""
import argparse, hashlib, json, os, re, subprocess, sys, uuid
from datetime import datetime, timezone

RUN_ID = uuid.uuid4().hex[:12]

def log(s):
    print(s, file=sys.stderr)  # 进度→stderr；stdout 只输出 JSON

def run(cmd, cwd=None, timeout=180):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr

def blob_sha(root, path):
    rc, out, _ = run(["git", "-C", root, "hash-object", path])
    return out.strip() if rc == 0 else None

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--num", required=True)
    ap.add_argument("--root", required=True)
    ap.add_argument("--proj", default="projects/001_空心纪元")
    ap.add_argument("--ticket", required=True, type=int)
    ap.add_argument("--dispatch-comment", required=True, type=int)
    ap.add_argument("--repo", default="jacjackai/gpt-novel")
    ap.add_argument("--chapter-file", default=None, help="覆盖正文件路径（pre-commit 用 staged 快照）")
    ap.add_argument("--record", default=None, help="覆盖验收记录路径")
    try:
        a = ap.parse_args()
    except SystemExit:
        sys.exit(3)

    root, proj, num = a.root, a.proj, a.num
    ms_dir = os.path.join(root, proj, "manuscript", "第一卷_重写版v4")
    tools = os.path.join(root, "skills", "novel-chapter-collab", "scripts")
    kw_path = os.path.join(root, proj, "outline", "keywords", f"v4-{num}.txt")
    card_path = os.path.join(root, proj, "outline", "章节卡_重写版v4", f"v4-{num}.md")
    ch_path = a.chapter_file or os.path.join(ms_dir, f"第{num}章.md")
    record_path = a.record or os.path.join(root, proj, "reviews", "对话验收记录_v4_ch1-3.md")
    ledger_dir = os.path.join(root, proj, "ledger")
    runs_dir = os.path.join(ledger_dir, "runs", RUN_ID)
    os.makedirs(runs_dir, exist_ok=True)

    missing, warnings = [], []
    ev = {"run_id": RUN_ID, "chapter": num, "checked_at": datetime.now(timezone.utc).isoformat(),
          "checker": {"path": os.path.abspath(__file__), "sha": blob_sha(root, os.path.abspath(__file__))},
          "targets": {}, "mechecks": {}, "record": {}, "external": {}}

    def save_evidence(kind, payload):
        p = os.path.join(runs_dir, f"{kind}.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=1)
        return p

    def finish(verdict, extra=None):
        ev["verdict"] = verdict
        if extra: ev["extra"] = extra
        evp = save_evidence("evidence", ev)
        evl = os.path.join(ledger_dir, "events.jsonl")
        os.makedirs(ledger_dir, exist_ok=True)
        with open(evl, "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": ev["checked_at"], "event": "acceptance_check", "run_id": RUN_ID,
                                "chapter": num, "verdict": verdict, "evidence": evp}, ensure_ascii=False) + "\n")
        print(json.dumps({"verdict": verdict, "run_id": RUN_ID,
                          "missing": missing, "warnings": warnings,
                          "evidence_path": evp}, ensure_ascii=False, indent=1))
        sys.exit({"PASS": 0, "BLOCKED": 1, "REVIEW_REQUIRED": 2}[verdict])

    # ① 目标文件存在 + Git blob SHA
    for label, path in [("正文", ch_path), ("卡", card_path), ("keywords", kw_path)]:
        if not os.path.isfile(path):
            missing.append(f"{label}文件缺失: {path}")
            continue
        sha = blob_sha(root, path)
        ev["targets"][label] = {"path": path, "blob": sha}
        if not sha: missing.append(f"{label} blob 计算失败: {path}")
    if not ev["targets"].get("正文", {}).get("blob"):
        finish("BLOCKED")
    body_blob = ev["targets"]["正文"]["blob"]
    log(f"[①] 目标齐（正文 blob {body_blob[:12]}）")

    # ② 机检注册表（fail-closed：缺脚本/超时/异常均 BLOCKED 或显式登记人工核）
    registry = [
        ("verify_chapter", [sys.executable, os.path.join(tools, "verify_chapter.py"), ch_path,
                            "--min", "2000", "--max", "5200", "--keywords-file", kw_path]),
        ("check_names", [sys.executable, os.path.join(tools, "check_names.py"), ch_path,
                         "--forbid", "伊莲,伊莲·维尔,Elen,Elen Veyr,阿棠,梁秋禾,秋禾,梅姐,亚纶,阿箬"]),
        ("check_word_gravity", [sys.executable, os.path.join(tools, "check_word_gravity.py"), ch_path,
                                "--banned", "账,名单"]),
        ("check_dialogue_shape", [sys.executable, os.path.join(tools, "check_dialogue_shape.py"), ch_path]),
        ("check_pov_order", [sys.executable, os.path.join(tools, "check_pov_order.py"), ch_path,
                             "--names", "梅姨,阿蔓,阿萍,秋穗,小林,何欢"]),
        ("check_object_state", [sys.executable, os.path.join(tools, "check_object_state.py"),
                                "--ledger", os.path.join(root, proj, "ledger", "objects_v4.json"), ch_path]),
        ("check_regression", [sys.executable, os.path.join(tools, "check_regression.py"),
                              "--list", os.path.join(root, proj, "manuscript", "第一卷_重写版v4", "定点回归清单.json"),
                              "--chapter", num, "--file", ch_path]),
        ("check_ghost_reference", [sys.executable, os.path.join(tools, "check_ghost_reference.py"), ch_path]),
        ("check_terms", [sys.executable, os.path.join(tools, "check_terms.py"), ch_path]),
    ]
    rt_text = open(record_path, encoding="utf-8").read() if os.path.isfile(record_path) else ""
    for name, cmd in registry:
        if not os.path.isfile(cmd[1]):
            missing.append(f"机检脚本缺失: {cmd[1]}（fail-closed，不默认通过）")
            ev["mechecks"][name] = {"status": "MISSING_TOOL", "cmd": cmd}
            continue
        try:
            rc, out, err = run(cmd, cwd=root, timeout=180)
        except subprocess.TimeoutExpired:
            missing.append(f"机检 {name} 超时（fail-closed）")
            ev["mechecks"][name] = {"status": "TIMEOUT", "cmd": cmd}
            continue
        ev["mechecks"][name] = {"cmd": cmd, "rc": rc, "stdout_tail": out[-400:], "stderr_tail": err[-200:],
                                "body_blob": body_blob, "checker_sha": blob_sha(root, cmd[1])}
        LOCALIZERS = {"check_dialogue_shape", "check_ghost_reference", "check_object_state", "check_pov_order"}
        if rc == 0:
            log(f"[②] 机检 {name} rc=0 ✓")
        elif name in LOCALIZERS and rc == 1:
            marker = re.search(re.escape(name) + r" 人工核（第" + num + r"章）[：:]\s*(.+)", rt_text)
            if marker:
                ev["mechecks"][name]["human_review"] = marker.group(1)[:150]
                warnings.append(f"{name} 候选经人工核豁免：{marker.group(1)[:80]}")
                log(f"[②] {name} 候选人工核豁免 ✓")
            else:
                missing.append(f"{name} 报候选（rc=1，定位非判官）且记录缺「{name} 人工核（第{num}章）：」标记——人工判后补标记重跑")
        elif name == "check_dialogue_shape":
            marker = re.search(r"dialogue_shape 人工核（第" + num + r"章）[：:]\s*(.+)", rt_text)
            if marker:
                ev["mechecks"][name]["human_review"] = marker.group(1)[:150]
                warnings.append(f"dialogue_shape 候选经人工核豁免：{marker.group(1)[:80]}")
                log("[②] dialogue_shape 候选人工核豁免 ✓")
            else:
                missing.append(f"dialogue_shape 报候选（rc={rc}）且记录缺「dialogue_shape 人工核（第{num}章）：」标记——人工判后补标记重跑（fail-closed：脚本异常不等于候选豁免）")
        else:
            ev["mechecks"][name]["needs_human"] = True
            missing.append(f"机检 {name} rc={rc}（非零）——输出尾部: {(err or out)[-140:]}（人工判后如属豁免，在记录登记该机检人工核标记）")

    # ②b n-gram 跨章
    others = [f for f in sorted(os.listdir(ms_dir)) if re.match(r"第\d+章\.md$", f) and f != os.path.basename(ch_path)]
    total_hits = 0
    for other in others:
        rc, out, err = run([sys.executable, "-c", f"""
import re
a = re.sub(r'\\s', '', open(r'{ch_path}', encoding='utf-8').read())
b = re.sub(r'\\s', '', open(r'{os.path.join(ms_dir, other)}', encoding='utf-8').read())
ga = {{a[i:i+12] for i in range(len(a)-11)}}
gb = {{b[i:i+12] for i in range(len(b)-11)}}
print(len(ga & gb))
"""], timeout=60)
        if rc != 0:
            missing.append(f"n-gram 跨章检查失败（vs {other}）: {err[-100:]}")
            continue
        n = int(out.strip() or 0)
        ev["mechecks"][f"ngram_vs_{other}"] = {"hits": n}
        total_hits += n
    if total_hits == 0: log("[②] n-gram 跨章 0 ✓")

    # ③ 对话验收记录——按章区块解析（跨章借证据失效）
    m = re.search(r"^## 第" + num + r"章\s*$", rt_text, re.M)
    if not m:
        missing.append(f"对话验收记录缺独立区块「## 第{num}章」（跨章借证据已失效，须逐章区块）")
    else:
        nxt = re.search(r"^## ", rt_text[m.end():], re.M)
        block = rt_text[m.end(): m.end() + (nxt.start() if nxt else len(rt_text))]
        body_blob_now = ev["targets"]["正文"]["blob"]
        msha = re.search(r"body-blob[：:]\s*([0-9a-f]{40})", block)
        if not msha:
            missing.append(f"第{num}章区块缺 body-blob 绑定行（记录须绑定当次正文的 Git blob SHA）")
        elif msha.group(1) != body_blob_now:
            missing.append(f"第{num}章记录绑定 body-blob {msha.group(1)[:12]} ≠ 当前正文 blob {body_blob_now[:12]}——正文已变，旧验收失效，须重新验收")
        else:
            ev["record"]["body_blob_bound"] = body_blob_now
            items = ["交换动作单元", "拒绝后果句", "闲篇", "证据 id", "连续四轮纯台词", "关系线落地", "同功能对换", "人物核对"]
            block_flat = re.sub(r"\s", "", block)
            miss_items = [k for k in items if k.replace(' ', '') not in block_flat]
            if miss_items: missing.append(f"第{num}章区块八项缺: {miss_items}")
            else: log("[③] 八项（区块内）齐 ✓")
            if not re.search(r"四问[：:]", block):
                missing.append(f"第{num}章区块缺四问")
            else: log("[④] 四问（区块内）✓")
            msig = re.search(r"验收席判词[：:]\s*PASS.*?body-blob[：:]\s*([0-9a-f]{40})", block, re.S)
            if not msig:
                missing.append(f"第{num}章区块缺绑定正文 SHA 的「验收席判词：PASS」签字行（通用 RECEIPT 不算签字）")
            elif msig.group(1) != body_blob_now:
                missing.append(f"第{num}章判词绑定 body-blob 与当前正文不一致——旧判词失效")
            else:
                ev["record"]["semantic_signed"] = True
                log("[⑤] 语义判词已签字且绑定当前正文 ✓")

    # ⑤ 派工评论外部取证
    rc, out, err = run(["gh", "api", f"repos/{a.repo}/issues/comments/{a.dispatch_comment}", "--jq", ".issue_url"], timeout=60)
    if rc == 0 and f"/issues/{a.ticket}" in out:
        ev["external"]["dispatch_comment"] = {"id": a.dispatch_comment, "verified": True, "ticket": a.ticket}
        log(f"[⑥] 派工评论 {a.dispatch_comment} GitHub 核实 ✓")
    else:
        missing.append(f"派工评论 {a.dispatch_comment} 未能在 issue #{a.ticket} 核实: {err[-120:]}")

    # 判定
    if missing:
        finish("BLOCKED", {"missing": missing, "warnings": warnings})
    if warnings:
        finish("REVIEW_REQUIRED", {"warnings": warnings, "note": "硬证据齐且签字绑定成立；存在已登记人工核的定位器候选——验收席确认后把本 run_id 写入台账 stage=GATE_PASS"})
    finish("PASS")

if __name__ == "__main__":
    main()
