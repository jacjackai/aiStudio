# 环4：collab 真实执行记录

## 前置发现（重要）
`main`（d3a34b4）的 `chapter_pipeline.sh` **完全没有** review gate：
```
grep -c "check_review_record" skills/.../chapter_pipeline.sh  → 0
ls skills/.../check_review_record.py                          → 不存在（No such file）
```
修复分支 `39d319b` 才有（`grep -c` → 2）。**故环4 在 39d worktree 上执行**，
否则测的是未修复路径。（我最初在 main 上跑出 rc=0，正是这个原因。）

## 环4a：无 review_record → 应 fail-closed
```
$ bash chapter_pipeline.sh start 01
rc=2

stdout: PASS — 事实依赖与规划版本可派工
```
```
stderr:
[BLOCKED] review_record 不可读/无效: [Errno 2] No such file or directory:
  '/private/tmp/teg4-39d/projects/FIXTURE-G/ledger/review_records/card-g01.json'
[BLOCKED] dispatch_preflight 审查记录缺失或未通过；不写 start event。
```
- events 前后**逐字节 diff 相同**（零新增）
- ledger **无** 该章条目
- 失败发生在 `append_event start` **之前**

## 环4b：有合法 review_record → 应放行
```
$ bash chapter_pipeline.sh start 01
rc=0

PASS — 事实依赖与规划版本可派工
PASS — dispatch_preflight reviewer record valid: rv-g4-ring4
[WAIT_DISPATCH·暂停] 章 01 启动（现有正文 blob 51aaf572afa8）。写手交付评论就绪后：
  .../chapter_pipeline.sh resume 01 --delivery-comment <id>
```
- events 新增**恰好一条**：
```json
{"chapter":"01","event":"start","detail":{"body_blob":"51aaf572afa8891b1a05d3687b7e9be71fe5a0e6"}}
```

## blob 一致性
| 项 | 值 |
|---|---|
| 正文实际 git blob | `51aaf572afa8891b1a05d3687b7e9be71fe5a0e6` |
| ledger 登记 blob | `51aaf572afa8891b1a05d3687b7e9be71fe5a0e6` |
| 结果 | **MATCH** |

## 真实来源（无 stub）
`check_review_record.py` 的 `verify_source()` 真实调用 `gh api`。
为此在 Issue #45 发布真实 `review-record` 评论 `6965018299`，
由 `record_review.py` 提取落盘，来源三字段（source_comment_id / source_ref / source_actor）
由 GitHub 返回填充，reviewer JSON 禁止自填。
