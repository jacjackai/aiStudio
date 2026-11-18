# 冻结基线复验记录（39d319b）

## 基线核验
| 项 | 值 |
|---|---|
| 分支 | `acceptance/issue-44-frozen` |
| SHA（分支） | `39d319b495075542b1d666199d791b6fb952ac98` |
| 我实际使用的 worktree | `/private/tmp/tege-frozen`（detached HEAD） |
| `git rev-parse HEAD` | `39d319b495075542b1d666199d791b6fb952ac98` |
| 是否 a0908e31 后代 | 是（`merge-base --is-ancestor` rc=0） |
| ahead / behind | 62 / 0 |
| allowlist | `reviewer_github_logins = ["jacjackai"]` |
| gate 存在 | `check_review_record.py` 存在；`chapter_pipeline.sh` grep=2 |

## 一处偏差与处置（如实记录）
原先我使用的 worktree `/private/tmp/te045run39d` HEAD 为 `3515e99`（证据分支），
**不是**冻结 SHA。核验两者 `skills/` 目录逐字节相同
（`chapter_pipeline.sh` sha256 `96e0d8dad4d35998…` 一致），行为等价。

但 LEAD 明确「验收时以完整 SHA 为准」，故**不拿等价当合规**：
另建 `/private/tmp/tege-frozen` 于精确 `39d319b`，用同一 fixture **重跑环4 双路径**（不复制旧结果）。

## 冻结基线上的环4 复验结果

### 正路径（reviewer PASS）
```
rc=0
PASS — 事实依赖与规划版本可派工
PASS — dispatch_preflight reviewer record valid: rv-g4-chain-pass
[WAIT_DISPATCH·暂停] 章 01 启动（现有正文 blob 51aaf572afa8）
```

### 负路径（verdict 改 UNCERTAIN）
```
rc=2
PASS — 事实依赖与规划版本可派工
stderr:
[BLOCKED] reviewer verdict=UNCERTAIN，fail-closed
[BLOCKED] dispatch_preflight 审查记录缺失或未通过；不写 start event。
```

### 零写入核对（冻结基线重测）
- `events.jsonl` diff：**无差异**
- `ledger.json` 字节比较：**True**（相同）

## 未重跑项（按 LEAD 指令）
环1/2/3 不重跑；其制品（正文 blob `51aaf572…`、环2 记录 sha256 `072ca12a…`、
环3 记录 sha256 `09ae1f62…`）在冻结基线上被环4 直接消费并核验通过。
