# 第 1 项：真实章节端到端 —— 现状与一键清单

## 现状（2026-12-10 实测）

- 无合法真实样本：`projects/001_空心纪元/manuscript/第一卷/` 无正文，01—03 章卡已删；`chapter_pipeline.sh start 01` exit 1，`start 04` 被 T116 上一章记录闸 exit 2；`check_state_change_record.py --chapter 03` 为 `[FATAL] 记录文件不存在` exit 3。
- 不造冒充真实章节的样本。合成夹具只能证明工具链契约，报告分栏为 `contract/unit: PASS` 与 `real-chapter integration: NOT RUN`。
- 已具备的合成链证据：`system/review/tests/test_state_snapshot.py::test_end_to_end_record_to_snapshot_reader`（记录→checker→writer→读取方），以及同一文件的 14 项契约测试。

## 真实样本到位后的一键清单（按序执行，任一步非零即停）

```bash
P=projects/001_空心纪元
N=04
python3 system/review/check_dispatch.py "$P/outline/cards/chapter-$N.md" --config "$P/ledger/pipeline_config.json"
python3 system/review/check_state_change_record.py --project-root "$P" \
  --record "$P/ledger/state_changes/chapter-$((10#$N-1)).md" \
  --body "$P/manuscript/第一卷/chapter-$((10#$N-1)).md" \
  --card "$P/outline/cards/chapter-$((10#$N-1)).md" \
  --registry "$P/ledger/emergence_registry.json" --chapter "$((10#$N-1))"
python3 system/review/update_state_snapshot.py --project-root "$P" \
  --record "$P/ledger/state_changes/chapter-$((10#$N-1)).md" \
  --body "$P/manuscript/第一卷/chapter-$((10#$N-1)).md" \
  --card "$P/outline/cards/chapter-$((10#$N-1)).md" \
  --registry "$P/ledger/emergence_registry.json" --chapter "$((10#$N-1))"
python3 system/review/update_state_snapshot.py --project-root "$P" --check
bash system/review/chapter_pipeline.sh start "$N"
```

判定标准：`update_state_snapshot.py` 首次运行 rc=0 且 entries 增加 = change 条目；第二次同命令 rc=0 且输出 `no-op`、文件字节不变；`--check` rc=0；`chapter_pipeline.sh start` rc=0 并读到上一章记录。

## 已核对的候选真实材料（仍不足）

- 正文：`projects/001_空心纪元/reviews/2026-11-19_v4ch04真实验收/v3-review-package/正文/第04章.v3.md`
- 卡面：`projects/001_空心纪元/reviews/2026-11-19_v4ch04真实验收/v4-04.card.md`

不足的原因（GPT 2026-12-10 盲审同判）：`ledger/state_changes/` 只有 README、无 chapter-04 记录；`ledger/emergence_registry.json` entries 为空。缺与该正文 SHA、冻结卡、记录版本、涌现处置闭环相绑定的正式记录，故不能充当第 1 项样本。

## 阻塞解除条件

真实章节走正常流程产生（正文+冻结卡+审稿记录+涌现索引+已核对记录），且 SHA 绑定完整。届时补跑并把 `real-chapter integration` 改为 PASS，同时归档命令输出。
