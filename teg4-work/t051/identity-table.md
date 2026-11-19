# T-EXEC-051-02 第1节 身份核对表（只读核查，零写集改动）

基线：`main @ abe994e73263a9018557e4b21f21aca82118dbd0`｜修复分支：`fix/T-EXEC-051-02-skill-runtime`｜worktree `/private/tmp/t051`

## 一、唯一身份表

| 规范 skill id | 仓库真源路径 | install.sh | 运行时 catalog | 调用方引用 | 当前安装位 | 判定 |
|---|---|---|---|---|---|---|
| `novel-chapter-collab` | `skills/novel-chapter-collab/SKILL.md`（42 文件） | 有 | **有** | 自身 | `~/.agents/skills/`（124行·**漂移**） | 可加载，漂移 |
| `novel-chapter-review` | `skills/novel-chapter-review/SKILL.md`（1 文件） | 有 | **有** | collab | `~/.agents/skills/`（115行·**漂移**） | 可加载，漂移 |
| `novel-chapter-writer` | `skills/novel-chapter-writer/SKILL.md` | 有 | **有** | collab | `~/.agents/skills/`（永真一致） | 正常 |
| `novel-spine-architect` | `skills/novel-spine-architect/SKILL.md`（13 文件） | 有 | **无** | collab L14/L25、review、collab/templates | **未安装** | **真源齐全，未分发** |
| `novel-dialogue` | `skills/novel-dialogue/SKILL.md`（6 文件） | 有 | **无** | review §2.2、collab L17 | **未安装** | **真源齐全，未分发** |
| `general-acceptance-ten-questions` | `skills/general-acceptance-ten-questions/SKILL.md`（1 文件） | 有 | **无** | review §2.3、collab L18 | **未安装** | **真源齐全，未分发** |
| `novel-chapter-planner` | **仓库 main 无真源**；历史分支 `e617769` 有旧版 | **无** | **有** | `refresh_planning_artifact.py:20` 硬编码、`planning_state.json`、卡面 `reviewed_by` | `~/.agents/skills/`（71行·**新版**） | **无真源，阻断** |
| `novel-chapter-peers-architect` | **全仓零命中（含全部分支与 git 历史）** | — | 无 | 仅 LEAD 派工文本 | 无 | **不存在，疑为误写** |

## 二、歧义逐项裁定

### 1. `novel-chapter-peers-architect` vs `novel-spine-architect`

**证据**：
- `grep -rn "peers-architect"` 全仓 → 零命中
- `git log --all -S"peers-architect"` → 零提交
- `find -type d -name "*peers*"` → 无目录

**结论**：`peers-architect` 在代码/历史/安装位均无任何足迹，**不是历史名也不是别名，是派工文本中的误写**。真身唯一＝`novel-spine-architect`（frontmatter `name: novel-spine-architect`，目录同名）。

**处置**：不新建、不重命名、不复制。以 `novel-spine-architect` 为唯一规范 id。

### 2. `novel-dialogue` / `general-acceptance-ten-questions` 的授权入口

**证据**：
- 两者真源齐全，`install.sh` 均做全量拷贝＋diff 校验
- `skill-settings.json` **只有** `disabledSkillNames: [computer-use, mac-cua, office-gui-basics]`，**无 scope/allow 字段**
- `config.yaml` 无 skill 节
- 两者均**不在** disabled 列表

**结论**：`Skill is outside this task's assigned scope` **不是被禁用，也不是配置拒绝**。最可能成因＝**技能未安装 → 不在 catalog → 运行时无法在任务 scope 内解析到该 id**。此结论属**高置信推断，未取得运行时源码证实** → 标记 **UNVERIFIED（成因）**。

**关键**：不能把「装上文件」当作该报错的当然修复（派工明令）。安装后须重测。

### 3. `novel-chapter-planner` 来源与版本冲突

**三个版本并存**：

| 版本 | 位置 | 时间 | 特征 |
|---|---|---|---|
| A（旧） | 分支 `e617769`（未合并 main） | 2026-11-17 11:07 | L55「上层批准后重新生成」，**无** `refresh_planning_artifact` 引用 |
| B（新） | `~/.agents/skills/` 安装位 | 2026-11-17 19:44 | L56 引用 `refresh_planning_artifact.py`；按 `fact_dependencies` 定向 STALE |
| C | 仓库 main | — | **不存在** |

