---
name: novel-chapter-collab
description: 小说单章生产编排器。定位为「写前给清方向边界、写后做防穿帮体检与版本入库」的轻装协调器——支持完整多席状态机（chapter_pipeline.sh）与单席直写工作台模式。不亲自写正文、不亲自作文学判决。触发：写下一章、章节协作、章节生产闭环、/novel-chapter-collab。
---

# Novel Chapter Collab — 单章生产编排器（轻闸护航版）

## 0. 定位与核心理念

本技能是**流程护栏与写后体检协调器**，不是卡死写手的流水线监工。核心理念：
1. **创作期松绑，校验期守底线**：写手写正文时只背章节卡给出的「目标、在场人物、硬红线」，在自由区内放开写人和生活质感；写完后再用机器脚本与轻量审查抓出真穿帮（废名、字数、POV 时序、设定冲突、吃书断链）。
2. **双模式自适应**：
   - **完整多席 CI 模式**：运行 GitHub issue 投递、独立 `novel-chapter-review` 与 `chapter_pipeline.sh` 全套状态机；
   - **单席 / Web 工作台创作模式**：保留「规划出卡 → 常量填充与卡面检 → 写正文 → 跑机检（`verify_chapter` / `check_pov_order` / `check_dialogue_shape`）＋ 读者三问复核 → 更新 `planning_state.json`」核心闭环，省去繁琐多席通讯仪式，保证节奏不断档。

| 能力 | 唯一规则源 / 执行技能 |
|---|---|
| 卷级骨架、节奏、伏笔与全书结构 | `novel-spine-architect` |
| 单章章节卡规划与状态依赖 | `novel-chapter-planner` |
| 单章正文创作与 F 级定点修订 | `novel-chapter-writer` |
| 写后体检、读者三问与连续性审查 | `novel-chapter-review` |
| 对话活人感与声线标准 | `novel-dialogue`（由写与审共用，只作尺度不作配额） |
| 轻检主尺与按需深检十问 | `general-acceptance-ten-questions` |
| 提取、常量预填、硬校验与状态机 | `system/review/` 下的脚本 |

---

## 1. 标准单章流程

### 1.1 卡先行：目标清楚、不绑手脚
1. 规划产出章节卡（模板 `templates/dispatch-sheet.md`）→ 运行 `prefill_card_constants.py` 注入项目常驻废名常量 → 运行 `check_dispatch.py --config <pipeline_config.json>`（与可选 `check_planning_dependencies.py`、`check_keywords_vs_card.py`）。
2. **卡面铁律**：卡面只锁死「必须推进的核心事件、在场/不出场名单、硬红线、物质锚点」，**严禁在卡面规定具体台词、动作顺序或禁止写手加日常细节**。

### 1.2 写作与写后体检
1. `novel-chapter-writer` 按冻结卡、在场人物卡与前章正文自由创作，只交付完整正文全文。
2. 运行写后硬体检：
   - 字数与硬边界词：`verify_chapter.py`
   - POV 命名时序：`check_pov_order.py`
   - 对话形态参考（只定位不自动判退）：`check_dialogue_shape.py`
3. 审查核对（`novel-chapter-review`）：
   - 执行**红线机检 ＋ 读者三问（硬骨头、章末变化、记忆点）＋ 关键物件/伤势连续性**；
   - **严禁因文风建议或自由区合理细节打回重写**：只有明确 **F 级硬伤** 才返回写手定点修复；普通建议记入下一章卡；
   - 有跨章影响的剧情涌现，按轻重交规划层记入 `planning_state.json` 或 `emergence_registry.json` 并更新后续依赖。

---

## 2. 完整多席状态机（GitHub CI / 严格协作模式）

当项目启用多席总线与强制状态机入库时，仍严格执行脚本真源：
1. **派工前闸（`chapter_pipeline.sh start <NN>`）**：在任何事件写入前核验 `dispatch_preflight` 审查记录、卡面常量一致性（`prefill_card_constants.py --check`）、`planning_state` 依赖与上一章 `state_changes/chapter-<prev>.md` 记录。
2. **提取与来源绑定**：写手在 GitHub issue 提交纯正文后，用 `check_chapter_source.py --card` 提取写入并校验 blob SHA。
3. **审查与终验入库（`chapter_pipeline.sh check <NN>` → `committed <NN>`）**：`novel-chapter-review` 输出审查结论及 `review-record` JSON 块，经 `record_review.py` 落盘，随后由 `sync_emergence_registry.py`、`check_emergence_registry.py`、`acceptance_check.py` 完成 P0 状态机校验与 commit 绑定。
4. **权限隔离**：在多席模式下，唯一正文作者是写手席，审查席不改写正文、不以自己重写替代修订令。

---

## 3. 暂停与异常处理

仅在以下真阻塞情况暂停推进：
- 涉及大设定/主角命运的作者硬约束冲突尚未拍板；
- 章节卡、人物卡或前章关键状态缺失/自相矛盾导致写不下去；
- 正文存在未修复的 F 级硬伤或机械校验未过；
- 多席 CI 模式下出现来源评论失配、blob 不一致或 `BLOCKED`/`REVIEW_REQUIRED`。

普通参考建议、定位器提示词或写手合理即兴细节，不得升级为阻断项。

---

## 4. 常用脚本真源（`system/review/`）

- `prefill_card_constants.py` / `check_dispatch.py` / `check_planning_dependencies.py` / `check_keywords_vs_card.py`：出卡与派工前校验；
- `verify_chapter.py` / `check_pov_order.py` / `check_dialogue_shape.py` / `check_object_state.py`：正文硬边界与定位体检；
- `chapter_pipeline.sh` / `check_chapter_source.py` / `record_review.py` / `acceptance_check.py` / `update_state_snapshot.py`：多席严格入库状态机。
