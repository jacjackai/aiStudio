# 最小修复方案（待 LEAD 批准，本轮不实施）

## 方案 R1：planner 真源归位（P1-1）

**依据**：安装位副本 = `a0908e3:skills/novel-chapter-planner/SKILL.md` 逐字节一致（sha256 `184ea534...`）。
来源合法、可追溯、属 #44 冻结基线，**非 ORPHAN**。

| 动作 | 内容 |
|---|---|
| 引入 | 从 `a0908e3` 取回 3 文件到 `skills/novel-chapter-planner/` |
| blob | `db0d815c` (SKILL.md) / `27894d42` (install.sh) / `1b4bd5b4` (references) |
| 脚本改动 | **零**（`refresh_planning_artifact.py` 已含约束，无需动） |
| 风险 | 引入后需同步考虑 #44 是否因此可推进（但那是另一票，不属本轮） |

**不做**：不收编安装位文件本身（按令），只从 git 冻结基线取；
不删安装位（按令）；不改 reviewer 硬编码（它是职责分离，不是缺陷）。

## 方案 R2：collab/review 漂移同步（P2-1）

**依据**：`a01f95a`（bring verified #45 review gate onto main）给真源加了 §4.1/§5.1，安装位未重装。

| 动作 | 内容 |
|---|---|
| 修复 | 重跑 `install.sh`（真源为权威，脚本自带 `diff -r` 校验） |
| 代码改动 | **零** |
| 当前差异 | collab 真源 `d04ad33d` vs 安装位 `816290c1`；review 真源 `04f47c54` vs 安装位 `be27b38e` |
| 影响 | 安装位缺 §4.1（审查记录持久化与派工闸）与 §5.1（双时点契约）→ 已安装版本无法执行 review-record 流程 |

## 方案 R3：三个依赖技能分发（P1-2 后续）

**依据**：真源齐全（spine 13 文件 / dialogue 6 / ten-questions 1），install.sh 均 rc=0，临时 HOME 62 文件零 DIFF。

| 动作 | 内容 |
|---|---|
| 修复 | 真实执行 install.sh（**需你单独批准**） |
| 代码改动 | **零** |
| 预期效果 | 三技能进入 catalog → 可加载 → 路由可用 → §2.2/§2.3 可执行 |

**但**：装完仍需重测 `is not found` 是否消失。若消失，则 G 环节历史报错成因被证实为「未注册」；若仍报 `outside scope`，则另有 scope 机制未查明（保持 UNVERIFIED）。

## 执行顺序建议

1. R1 + R2（真源与分发，零代码改动）
2. 真实安装（需批准）→ 复测加载/路由
3. 若加载成功 → 用合成夹具补 §2.2/§2.3/§2.4
4. 全部证据齐后，再谈 #44 G 范围

## 明确不做（按令）

- 不合并、不 PR、不部署、不改 main
- 不改脚本、不改 reviewer 硬编码、不放宽门禁
- 不动 #47/#48/#49 已验收成果
- 不动正文、卡、canon、ledger
