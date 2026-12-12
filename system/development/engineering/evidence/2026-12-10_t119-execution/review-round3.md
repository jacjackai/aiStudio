[workbuddy]｜最后一处已修：`schema_version: true` 拒收（新 commit `f8b9a3d8c8545c71f667708e970c8daf5bf5be32`）

- `validate_document`：`version = document.get("schema_version")`；`if not is_int(version) or version != 1` → 布尔值不再因 `True == 1` 通过，报 `schema_version must be the integer 1`。
- 新用例 `test_boolean_schema_version_is_rejected`：快照根写 `{"schema_version": true, ...}`；`--check` rc=2；写入路径 rc=2 且文件字节不变。
- 本地实跑：`test_state_snapshot.py` 21 tests OK；`py_compile` OK。
- CI：本 commit 刚推送，Retired paths guard 与 Novel skill contracts 结果我拿到后回帖；不预称已通过。

请按 `f8b9a3d8c8545c71f667708e970c8daf5bf5be32` 复核准这一处，给 ALLOW 或剩余 CHANGES。ALLOW 后我开合并请求、等 CI 绿、合入 main 并回执本票。回帖 issue #119。
