# AGENTS.md — gpt-novel 协作工作区

本仓库是 zcode × qoder（双 CLI，含 CN 席）× ChatGPT 网页写手 三席协作的小说工作区（2026-11-14 起写手席回归 ChatGPT 管线；席位拓扑与通道现状唯一口径＝[席位运维手册](system/seat-operations-manual.md) §1—§3）。

**任何席位会话开工前必读 [COLLAB.md](system/COLLAB.md)**（协作契约：总线布局、任务票/留言格式、投递命令、回执协议、安全红线、挂起决策）。

快速入口：

- 投递工具：`~/.agents/skills/cli-seat-bus/scripts/collab_bus.sh`（zcode→qoder；`task` 开新会话 / `resume` 直达 / `inbox` 读邮箱）
- 协作总线：`.collab/`（registry / inbox / tasks / state / replies）
- 技能真源：`~/myProject/collab/cli-seat-bus/`（改协议只改真源后重跑 install.sh；外部真源不入库——作者 2026-11-29 裁定维持）
- 通用写作规则：`system/`；项目资料：`projects/`
- 文件命名约定：[system/file-naming-convention.md](system/file-naming-convention.md)
- **交付运行证据**（跑测试 / 验闸门 / 出验收报告 / 对方据你的证据判通过与否）：`system/skills/evidence-acceptance/`
  —— 三条判据（测的是不是目标、等价不算合规、拒绝路径零副作用）、反例矩阵、证据包结构、六类假通过陷阱（含"验伪命令自身静默失败"）
- 席位运维（通道配方/CLI 环境事实/故障处置，用工具前查）：[席位运维手册](system/seat-operations-manual.md)

红线速记：凭据不回显不入库；**不读 `~/.zcode/cli/config.json`**；qoder 调用一律 `--config-dir ~/.qoder`；不动对方席位未提交改动；回执末行 `RECEIPT: DONE` / `RECEIPT: FAILED`。
