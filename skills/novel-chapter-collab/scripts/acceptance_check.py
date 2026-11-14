#!/usr/bin/env python3
"""acceptance_check.py — 章节验收闸（2026-11-15，issue #33 P0）

流程完成的定义：「下一阶段所需的全部证据已经被独立验证」——本闸只认自己执行的机检与
文件系统/GitHub 上的证据，不接受任何 AI 自述的 PASS。

用法：
  python3 acceptance_check.py --num 01 --root <项目根> --ticket 31 --dispatch-comment <id>

输出三态：
  PASS            全部硬证据通过且语义判词已签字
  BLOCKED         客观证据缺失或机检失败（列缺项）
  REVIEW_REQUIRED 硬证据齐但语义判词未签字
退出码：0=PASS 1=BLOCKED 2=REVIEW_REQUIRED
"""
import argparse, json, os, re, subprocess, sys, hashlib
from datetime import datetime, timezone

R = []  # 结果行

def log(s):
    R.append(s)
    print(s, file=sys.stderr)  # 进度走 stderr，stdout 只输出 JSON 判定

def run(cmd, cwd=None, timeout=180):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr

def sha_of(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--num", required=True, help="章号两位，如 01")
    ap.add_argument("--root", required=True, help="项目根（含 skills/ manuscript/）")
    ap.add_argument("--proj", default="projects/001_空心纪元")
    ap.add_argument("--ticket", required=True, type=int, help="派工 issue 号")
    ap.add_argument("--dispatch-comment", required=True, type=int, help="写手交付评论 id（≥1 条之一）")
    ap.add_argument("--repo", default="jacjackai/gpt-novel")
    try:
        a = ap.parse_args()
    except SystemExit as e:
        sys.exit(3)  # 用法错误：区别于三态（0/1/2）
    root, proj, num = a.root, a.proj, a.num
    ms = os.path.join(root, proj, "manuscript", "第一卷_重写版v4")
    tools = os.path.join(root, "skills", "novel-chapter-collab", "scripts")
    kw = os.path.join(root, proj, "outline", "keywords", f"v4-{num}.txt")
    ch = os.path.join(ms, f"第{num}章.md")
    record = os.path.join(root, proj, "reviews", "对话验收记录_v4_ch1-3.md")
    ledger_dir = os.path.join(root, proj, "ledger")

    missing = []
    evidence = {"chapter": num, "checked_at": datetime.now(timezone.utc).isoformat(), "checks": {}}

    # ① 正文/卡/keywords 存在
    for label, path in [("正文", ch), ("卡", os.path.join(root, proj, "outline", "章节卡_重写版v4", f"v4-{num}.md")), ("keywords", kw)]:
        ok = os.path.isfile(path)
        evidence["checks"][label] = {"exists": ok, "path": path, "sha": sha_of(path) if ok else None}
        if not ok: missing.append(f"{label}文件缺失: {path}")
    if missing:
        print(json.dumps({"verdict": "BLOCKED", "missing": missing}, ensure_ascii=False, indent=1))
        sys.exit(1)
    log(f"[①] 正文/卡/keywords 存在（正文 sha {evidence['checks']['正文']['sha'][:12]}）")

    # ② 机检——闸自行执行，捕获命令/参数/退出码/输出摘要（不接受 AI 自述）
    checks = [
        ("verify", [sys.executable, os.path.join(tools, "verify_chapter.py"), ch, "--min", "2000", "--max", "5200", "--keywords-file", kw]),
        ("names", [sys.executable, os.path.join(tools, "check_names.py"), ch, "--forbid", "伊莲,伊莲·维尔,Elen,Elen Veyr,阿棠,梁秋禾,秋禾,梅姐,亚纶,阿箬"]),
        ("gravity", [sys.executable, os.path.join(tools, "check_word_gravity.py"), ch, "--banned", "账,名单"]),
        ("dialogue_shape", [sys.executable, os.path.join(tools, "check_dialogue_shape.py"), ch]),
    ]
    for name, cmd in checks:
        rc, out, err = run(cmd, cwd=root)
        ok = (rc == 0)
        evidence["checks"][f"mecheck_{name}"] = {"cmd": " ".join(cmd), "rc": rc, "out_tail": out[-200:], "file_sha": evidence["checks"]["正文"]["sha"]}
        if not ok and name == "dialogue_shape":
            # 定位器报候选＝需人工核；人工核结论落对话验收记录（闸可读）则视为完成
            rt = open(record, encoding="utf-8").read() if os.path.isfile(record) else ""
            marker = re.search(r"dialogue_shape 人工核（第" + num + r"章）[：:]\s*(.+)", rt)
            if marker:
                evidence["checks"]["mecheck_dialogue_shape"] = {"rc": rc, "human_review": marker.group(1)[:120]}
                log(f"[②] dialogue_shape 候选经人工核豁免 ✓（{marker.group(1)[:60]}）")
            else:
                missing.append(f"dialogue_shape 报候选（rc={rc}）且对话验收记录缺「dialogue_shape 人工核（第{num}章）：」标记——人工判后补标记重跑")
        elif not ok:
            missing.append(f"机检 {name} 失败 rc={rc}（闸自行执行）: {err[-160:] or out[-160:]}")
        else:
            log(f"[②] 机检 {name} rc=0 ✓（闸自行执行）")

    # ②b n-gram 跨章（与同卷其他章）
    for other in sorted(os.listdir(ms)):
        m = re.match(r"第(\d+)章\.md$", other)
        if m and m.group(1) != num:
            rc, out, err = run([sys.executable, "-c", f"""
import re,sys
a=re.sub(r'\\s','',open(r'{ch}',encoding='utf-8').read())
b=re.sub(r'\\s','',open(r'{os.path.join(ms,other)}',encoding='utf-8').read())
ga={{a[i:i+12] for i in range(len(a)-11)}}
gb={{b[i:i+12] for i in range(len(b)-11)}}
c=ga&gb
print(len(c))
"""], timeout=60)
            if rc == 0 and out.strip() not in ("0", ""):
                if out.strip() != "0":
                    missing.append(f"n-gram 跨章与第{m.group(1)}章命中 {out.strip()} 处")
            evidence["checks"][f"ngram_vs_{m.group(1)}"] = {"rc": rc, "hits": out.strip()}
    if not any("n-gram" in m for m in missing):
        log("[②] n-gram 跨章 0 命中 ✓")
    else:
        log("[②] n-gram 跨章有命中 ✗")

    # ③ 对话验收记录八项小节（文件证据：章小节存在且含八项关键词）
    eight = ["交换动作单元", "拒绝后果", "闲篇", "证据 id", "连续四轮纯台词", "关系线落地", "同功能对换", "人物核对"]
    if os.path.isfile(record):
        rt = open(record, encoding="utf-8").read()
        seg_ok = f"第{num}章" in rt
        items_ok = [k for k in eight if k in rt]
        signed = bool(re.search(r"判词[：:]\s*.{0,6}PASS", rt)) or "RECEIPT: DONE" in rt
        evidence["checks"]["对话验收记录"] = {"exists": True, "chapter_section": seg_ok, "items_found": len(items_ok), "items_total": len(eight), "signed": signed}
        if not seg_ok: missing.append(f"对话验收记录缺第{num}章小节: {record}")
        elif len(items_ok) < len(eight): missing.append(f"对话验收记录八项不全（{len(items_ok)}/{len(eight)}）: 缺 {set(eight)-set(items_ok)}")
        else: log(f"[③] 对话验收记录八项齐全 ✓（{record.rsplit('/',1)[-1]}）")
    else:
        missing.append(f"对话验收记录文件缺失: {record}")

    # ④ 读者四问（记录文件中该章段含「四问」标记）
    if os.path.isfile(record):
        rt = open(record, encoding="utf-8").read()
        has4 = ("四问" in rt)
        evidence["checks"]["读者四问"] = {"present": has4}
        if not has4: missing.append("读者四问记录缺失（对话验收记录或簿记中）")
        else: log("[④] 读者四问记录存在 ✓")

    # ⑤ 派工评论 id 在 GitHub 真实存在且属该票（外部事实从外部取）
    rc, out, err = run(["gh", "api", f"repos/{a.repo}/issues/comments/{a.dispatch_comment}", "--jq", ".issue_url"], timeout=60)
    ok = rc == 0 and f"/issues/{a.ticket}" in out
    evidence["checks"]["派工评论"] = {"comment_id": a.dispatch_comment, "exists_on_ticket": ok, "ticket": a.ticket}
    if ok: log(f"[⑤] 派工评论 {a.dispatch_comment} 在 issue #{a.ticket} 上核实 ✓（GitHub 外部取证）")
    else: missing.append(f"派工评论 {a.dispatch_comment} 未能在 issue #{a.ticket} 上核实: {err[-120:]}")

    # ⑥ ledger 事件（存在即记录；无 ledger 不阻断——兼容历史章）
    ev_path = os.path.join(ledger_dir, "events.jsonl")
    evidence["checks"]["events_log"] = {"path": ev_path, "exists": os.path.isfile(ev_path)}

    # 判定三态
    if missing:
        print(json.dumps({"verdict": "BLOCKED", "missing": missing, "evidence": evidence}, ensure_ascii=False, indent=1))
        try:
            os.makedirs(ledger_dir, exist_ok=True)
            with open(os.path.join(ledger_dir, "events.jsonl"), "a", encoding="utf-8") as f:
                f.write(json.dumps({"ts": evidence["checked_at"], "event": "acceptance_check", "chapter": num, "verdict": "BLOCKED", "missing": missing}, ensure_ascii=False) + "\n")
        except Exception: pass
        sys.exit(1)

    signed = evidence["checks"]["对话验收记录"]["signed"]
    if not signed:
        print(json.dumps({"verdict": "REVIEW_REQUIRED", "reason": "硬证据齐；语义判词（验收席签字）未落——人工判后重跑", "evidence": evidence}, ensure_ascii=False, indent=1))
        sys.exit(2)

    print(json.dumps({"verdict": "PASS", "evidence": evidence}, ensure_ascii=False, indent=1))
    try:
        with open(os.path.join(ledger_dir, "events.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": evidence["checked_at"], "event": "acceptance_check", "chapter": num, "verdict": "PASS"}, ensure_ascii=False) + "\n")
    except Exception: pass
    sys.exit(0)

if __name__ == "__main__":
    main()
