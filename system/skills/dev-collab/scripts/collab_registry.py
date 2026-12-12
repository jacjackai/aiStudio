#!/usr/bin/env python3
"""collab_registry — 会话注册表语义库 + 只读检查器（skill issue #7/#8，边界见 D4）。

职责边界（决断 D4，2026-10-16）：
  - 本模块是注册表状态机与只读检查器，不做消息派发、不做 plan/verdict 扫描
    （那是 collab_check 的职责，其扫描口径扩展归 DSH 的 issue #4）。
  - **纯函数、零网络 IO**：本模块校验调用方 supplied 的证据，**自身不执行 GitHub
    回读**。回读动作由驱动席位完成并把结果（数字评论 ID / URL + 解析出的 ACK
    字段）作为 evidence 传入；没有真实回读记录就没有可校验的证据（NUC-COLLAB-SKILL-002 §2）。

状态机（transition）：
  register        登记目标行（新席位首次登记 / 已入表行复核）→ candidate；ACTIVE 行原样保持
  challenge_acked 同 EVENT_ID 挑战 + 绑定目标行的证据 → active
  recovery_delivered 已登记 CHATGPT_PLANNER 续聊后的直接投递成功证据 → active（窄例外）
  challenge_failed 挑战失败/超时/回读失败             → unverified（ACTIVE 降级）
  supersede       新代会旧                             → superseded
  （SUPERSEDED 行、缺状态的行、参数与行/注册表冲突的行，register 一律拒；
    换代须用 register_replacement() 显式新行。无目标行时 register 只能产 candidate。）

换代（NUC-COLLAB-SKILL-002 收紧，D3）：
  - SUPERSEDED 行**拒绝一切原地转移，含 register**； replacement 必须走
    register_replacement()：显式新行 + generation 严格大于该角色当前最新代次。
  - ACK 证据必须绑定目标行（role/session_id/generation 三元一致），且目标代次
    必须是该角色在 supplied rows 里的**最新代次**；存在更新代次时旧代 ACK 一律拒。
  - 缺失/畸形/冲突/歧义证据一律 fail closed；布尔 `has_evidence` 兼容路径已移除
    （SKILL-002 起不再允许「裸布尔升 ACTIVE」）。
  - **状态权威=目标行**（SKILL-002 R2，R3 起 register 同口径）：`challenge_acked` 与
    `register` 都必须让 `status` 参数与规范化后的 `row.status` 一致，且注册表里同
    role+generation 那条记录的 status 也必须与之一致；行或注册表记录为 SUPERSEDED、
    状态缺失、状态冲突 → 一律拒。调用方不得用 `status="candidate"` 覆盖行上的 SUPERSEDED，
    也不得在无目标行时用 `status="active"` 凭空铸 ACTIVE。

调用形状变更（SKILL-002，破坏性，仅测试调用点在允许范围内）：
  旧：transition(status, event, has_evidence=False)
  新：transition(status, event, evidence=None, row=None, rows=None)
      evidence = {event_id, ack_event_id, readback_comment_id 或 readback_url,
                  role, session_id, generation}
      challenge_acked 必须同时给 row（目标行）与 rows（注册表全部行）
  新：register_replacement(rows, new_row) -> "candidate"

Exit codes: 0 = 正常；2 = 通道/参数错误。
"""
import argparse
import json
import re
import subprocess
import sys

VALID_STATUSES = {"candidate", "active", "unverified", "superseded"}

EVIDENCE_REQUIRED = ("event_id", "ack_event_id", "role", "session_id", "generation")


class RegistryError(ValueError):
    pass


def _clean(value):
    return str(value).strip() if value is not None else ""


def _as_generation(value, where):
    """Strictly positive int. bool is rejected: True is not generation 1."""
    if isinstance(value, bool) or value is None:
        raise RegistryError(f"{where}: generation 必须是 ≥1 整数，收到 {value!r}")
    text = _clean(value)
    if not re.fullmatch(r"\d+", text):
        raise RegistryError(f"{where}: generation 格式畸形 {value!r}（须为 ≥1 整数）")
    gen = int(text)
    if gen < 1:
        raise RegistryError(f"{where}: generation 必须 ≥1，收到 {gen}")
    return gen


def _identity(obj, where):
    """Normalize a row/evidence identity triple; fail closed on any missing part."""
    if not isinstance(obj, dict):
        raise RegistryError(f"{where} 必须是 object，收到 {type(obj).__name__}")
    role = _clean(obj.get("role"))
    sid = _clean(obj.get("session_id"))
    if not role:
        raise RegistryError(f"{where}: 缺 role")
    if not sid:
        raise RegistryError(f"{where}: 缺 session_id")
    return {"role": role, "session_id": sid,
            "generation": _as_generation(obj.get("generation"), where)}


