#!/usr/bin/env python3
"""acceptance_check.py v3 — 章节验收闸（2026-11-15 修订版；历史出处见 archive）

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

def checker_trust_p11(root, my_sha, num, ledger_dir, ev, warnings):
    """P1-1/P1-1b 闸可信基线（P0LIFT ③，GPT #37 判词 2026-11-16：两处 fail-open 分支改 fail-closed）。

    返回 (verdict, extra)：verdict ∈ {"BLOCKED","REVIEW_REQUIRED",None}；None＝基线干净可继续。
    抽出为模块级函数以便回归件（regression_p0lift.py）直接 import 调用真实逻辑，不复制判据。
      a. 运行版 SHA 为空（blob_sha 计算失败）→ BLOCKED
      b. HEAD 基线不可读（git show 失败／闸未跟踪／无 HEAD）→ REVIEW_REQUIRED（原 fail-open：静默跳过）
      c. HEAD blob 为空 → REVIEW_REQUIRED（原 fail-open：静默跳过）
      d. HEAD blob ≠ 运行版（未提交修改）→ REVIEW_REQUIRED
      e. 本章最近一条 gate_pass/gate_signed 缺/空 checker_sha → REVIEW_REQUIRED（原 fail-open：回退用更早事件 SHA）
      f. 最近一条 checker_sha ≠ 运行版 且未以当前版重签 → REVIEW_REQUIRED
    """
    checker_rel = os.path.relpath(os.path.abspath(__file__), root)
    if not my_sha:
        return "BLOCKED", {"missing": ["运行版闸 sha 为空（blob_sha 计算失败）——无法核验闸可信性"], "warnings": warnings}
    hrc, head_checker, _ = run(["git", "-C", root, "show", "HEAD:" + checker_rel], timeout=30)
    if hrc != 0:
        return "REVIEW_REQUIRED", {"warnings": warnings + [f"HEAD 闸基线不可读（git show HEAD:{checker_rel} rc={hrc}）——闸未跟踪或无 HEAD，无法核验闸可信性；须在干净的已跟踪提交态下运行"]}
    head_blob = subprocess.run(["git", "-C", root, "hash-object", "--stdin"], input=head_checker,
                               capture_output=True, text=True).stdout.strip()
    if not head_blob:
        return "REVIEW_REQUIRED", {"warnings": warnings + ["HEAD 闸 blob 为空——无法核验闸可信性"]}
    if head_blob != my_sha:
        return "REVIEW_REQUIRED", {"warnings": warnings + [f"checker 有未提交修改（HEAD blob {head_blob[:12]} ≠ 运行版 {my_sha[:12]}）——先提交闸再验收"]}
    # 事件扫描：锁定「本章最近一条 gate_pass/gate_signed」——不是「最近一条带 SHA 的」
    latest_gate = None      # None＝本章尚无 gate 事件
    latest_sha = None       # 最近一条的 checker_sha；""＝事件在但无 SHA
    evp_ = os.path.join(ledger_dir, "events.jsonl")
    if os.path.isfile(evp_):
        for line in open(evp_, encoding="utf-8"):
            try:
                e = json.loads(line)
            except Exception:
                continue
            if str(e.get("chapter")).zfill(2) == num.zfill(2) and e.get("event") in ("gate_pass", "gate_signed"):
                latest_gate = e
                latest_sha = (e.get("detail") or {}).get("checker_sha") or ""
    if latest_gate is not None and not latest_sha:
        return "REVIEW_REQUIRED", {"warnings": warnings + ["本章最近一条 gate 事件缺 checker_sha——无法判定签字所用 checker 版本，不得回退更早事件；以当前闸版重签后重跑"]}
    if latest_sha and latest_sha != my_sha:
        sig_ck = ev.get("record", {}).get("semantic_signed", {}).get("checker", "")
        if sig_ck and my_sha.startswith(sig_ck[:12]):
            log("[⑦] checker 更新后判词已按当前版重签（" + sig_ck[:12] + "）✓")
            return None, None
        return "REVIEW_REQUIRED", {"warnings": warnings + [f"checker 在签字后已更新（签字版 {latest_sha[:12]} ≠ 运行版 {my_sha[:12]}）——旧签字失效，判词行须带 checker 字段以当前版重签后重跑"]}
    return None, None

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--num", required=True)
    ap.add_argument("--root", required=True)
    ap.add_argument("--config", default=None, help="项目管线配置（pipeline_config.json）；缺省自动搜 <root>/projects/*/ledger/pipeline_config.json，多份或缺失→fail-closed 报未配置（项目专属值全部外置，通用层不带任何作品默认值）")
    ap.add_argument("--ticket", type=int, default=None, help="缺省取 config.ticket")
    ap.add_argument("--dispatch-comment", required=True, type=int)
    ap.add_argument("--repo", default=None, help="缺省取 config.repo")
    ap.add_argument("--chapter-file", default=None)
    ap.add_argument("--record", default=None)
    try:
        a = ap.parse_args()
    except SystemExit as e:
        sys.exit(0 if e.code in (0, None) else 3)  # --help 返回 0，参数错才 3

    import glob as _glob
    if a.config:
        cfg_path = a.config if os.path.isabs(a.config) else os.path.join(a.root, a.config)
        if not os.path.isfile(cfg_path):
            log("[×] 未配置：--config 指定文件不存在 " + cfg_path); sys.exit(3)
    else:
        cands = _glob.glob(os.path.join(a.root, "projects", "*", "ledger", "pipeline_config.json"))
        if len(cands) != 1:
            log("[×] 未配置：pipeline_config.json 自动搜索命中 %d 份（须唯一或显式 --config）：%s" % (len(cands), cands))
            sys.exit(3)
        cfg_path = cands[0]
    try:
        CFG = json.load(open(cfg_path, encoding="utf-8"))
    except Exception as ex:
        log("[×] 未配置：pipeline_config.json 不可读（%s）" % ex); sys.exit(3)
    for k in ("project", "repo", "manuscript_dir", "record_file", "forbid_names", "banned_words", "pov_names", "object_ledger", "regression_list"):
        if not CFG.get(k):
            log("[×] 未配置：config 缺必备字段 %s" % k); sys.exit(3)

    root, num = a.root, a.num
    proj = CFG["project"]
    repo = a.repo or CFG["repo"]
    ticket = a.ticket if a.ticket is not None else int(CFG.get("ticket", 0))
    if ticket <= 0:
        log("[×] 未配置：config.ticket 缺失（--ticket 亦未给）"); sys.exit(3)
    a.repo, a.ticket = repo, ticket
    ms_dir = os.path.join(root, proj, CFG["manuscript_dir"])
    # checker 只按「兄弟关系」找自己同一目录里的件——不经过数据根。拼
    # root/system/skills/<name>/scripts 会让安装位那份 acceptance_check 回手去跑仓库里
    # 的另一份源码（历史出处见 archive）；仓库根从此只用来定位作品数据。
    tools = os.path.dirname(os.path.abspath(__file__))
    try:
        num_i = int(num)
    except ValueError:
        log("[×] 未配置：--num 非数字（%s）" % num); sys.exit(3)
    kw_path = os.path.join(root, proj, CFG["keywords_file"].format(num=num_i))
    card_path = os.path.join(root, proj, CFG.get("card_dir", ""), CFG["card_file"].format(num=num_i))
    ch_path = a.chapter_file or os.path.join(ms_dir, CFG["chapter_file"].format(num=num_i))
    record_path = a.record or os.path.join(root, proj, CFG["record_file"])
    ledger_dir = os.path.join(root, proj, "ledger")
    runs_dir = os.path.join(ledger_dir, "runs", RUN_ID)
    os.makedirs(runs_dir, exist_ok=True)
    log("[config] " + os.path.relpath(cfg_path, root))
    log("[tools] " + tools)  # 落点一眼可见：跑的是哪一份 checker，不靠推断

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

    # ① 目标文件 + blob（正文/卡/keywords/回归清单/物件台账/验收记录 全部入包；路径全出 config）
    rec_path = record_path
    obj_ledger_path = os.path.join(ledger_dir, CFG["object_ledger"])
    regression_list_path = os.path.join(ms_dir, CFG["regression_list"])
    targets = {"正文": ch_path, "卡": card_path, "keywords": kw_path,
               "回归清单": regression_list_path,
               "物件台账": obj_ledger_path,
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

    # ② 机检注册表（九项；定位器/判据分治；词表/人名/字数全部出 config，通用层不带作品默认值）
    registry = [
        ("verify_chapter", [sys.executable, os.path.join(tools, "verify_chapter.py"), ch_path,
                            "--min", str(CFG.get("char_min", 2000)), "--max", str(CFG.get("char_max", 5200)),
                            "--keywords-file", kw_path]),
        ("check_names", [sys.executable, os.path.join(tools, "check_names.py"), ch_path,
                         "--forbid", CFG["forbid_names"]]),
        ("check_word_gravity", [sys.executable, os.path.join(tools, "check_word_gravity.py"), ch_path,
                                "--banned", CFG["banned_words"]]),
        ("check_dialogue_shape", [sys.executable, os.path.join(tools, "check_dialogue_shape.py"), ch_path]),
        ("check_pov_order", [sys.executable, os.path.join(tools, "check_pov_order.py"), ch_path,
                             "--names", CFG["pov_names"]]),
        ("check_object_state", [sys.executable, os.path.join(tools, "check_object_state.py"),
                                "--ledger", obj_ledger_path, ch_path]),
        ("check_regression", [sys.executable, os.path.join(tools, "check_regression.py"),
                              "--list", regression_list_path,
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
            # P1-5/P1-3（GPT 复审 6890413251）：marker 只认本章区块内；必含 结论/判定人/body-blob/checker/run 六字段，
            # 任一缺失或不匹配＝不豁免（fail-closed）。旧 marker（缺字段/跨章）一律失效。
            mk_block = re.search(r"## 第" + num + r"章\n([\s\S]*?)(?=\n## 第|\n## (?!第)|\Z)", rt_text)
            scope = mk_block.group(1) if mk_block else ""
            mkr = re.search(re.escape(name) + r" 人工核（第" + num + r"章）[：:][^\n]*", scope, re.M)
            if len(re.findall(re.escape(name) + r" 人工核（第" + num + r"章）[：:]", scope)) > 1:
                missing.append(f"{name} 人工核 marker 重复行（每定位器每章恰好一条）")
                continue
            if not mkr:
                missing.append(f"{name} 报候选（rc=1）且本章区块缺「{name} 人工核（第{num}章）：」标记——人工判后补标记重跑")
                continue
            line = mkr.group(0)
            conc = re.match(r"^[^：:]*[：:]\s*([^｜\n]*)", line).group(1).strip()
            mby = re.search(r"判定人[：:]\s*([^｜\n]+)", line)
            mb3 = re.search(r"body-blob[：:]\s*([0-9a-f]{40})", line)
            mck = re.search(r"checker[：:]\s*([0-9a-f]{12,40})", line)
            mrn = re.search(r"run[：:]\s*([0-9a-z]{12,40})", line)
            mloc = re.search(r"locator[：:]\s*([^｜\n]+)", line)
            errs = []
            if not conc: errs.append("结论为空")
            if not mby: errs.append("缺判定人字段")
            if not mb3: errs.append("缺 body-blob 字段")
            elif mb3.group(1) != body_blob: errs.append(f"body-blob {mb3.group(1)[:12]} ≠ 当前 {body_blob[:12]}")
            if not mck: errs.append("缺 checker 字段")
            elif mck.group(1) != ev["checker"]["sha"][:len(mck.group(1))]: errs.append(f"checker {mck.group(1)[:12]} ≠ 运行版 {ev['checker']['sha'][:12]}")
            if not mloc: errs.append("缺 locator 字段（候选定位，如 L行号）")
            # run 绑定（GPT 第四轮 6891018923）：marker.run 指向的 run 须与「该 run 的历史证据包」交叉核验——
            # 章号/正文 blob/checker sha/该定位器 rc=1 四件套，防随意借用本章其他历史 run（非候选 run）。
            if not mrn:
                errs.append("缺 run 字段")
            else:
                he = os.path.join(ledger_dir, "runs", mrn.group(1), "evidence.json")
                if not os.path.isfile(he):
                    errs.append(f"run {mrn.group(1)[:12]} 无证据包（runs/{mrn.group(1)}/evidence.json 缺失，fail-closed）")
                else:
                    try:
                        hev = json.load(open(he, encoding="utf-8"))
                    except Exception as ex:
                        hev = {}
                        errs.append(f"run {mrn.group(1)[:12]} 证据包不可读（{ex}）")
                    if hev:
                        if str(hev.get("chapter", "")).zfill(2) != num.zfill(2):
                            errs.append(f"run 章号 {hev.get('chapter')} ≠ 本章 {num}")
                        hblob = (hev.get("targets") or {}).get("正文", {}).get("blob", "")
                        if not hblob or hblob != body_blob:
                            errs.append("run 证据包正文 blob ≠ 当前正文（候选已变，重新人工核）")
                        hck = (hev.get("checker") or {}).get("sha", "")
                        if not hck:
                            errs.append("run 证据包缺 checker sha")
                        elif mck and not hck.startswith(mck.group(1)):
                            errs.append(f"run 证据包 checker {hck[:12]} ≠ marker 签字 checker {mck.group(1)[:12]}（候选非当前签字版本生成）")
                        if hev.get("mechecks", {}).get(name, {}).get("rc") != 1:
                            errs.append(f"run {mrn.group(1)[:12]} 中 {name} 无候选（rc≠1）——marker 指向的不是该候选证据")
            if errs:
                missing.append(f"{name} 人工核 marker 不合格（{'；'.join(errs)}）——旧/残 marker 不豁免，重核后按新格式补标记")
            else:
                ev["mechecks"][name]["human_review"] = {"conclusion": conc[:200], "by": mby.group(1).strip(),
                                                       "body_blob": mb3.group(1), "checker": mck.group(1),
                                                       "run": mrn.group(1), "locator": mloc.group(1).strip()[:40]}
                warnings.append(f"{name} 候选经人工核豁免：{conc[:80]}")
                log(f"[②] {name} 候选人工核豁免 ✓（marker 七字段绑定）")
        else:
            missing.append(f"机检 {name} rc={rc}（非零）——{(err or out)[-140:]}（人工判后如属豁免登记标记）")

    # ②b n-gram 跨章（2026-11-16 首跑发现：交付标记行 REWRITE-chNN DONE 系投递证明惯例、
    # 跨章天然相同，非正文重复——比较前剔除，只盯正文本身；ch01 提交后首次跨章闸发现）
    others = [f for f in sorted(os.listdir(ms_dir)) if re.match(r"第\d+章\.md$", f) and f != os.path.basename(ch_path)]
    for other in others:
        rc, out, err = run([sys.executable, "-c", f"""
