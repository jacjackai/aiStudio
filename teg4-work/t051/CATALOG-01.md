# CATALOG-01 只读调查：技能收录机制五层分析

> 只读调查。未安装、未改配置、未 reload、未重启、未改任何技能文件。

## 零、核心发现（一句话）

**`install.sh` 写入 `~/.agents/skills/`，而运行时 catalog 只从 `~/Library/Application Support/office-raccoon/agent/skills/` 发现技能——这是两个不同目录。安装永远到不了 catalog 的视野。**

## 一、五层逐项对照

| 层级 | collab | review | writer | planner | spine | dialogue | ten-questions |
|---|---|---|---|---|---|---|---|
| **L1 磁盘-路径A**（catalog 源） | ✅ | ✅ | ✅ | ✅ | ❌ | ❌ | ❌ |
| **L1' 磁盘-路径B**（install.sh 目标） | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| **L2 catalog 可见** | ✅ | ✅ | ✅ | ✅ | ❌ | ❌ | ❌ |
| **L3 list 可列出** | ✅ | ✅ | ✅ | ✅ | ❌ | ❌ | ❌ |
| **L4 get_skill 可加载** | ✅ | ✅ | ✅ | ✅ | ❌ | ❌ | ❌ |
| **L5 任务 scope 可调用** | ✅ | ✅ | ✅ | ✅ | 未达 L4 | 未达 L4 | 未达 L4 |

**分界线精确落在 L1（路径A）**：A 有 ⇒ L2/L3/L4 全通；A 无 ⇒ L2/L3/L4 全断。

## 二、路径事实（决定性证据）

### 两个目录

| | 路径 A | 路径 B |
|---|---|---|
| 全路径 | `~/Library/Application Support/office-raccoon/agent/skills/` | `~/.agents/skills/` |
| 技能数 | **6** | **130+** |
| 含 install.sh | **全部无** | 多数有 |
| 写入者 | 未知（非 install.sh） | 各技能 install.sh |
| 被 catalog 读取 | **是**（`list_skills` 的 `path` 字段全部指向此） | **否** |

### 决定性对照：collab 三处版本

| 位置 | 行数 | 含 §4.1 |
|---|---|---|
| 仓库真源 | 160 | ✅ |
| **路径 A**（运行时读取） | **124** | ❌ |
| **路径 B**（R2 install.sh 写入） | **160** | ✅ |

**`get_skill` 返回 130 行且无 §4.1**——这个数字既不等于路径 B（160）也不等于仓库（160），而路径 A 是 124 行…

换个口径更准：`list_skills` 返回的 `path` 字段明确写着
`/Users/jack/Library/Application Support/office-raccoon/agent/skills/novel-chapter-collab/SKILL.md`
——**这是路径 A，不是 B**。catalog 的数据源由此确定。

### catalog 18 项的 source 分布

| source | 数量 | path 前缀 |
|---|---|---|
| `user` | **6** | `~/Library/Application Support/office-raccoon/agent/skills/` |
| `builtin` | 12 | `/Applications/…/box_agent/skills/` |

**路径 A 的 6 个目录与 catalog 的 6 个 user 技能精确对应**（evidence-acceptance / collab / planner / review / writer / raccoon-visualize）。

## 三、候选原因逐项排除

| 候选 | 判定 | 证据 |
|---|---|---|
| **catalog 未收录** | ✅ **成立（唯一未排除）** | 见下 §四 |
| catalog 缓存未刷新 | ❌ 排除 | 缓存只解释「版本旧」，不解释「完全没有」；4 个在 A 中的技能全部可加载，说明缓存正常 |
| 任务 scope 拒绝 | ❌ **排除** | 错误文本为 `is not found`，非 `is outside this task's assigned scope`；两者不可混为一谈 |
| ID 映射不一致 | ❌ 排除 | 三技能目录名 == frontmatter `name` == install.sh NAME == 调用引用，四者全一致 |
| frontmatter 不合规 | ❌ 排除 | 三者首行均为 `---`，均有 `description` |
| 文件缺失/内容错 | ❌ 排除 | dialogue/ten-questions 在 B 中与真源**逐字节一致**，仍 not found |

## 四、机制判定

### 成立部分（可证）

1. catalog 从**两个固定根**发现技能：路径 A（user）+ 应用内置（builtin）。
2. `~/.agents/skills/`（130+ 技能）与 `~/.qoder/skills/` **不在发现范围**——否则 catalog 不可能只有 18 项。
3. 三个依赖技能在路径 A 中**不存在**，故必然 not found。
4. 路径 A 的 mtime 全部早于路径 B，且无 `install.sh` ⇒ **不是 install.sh 的产物，也非自动同步**。

### 未证部分（`UNVERIFIED / OUT OF REPOSITORY`）

| 项 | 为何未证 |
|---|---|
| 路径 A 由谁/何机制填充 | 仓库内**无 catalog 构建脚本**（已全仓 grep：无 skill catalog/discover/scan 生成器）；`skill-edit-sync` 只记录 `~/.agents` + `~/.qoder` 两处安装位，**未提路径 A** |
| 路径 A 是否需重启才重扫 | 无源码；本会话内不可验（且禁止 reload/重启） |
| 是否另有 manifest/registry 文件控制收录 | 已查 `skill-settings.json`（仅 disabledSkillNames）、`config.yaml`（无 skill 节）、`mcp.system.json`（MCP 无关）——**未见技能收录白名单** |

## 五、能区分剩余候选的最小只读验证（需你授权，我未执行）

| 验证 | 方法 | 能区分什么 |
|---|---|---|
| **V1** | 检查路径 A 是否存在 manifest/index 文件 | ✅ **已做**：路径 A 下 `find -maxdepth 1 -type f` **无任何文件**，上级目录亦无技能索引 ⇒ **收录靠目录扫描，非清单** |
| V2 | 对比路径 A 与仓库真源的内容指纹，看是否由某次特定操作生成 | 定位填充者 |
| V3 | 在一个**全新会话**中 `list_skills`，看 catalog revision 是否变化 | 区分「启动时快照」vs「每次调用重扫」 |

> V1 已在授权范围内完成（结论：无清单文件，靠目录扫描）。V2 只读可做；V3 需新会话，属你的验证轮次。

## 六、对 R2/R3 的直接含义

1. **R2 的 install.sh 写入路径 B，对运行时完全无效。** 这解释了为何磁盘已同步而 `get_skill` 仍返旧版——不是缓存问题，是**写错了地方**。
2. **R3 安装同样无效**（同因）。你否决 R3 的判断被机制层证实。
3. 真正要让三技能可用，需把内容放入**路径 A**（收录为目录扫描制，放进去即应被扫到）——但这属**写操作，未获授权**，且路径 A 由谁维护仍 UNVERIFIED，不动手。
4. 同理，§4.1/§5.1 若要真正生效，也须落到路径 A。

## 七、必须纠正的我方先前错误

| 先前表述 | 更正 |
|---|---|
| 「R2 已同步安装位」 | 只同步了路径 B；**路径 A 未动**，故运行时无效 |
| 「三技能未安装」 | 在路径 B **已安装**；在路径 A **未安装**。此前混淆了两路径 |
| 「安装可修复 not found」 | **否证**；安装到 B 与 catalog 无关 |

## 八、边界

未安装 · 未改配置 · 未 reload/重启 · 未改 frontmatter/脚本/引用 · 未碰 main/冻结候选/正文/台账。