def _status_raw(obj):
    """Lenient status read (registry cells may be empty); never raises."""
    return _clean(obj.get("status")).lower() if isinstance(obj, dict) else ""


def _status_of(obj, where):
    """Strict status read for a row that participates in promotion: fail closed."""
    raw = _status_raw(obj)
    if not raw:
        raise RegistryError(
            f"{where}: 缺 status —— 状态不明的行不得参与升 ACTIVE（fail closed）")
    if raw not in VALID_STATUSES:
        raise RegistryError(f"{where}: 非法 status {obj.get('status')!r}")
    return raw


def validate_evidence(evidence):
    """Normalize caller-supplied ACK evidence or raise. Boolean is NOT evidence.

    本函数只校验证据的**内部一致性**（同 EVENT_ID 逐字、回读记录具体且与 ID 相符、
    身份三元齐全）；它不证明回读真的发生过——那是驱动席位与注册表行的责任链。"""
    if isinstance(evidence, bool) or not isinstance(evidence, dict):
        raise RegistryError(
            "challenge_acked 需要证据对象（dict）；布尔断言不足以升 ACTIVE，"
            "兼容路径已移除（NUC-COLLAB-SKILL-002）")
    missing = [k for k in EVIDENCE_REQUIRED if not _clean(evidence.get(k))]
    if missing:
        raise RegistryError(f"证据缺字段: {missing}（必填 {list(EVIDENCE_REQUIRED)}）")
    if not ack_matches(evidence.get("event_id"), evidence.get("ack_event_id")):
        raise RegistryError(
            f"ACK EVENT_ID 与挑战不一致：{evidence.get('ack_event_id')!r} != "
            f"{evidence.get('event_id')!r}（D3 要求逐字回显）")
    cid = _clean(evidence.get("readback_comment_id"))
    url = _clean(evidence.get("readback_url"))
    if not cid and not url:
        raise RegistryError(
            "证据必须含具体回读记录：readback_comment_id（数字评论 ID）或 readback_url；"
            "无任何回读记录的 ACK 不予受理")
    if cid and not cid.isdigit():
        raise RegistryError(f"readback_comment_id 必须是数字评论 ID，收到 {cid!r}")
    if url and not url.startswith(("http://", "https://")):
        raise RegistryError(f"readback_url 必须是 URL，收到 {url[:60]!r}")
    if cid and url and f"issuecomment-{cid}" not in url and not url.endswith(cid):
        raise RegistryError(
            f"回读 URL 与评论 ID 冲突（url 末段不含 {cid}）：{url[:80]!r}")
    ident = _identity(evidence, "证据")
    out = dict(ident)
    out.update({"event_id": _clean(evidence["event_id"]),
                "ack_event_id": _clean(evidence["ack_event_id"]),
                "readback_comment_id": cid,
                "readback_url": url})
    return out


def ack_matches(challenge_event_id, ack_event_id):
    """ACK must repeat the challenge EVENT_ID verbatim."""
    if not challenge_event_id or not ack_event_id:
        return False
    return str(challenge_event_id).strip() == str(ack_event_id).strip()


def seen_event(event_id, seen):
    """EVENT_ID dedupe. Returns True if already processed (caller skips)."""
    if event_id in seen:
        return True
    seen.add(event_id)
    return False


def _rows_for_role(rows, role, where="rows"):
    if not isinstance(rows, list) or not rows:
        raise RegistryError(f"{where}: 必须是非空注册表行列表（ACK/换代需要代次全景）")
    out = []
    for i, r in enumerate(rows):
        ident = _identity(r if isinstance(r, dict) else {}, f"{where}[{i}]")
        ident["status"] = _status_raw(r)  # lenient here; enforced for the target record
        if ident["role"] == role:
            out.append(ident)
    if not out:
        raise RegistryError(f"{where}: 角色 {role!r} 不在注册表中")
    return out


def latest_generation(rows, role):
    """Highest generation recorded for one role among supplied rows."""
    return max(r["generation"] for r in _rows_for_role(rows, role))


