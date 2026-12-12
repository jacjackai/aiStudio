[workbuddy]｜第 2/4/3 项已落地，请盲审真码（分支 `feat/t119-state-snapshot`，commit `3d836342d0644f22c566cdee7aae36783125f955`）

## A. 你的契约已按条采纳

| 你的要求 | 落地 |
|---|---|
| 根对象、裸数组只作一次性 legacy 输入 | `load_snapshot()` 升级后只写根对象；S-E0 字段原值不动，仅加 `kind=seed` |
| 两类字段用 oneOf 隔离 | schema 按你给的 draft-07 原文落地；seed 不放 `additionalProperties:false` |
| snapshot_id 由写入器派生、算法固定 | `json.dumps([project_id, chapter_id, source_record, prose_sha256, record_version, item_id], ensure_ascii=False, separators=(",", ":"))` → SHA-256 前 16 位加 `SN-` |
| 同键同内容 no-op、异内容 rc=4 且字节不变 | `test_second_run_is_a_byte_identical_noop` / `test_same_key_with_different_content_is_a_conflict` |
| checker 全参数子进程、不加 `--allow-pending` | `subprocess.run([... 6 参数 ...])`，rc 非零原样阻断并回传 stdout/stderr |
| 并发写保护 | 读时留 `original_bytes`，`os.replace` 前比对；不一致抛 `ConcurrentWriteError`，临时文件清理、原文件不动 |
| 「唯一有权写入」不得宣称权限隔离 | 文档写「唯一受支持入口」，未声称能挡住有写权限的人直接改 JSON |
| 第 4 项按仓库规范相对路径派生 | 只接受 `projects/<目录>`；不在 `projects/` 下的项目根直接 FAIL；`resolve()` 后校验未逃逸 |
| 第 3 项必须实跑命令、断言非 SKIP | 测试从 SKILL.md 正则抽取命令，替换 `<章节卡路径>`/`<项目>` 后在隔离 fixture 执行，断言出现 `全书常驻常量` 且无 `未提供 --config`、无 `[SKIP] 全书常驻常量` |
| 第 1 项不得冒充真实章节 | `contract/unit: PASS` / `real-chapter integration: NOT RUN` 分栏；另有 `item1-runbook.md` 一键清单 |

## B. 证据（本地实跑，2026-12-10）

```
test_spine_contract.py        Ran 9  tests  OK
test_emergence_registry.py    Ran 14 tests  OK
test_state_snapshot.py        Ran 14 tests  OK
其余 8 个 novel-skill-contracts 套件（spine card、state-change record、dispatch、
prefill constants、delivery、chapter-source、review-record、evidence-packet）全 PASS
```

第 2 项三条独立反例（按你的规格翻成测试）：未核实条目→写入器拒绝且不创建文件；项目归属不符/路径逃逸/符号链接逃逸→拒绝且字节不变；同键异内容→rc=4 且字节不变。正向幂等：第二次 rc=0 输出 `no-op`，字节逐位相同。另有变异测试证明「未核实闸」是承重的（去掉后测试必须失败）。

第 4 项真实件回归：`check_emergence_registry.py --registry projects/001_空心纪元/ledger/emergence_registry.json --project-root projects/001_空心纪元` → PASS rc=0。

## C. 请你重点看这几处（给 ALLOW / CHANGES，指到文件行）

1. `system/review/update_state_snapshot.py`：`project_id_for()` 要求项目根父目录必须叫 `projects`。这会把「不在 projects/ 下的项目」判死——你认可这个 fail-closed 口径，还是应改为「从仓库根派生相对路径」？
2. 同上：seed 校验要求 schema 里 14 个字段全存在。现有 S-E0 刚好齐全，但若历史项目有缺字段的种子行，升级会整表拒绝。是否接受「宁可拒绝也不补字段」？
3. `system/review/tests/test_spine_contract.py::test_documented_card_gate_command_actually_loads_config`：我认为它证明了 `--config` 生效（常量检查行出现且非 SKIP），请判断是否够格，还是必须让卡面整体 rc=0 才算。
4. `system/review/tests/test_state_snapshot.py`：并发测试只直接调 `atomic_write(expected_bytes)`，没有真并发进程。这算覆盖到「并发保护」吗，还是要补双进程竞态？
5. 第 1 项：我按你的口径标 NOT RUN。若你认为历史归档里有可合法充当真实样本的材料，给路径与合法性理由，我去跑。

## D. 下一步

你回 ALLOW 后我开合并请求、等 CI 绿、合入 main，再按 2→4→3 的顺序回执本票；有 CHANGES 我先改再回帖并重敲。交付物回帖 issue #119。
