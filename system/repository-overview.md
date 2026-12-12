# GPT novel

> 本文件 2026-12-04 由仓库根 `README.md` 归位至 `system/repository-overview.md`（单一 `system/` 原则，issue #85 第二交付段）；仓库根 `README.md` 只保留入口指针。

小说创作工作区。以 GitHub 作为正式资料源，按“通用规则 + 独立项目资料”组织内容。

## 目录

- [development/](development/README.md)：系统目标、需求、架构、决策、验证及各模块工程文档。
- [COLLAB.md](COLLAB.md)：跨席协作契约（总线布局、任务票与留言格式、回执协议、安全红线）——开工前必读。
- [seat-operations-manual.md](seat-operations-manual.md)：易变实测经验的唯一家（通道配方、环境事实、故障处置）；与 COLLAB 冲突时以 COLLAB 为准。
- [skills/](skills/)：本仓承载的写作与协作技能真源（`truth` 登记见 `skills/skill-edit-sync/scripts/truth_sources.conf`）。
- [system 模块说明](README.md)：跨项目通用写作规则、协作规则与资料维护规范。
- [file-naming-convention.md](file-naming-convention.md)：system/ 文件的英文 kebab-case 命名约定。
- [scripts/](scripts/)：仓库级闸门与工具（退役路径闸、bash 3.2 变量边界闸、CI 反空转检查、协作总线入口）——2026-12-03 由仓库根 `scripts/` 迁入（作者裁定「代码／规范／文档统一收进 `system/`」，issue #87 阶段 1）。
- [projects/](../projects/README.md)：各部小说的独立资料。
- [《空心纪元》](../projects/001_空心纪元/README.md)：首个入库项目。
- [projects/001_空心纪元/reviews/](../projects/001_空心纪元/reviews/)：该书／该卷的**评审产出**（结论报告＋验收原始读数）——产出随项目走。
- [archive/](../archive/)：封版与退役留档，只作历史证据，不是现行指令源。
- [development/engineering/evidence/](development/engineering/evidence/README.md)：已结案工单的历史取证保留件、以及一轮机制改动的过程记录（provenance），不是现行门禁。

## 维护原则

1. 系统设计与工程文档统一放在 `system/development/`（五份系统基线文档位于 `system/development/design/`，规范源入口＝[`development/README.md`](development/README.md)）；通用运行规则放在 `system/`；单部作品专属设定放在对应项目目录。
2. 每本书每类资料只保留一个现行版本；作者裁定以该书的《作者裁定录》为准。
3. 明确区分“已确认”“已采纳”“待细化”“待确认”，不把提案自动升级为事实。
4. 设定发生变化时，更新对应资料并记录必要的变更理由。
5. 目录保持轻量；只有实际出现资料需求时才增加分类。
6. 已退役的目录不靠记忆守：由 `system/scripts/check_retired_paths.sh` 机检（现行名单：仓库文档目录 2026-12-02 退役、取证工作目录 2026-12-02 退役），任何新增指向它们的引用、或目录复活，即 CI 失败；放行只按「文件＋行内字面片段」逐条登记，不接受整文件放行。
7. **评审＝一个模块，代码与产出分家**：评审的判据与规则在 `system/`，可执行的检查器在 `system/review/`（评审引擎唯一源码，2026-12-04 起）；**评审产出进对应项目目录**（`projects/<书>/reviews/`）；一轮机制改动的过程记录与取证包进 `system/development/engineering/evidence/`；纯历史快照进 `archive/`。仓库根不再有 `reviews/`（2026-12-03 作者裁定、issue #84 执行）。

## 当前状态

首个项目《空心纪元》已完成单一版本整理（2026-11-29 作者令）。
