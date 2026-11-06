---
task_id: T-20261106-01-hook-retire
from: zcode
to: qoder
created: 2026-11-06T00:00:00Z
channel: cli-direct-cn
session_id: 15d9ebfd-0143-462a-be3c-b9968d14d93b
status: open
---

QODER_PLAN_BEGIN
目标：按作者 2026-11-06 拍板「章末钩子退役」执行契约层改动。
决策依据（先通读，判词原话与执行约束以它为准）：
- projects/001_空心纪元/讨论记录_2026-11-06_章末钩子退役.md（zcode×GPT 两轮收敛共识）

背景一句话：退役「钩子四型与轮换」制度（章末不再强制设钩）；保留 27 条接缝表但
X 列从「上一章钩子列正文逐字子串」改为「引用上一章 chapter_end_state 状态字段」；
新增唯一硬性判据＝每章至少一项「有效状态变化」（四条判定见讨论记录 §1 Q2）。

执行项：
1. projects/001_空心纪元/验收变量.md
   a) §7.4「钩子四型与轮换」整节标注作废（保留原文作历史，不物理删除，注记作者裁决日期与讨论记录指针）。
   b) §7.1 引文闸 E1 条目改为新口径：X＝上一章 chapter_end_state 状态字段引用，不再要求正文逐字子串；注记对已验收缝（01→02、02→03 等）不回退重判。
   c) §7.2 中依赖钩子判型的表述（定型口径、v9 实测分布等）随 §7.4 一并注记失效。
   d) §7.5 及其他提到 check_pacing.py 硬闸的行，改为「已退役（2026-11-06），仅作历史复现」。
2. projects/001_空心纪元/outline/第一卷章节大纲.md
   a) §2 28章表新增第九栏「章末状态(chapter_end_state)」，六字段 actor/situation/knowledge/possession/constraints/unresolved；表头或表下注记「有效状态变化闸」四条判定与「允许小变化，不允许零有效变化」。
   b) v9-01/02/03 三行按已入库正文实际补登六字段：每个字段值附正文行号依据（manuscript/第一卷/第NN章.md 行号）；正文无支持的字段填 UNKNOWN，不得推断填充；E1—E4 分级与证据隔离纪律照常执行（两个须隔离的证据不得在字段内写成互证）；「登记不是追认」——不为填满制造确定性。
   c) v9-04..28 未写章该栏统一填「待正文落盘后补登」。
   d) §3 接缝表 X 列读法改为「引用上一章 chapter_end_state 对应字段」，不复制六字段内容；表下注记判据变更与生效轮次。
   e) §8.6/§8.7（pacing 复跑口径）注记退役，指向验收变量 §7.4 作废注记。
3. skills/novel-chapter-collab/scripts/check_pacing.py：文件头加退役注记（作者裁决日期＋讨论记录指针＋「仅作历史复现，不作执行口径」）；代码与历史 JSON（outline/第一卷节奏评分表v9.json、第一卷钩子定型修码前基线v9.json）一律不动；不新建替代脚本（结构化字段存在性检查暂由人工验收承担，脚本化另行开票）。
4. 完工自检（全部通过才算完工）：
   a) python3 skills/novel-chapter-collab/scripts/check_structure_names.py projects/001_空心纪元/outline/第一卷章节大纲.md projects/001_空心纪元/characters/人物总表.md projects/001_空心纪元/characters/人物关系演变表.md projects/001_空心纪元/01_讨论共识与待决问题.md projects/001_空心纪元/验收变量.md projects/001_空心纪元/证据登记表.md projects/001_空心纪元/对话授权登记.md --retired "伊莲·维尔,伊莲,Elen,阿棠,梁秋禾,秋禾,梅姐,亚纶" → rc=0
   b) python3 skills/novel-chapter-collab/scripts/verify_chapter.py projects/001_空心纪元/manuscript/第一卷/第01章.md --min 2400 --max 2600 --keywords-file projects/001_空心纪元/outline/keywords/v9-01.txt → 去空白 2817；第02章/第03章同理 → 2529 / 2481（读数与入库一致＝正文零改动的证据；硬边界词零命中）
   c) git status 授权改动面＝验收变量.md、outline/第一卷章节大纲.md、check_pacing.py 三文件；出现其他文件改动即自查说明。
5. 自检通过后：git add 仅限上述三文件并 commit（信息按仓库既有格式，写明作者裁决日期与本票 id），不 push。

范围红线：
- manuscript/ 正文一个字不动；drafts/ 归档件不动；.collab/、COLLAB.md、AGENTS.md 不动
- 不新增独立登记文件（判词明确否决第二份并行册）
- outline/keywords/ 不动
- 旧名（阿棠/伊莲/梅姐/亚纶等）不得因本轮改动出现在任何被改文件的现行口径段落
- 结构层改名同步闸 rc=0 是完工前置，不是可选项

验收口径：QODER_REPORT_BEGIN/END 报告块五项齐全（执行项逐条状态＋四项自检读数），
整个回复最后一行 RECEIPT: DONE（任何一项不成立即 RECEIPT: FAILED 并写明哪项不成立）。
QODER_PLAN_END
