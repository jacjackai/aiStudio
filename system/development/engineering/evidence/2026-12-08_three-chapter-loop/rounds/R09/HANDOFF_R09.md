# R09 交接任务书 — 第04章独立写手席 + 独立评审席

> 给接手的 AI（人或模型）的操作说明。仓库根＝`gpt-novel/`，以下路径均相对 `system/development/engineering/evidence/2026-12-08_three-chapter-loop/`。
> 背景一句话：本章卡刚做过减法（撤掉「钟/期限」与「B 档情绪事件」两栏，撤掉全部字段标签与两处钩子），要验证**卡面变薄之后，写手能不能写、验收能不能兜住**。上一轮正文由施工方代写，不独立，作废重跑（文件保留在 `rounds/R09/`，仅供对照，**写手席不得阅读**）。

## 0. 分工与红线

| 席位 | 谁做 | 能读什么 | 交付 |
|---|---|---|---|
| 写手席 | 另一个 AI（须与评审席不同实例/模型） | 只读：本章卡、第01—03章正文、本章出场者人物卡 | `rounds/R10/chapter-04.md` |
| 评审席 | 再一个不同实例/模型 | 读：新正文、本章卡、前三章、人物卡、十问技能文件 | `rounds/R10/review.md` |

红线：写手席**不得**读 `rounds/R09/*`、不得读 `system/writing-rules.md`、不得读任何验收技能文件；评审席**不得**读 `rounds/R09/review-self.md`（防锚定）。两席都不得修改 `rounds/R08/cards/第04章.md`。

## 1. 写手席指令（原样粘贴给写手，不要再加解释）

```
你是这部小说的写手。写第04章正文。

只读这四个来源，别的都不要看：
1. 章节卡：system/development/engineering/evidence/2026-12-08_three-chapter-loop/rounds/R08/cards/第04章.md
2. 上一章：system/development/engineering/evidence/2026-12-08_three-chapter-loop/rounds/R05-errata/chapter-03.md
3. 前两章（只为了解人名、称呼、语气）：rounds/R05-errata/chapter-01.md、chapter-02.md（同目录）
4. 本章出场人物卡（在 projects/001_空心纪元/characters/ 下）：孙可可.md、梅姨.md、阿萍.md、马尔科.md

要求：
- 2000—5200 汉字，中文全角标点。
- 视角跟着孙可可，只写她看得见、听得见、想得到的东西。
- 按卡上的「梗概」走，卡的「红线」一条都不许破。
- 卡的「执行边界与创作自由」里说「只规定结果」的地方，你自己决定怎么写。
- 不要写剧情提要、不要写章节说明、不要留占位符，直接交付正文。
- 文件开头一行标题，格式：`# 第04章　<两到四字章名>`。

输出：把正文写到 system/development/engineering/evidence/2026-12-08_three-chapter-loop/rounds/R10/chapter-04.md
写完只回一句：`DONE <汉字数>`。
```

## 2. 评审席指令（原样粘贴给评审，等写手交付后再发）

```
你是这部小说的独立评审，不是作者、不是写手。审查第04章正文。

读这些：
- 正文：rounds/R10/chapter-04.md
- 卡：rounds/R08/cards/第04章.md（注意：卡面此前做过减法，某些你习惯的字段已经不在卡上，不要因为「卡上没写」就放过问题，也不要因为「卡上没写」就自己发明要求）
- 前三章：rounds/R05-errata/chapter-01.md — chapter-03.md
- 人物卡：projects/001_空心纪元/characters/ 下 孙可可、梅姨、阿萍、马尔科
- 判据：system/skills/general-acceptance-ten-questions/SKILL.md（全文读，按现口径）
- 对话判据：system/skills/novel-dialogue/SKILL.md

做三件事：
1. 逐项核卡：梗概每一拍是否落地、出场名单是否都在（含「不出场」者的带过句）、红线是否零违反、卡上写「必须发生」的事是否发生。
2. 按十问出判词：读者三问、Q4 动机、Q5 物件状态、B 档（按十问现行条文，逐字照做，不要自行加严也不要放宽）、对话（交换动作单元／拒绝后果句／闲篇）、AI 痕迹。
3. 每条问题给：等级（S/A/B）、正文行号、原文锚点、判据来源（引技能文件的条号或原句）、修复方向。没有把握的写「存疑」，不要凑数。

禁止：改写正文；评价「这章好不好看」而不给条目；把「卡上没写」当成豁免理由。

输出 rounds/R10/review.md，结构：
- 版本头（正文 sha256 前 16、汉字数、所读文件）
- 判词表（逐项 PASS／F-REWORK／REVIEW_REQUIRED／UNCERTAIN）
- 问题表
- 结论一行：`VERDICT: READY` 或 `VERDICT: REWORK`
末行必须单独一行：`RECEIPT: DONE`
```

## 3. 执行席（接手的人）另外要跑的机检

在 `system/` 目录下，正文写到 `rounds/R10/chapter-04.md` 之后：

```bash
C=development/engineering/evidence/2026-12-08_three-chapter-loop/rounds/R10/chapter-04.md
python3 review/check_dispatch.py development/engineering/evidence/2026-12-08_three-chapter-loop/rounds/R08/cards/第04章.md
python3 review/check_dialogue_shape.py "$C"
python3 review/check_word_gravity.py "$C"
python3 review/check_ghost_reference.py "$C"
python3 review/check_names.py "$C"          # 未配废名清单时为 SKIP，不是 PASS
```

把原始输出存 `rounds/R10/machine-checks.txt`。字数统计：

```bash
python3 -c "import re,sys;t=open(sys.argv[1],encoding='utf-8').read();print(len(re.findall(r'[\u4e00-\u9fff]',t)))" "$C"
```

## 4. 交回来之后要回答的三个问题（这一轮的唯一目的）

1. **卡够不够**：写手只看卡＋上一章，有没有写不出来、或写出了卡外的东西？具体到哪一拍、哪句。
2. **验收兜不兜得住**：卡面撤掉的期限压力，正文还看不看得见？如果看不见，评审席有没有任何一条能接住（现在十问里已经没有这一项，预期接不住——请核实并写明）。
3. **B 档是不是隐藏考点**：写手卡上看不到，评审席却按十问 §2.2／§63 打回——本轮是否发生？发生了就把「卡与判据不一致」记成机制缺陷，不要记成写手失误。

## 5. 已知环境事实（省得接手的人白试）

- `codex` 缺 `TOKENROUTER_API_KEY`；`claude -p` 会挂死；`bsk` 当前无活动会话。要真跑独立席位，需先开一个网页版会话或补上 key。
- `check_pov_order.py` 对这几章会输出「名单内无人物出现」，是空心脏读数（脚本自带 WARN），不要当证据。
- 前三章正文用的是半角逗号（各 52 处），新正文请用全角，别跟着错。