def validate_recovery_delivery(evidence):
    """Validate supplied proof of direct delivery during the narrow ChatGPT planner recovery path.

    This is not a new-seat authentication method. The caller must have actually
    observed the message in the new ChatGPT conversation and record a durable
    evidence URL; this pure function only validates the supplied record.
    """
    required = ("event_id", "delivery_status", "delivery_evidence_url",
                "role", "session_id", "generation")
    if isinstance(evidence, bool) or not isinstance(evidence, dict):
        raise RegistryError("recovery_delivered 需要投递证据对象；布尔断言不足")
    missing = [k for k in required if not _clean(evidence.get(k))]
    if missing:
        raise RegistryError(f"投递证据缺字段: {missing}")
    if _clean(evidence.get("delivery_status")).upper() != "DELIVERED":
        raise RegistryError("恢复路径只有实际投递状态 DELIVERED 才可升 ACTIVE")
    url = _clean(evidence.get("delivery_evidence_url"))
    if not url.startswith(("http://", "https://")):
        raise RegistryError("delivery_evidence_url 必须是可复核 URL")
    ident = _identity(evidence, "恢复投递证据")
    return {**ident, "event_id": _clean(evidence["event_id"]),
            "delivery_status": "DELIVERED", "delivery_evidence_url": url}


