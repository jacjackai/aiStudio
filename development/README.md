# 系统开发文档入口

本目录是 `gpt-novel` 系统开发知识的唯一规范入口，按**系统级文档**与**模块级文档**组织。这里存放目标、需求、架构、决策、开发规则、接口契约和验证证据；不存放运行代码，也不替代技能或作品本身的规范真源。系统设计与工程文档统一归入 `development/`；既有 `docs/skill-migrations/` 保留为迁移记录，不作为第二套系统设计文档目录。

## 一、系统级文档

| 文档 | 职责 | 当前状态 |
|---|---|---|
| [SYSTEM_CHARTER.md](SYSTEM_CHARTER.md) | 系统定位、最终目标、原则、边界和成功定义 | 初始基线已建立 |
| [SYSTEM_REQUIREMENTS.md](SYSTEM_REQUIREMENTS.md) | 端到端能力链、需求、依赖和状态追踪 | 初始基线已建立；细项待分解 |
| [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md) | 仓库边界、产品运行时架构和模块关系 | 仓库边界已记录；运行时架构待考古 |
| [SYSTEM_DECISIONS.md](SYSTEM_DECISIONS.md) | 系统级决策、理由、后果和待决项 | 初始决策登记已建立 |
| [SYSTEM_VALIDATION.md](SYSTEM_VALIDATION.md) | 验证层级、判定词汇、证据要求和验收原则 | 初始框架已建立；阶段门待定义 |
| [SYSTEM_DESIGN_MEMO.md](SYSTEM_DESIGN_MEMO.md) | 当前设计讨论、确认结论、待决问题和证据索引 | 持续更新的讨论记录，非规范文件 |

**使用规则：**
- 系统目标与原则以 Charter 为准；需求以 Requirements 为准；跨模块结构以 Architecture 为准；已确认决策以 Decisions 为准；验证口径以 Validation 为准。
- Memo 用于保存讨论过程和未决问题。结论正式确定后，应同步进入对应正式文档；Memo 不得成为第二套规范。
- 模块专属规则和决策仍以模块文档为准，系统级文档只定义跨模块关系并链接到模块真源。
- 作品专属规则与资料归入 `projects/<project>/`，不写入系统级规范。

## 二、模块级开发文档

### Distribution（当前已登记模块）

跨客户端技能发现、依赖解析、打包、安装、完整性验证、更新与回滚能力。实现位于 `system/distribution/`，文档位于 [distribution/](distribution/README.md)。

| 文档 | 职责 |
|---|---|
| [distribution/README.md](distribution/README.md) | 模块入口、命令和文档导航 |
| [distribution/ARCHITECTURE.md](distribution/ARCHITECTURE.md) | 模块目标架构、依赖、生命周期和边界 |
| [distribution/DEVELOPMENT_RULES.md](distribution/DEVELOPMENT_RULES.md) | 实施不变量、安全规则、变更流程 |
| [distribution/CLIENT_CONTRACT.md](distribution/CLIENT_CONTRACT.md) | 客户端适配契约与逐客户端验证状态 |
| [distribution/DECISIONS.md](distribution/DECISIONS.md) | 模块 ADR-001 至 ADR-010 |

模块文档中的目标架构、实现状态和客户端运行时证据必须分开阅读；模块文档明确标记的 UNCERTAIN 不得被系统级摘要升级为 PASS。

## 三、当前规范真源与资产归属

| 资产类别 | 规范/实现真源 | 说明 |
|---|---|---|
| 通用创作规则 | `system/` | 跨作品适用；由 [system/README.md](../system/README.md) 导航 |
| 技能定义与技能资源 | `skills/<skill-id>/` | 技能源文件唯一；分发安装件是生成输出 |
| 系统模块实现 | `system/<module>/` | 模块代码、配置和模块测试 |
| 模块工程文档 | `development/<module>/` | 与实现模块对应 |
| 作品专属资料 | `projects/<project>/` | 世界观、人物、剧情、大纲、正文及项目验收变量 |
| 历史档案 | 明确标记的 archive / migration 路径 | 供追溯，不自动构成现行规则 |

当前仓库可识别到的技能目录包括：`evidence-acceptance`、`general-acceptance-ten-questions`、`novel-chapter-collab`、`novel-chapter-planner`、`novel-chapter-review`、`novel-chapter-writer`、`novel-dialogue`、`novel-spine-architect`、`person-calibrate`、`skill-edit-sync`。技能不是系统模块目录；其职责和调用关系应以各自 SKILL.md 为准。

## 四、目录与变更约定

- 系统级实现代码、配置和自动化测试归入 `system/<module>/`。
- 对应的开发文档归入 `development/<module>/`。
- 跨模块架构与全局开发约定放在本目录根部。
- 技能内容以 `skills/` 为唯一规范来源；系统规则不得复制技能内部的专业判据。
- 作品资料以 `projects/` 为唯一项目真源；不得把作品专名、章节路径和项目参数固化进通用规则。
- 新模块必须同时登记实现入口和文档入口，并说明与现有模块的边界。
- 修改模块行为时，同步更新模块文档；只有跨模块契约或系统级决策变化时才修改系统级文档。
- 文档状态必须区分 CONFIRMED、PENDING、UNVERIFIED 等，不得把推测或历史痕迹写成已验证事实。
- 新增系统级与开发文档使用英文文件名，采用稳定、可跨平台处理的描述性命名；正文语言不受此限制。已有中文文件名作为历史资产保留，不在无专项迁移评估时批量改名。
