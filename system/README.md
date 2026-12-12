# 通用创作规则与系统模块（极简护航版）

本目录存放跨作品通用规则与执行工具。具体作品的世界观、人物卡、分卷规划与硬参数留在各自作品目录（如 `projects/001_空心纪元/`）。

---

## 一、日常小说创作极简入口（只读这核心 6 份，总计约 30 KB）

无论接手哪部书、处于单席还是工作台模式，创作与审校日常只需关注以下核心规则：

1. [通用写作总则](writing-rules.md) — 故事优先、节奏换挡、B 档活人温度、创作自由区与跨章连续性
2. [大纲架构师](skills/novel-spine-architect/SKILL.md) — 三层世界底盘、关系先导、拍本位规划与幕间五问巡检
3. [单章规划师](skills/novel-chapter-planner/SKILL.md) — 轻装章节卡写法（只定目标、出场与红线，不绑台词）
4. [单章写手](skills/novel-chapter-writer/SKILL.md) — 正文创作授权与唯一全文交付纪律
5. [对话活人感标准](skills/novel-dialogue/SKILL.md) ＋ [轻量审查与读者三问](skills/novel-chapter-review/SKILL.md) — 来往/声线/排雷，只拦真穿帮不打压文风
6. [轻量涌现处理协议](creative-emergence-evaluation-protocol.md) — 保护即兴好点子、分级同步新事实

> 如需全流程状态机（含 `write → rethink → revise` 写后反省微调环）或按需深检十问参考：[单章生产编排器](skills/novel-chapter-collab/SKILL.md)、[通用验收十问](skills/general-acceptance-ten-questions/SKILL.md)。

---

## 二、外围工程与运维模块（日常写小说无需加载）

以下模块仅服务于**外部多 CLI 席位协作、网页自动化投递或仓库工程维护**，不参与日常创作约束：

- **确定性机检工具**：`system/review/`（字数、废名、POV 时序、对话形态、卡面依赖与状态机脚本）
- **跨席协作与席位运维**：[COLLAB](COLLAB.md)、[席位运维手册](seat-operations-manual.md)、[双席总线](gpt-dual-seat-collab-bus.md)、`skills/dev-collab/`、`skills/teammate/`、`skills/coder/`、`skills/opencode-worker/`、`skills/evidence-acceptance/`
- **外部网页自动化与分发**：`skills/gpt-web-handoff/`、`skills/web-llm-probe/`、`skills/chatgpt-web-composer-inject/`、`skills/chatgpt-github-connect/`、`skills/web-committee/`、`skills/skill-edit-sync/`、`system/distribution/`
- **基础约定与模板**：[文件命名约定](file-naming-convention.md)、[创作协作规则](creation-collaboration-rules.md)、[资料维护规则](material-maintenance-rules.md)、[规范术语表](vocabulary/README.md)、`system/templates/`

---

## 三、通用层红线

1. 若通用规则与具体作品已批准的专属设定冲突，**以作品专属设定为准**。
2. `system/` 永不硬编码单部作品的人名、章号或普通汉字禁词表；作品专名与字数配置留在对应项目的 `pipeline_config.json` 与 `验收变量.md`。