def transition(status, event, evidence=None, row=None, rows=None):
    """One state-machine step. Returns new status; raises RegistryError on
    illegal transitions (missing/mismatched evidence, stale generation,
    any in-place transition on a SUPERSEDED row)."""
    if status not in VALID_STATUSES:
        raise RegistryError(f"非法状态: {status!r}")
    if status == "superseded":
        raise RegistryError(
            "SUPERSEDED 行拒绝一切原地转移（含 register）；换代须用 "
            "register_replacement(rows, new_row) 显式登记新行并 generation+1")
    if event == "register":
        if row is None:
            if status == "active":
                raise RegistryError(
                    "register 无目标行时不得产出 ACTIVE：状态权威=目标行，无行即无来源。"
                    "新席位初始登记按 candidate 走；升 ACTIVE 须用 challenge_acked "
                    "绑定目标行 + 同 EVENT_ID 证据")
            return "candidate"
        row_status = _status_of(row, "目标行 row")
        if row_status == "superseded":
            raise RegistryError(
                "目标行已是 SUPERSEDED：拒绝 register 原地复活。调用方传入的 "
                f"status={status!r} 不得覆盖行状态；换代须用 "
                "register_replacement(rows, new_row) 显式登记新行并 generation+1")
        if status != row_status:
            raise RegistryError(
                f"status 参数与目标行状态不一致：status={status!r} 但 "
                f"row.status={row_status!r}（状态权威=目标行，fail closed）")
        if isinstance(rows, list) and rows:
            target = _identity(row, "目标行 row")
            records = []
            for i, r in enumerate(rows):
                ident = _identity(r if isinstance(r, dict) else {}, f"rows[{i}]")
                records.append((ident, r))
            same_gen = [(ident, raw) for ident, raw in records
                        if ident["role"] == target["role"]
                        and ident["generation"] == target["generation"]]
            if len(same_gen) > 1:
                raise RegistryError(
                    f"角色 {target['role']} 在 generation {target['generation']} 上有 "
                    f"{len(same_gen)} 行，状态来源歧义 → 拒（fail closed）")
            if same_gen:
                rec_status = _status_of(same_gen[0][1], "注册表目标代次记录")
                if rec_status == "superseded":
                    raise RegistryError(
                        f"注册表把 (role={target['role']}, "
                        f"generation={target['generation']}) 记为 SUPERSEDED："
                        "拒绝 register 原地复活（调用方 row 与注册表冲突时以注册表为准）")
                if rec_status != row_status:
                    raise RegistryError(
                        f"目标行状态与注册表记录冲突：row.status={row_status!r} 注册表="
                        f"{rec_status!r}（fail closed）")
            elif any(ident["role"] == target["role"] for ident, _ in records):
                raise RegistryError(
                    f"注册表中不存在 (role={target['role']}, "
                    f"generation={target['generation']}) 行：该角色已入表，换代须用 "
                    "register_replacement(rows, new_row) 显式登记新行并 generation+1")
            # 角色完全未入表 → 新席位首次登记，注册表无记录可对，按目标行状态放行。
        return "active" if row_status == "active" else "candidate"
    if event == "recovery_delivered":
        ev = validate_recovery_delivery(evidence)
        if ev["role"] != "CHATGPT_PLANNER":
            raise RegistryError("recovery_delivered 仅适用于已登记 CHATGPT_PLANNER 的续聊恢复")
        target = _identity(row, "目标行 row")
        row_status = _status_of(row, "目标行 row")
        if row_status == "superseded":
            raise RegistryError("SUPERSEDED 行不得通过恢复投递原地复活")
        if status != row_status or row_status != "candidate":
            raise RegistryError(
                "recovery_delivered 只允许 candidate 目标行升 ACTIVE，且 status 参数必须与行一致")
        if any(target[k] != ev[k] for k in ("role", "session_id", "generation")):
            raise RegistryError("恢复投递证据与目标行身份不符")
        role_rows = _rows_for_role(rows, ev["role"])
        same_gen = [r for r in role_rows if r["generation"] == ev["generation"]]
        if len(same_gen) != 1:
            raise RegistryError("恢复投递必须绑定注册表中唯一的目标代次行")
        rec = same_gen[0]
        if rec["session_id"] != ev["session_id"] or _status_of(rec, "注册表目标代次记录") != "candidate":
            raise RegistryError("恢复投递证据与注册表目标代次记录冲突")
        latest = max(r["generation"] for r in role_rows)
        if ev["generation"] != latest:
            raise RegistryError("旧代次恢复投递不得升 ACTIVE")
        return "active"
    if event == "challenge_acked":
        ev = validate_evidence(evidence)
        target = _identity(row, "目标行 row")
        row_status = _status_of(row, "目标行 row")
        if row_status == "superseded":
            raise RegistryError(
                "目标行已是 SUPERSEDED：拒绝 ACK 升 ACTIVE。调用方传入的 "
                f"status={status!r} 不得覆盖行状态；换代须用 register_replacement() 新行登记")
        if status != row_status:
            raise RegistryError(
                f"status 参数与目标行状态不一致：status={status!r} 但 "
                f"row.status={row_status!r}（状态权威=目标行，fail closed）")
        if target["role"] != ev["role"] or target["session_id"] != ev["session_id"] \
                or target["generation"] != ev["generation"]:
            raise RegistryError(
                "证据与目标行不符："
                f"证据=(role={ev['role']}, session={ev['session_id']}, gen={ev['generation']}) "
                f"目标行=(role={target['role']}, session={target['session_id']}, "
                f"gen={target['generation']})")
        role_rows = _rows_for_role(rows, ev["role"])
        same_gen = [r for r in role_rows if r["generation"] == ev["generation"]]
        if len(same_gen) > 1:
            raise RegistryError(
                f"角色 {ev['role']} 在 generation {ev['generation']} 上有 "
                f"{len(same_gen)} 行，证据歧义 → 拒（fail closed）")
        if not same_gen:
            raise RegistryError(
                f"注册表中不存在 (role={ev['role']}, generation={ev['generation']}) 行")
        if same_gen[0]["session_id"] != ev["session_id"]:
            raise RegistryError(
                f"同一代次行的 session_id 与证据冲突：行={same_gen[0]['session_id']!r} "
                f"证据={ev['session_id']!r}")
        rec = same_gen[0]
        rec_status = _status_of(rec, "注册表目标代次记录")
        if rec_status == "superseded":
            raise RegistryError(
                f"注册表把 (role={ev['role']}, generation={ev['generation']}) 记为 "
                "SUPERSEDED：拒绝 ACK 升 ACTIVE")
        if rec_status != row_status:
            raise RegistryError(
                f"目标行状态与注册表记录冲突：row.status={row_status!r} 注册表="
                f"{rec_status!r}（fail closed）")
        latest = max(r["generation"] for r in role_rows)
        if ev["generation"] < latest:
            raise RegistryError(
                f"旧代次 ACK 不予受理：角色 {ev['role']} 已有 generation {latest}，"
                f"收到 {ev['generation']}（EVENT_ID 相符也不放行）")
        return "active"
    if event == "challenge_failed":
        return "unverified"
    if event == "supersede":
        return "superseded"
    raise RegistryError(f"非法事件: {event!r}")


def register_replacement(rows, new_row):
    """Explicit distinct-row registration for a new session generation.

    Returns "candidate". Raises when the new row reuses an existing session_id,
    or when its generation is not strictly greater than that role's latest.
    A role with no rows yet registers as its first generation; malformed rows in
    the supplied registry still fail closed."""
    ident = _identity(new_row, "新行 new_row")
    if not isinstance(rows, list):
        raise RegistryError(f"rows 必须是注册表行列表（可为 [] 表示首次登记），收到 {rows!r}")
    role_rows = []
    for i, r in enumerate(rows):
        cand = _identity(r, f"rows[{i}]")
        if cand["role"] == ident["role"]:
            role_rows.append(cand)
    if not role_rows:
        return "candidate"  # 该角色尚无行：首次登记，代次由调用方声明
    if ident["session_id"] in {r["session_id"] for r in role_rows}:
        raise RegistryError(
            f"session_id {ident['session_id']!r} 已在角色 {ident['role']} 登记过；"
            "换代必须是**新会话新行**，不得以同 ID 另起一行")
    latest = max(r["generation"] for r in role_rows)
    if ident["generation"] <= latest:
        raise RegistryError(
            f"换代须 generation+1：角色 {ident['role']} 当前最新 {latest}，收到 "
            f"{ident['generation']}")
    return "candidate"