**决定性判据**：`refresh_planning_artifact.py`（main 现存）L20 硬编码 `reviewer != "novel-chapter-planner"` 即拒。**版本 B 与现行脚本契约一致，版本 A 与现行脚本脱节**。

**结论**：安装位副本不是脏副本，而是**比分支更贴现行契约的新版**。但它在仓库无真源 → 无法追溯、无法评审、`install.sh` 缺失、`references/card-v2-migration.md` 也缺。属**阻断**：不得直接覆盖进仓库（派工明令），须 LEAD 裁定。

### 4. 调用方引用一致性

六个技能 frontmatter `name` 与目录名**全部一致**（SAME），调用方引用 id 与规范 id **全部一致**。**不存在命名不一致问题**——排除这一可能成因。

## 三、漂移真实性

| 技能 | 真源 mtime | 安装位 mtime | 缺失章节 | 成因 |
|---|---|---|---|---|
| collab | 11-19（main） | 11-18 18:56 | **§4.1** | 真源 11-18 后由 `a01f95a`（bring verified #45 review gate onto main）新增 §4.1，安装位未同步 |
| review | 11-19（main） | 11-17 19:08 | **§5.1**（含 Scope A/B、失效与校验） | 同上，`a01f95a` 新增 |

**成因定性**：不是 install.sh 缺陷，是**真源更新后未重跑安装**（正常漂移）。临时 HOME 重装后 §4.1／§5.1 均在，逐文件 SHA 全一致。

## 四、隔离安装实测（临时 HOME）

`HOME=/private/tmp/t051home`，五个技能 install.sh 全部 rc=0，逐文件 SHA256 聚合校验：

| 技能 | 文件数 | 真源 SHA(12) | 安装 SHA(12) | 一致 |
|---|---|---|---|---|
| novel-spine-architect | 13 | `e5257fc476bd` | `e5257fc476bd` | ✅ |
| novel-dialogue | 6 | `e56776055676` | `e56776055676` | ✅ |
| general-acceptance-ten-questions | 1 | `86497c22d7f6` | `86497c22d7f6` | ✅ |
| novel-chapter-collab | 42 | `d04ad33d6400` | `d04ad33d6400` | ✅ |
| novel-chapter-review | 1 | `04f47c54ecbd` | `04f47c54ecbd` | ✅ |

frontmatter 合规（name==目录名、有 description、首行 `---`）：五者全部 OK。

## 五、运行时边界的硬事实

- 运行时 catalog 读取**固定 user 目录** `~/Library/Application Support/office-raccoon/agent/skills/`
- 该路径**无法用 HOME 环境变量重定向**（本会话 catalog 全 18 项 path 字段均指向真实 user 目录）
- **因此**：临时 HOME 能做到「安装一致性与 frontmatter 合规」，**做不到**「运行时真实加载」——后者需真实安装位，本轮被明令禁止

→ 第 3 节第 2 项（发现/加载）、第 3 项（路由/权限）**在「不碰真实安装位」约束下不可完成**，须 LEAD 裁定放开边界或改由他途。

## 六、阻断点汇总（须 LEAD 裁定）

| # | 阻断 | 性质 | 需裁定 |
|---|---|---|---|
| **P1-1** | `novel-chapter-planner` 仓库无真源，但被脚本硬编码为合法 reviewer | 生产依赖缺真源 | 是否纳入安装位新版为真源（需来源/许可确认），或另指路径 |
| **P1-2** | 运行时无法在临时 HOME 加载技能，真实安装位被禁 | 验收边界冲突 | 是否授权一次性真实安装（可逆），或接受「加载/路由」标 UNVERIFIED |
| **P2-1** | collab §4.1 / review §5.1 漂移 | 可修（重跑 install） | 无争议，随 A 项一并处理 |
| **UNVERIFIED** | scope 报错成因 | 未取得运行时源码 | 安装后重测才能证实/证伪 |
