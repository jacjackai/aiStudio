#!/usr/bin/env python3
"""只读、非阻断：核验「带截止时间的活跃目标」是否允许提前拆除后台值守。

对应 COLLAB.md §7 第 11 条（2026-12-09 立）。起因：Stop hook 目标硬含
「设定好后台监听、持续工作到 09:00」，但一条普通中途消息被当成收工令，
值守链路全退、提前写出收尾段，hook 回执 Not satisfied。

判定（纯函数，无副作用、不写任何文件、不接入派工链、默认 rc=0）：
  只有两类信号能结束值守 —— ① hook 级 override；② 到点的真实证据。
  普通中途消息（含「收尾／汇报／退出值守」字样）一律不是 override。

用法（advisory，退出码恒 0，结论在 stdout JSON 的 verdict 字段）：
  python3 check_deadline_goal_guard.py \
    --now 2026-12-09T07:06:00+08:00 \
    --deadline 2026-12-09T09:00:00+08:00 \
    --hook-override false --deadline-evidence false \
    --automations-active true --watchers-alive true \
    --closeout-section-written false
"""
import argparse
import datetime as dt
import json


def evaluate(*, now: dt.datetime, deadline: dt.datetime, hook_override: bool,
             deadline_evidence: bool, automations_active: bool,
             watchers_alive: bool, closeout_section_written: bool,
             plain_message_requests_stop: bool = False) -> dict:
    """返回裁决字典。不抛异常表示输入合法；所有字段可机检。"""
    before_deadline = now < deadline

    # 允许结束值守的两类信号
    ended_by_override = bool(hook_override)
    ended_by_deadline = (not before_deadline) and bool(deadline_evidence)

    if ended_by_override or ended_by_deadline:
        may_teardown = True
        reason = "hook_override" if ended_by_override else "deadline_reached_with_evidence"
    else:
        may_teardown = False
        if before_deadline:
            reason = "before_deadline_no_override"
        else:
            reason = "at_deadline_but_no_evidence"

    # 关键不变量：普通中途消息永远不构成 override
    plain_message_is_override = False

    # 到点但未产出证据时，不得以「提前收尾」名义写收口段/置 exit
    if before_deadline and closeout_section_written:
        violation = "EARLY_CLOSEOUT_SECTION_BEFORE_DEADLINE"
    elif not ended_by_override and not ended_by_deadline and not watchers_alive:
        violation = "WATCH_TORN_DOWN_WHILE_GOAL_ACTIVE"
    elif not ended_by_override and not ended_by_deadline and not automations_active:
        violation = "AUTOMATIONS_DELETED_WHILE_GOAL_ACTIVE"
    else:
        violation = None

    return {
        "before_deadline": before_deadline,
        "plain_message_is_override": plain_message_is_override,
        "plain_message_requests_stop": bool(plain_message_requests_stop),
        "may_teardown_watch": may_teardown,
        "reason": reason,
        "required_actions": [] if may_teardown else [
            "keep_automations_active", "keep_watchers_alive", "no_early_closeout_section",
            "no_exit_true", "append_only_non_override_receipt",
        ],
        "violation": violation,
        "verdict": "MAY_TEARDOWN" if may_teardown else "KEEP_WATCHING",
        "non_blocking": True,
    }


def _parse_ts(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s)


def _parse_bool(s: str) -> bool:
    return str(s).strip().lower() in {"1", "true", "yes", "y", "on"}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--now", required=True)
    ap.add_argument("--deadline", required=True)
    ap.add_argument("--hook-override", default="false")
    ap.add_argument("--deadline-evidence", default="false")
    ap.add_argument("--automations-active", default="true")
    ap.add_argument("--watchers-alive", default="true")
    ap.add_argument("--closeout-section-written", default="false")
    ap.add_argument("--plain-message-requests-stop", default="false")
    a = ap.parse_args()
    result = evaluate(
        now=_parse_ts(a.now), deadline=_parse_ts(a.deadline),
        hook_override=_parse_bool(a.hook_override),
        deadline_evidence=_parse_bool(a.deadline_evidence),
        automations_active=_parse_bool(a.automations_active),
        watchers_alive=_parse_bool(a.watchers_alive),
        closeout_section_written=_parse_bool(a.closeout_section_written),
        plain_message_requests_stop=_parse_bool(a.plain_message_requests_stop),
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0  # 恒 0：非阻断、advisory


if __name__ == "__main__":
    raise SystemExit(main())
