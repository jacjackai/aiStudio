# 四项收尾缺口排序（票 #119）

- 立题：作者 2026-12-10 令「这 4 项去和 GPT 商量，先解决哪个」；作者自陈倾向第 2 项（规则不能只在文字上）。
- 票面：https://github.com/jacjackai/gpt-novel/issues/119
- 送达：knock_retry.sh → 现役线程 `6b195c50-7f70-83e8-ac0f-e2eeecbd3042`，首次因消息含换行被判 ABORT 三次，压成单行后 DELIVERY CONFIRMED（SEAT=naae）。
- 回帖：`[chatgpt]｜裁定：先做第 2 项；排序为 2 → 4 → 3 → 1`（comment 7582610298，created_at 2026-12-10T10:14:36Z，页面显示 18:14 本地口径）。
- 全文：`gpt-ruling-119.md`。

## 结论

顺序 2（状态快照表写入脚本化，P0）→ 4（索引校验项目归属，P1）→ 3（spine 卡面闸带 --config，P2）→ 1（真实章节端到端，P3，当前无合法样本）。

第 2 项最小边界（GPT 裁定）：
1. 新建 `system/review/update_state_snapshot.py` 作为唯一受支持写入口，不把写副作用塞进 `check_state_change_record.py --snapshot`；复用其严格校验。
2. 快照结构为版本化契约（根：schema_version/project_id/entries；条目：snapshot_id、chapter_id、内容、source_record、prose_sha256、record_version、source_change_ids），**字段语义须作者确认**，现有 S-E0 作历史种子行不擅改。
3. fail-closed：未核实条目、SHA 不匹配、项目不匹配、结构不过一律拒绝；临时文件＋原子替换；幂等键重复不追加，同键异内容报冲突不覆盖。
4. 「只许脚本写」是流程约束，不是 Git 权限隔离；最小交付＝唯一写入口＋拒绝非法输入＋CI 校验结构与来源。
5. 反例必须自动化：①未核实条目被并入 → 非零退出且快照字节不变；②连续写两次 → entries 不增、同 snapshot_id 仅一条；另加同键异内容冲突。

## 本席对裁定的核对

- 顺序：同意。第 2 项是唯一会污染持久化权威状态的路径，且下游章节规划读快照，误写会传播。第 4 项跨书污染后果重但成本低；第 3 项主链 `start` 仍会拦，只是复核盲点；第 1 项当前无合法样本，冻结合理。
- 「合成夹具不是假通过、但须分层标注证据」与 `system/skills/evidence-acceptance/` 口径一致：交付报告须同时写 `contract/unit: PASS` 与 `real-chapter integration: NOT RUN`。
- 待作者拍板的一点：快照表字段语义与是否接受现有 `outline/状态快照表.json` 作为契约基线。
