# T-EXEC-051-02 只读运行时核验与 P1-1 来源追溯（补充裁定后）

执行时间：2026-11-19｜分支 `fix/T-EXEC-051-02-skill-runtime @ 2694571`｜基线 `main @ abe994e`

## 零、真实安装位零改动证明

| 项 | 值 |
|---|---|
| 核验前指纹 | `c5468426acc4553a6313955b7f74958ce77393397405f04d44495b45179f7b61` |
| 核验后指纹 | `c5468426acc4553a6313955b7f74958ce77393397405f04d44495b45179f7b61` |
| 结论 | **逐字节一致，零改动** |

口径：`find . -type f ! -path "*__pycache__*" | sort | xargs shasum -a 256 | shasum -a 256`（58 文件）
目录 mtime 未变（planner 11-17 19:44 / collab 11-18 16:24）。
**未执行任何 install / update / uninstall / 覆盖 / 删除 / 配置修改。**

## 一、技能发现（list）— 只读运行时接口

`list_skills(query="novel")` → **total = 4**

| id | 在 catalog |
|---|---|
| novel-chapter-collab | ✅ |
| novel-chapter-review | ✅ |
| novel-chapter-writer | ✅ |
| novel-chapter-planner | ✅ |
| **novel-spine-architect** | ❌ |
| **novel-dialogue** | ❌ |
| **general-acceptance-ten-questions** | ❌ |

## 二、技能加载（get）— list 不等于 load，逐个实测

| id | get_skill 返回 | 判定 |
|---|---|---|
| `novel-spine-architect` | `Error: Required Skill 'novel-spine-architect' is not found.` | **加载失败** |
| `novel-dialogue` | `Error: Required Skill 'novel-dialogue' is not found.` | **加载失败** |
| `general-acceptance-ten-questions` | `Error: Required Skill 'general-acceptance-ten-questions' is not found.` | **加载失败** |
| `novel-chapter-planner`（对照） | 成功返回 revision `a3c8a7dcec...` | **加载成功** |

**对照实验成立**：同一接口、同一会话，catalog 内技能可加载，catalog 外技能报 not found。故失败原因定位为**未注册**，不是权限拒绝。

## 三、路由（调用方 → 依赖）

调用点（真实安装位版本）：

- `collab/SKILL.md` L14：卷级规划 → `novel-spine-architect`
- `collab/SKILL.md` L17：对话八项 → `novel-dialogue`
- `collab/SKILL.md` L18：通用验收 → `general-acceptance-ten-questions`
- `review/SKILL.md` L32：`调用 novel-dialogue`
- `review/SKILL.md` L38：`调用 general-acceptance-ten-questions`

**路由结果**：三个目标 id 均不在 catalog → 调用必失败。与 #44 G 环节实测报错
`Skill is outside this task's assigned scope` **现象一致**。

> 措辞差异说明：本次实测错误文本为 `is not found`，历史记录为 `is outside this task's assigned scope`。
> 两者均指向「运行时解析不到该 id」，但**具体分支未取得运行时源码证实** → 保留 `UNVERIFIED（措辞差异成因）`。

## 四、P1-1 来源追溯（关键：推翻 ORPHAN 假设）

### 1. 安装位副本指纹

```
SKILL.md sha256 = 184ea53454719b28f22c08e91064acf4aa407ce532ad5f4dc06c2e0814f7878e
size = 4923   mtime = 2026-11-17 19:44:58
```

### 2. 该内容在 git 历史中存在

全历史扫描（`git rev-list --all` × blob sha256 比对）**命中多次**，首现：

| 时间 | 提交 | 标题 |
|---|---|---|
| 2026-11-17 12:50:28 | `b8c5015` | **Restrict stale chapter-card revalidation to chapter planner** |
| 2026-11-17 12:50:59 | `11b7328` | Align revalidation success fixture with chapter planner role |
| 2026-11-17 12:53:05 | `a0908e3` | Remove author bottleneck from delegated planning workflow |

### 3. 完整三文件存在于 #44 原目标基线

`a0908e3`（即 `acceptance/issue-44-frozen` 祖先，#44 原目标基线）：

| 文件 | blob |
|---|---|
| `skills/novel-chapter-planner/SKILL.md` | `db0d815c1b9cf60ce35fe423987edff86c8ca8f9` |
| `skills/novel-chapter-planner/install.sh` | `27894d42789746894c906f375130913efcafa577` |
| `skills/novel-chapter-planner/references/card-v2-migration.md` | `1b4bd5b406ddc15298df2449d10d9c58b5cf9d8b` |

**且 `git cat-file -p a0908e3:...SKILL.md | sha256` = `184ea534...` = 安装位副本逐字节一致。**

→ **安装位 planner 是该冻结基线的忠实安装产物，不是孤儿副本。**

### 4. 为何 main 没有

`main` 从未包含 `skills/novel-chapter-planner/`。该技能只在以下分支：
`evidence/local-runtime-verification`、`evidence/t-exec-045-runtime(-02)`、`integ/issue-44-with-45-fix`、`work/T-20261117-02-e2e-rerun`、`work/T-20261117-02-planning-state-runtime`、`acceptance/issue-44-frozen`。

**即：#44 的规划席技能迁移成果未合入 main，但已在生产安装位生效。**

### 5. 硬编码 reviewer 的原始理由

`b8c5015` 原 diff（`refresh_planning_artifact.py`）：

```python
+    if artifact.get("artifact_type") != "chapter_card":
+        raise ValueError("该入口只处理 chapter_card 制品")
+    if reviewer != "novel-chapter-planner":
+        raise ValueError("chapter_card 只能由 novel-chapter-planner 重新验证")
```

提交标题即理由：**Restrict stale chapter-card revalidation to chapter planner**——
即「STALE 章节卡只能由规划席重新验证」，属**职责分离**约束，不是身份冒充或走过场。

### 6. 与 main 现有脚本的关系

`main` 的 `skills/novel-chapter-collab/scripts/refresh_planning_artifact.py` L19-20 **已含**该约束（该脚本随 #45 修复进了 main），但**其配套的 planner 真源没进 main** → 形成「脚本要求某身份，而该身份在 main 无真源」的悬空状态。

## 五、裁定项对应

| 项 | 你的裁定 | 本轮执行 |
|---|---|---|
| P1-2 | 授权只读运行时核验 | ✅ 已做发现/加载/路由；零改动；无持久化副作用 |
| P1-1 | 不授权直接收编；先追溯来源 | ✅ 已追溯：**来源合法可证**（a0908e3 冻结基线），非 ORPHAN |
| 3 | reviewer 身份与 planner 真源分开 | ✅ 未冒充；仅记录脚本约束的职责分离原意 |
| 4 | 提交证据与最小修复方案，不进安装/改脚本/集成 | ✅ 本轮零代码改动 |

## 六、边界与未决

- **§2.2 / §2.3 / §2.4 仍未取得技能执行证据**：依赖技能不可加载，无法进入其判据流程。本轮**未伪造**任何 PASS。
- `UNVERIFIED（措辞差异成因）`：`is not found` vs `is outside this task's assigned scope` 的具体分支未证实。
- 真实安装位 planner 可加载但其真源不在 main → 属**配置悬空**，非我能自行消解。
