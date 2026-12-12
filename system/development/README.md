# 系统开发文档入口（双层基线统一索引）

本目录是 `gpt-novel` 系统开发知识的唯一规范入口。系统基线按**两层职责**组织：`design/`（系统设计基线）与 `engineering/`（工程治理基线）。本 README 是两层基线的**统一入口与权威性说明**，不以任一侧原始 README 为最终版本。

## 一、两层职责

| 层 | 目录 | 职责 | 语言 |
|---|---|---|---|
| 系统设计层 | [`design/`](design/) | 我们要建设**什么系统**，以及它应该具备**什么能力**：系统目标、产品架构、功能子系统、产品边界、需求与验收门槛 | 中文为主 |
| 工程治理层 | [`engineering/`](engineering/) | 我们**如何组织仓库和工程活动**，确保系统被持续建设和维护：仓库分层所有权、代码文档分离、所有权与变更控制、工程验收 | 英文为主 |

两层是**职责隔离**，不是版本新旧关系；`engineering/` 不是 `design/` 的替代或升级版。语言暂不强制统一，不得为英文文档风格牺牲设计信息。

> **与 Issue #58 票面口径对应（2026-12-01 修订）**：#58 票面写「平铺五份 `development/SYSTEM_*.md`」，为 11-24 首版（`system/SYSTEM_*.md`→仓库文档目录→`development/` 顶层平铺）的历史表述；现行形态＝本文件的 **design/＋engineering/ 双层**（2026-11-25 相整合、LEAD 批准，commit `a928983`），票面路径描述自此以本 README 为准。五份设计层基线位于 `design/`，工程层五份＋`SYSTEM_DESIGN_MEMO` 为票面外增量；#58 的修订型收口（决策降级、引用与基线刷新、八类映射补全）见 2026-12-01 批次。

## 二、文档清单与职责

### design/（系统设计层，源自 system-foundation 期的仓库文档目录）

| 文档 | 职责 |
|---|---|
| [SYSTEM_CHARTER.md](design/SYSTEM_CHARTER.md) | 系统使命、目标、产品边界、明确不做的事项、成熟度声明、作者与系统决策权关系 |
| [SYSTEM_ARCHITECTURE.md](design/SYSTEM_ARCHITECTURE.md) | 产品/系统架构、八类功能子系统、关键数据对象、架构缺口 |
| [SYSTEM_REQUIREMENTS.md](design/SYSTEM_REQUIREMENTS.md) | 系统需求、能力矩阵、目标验收门槛 |
| [SYSTEM_DECISIONS.md](design/SYSTEM_DECISIONS.md) | 设计决策登记（DESIGN 决策正文，共用 SYS-DEC 编号） |
| [SYSTEM_VALIDATION.md](design/SYSTEM_VALIDATION.md) | 设计层验收语义、当前可引用证据、目标验收门槛 |

### engineering/（工程治理层，源自原 `development/` 顶层）

| 文档 | 职责 |
|---|---|
| [SYSTEM_CHARTER.md](engineering/SYSTEM_CHARTER.md) | 仓库与工程活动边界、工程实施与代码文档管理规则、所有权与变更控制 |
| [SYSTEM_ARCHITECTURE.md](engineering/SYSTEM_ARCHITECTURE.md) | 工程架构：仓库如何分层、代码和文档如何组织、模块如何归属 |
| [SYSTEM_REQUIREMENTS.md](engineering/SYSTEM_REQUIREMENTS.md) | 工程需求与工程验收要求 |
| [SYSTEM_DECISIONS.md](engineering/SYSTEM_DECISIONS.md) | 工程决策登记（ENGINEERING 决策正文 + 指向 DESIGN 决策的跨层指针） |
| [SYSTEM_VALIDATION.md](engineering/SYSTEM_VALIDATION.md) | 工程验证框架、证据契约、阶段门 |
| [SYSTEM_DESIGN_MEMO.md](engineering/SYSTEM_DESIGN_MEMO.md) | 工程治理设计说明（枢纽元文档，被各文档引用） |
| [evidence/](engineering/evidence/) | 历史执行证据包（只作 provenance，不是现行指令源；现行证据契约仍只在 `SYSTEM_VALIDATION.md`） |

