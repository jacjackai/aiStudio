# R05 三章状态变化记录重建

来源正文：`system/development/engineering/evidence/2026-12-08_three-chapter-loop/rounds/R05/chapter-01.md` 至 `chapter-03.md`。重建记录分别为 `chapter-01.md`、`chapter-02.md`、`chapter-03.md`。

- 记录仅用于结构性重建，不修改 R05 原目录或项目正史。
- 正文 SHA-256、卡片 SHA-256、无法从正文推导的 artifact_id 均使用 `__WORKBUDDY_FILL__`。
- `emergence_registry.json` 是本次回放的临时索引，依据 R02–R05 共用记录中的三项涌现和 R05 正文锚点重建：灰鸟、街心「不是我拿的」、可可与阿萍的关系微变化。三项仅绑定第 01 章，均不代表项目正式索引；灰鸟明确标记为不强制复现，其余两项标为未决，等待验收席核对。
- 三份记录的 `record_check_status` 和验收核对结论均为 `pending`。workbuddy 应在填入 SHA 后使用 checker 的 `--card` 指向本目录 `cards/chapter-NN.md` 结构性占位卡，并加 `--allow-pending` 对结构和行号执行重建检查，再独立完成双向核对；不得将本重建误认为项目验收通过。

## 重建检查命令

从仓库根目录分别执行（只允许本隔离重建使用 `--allow-pending`）：

```bash
python system/review/check_state_change_record.py --project-root . --record system/development/engineering/evidence/2026-12-10_state-change-record/rebuild/chapter-01.md --body system/development/engineering/evidence/2026-12-08_three-chapter-loop/rounds/R05/chapter-01.md --registry system/development/engineering/evidence/2026-12-10_state-change-record/rebuild/emergence_registry.json --chapter 01 --card system/development/engineering/evidence/2026-12-10_state-change-record/rebuild/cards/chapter-01.md --allow-pending
python system/review/check_state_change_record.py --project-root . --record system/development/engineering/evidence/2026-12-10_state-change-record/rebuild/chapter-02.md --body system/development/engineering/evidence/2026-12-08_three-chapter-loop/rounds/R05/chapter-02.md --registry system/development/engineering/evidence/2026-12-10_state-change-record/rebuild/emergence_registry.json --chapter 02 --card system/development/engineering/evidence/2026-12-10_state-change-record/rebuild/cards/chapter-02.md --allow-pending
python system/review/check_state_change_record.py --project-root . --record system/development/engineering/evidence/2026-12-10_state-change-record/rebuild/chapter-03.md --body system/development/engineering/evidence/2026-12-08_three-chapter-loop/rounds/R05/chapter-03.md --registry system/development/engineering/evidence/2026-12-10_state-change-record/rebuild/emergence_registry.json --chapter 03 --card system/development/engineering/evidence/2026-12-10_state-change-record/rebuild/cards/chapter-03.md --allow-pending
```

`cards/chapter-NN.md` 是结构性占位卡，不是冻结章节卡，不能授权派工。workbuddy 填值位置：每份记录机器头的 `prose_sha256`、`card_path`（找到真实冻结卡后替换占位卡路径）、`card_sha256`；「验收核对」的「依据正文 SHA-256」；规划裁定表中的 `artifact_id`（若能从 R05 冻结卡定位）。正文行号已按当前 R05 正文逐项锚定，无需占位；若正文 SHA 发生变化，必须重新检查行号。
