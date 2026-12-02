# GPT novel

小说创作工作区。以 GitHub 作为正式资料源，按“通用规则 + 独立项目资料”组织内容。

## 目录

- [development/](development/README.md)：系统目标、需求、架构、决策、验证及各模块工程文档。
- [COLLAB.md](COLLAB.md)：跨席协作契约（总线布局、任务票与留言格式、回执协议、安全红线）——开工前必读。
- [席位运维手册.md](席位运维手册.md)：易变实测经验的唯一家（通道配方、环境事实、故障处置）；与 COLLAB 冲突时以 COLLAB 为准。
- [skills/](skills/)：本仓承载的写作与协作技能真源（`truth` 登记见 `skills/skill-edit-sync/scripts/truth_sources.conf`）。
- [system/](system/README.md)：跨项目通用写作规则、协作规则与资料维护规范。
- [projects/](projects/README.md)：各部小说的独立资料。
- [《空心纪元》](projects/001_空心纪元/README.md)：首个入库项目。
- [reviews/](reviews/2026-11-12_整卷三方评审对账.md)：整卷评审与跨席对账留档；只作通用写作机制的准入证据，不属作品资料层，也不改作品目录。
- [archive/](archive/)：封版与退役留档，只作历史证据，不是现行指令源。

## 维护原则

1. 系统设计与工程文档统一放在 `development/`（五份系统基线文档位于 `development/design/`，规范源入口＝[`development/README.md`](development/README.md)）；通用运行规则放在 `system/`；单部作品专属设定放在对应项目目录。
2. 每本书每类资料只保留一个现行版本；作者裁定以该书的《作者裁定录》为准。
3. 明确区分“已确认”“已采纳”“待细化”“待确认”，不把提案自动升级为事实。
4. 设定发生变化时，更新对应资料并记录必要的变更理由。
5. 目录保持轻量；只有实际出现资料需求时才增加分类。
6. 已退役的目录不靠记忆守：仓库文档目录（2026-12-02 退役）由 `scripts/check_docs_path_retired.sh` 机检，任何新增指向它的引用即 CI 失败。

## 当前状态

首个项目《空心纪元》已完成单一版本整理（2026-11-29 作者令）。
