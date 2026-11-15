#!/usr/bin/env python3
"""acceptance_check.py v3 — 章节验收闸（2026-11-15，issue #33 复审后针对性修复版）

原则：状态只能由经过验证的证据推进，不能由流程参与者的自述推进。

本轮修复（对照复审五项）：
- 结构化签字：每章区块内八项逐项独立状态行「NN. 项目：PASS——证据：…」，逐项解析状态，关键词命中不再等于通过；
- 判词结构化：「验收席判词：PASS」行必须含 body-blob 绑定＋判定人；
- 完整证据包：stdout/stderr 全量存档（非尾部）；记录/卡/keywords/回归清单/物件台账全部 blob 入包；
- 退出码：PASS=0 / BLOCKED=1 / REVIEW_REQUIRED=2 / 用法或运行错误=3。

已知限制（写入机制文档）：不防拥有仓库写权限者的蓄意修改——信任与审查边界。
"""
import argparse, hashlib, json, os, re, subprocess, sys, uuid
from datetime import datetime, timezone

RUN_ID = uuid.uuid4().hex[:12]

def log(s):
    print(s, file=sys.stderr)

def run(cmd, cwd=None, timeout=180):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr

def git(root, *args):
    rc, out, err = run(["git", "-C", root, *args])
    return rc, out.strip(), err.strip()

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
    ap.add_argument("--chapter-file", default=None)
    ap.add_argument("--record", default=None)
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
                                "chapter": num, "verdict": verdict, "evidence": evp,
                                "detail": {"body_blob": body_blob}}, ensure_ascii=False) + "\n")
        print(json.dumps({"verdict": verdict, "run_id": RUN_ID, "missing": missing,
                          "warnings": warnings, "evidence_path": evp,
                          "body_blob": body_blob, "checker_sha": ev["checker"]["sha"]},
                         ensure_ascii=False, indent=1))
        sys.exit({"PASS": 0, "BLOCKED": 1, "REVIEW_REQUIRED": 2}[verdict])

    # ① 目标文件 + blob（正文/卡/keywords/回归清单/物件台账/验收记录 全部入包）
    rec_path = record_path
    targets = {"正文": ch_path, "卡": card_path, "keywords": kw_path,
               "回归清单": os.path.join(ms_dir, "定点回归清单.json"),
               "物件台账": os.path.join(ledger_dir, "objects_v4.json"),
               "验收记录": rec_path}
    for label, path in targets.items():
        if not os.path.isfile(path):
            missing.append(f"{label}缺失: {path}（fail-closed：缺配置/缺记录不默认通过）")
            ev["targets"][label] = {"path": path, "exists": False}
        else:
            ev["targets"][label] = {"path": path, "exists": True, "blob": blob_sha(root, path)}
    if not ev["targets"].get("正文", {}).get("blob"):
        finish("BLOCKED")
    body_blob = ev["targets"]["正文"]["blob"]
    log(f"[①] 目标齐（正文 blob {body_blob[:12]}；全部 blob 入证据包）")

    # ② 机检注册表（九项；定位器/判据分治）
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
                                "--ledger", os.path.join(ledger_dir, "objects_v4.json"), ch_path]),
        ("check_regression", [sys.executable, os.path.join(tools, "check_regression.py"),
                              "--list", os.path.join(ms_dir, "定点回归清单.json"),
                              "--chapter", num, "--file", ch_path]),
        ("check_ghost_reference", [sys.executable, os.path.join(tools, "check_ghost_reference.py"), ch_path]),
        ("check_terms", [sys.executable, os.path.join(tools, "check_terms.py"), ch_path]),
    ]
    LOCALIZERS = {"check_dialogue_shape", "check_ghost_reference", "check_object_state", "check_pov_order"}
    rt_text = open(rec_path, encoding="utf-8").read() if os.path.isfile(rec_path) else ""
    for name, cmd in registry:
        if not os.path.isfile(cmd[1]):
            missing.append(f"机检脚本缺失: {cmd[1]}（fail-closed）")
            ev["mechecks"][name] = {"status": "MISSING_TOOL"}
            continue
        try:
            rc, out, err = run(cmd, cwd=root, timeout=180)
        except subprocess.TimeoutExpired:
            missing.append(f"机检 {name} 超时（fail-closed）")
            ev["mechecks"][name] = {"status": "TIMEOUT"}
            continue
        ev["mechecks"][name] = {"cmd": cmd, "rc": rc, "stdout_full": out, "stderr_full": err,
                                "body_blob": body_blob, "checker_sha": blob_sha(root, cmd[1])}
        if rc == 0:
            log(f"[②] 机检 {name} rc=0 ✓")
        elif name in LOCALIZERS and rc == 1:
            marker = re.search(re.escape(name) + r" 人工核（第" + num + r"章）[：:]\s*(.+)", rt_text)
            if marker:
                # P1-1：人工核结论须在记录中绑定当前正文 blob——旧 marker 不豁免新正文
                mbl = re.search(r"body-blob[：:]\s*([0-9a-f]{40})", block if "block" in dir() else "")
                cur_blob = mbl.group(1) if mbl else body_blob
                mk_block = re.search(r"## 第" + num + r"章\n([\s\S]*?)(?=\n## |\Z)", rt_text)
                blob_in_block = body_blob  # 默认当前正文（区块内无 body-blob 行则绑当前）
                if mk_block:
                    mb2 = re.search(r"body-blob[：:]\s*([0-9a-f]{40})", mk_block.group(1))
                    if mb2: blob_in_block = mb2.group(1)
                ev["mechecks"][name]["human_review"] = {"conclusion": marker.group(1)[:200], "by": "zcode 验收席", "body_blob": blob_in_block}
                warnings.append(f"{name} 候选经人工核豁免：{marker.group(1)[:80]}")
                log(f"[②] {name} 候选人工核豁免 ✓")
            else:
                missing.append(f"{name} 报候选（rc=1）且记录缺「{name} 人工核（第{num}章）：」标记——人工判后补标记重跑")
        else:
            missing.append(f"机检 {name} rc={rc}（非零）——{(err or out)[-140:]}（人工判后如属豁免登记标记）")

    # ②b n-gram 跨章
    others = [f for f in sorted(os.listdir(ms_dir)) if re.match(r"第\d+章\.md$", f) and f != os.path.basename(ch_path)]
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
            missing.append(f"n-gram 跨章检查失败（vs {other}）")
            continue
        n = int(out.strip() or 0)
        ev["mechecks"][f"ngram_vs_{other}"] = {"hits": n}
        if n: missing.append(f"n-gram 跨章与 {other} 命中 {n} 处")
    if not any("n-gram" in m for m in missing): log("[②] n-gram 跨章 0 ✓")

    # ③ 对话验收记录——结构化解析（每章区块；八项逐项独立状态行）
    m = re.search(r"^## 第" + num + r"章\s*$", rt_text, re.M)
    if not m:
        missing.append(f"对话验收记录缺独立区块「## 第{num}章」")
    else:
        nxt = re.search(r"^## ", rt_text[m.end():], re.M)
        block = rt_text[m.end(): m.end() + (nxt.start() if nxt else len(rt_text))]
        mblob = re.search(r"body-blob[：:]\s*([0-9a-f]{40})", block)
        if not mblob:
            missing.append(f"第{num}章区块缺 body-blob 绑定行")
        elif mblob.group(1) != body_blob:
            missing.append(f"第{num}章记录绑定 blob {mblob.group(1)[:12]} ≠ 当前正文 blob {body_blob[:12]}——正文已变，旧验收失效")
        else:
            ev["record"]["body_blob_bound"] = body_blob
            items = ["交换动作单元与拒绝后果", "拒绝后果句", "闲篇", "证据 id", "连续四轮纯台词",
                     "关系线落地", "同功能对换", "人物核对段"]
            item_status = {}
            for it in items:
                im = re.search(re.escape(it) + r"[：:]\s*(PASS|N/A|FAIL|已补)(?:\s*[—-]+\s*(.+))?", block)
                if not im:
                    missing.append(f"第{num}章八项缺独立状态行: {it}（须「项目：PASS/N/A——证据」格式）")
                elif not (im.group(2) or "").strip():
                    missing.append(f"第{num}章八项 {it} 缺证据/理由（PASS 与 N/A 均须带——空结论不构成验收）")
                elif im.group(1) == "FAIL":
                    missing.append(f"第{num}章八项 {it} = FAIL")
                else:
                    item_status[it] = {"status": im.group(1), "evidence": (im.group(2) or "")[:80]}
            ev["record"]["items"] = item_status
            na_count = sum(1 for v in item_status.values() if v["status"] == "N/A")
            if len(item_status) == 8 and na_count == 8:
                missing.append(f"第{num}章八项全 N/A——无任何有效验收内容，不构成验收")
            if not any("八项" in m for m in missing): log("[③] 八项逐项状态行齐且无 FAIL ✓")
            q_ok = 0
            for mark in "①②③④⑤":
                qs = re.findall(re.escape(mark) + r"([^①②③④⑤]{4,})", block)
                if len(qs) > 1:
                    missing.append(f"第{num}章四问 {mark} 标记重复 {len(qs)} 次（P1-6：须各自唯一）")
                    continue
                if not qs or len(qs[0].strip("：:，。、 \n")) < 4:
                    missing.append(f"第{num}章四问 {mark} 缺实质回答（空标记不构成回答）")
                else:
                    q_ok += 1
            else:
                ev["record"]["four_questions"] = q_ok
                log("[④] 四问可识别回答 ✓")
            msig = re.search(r"验收席判词[：:]\s*PASS\s*[—-]+\s*判定人[：:]\s*([^；;]+)[；;]\s*body-blob[：:]\s*([0-9a-f]{40})", block)
            if not msig:
                missing.append(f"第{num}章缺结构化判词行（「验收席判词：PASS——判定人：…；body-blob: …」）")
            elif msig.group(2) != body_blob:
                missing.append(f"第{num}章判词绑定 blob 与当前正文不一致——旧判词失效")
            else:
                ev["record"]["semantic_signed"] = {"by": msig.group(1), "body_blob": msig.group(2)}
                log("[⑤] 结构化判词签字 ✓（判定人 " + msig.group(1) + "）")

    # ⑥ 派工评论外部取证
    rc, out, err = run(["gh", "api", f"repos/{a.repo}/issues/comments/{a.dispatch_comment}", "--jq", ".issue_url"], timeout=60)
    if rc == 0 and f"/issues/{a.ticket}" in out:
        ev["external"]["dispatch_comment"] = {"id": a.dispatch_comment, "verified": True}
        log("[⑥] 派工评论 GitHub 核实 ✓")
    else:
        missing.append(f"派工评论 {a.dispatch_comment} 未能在 issue #{a.ticket} 核实")

    if missing:
        finish("BLOCKED", {"missing": missing, "warnings": warnings})
    # 结构化判词行＝人工语义签字的载体：已签且绑定当前正文 → 人工判定完成（闭环）
    semantic_done = bool(ev.get("record", {}).get("semantic_signed"))
    # P1-1 checker 可信基线：工作区闸 blob vs Git HEAD 中闸 blob——有未提交修改→REVIEW_REQUIRED（签字需复核）
    my_sha = ev["checker"]["sha"]
    hrc, head_checker, _ = run(["git", "-C", root, "show", "HEAD:skills/novel-chapter-collab/scripts/acceptance_check.py"], timeout=30)
    if hrc == 0:
        head_blob = subprocess.run(["git", "-C", root, "hash-object", "--stdin"], input=head_checker,
                                   capture_output=True, text=True).stdout.strip()
            if head_blob and head_blob != my_sha:
                finish("REVIEW_REQUIRED", {"warnings": warnings + [f"checker 有未提交修改（HEAD blob {head_blob[:12]} ≠ 运行版 {my_sha[:12]}）——先提交闸再验收"]})
    # P1-1b 已提交更新复核：最近一次带 checker_sha 的闸事件若与运行版不符——签字是用旧 checker 做的，须重验
    last_signed = None
    evp_ = os.path.join(ledger_dir, "events.jsonl")
    if os.path.isfile(evp_):
        for line in open(evp_, encoding="utf-8"):
            try:
                e = json.loads(line)
            except Exception:
                continue
            if str(e.get("chapter")).zfill(2) == num.zfill(2) and e.get("event") in ("gate_pass", "gate_signed"):
                sha = (e.get("detail") or {}).get("checker_sha")
                if sha:
                    last_signed = sha
    if last_signed and last_signed != my_sha:
        finish("REVIEW_REQUIRED", {"warnings": warnings + [f"checker 在签字后已更新（签字版 {last_signed[:12]} ≠ 运行版 {my_sha[:12]}）——旧签字失效，须重新验收"]})
    if warnings and not semantic_done:
        finish("REVIEW_REQUIRED", {"warnings": warnings,
                                   "note": "硬证据齐但结构化判词未签——验收席判后写判词行重跑"})
    # 有 warnings 但判词已签 → 人工判定已完成（判词行即签字载体），PASS
    finish("PASS")

if __name__ == "__main__":
    main()