import re
def strip_marker(t):
    return re.sub(r'(?m)^.*REWRITE-ch\\d+\\s*DONE.*$', '', t)
a = re.sub(r'\\s', '', strip_marker(open(r'{ch_path}', encoding='utf-8').read()))
b = re.sub(r'\\s', '', strip_marker(open(r'{os.path.join(ms_dir, other)}', encoding='utf-8').read()))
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
            # P1-6（GPT 复审 6890413251）：八项名逐字对齐 novel-dialogue §5 规范清单；每项恰好一行；
            # 状态仅 PASS/N/A/FAIL；N/A 须受控理由（空/占位/「无」类拒绝）；「争议条目」缺项＝须显式 N/A
            items = ["交换动作单元清单及各单元场型", "拒绝后果句", "证据 id", "可指认损失判词",
                     "争议条目及裁决状态", "连续四轮纯台词", "关系线落地", "声线同功能对换"]
            # P1-6（GPT 第三轮 6890545476）：N/A 受控理由＝记录头 NA-CATEGORIES 枚举（项目层声明、通用层执行）；
            # 未知类别/缺枚举行 fail-closed。八项名逐字对齐 novel-dialogue §5；每项恰好一行；状态仅 PASS/N/A/FAIL
            na_cats_m = re.search(r"^>?\s*NA-CATEGORIES[：:]\s*([^\n]+)", rt_text, re.M)
            na_cats = [c.strip() for c in re.split(r"[|｜]", na_cats_m.group(1)) if c.strip()] if na_cats_m else []
            item_status = {}
            for it in items:
                ims = re.findall(re.escape(it) + r"[：:]\s*(PASS|N/A|FAIL|已补)(?:\s*[—-]+\s*(.*?))?\s*$", block, re.M)
                if len(ims) > 1:
                    missing.append(f"第{num}章八项 {it} 状态行重复 {len(ims)} 行（P1-6：每项恰好一行）")
                    continue
                if not ims:
                    missing.append(f"第{num}章八项缺独立状态行: {it}（须「项目：PASS/N/A——证据」格式）")
                    continue
                stt, evid = ims[0][0], (ims[0][1] or "").strip()
                if stt == "FAIL":
                    missing.append(f"第{num}章八项 {it} = FAIL")
                    continue
                if stt == "已补":
                    missing.append(f"第{num}章八项 {it} = 已补（P1-6：终态只许 PASS/N/A/FAIL）")
                    continue
                if not evid:
                    missing.append(f"第{num}章八项 {it} {stt} 缺证据/理由（空结论不构成验收）")
                    continue
                if stt == "N/A":
                    # GPT 第四轮：严格枚举（等值）——「合法前缀＋任意尾缀」不得通过；补充说明另走行尾注记，不混入类别字段
                    if not na_cats:
                        missing.append(f"第{num}章八项 {it} N/A 但记录缺 NA-CATEGORIES 枚举行（fail-closed）")
                        continue
                    if evid not in na_cats:
                        missing.append(f"第{num}章八项 {it} N/A 理由「{evid[:40]}」非受控枚举项（须与 NA-CATEGORIES 某项逐字相等）")
                        continue
                item_status[it] = {"status": stt, "evidence": evid[:80]}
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
                # P1-1b 重签闭环：判词行须带 checker 字段（同一条判词行内；checker 更新后须以新版重签）
                msig_line = next((l for l in block.splitlines() if "验收席判词" in l and "PASS" in l), "")
                mck2 = re.search(r"checker[：:]\s*([0-9a-f]{12,40})", msig_line)
                if mck2:
                    ev["record"]["semantic_signed"]["checker"] = mck2.group(1)
                else:
                    missing.append(f"第{num}章判词行缺 checker 字段（P1-1b：checker 更新后以新版重签须可追溯）")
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
    # P1-1/P1-1b 闸可信基线（P0LIFT ③，GPT #37：两处 fail-open 分支改 fail-closed）。逻辑抽到模块级
    # checker_trust_p11()——回归件 regression_p0lift.py 直接 import 调用真实判据；verdict 非 None 即 finish。
    v11, extra11 = checker_trust_p11(root, my_sha, num, ledger_dir, ev, warnings)
    if v11 is not None:
        finish(v11, extra11)
    if warnings and not semantic_done:
        finish("REVIEW_REQUIRED", {"warnings": warnings,
                                   "note": "硬证据齐但结构化判词未签——验收席判后写判词行重跑"})
    # 有 warnings 但判词已签 → 人工判定已完成（判词行即签字载体），PASS
    finish("PASS")

if __name__ == "__main__":
    main()