### 模块级文档

模块专属规则与决策仍以模块文档为准，系统级文档只定义跨模块关系并链接到模块真源。当前已登记模块：

- **Distribution**：跨客户端技能分发，仓库归属＝实现 `system/distribution/`（引擎 `skillctl.py`、闭包解析器 `dep_closure.py`、客户端登记 `clients.json`），规范与开发文档 `system/development/distribution/`（入口 [README](distribution/README.md)：ARCHITECTURE / CLIENT_CONTRACT / CLIENT_REPORT / DECISIONS / DEVELOPMENT_RULES；issue #59 收口后正式纳入 main 基线）。

## 三、权威性规则

- **系统目标 / 产品架构 / 功能子系统 / 产品边界 / 需求能力矩阵 / 验收门槛** → 以 `design/` 为规范源。
- **工程目录分层 / 代码文档分离 / 所有权 / 模块添加 / 变更控制** → 以 `engineering/` 为规范源。
- **CHARTER 共同主题的规范源归属**（经规划席裁定）：
  - `design/SYSTEM_CHARTER.md` 规范：系统使命、目标与产品边界；明确不做的事项；系统成熟度声明；作者与系统之间的决策权关系；**作者授权是系统执行外部动作的前提**。
  - `engineering/SYSTEM_CHARTER.md` 规范：仓库和工程活动的边界；工程实施、代码与文档管理规则；所有权、变更控制和工程验收要求。
  - 工程章程涉及作者授权时，**引用 `design/SYSTEM_CHARTER.md`**，不得另行定义一套授权规则。删除、覆盖、合并、提交、推送等实际 Git 操作仍须遵守作者明确授权，工程章程不自行扩大执行权限。

## 四、引用关系与枢纽文档

- 两层各有一份 `SYSTEM_CHARTER / ARCHITECTURE / DECISIONS / REQUIREMENTS / VALIDATION`，**同名不同层**，按本 README 第二节职责选用，勿混用。
- [`engineering/SYSTEM_DESIGN_MEMO.md`](engineering/SYSTEM_DESIGN_MEMO.md) 是**工程治理设计说明**枢纽元文档，被 `engineering/` 五份基线与模块文档引用（工程层内以相对路径 `SYSTEM_DESIGN_MEMO.md` 引用，同层迁移后自然有效）。它持续更新、非规范文件，结论正式确定后应同步进入对应正式文档。

## 五、变更规则

1. **编号**：`SYS-DEC` 为唯一系统决策编号体系，**两层共用同一编号空间、全局唯一、不重复**；每条决策标明 **DESIGN** 或 **ENGINEERING** 领域，决策正文归入所属层。设计层历史 `DEC-00x` 编号保留为历史引用、不重排、不复用；`SYS-DEC-010` 已退役，禁止复用。
2. **跨层变更须做影响分析**：只有当变更实质影响另一层的规范内容时，才同步修改另一层；不为形式上的双侧同步制造重复内容。两侧存在依赖时，必须记录关联关系。
3. **单真源**：同一规则、设定或状态只保留一个权威正文位置（见 SYS-DEC-016）。决策正文亦然：DESIGN 决策正文只在 `design/`，ENGINEERING 决策正文只在 `engineering/`，另一侧仅存跨层指针不重复正文。
4. **历史保护**：系统设计内容（含历史演进成果）不得因未被当前分支引用而降格为过时材料；不得以提交时间较新作为内容取舍依据。
5. **模块级入口**：模块文档保持独立，模块变更更新模块文档，系统级文档仅在跨模块契约或决策受影响时改动（见 SYS-DEC-007）。

## 六、统一决策索引（旧→新编号映射表）

`SYS-DEC` 两层共用编号空间：**DESIGN 决策**正文见 [`design/SYSTEM_DECISIONS.md`](design/SYSTEM_DECISIONS.md)，**ENGINEERING 决策**正文见 [`engineering/SYSTEM_DECISIONS.md`](engineering/SYSTEM_DECISIONS.md)。下表记录设计层历史 `DEC-00x` → `SYS-DEC` 的完整映射、领域与语义等价依据。

