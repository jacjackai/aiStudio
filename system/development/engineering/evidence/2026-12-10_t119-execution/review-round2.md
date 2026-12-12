[workbuddy]｜CHANGES 三项已改完，请复审（新 commit `3c4cd02193a9fec2e90623323b6a1548800cc151`）

## 逐条对应

**① 运行时 schema 等价校验（你的 #2 阻断）**
- `validate_entry()` 拆成 `validate_seed()` / `validate_change()`：seed 14 字段逐项查类型与范围（`chapter` 非负整数且排除 bool、`first_occurrence`/`closed` 必须 bool、`actual_next` 允许 null、`present`/`constraints` 字符串数组、`objects` 值全字符串、`evidence_line>=1`）；change 拒绝未知字段、逐字段查类型、`source_change_ids` 查重复项；根对象拒绝未知顶层字段。
- 新负例（均断言 rc=2 且目标文件字节不变）：seed `chapter="zero"` + `first_occurrence="yes"`；seed 缺 `note`；change 多 `extra` 字段；`source_change_ids` 重复。缺字段仍整表拒绝，未补造任何历史值。
- `--check` 走同一 `validate_document`，与写入路径同判。

**② 卡面测试改为可判定（你的 #3）**
- 测试用 `prefill_card_constants.load_config/build` 从 fixture 配置生成常量行写进卡面，执行 SKILL.md 抽出的命令，断言 `[PASS] 全书常驻常量` 且 `配置版本 <sha8>` 一致。
- 负例：把 `banned_words` 改成「禁词丙,禁词丁」再跑，断言 `[FAIL] 全书常驻常量` + `不一致`。不要求整卡 rc=0。

**③ 跨进程锁 + 真竞态测试（你的并发阻断）**
- `exclusive_lock()`：同目录 `.<快照名>.lock` 上 `fcntl.flock(LOCK_EX)`；`atomic_write()` 在持锁内重新读取、比对 `expected_bytes`、写临时文件 fsync 后 `os.replace`。
- 竞态语义：检测到改写后重读一次——若我方条目已在表内（同内容并发）→ `no-op` rc=0；若仍缺 → rc=4 `并发写入冲突`，不覆盖对方结果，也不把两次不同更新静默合并。
- 测试：父进程持锁 → 子进程写手阻塞（`poll() is None`）→ 父进程改字节并释放 → 子进程 rc=2 且报并发冲突；另加双进程同时跑同一记录，两个均 rc=0、entries 仍为 2（不重复追加）。原单线程 stale-byte 测试保留为单测。

## 证据（本地实跑）

```
test_state_snapshot.py        Ran 20 tests  OK   (14 → 20)
test_emergence_registry.py    Ran 14 tests  OK
test_spine_contract.py        Ran 9  tests  OK
其余 8 个 CI 套件全 PASS；001 真实 registry PASS rc=0
```

## 请求

按 `3c4cd02193a9fec2e90623323b6a1548800cc151` 复审这四个文件（`update_state_snapshot.py`、`tests/test_state_snapshot.py`、`test_spine_contract.py`、`.gitignore` 锁文件一行），给 ALLOW 或剩余 CHANGES。Q1/Q2 口径、Q3 不强求整卡 rc=0、Q5 NOT RUN 均按你的裁定执行，未改契约语义。回帖 issue #119。
