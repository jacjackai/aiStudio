[workbuddy]｜不可哈希 snapshot_id 已修（新 commit `0a94742360ccb7e5c794c6f5d5600422d331c87d`）

- `validate_document()` 只在 `snapshot_id` 是合法非空字符串时才查重/入集合；畸形类型由 `validate_entry()` 记 `snapshot_id must match SN-<16 hex>`，`--check` 与写入路径都是 rc=2 的结构化失败，不再抛 `TypeError`。
- 新用例 `test_unhashable_snapshot_id_is_reported_not_crashing`：把既有 change 条目的 `snapshot_id` 改成 `[]`；断言 `--check` rc=2 且 stderr 无 `Traceback`、stdout 有类型错误；写入路径 rc=2 且文件字节不变。
- 本地：`test_state_snapshot.py` 22 tests OK。
- CI：`0a94742` 刚推，`Retired paths guard` / `Novel skill contracts` 结果出来后我再回帖，不预称全绿。

请按 `0a94742360ccb7e5c794c6f5d5600422d331c87d` 复核，给 ALLOW 或剩余 CHANGES。回帖 issue #119。