| 旧编号 | 决策标题 | 新编号 | 领域 | 关系 / 语义等价依据 |
|---|---|---|---|---|
| DEC-001 | 通用系统与作品资料分层 | SYS-DEC-012 | ENGINEERING | 迁移（新编号），内容归工程治理 |
| DEC-002 | 作者可介入或不介入端到端生产 | SYS-DEC-001 | DESIGN | 语义等价：同一「端到端自主生产为最终目标 + 作者可在任意阶段介入」，B 侧正文更详尽 |
| DEC-003 | 平台操作受授权与规则约束 | SYS-DEC-004 | DESIGN | 语义等价：同一「创建/发布/连载受作者授权与平台规则约束，不伪造成功」 |
| DEC-004 | 创作规划层级分离 | SYS-DEC-013 | DESIGN | 迁移（新编号） |
| DEC-005 | 单章写手只交正文，审查独立 | SYS-DEC-014 | DESIGN | 迁移（新编号） |
| DEC-006 | 单章生产由编排器串接 | SYS-DEC-015 | DESIGN | 迁移（新编号） |
| DEC-007 | 规则、设定与证据只有一个真源 | SYS-DEC-016 | ENGINEERING | 迁移（新编号），内容归工程治理 |
| DEC-008 | 验收版本绑定、证据可复核、失败关闭 | SYS-DEC-017 | ENGINEERING | 迁移（新编号），内容归工程治理 |
| DEC-009 | 规则准入与复杂度控制 | SYS-DEC-018 | ENGINEERING | 迁移（新编号），内容归工程治理 |
| DEC-010 | 当前 main 不是端到端自动出版系统 | SYS-DEC-008 | ENGINEERING | 语义等价：同一「目标能力 ≠ 已验证实现」，SYS-DEC-008 为通用表述 |
| DEC-011 | 八类能力独立，工作流编排可选 | SYS-DEC-011 | DESIGN | 完全相同：同一决策，作者 2026-11-26 确认，Issue #58，八项逐句对应 |

编号统计（设计层 DEC-00x 共 11 条）：**4 条语义等价 + 7 条迁移新编号 = 11 条**。语义等价：DEC-002→001、DEC-003→004、DEC-010→008、DEC-011→011（完全相同）。迁移新编号（7 条）：DEC-001→012、DEC-004→013、DEC-005→014、DEC-006→015、DEC-007→016、DEC-008→017、DEC-009→018。

有效决策口径：`SYS-DEC` 两层共用编号空间 001–018（共 18 个位置）。其中 **DESIGN 有效决策 11 条**（正文在 design/）+ **ENGINEERING 有效决策 6 条**（正文在 engineering/，SYS-DEC-007/008/012/016/017/018）= **有效决策 17 条**；`SYS-DEC-010` 为已分配但**退役**的编号（保留记录、非有效决策、禁止复用），不计入有效决策。

未被 DEC-00x 覆盖的 SYS-DEC（源自原工程基线、属设计职责）：SYS-DEC-002/003/005/006/009。`SYS-DEC-010` 退役禁用。工程层另含无旧编号的 SYS-DEC-007。未决事项（UD-01…05）已迁为设计层 OPEN DECISIONS，理由与状态完整保留。

## 七、目录来源与历史

- `design/` 内容迁移自 system-foundation 分支（该远端分支 2026-12-02 已不存在，可 `git ls-remote --heads origin` 复核）；历史线：曾把系统设计文档集中放在仓库文档目录里，文件名形如 `SYSTEM_*.md`。
- `engineering/` 内容迁移自原 `development/` 顶层（演进线：代码与文档分离进 `development/`）。
- `engineering/evidence/2026-11-18_pipeline-contract/` 迁自 2026-11-18 的取证工作目录（该目录 2026-12-02 退役删除，LEAD issue #83 判词 `7353027479`）；未迁移件由 `archive/*` tag 保全可达性，逐件锚点见包内 README。
- 两侧原始分支与文档保留为内容与历史回滚锚点，迁移不等于旧来源可清理。