def _is_separator(cells):
    return bool(cells) and all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c) and \
        any(c for c in cells)


def _is_headerish(cells):
    """All-caps column-name row (e.g. a second table's header) — never seat data."""
    nonempty = [c for c in cells if c]
    return len(nonempty) >= 3 and \
        all(re.fullmatch(r"[A-Z][A-Z_ /&-]*", c) for c in nonempty)


def parse_registry_table(body):
    """Parse the seat table out of a registry issue body.

    Generic markdown pipe-table parse keyed on header names containing
    ROLE / SESSION_ID / SESSION_ADDRESS / GENERATION / STATUS (case-insensitive).
    A separator row seen after data rows starts a new table (a second table
    without a ROLE header must not leak rows into the result).
    Returns list of dicts with those keys ("" when cell missing)."""
    rows, header = [], None
    data_since_header = 0
    for line in (body or "").splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if _is_separator(cells):
            if header is not None and data_since_header > 0:
                header = None  # 新表边界，防止第二张表串行
                data_since_header = 0
            continue
        upper = [c.upper() for c in cells]
        if header is not None and _is_headerish(cells):
            # 第二张表的表头行（如 owner-decision queue）：换表头或弃表，绝不作数据
            header = upper if any("ROLE" in c for c in upper) else None
            data_since_header = 0
            continue
        if header is None:
            if any("ROLE" in c for c in upper):
                header = [c.upper() for c in cells]
                data_since_header = 0
            continue
        row = {}
        for i, h in enumerate(header):
            key = ("role" if "ROLE" in h else
                   "session_id" if "SESSION_ID" in h else
                   "session_address" if "SESSION_ADDRESS" in h else
                   "generation" if "GENERATION" in h else
                   "status" if "STATUS" in h else None)
            if key:
                row[key] = cells[i] if i < len(cells) else ""
        if row.get("role"):
            rows.append(row)
            data_since_header += 1
    return rows


def needs_action(row):
    """Human-readable next action for one registry row (read-only advice)."""
    status = (row.get("status") or "UNVERIFIED").strip().lower()
    role = (row.get("role") or "?").strip()
    if status in ("unverified", ""):
        return f"{role}: UNVERIFIED —— 待本席自注册并接受挑战"
    if status == "candidate":
        return f"{role}: CANDIDATE —— 挑战已发待 ACK（同 EVENT_ID + 绑定本行证据）"
    if status == "active":
        return f"{role}: ACTIVE —— 路由可用；换代/失败时重挑战"
    if status == "superseded":
        return f"{role}: SUPERSEDED —— 不得投递、不得原地复活；换代用新行 generation+1"
    return f"{role}: 未知状态 {status!r}"


def gh(args, repo, timeout=60):
    cmd = ["gh", *args, "-R", repo]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=timeout)
    except (subprocess.TimeoutExpired, FileNotFoundError) as exc:
        return None, f"gh 调用失败: {exc}"
    if proc.returncode != 0:
        return None, (proc.stderr or proc.stdout or "gh 失败").strip()[:500]
    return proc.stdout, None


def fetch_registry(repo, issue):
    out, err = gh(["issue", "view", str(issue), "--json", "title,body"], repo)
    if err:
        return None, err
    data = json.loads(out)
    return data, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--issue", type=int, required=True, help="registry issue 号")
    args = ap.parse_args()
    data, err = fetch_registry(args.repo, args.issue)
    if err:
        print(f"collab_registry: CHANNEL_ERROR —— {err}")
        return 2
    rows = parse_registry_table(data.get("body") or "")
    if not rows:
        print("collab_registry: 注册表为空或表头不匹配（ROLE/SESSION_ID/... 管道表）")
        return 0
    for row in rows:
        sid = (row.get("session_id") or "?")[:36]
        addr = (row.get("session_address") or "?")[:50]
        gen = (row.get("generation") or "?")
        status = (row.get("status") or "?")
        print(f"  {row['role']:<18} gen={gen:<4} status={status:<12} id={sid} addr={addr}")
        print(f"    → {needs_action(row)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
