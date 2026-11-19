# V2 只读溯源：路径 A 的所有权与生命周期

> 只读。未修改任何目录、脚本、配置。未重启。

## 问 1：路径 A 六个技能分别对应仓库哪些 commit/blob？

| 技能 | 路径A 内容 sha256(12) | 行数 | 首次匹配提交 | 该提交在 main？ |
|---|---|---|---|---|
| novel-chapter-collab | `6a8202236944` | 124 | `a3f30ae`（11-18 18:54） | 是（亦见 `c89664c` 11-18 22:15） |
| novel-chapter-review | `a81a803f2fbe` | 115 | `a33abe1`（11-17 18:18） | 是 |
| novel-chapter-writer | `538dcf3a0594` | 62 | `e617769`（11-17 11:07） | **否**（#44 分支） |
| novel-chapter-planner | `184ea5345471` | 71 | `b8c5015`（11-17 12:50） | **否**（#44 分支） |
| evidence-acceptance | `8520708e9d01` | 183 | 与仓库 main **完全一致** | 是 |
| **raccoon-visualize** | `f6cbc94e6a17` | 317 | **仓库中不存在** | — |

### 决定性差异：路径 A 不是仓库的干净副本

| 技能 | 路径A | 仓库 | 差异 |
|---|---|---|---|
| collab | 43 文件 | 42 | A **多** `scripts/test_planning_state.py` |
| planner | 1 文件（仅 SKILL.md） | 2+（含 install.sh、references/） | A **缺** install.sh 与 references |

`test_planning_state.py` 精确匹配提交 `fe3ed337`（11-18 18:58「ci: wire the two unwired suites」）——**该提交不在 main**。

→ **路径 A 的 collab 混入了一个只在未合并分支上的文件。这不可能由 `install.sh`（写路径 B）产生。**

## 问 2：能否找到路径 A 的实际填充者和导入机制？

**未找到。判定 `UNVERIFIED / OUT OF REPOSITORY`。**

证据：
1. 仓库内**无 catalog 构建/发现/扫描脚本**（全仓 grep `skill.*catalog|catalog.*skill|scan.*skills|discover.*skill` 零命中）。
2. `skill-edit-sync` 技能只记录 **`~/.agents/skills/` + `~/.qoder/skills/`** 两处安装位，**全文未提路径 A**。
3. 路径 A 无 `install.sh`（六个技能全部没有）→ 不是任何 install.sh 的产物。
4. 各技能目录 mtime 分散于 11-16 08:47 至 11-18 18:56，**不是一次性批量导入**。

## 问 3：A 是应用缓存，还是正式安装目标？

**判定：应用自管的用户技能目录（runtime discovery root），兼具缓存与正式目录性质。**

关键证据：

| 证据 | 含义 |
|---|---|
| **`raccoon-visualize` 只存在于 A** | 它不在仓库、也不在 `~/.agents`。它是应用自带/应用安装的技能 → **A 是应用的技能存放地，不是本项目的镜像** |
| `~/…/agent/.raccoon-visualize-managed.json` 含 `digest` + `.raccoon-visualize-provisioned` = `installed` | **应用有技能安装机制并在 A 侧留下管理标记** |
| A 的 collab 含 `__pycache__/*.pyc`（cpython-312） | 该目录被**实际执行过**，是活的运行目录 |
| A 的 planner 只有 SKILL.md，缺 install.sh/references | 应用导入时**只取 SKILL.md 或部分内容**，不整份复制 → 符合「导入」而非「镜像」 |

→ **A 是应用管理的目录，其内容由应用的导入/安装流程产生，不是本项目的同步目标。**

## 问 4：项目应调整安装器、加同步步骤，还是调用应用导入接口？

**三选一的证据倾向：需调用应用支持的导入机制（现无证据表明该项目可直接写 A）。**

理由：
1. `install.sh` 全部指向 `~/.agents` + `~/.qoder`，这是**应用不读取**的目录 → 属**设计错位**，非单个脚本缺陷。
2. 直接写 A 会**绕过应用导入机制**（A 里暴露 `managed-revisions.json`、`provisioned` 等应用侧状态文件，手写会与这些状态脱节）。
3. A 中 collab 混入未合并分支的文件 `test_planning_state.py`，说明**历史上有过非 install.sh 的写入路径**，其来源不明——贸然手写会加剧状态不一致。

**因此：不批准直接写 A 是正确判断。** 需要的是应用侧支持的导入接口，或在应用外部维护、由应用触发的同步流程。**具体接口名与调用方式：`UNVERIFIED / OUT OF REPOSITORY`。**

## 五、对 R2 的最终结论（与你的裁定一致）

| 项 | 状态 |
|---|---|
| R2 路径 B 磁盘同步 | **PASS** |
| R2 运行时有效性 | **BLOCKED**（目标目录未被 catalog 读取，重启无效） |
| R2 总体 | **NOT CLOSED** |

**追加证据**：路径 A 的 collab 是 124 行旧版，路径 B 已是 160 行含 §4.1。二者**永远不会自动对齐**——因为它们由不同机制维护。

## 六、需要平台/运行时提供的最小证据（到此停止，不猜测性修复）

| # | 需要什么 | 用途 |
|---|---|---|
| 1 | 技能导入接口的官方说明（CLI/API/UI 路径） | 确定「正确安装」的方式 |
| 2 | A 的目录契约：哪些文件被读取（仅 SKILL.md？还是含 scripts/templates？） | 决定安装内容粒度 |
| 3 | `managed-revisions.json` 语义 | 判断手动变更是否会被覆盖 |
| 4 | A 与 `~/.agents` 的关系是否为「应用只读自己的副本」 | 确认双目录是否应长期并存 |

## 七、边界

未修改任何目录、脚本、配置 · 未重启 · 未安装 · 未碰 main/冻结候选/正文/台账
