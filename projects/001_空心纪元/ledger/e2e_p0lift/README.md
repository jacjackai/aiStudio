# P0LIFT 管线级 e2e（#38 首次派工前置，2026-11-16）

GPT #37 判词要求：首次真实派工前补跑管线级 e2e，留存原始 stdout/stderr 与 rc。本目录即证据。

| 路径 | 命令 | rc | 说明 |
|---|---|---|---|
| PASS 正常 | `chapter_pipeline.sh check 01` | 0 | 机检九项＋语义签字＋P1-1/P1-1b 全过，REVIEW 无→PASS 传播（rc0） |
| fail-closed（篡改） | 临时给 checker 加未提交行→`check 01` | 1 | checker 运行版变→旧 marker 失效（marker 绑旧 checker）→**BLOCKED**，闸不放行者改动过的 checker（最强 fail-closed 信号） |
| 复原重过 | `git checkout` 还原 checker→`check 01` | 0 | 运行版复回 HEAD，重过闸 PASS |

- **rc=2（REVIEW_REQUIRED）传播**：管线 L265 单行 `REVIEW_REQUIRED→exit 2`；判据由 `regression_p0lift.py`（import 真 `checker_trust_p11`，7 场景含 S-uncommitted/S-untracked/S-event-nosha→REVIEW_REQUIRED）单元层证明。篡改场景实测走 BLOCKED（marker 失效优先），与 rc=2 路径互不矛盾。
- 快照：`events_snapshot.jsonl`（事件序列）＋`blob_snapshot.json`（checker 运行版＝HEAD 12aa7e0＋ch01 正文 791cedc）。
- 不表述为「e2e 全绿通过」——GPT 判词要求；本 e2e 证明的是 fail-closed 传播链（PASS rc0／篡改 fail-closed／复原 rc0）＋rc=2 单元覆盖。
