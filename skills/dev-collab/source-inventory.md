# dev-collab · 源文件盘点与上传取证（NUC-COLLAB-SKILL-001）

> **本文件是上传取证产物，不是技能本体的一部分。** 技能负载 = 本目录下除本文件外的 21 个文件。
> 本文件按 Issue #7 本轮指令放置于 `skills/dev-collab/source-inventory.md`。

> **更新说明（规划席，2026-10-19）**：以下 §3 等哈希/测试读数是 DSH 上传时的**初始快照**，不是当前分支 HEAD 的清单。上传后规划席已在同一分支修改 SKILL.md、传输手册、协议模板、注册表模板、`collab_registry.py` 与其测试，以落实续聊恢复规则；当前版本以分支最新提交为准。旧清单保留作上传时证据，不得用于验证当前 HEAD 或直接部署。

> **【漂移处置闭环 · 2026-10-23】本文档 §7 记录的「真源 dshDev/dev-collab 停在 v2.1.0」问题已处置完毕，本节内容仅作历史证据：**
> - 2026-10-23 17:15：`~/myProject/dshDev/dev-collab/SKILL.md` 已回写为 v3.0.1（与安装位同版本）。
> - 2026-10-23 21:42：真源补齐 `install.sh` / `scripts/` / `references` 完整 v3 载荷，并执行 `install.sh` 同步到 `~/.agents/skills/dev-collab` 与 `~/.qoder/skills/dev-collab`。
> - 处置后核验（2026-10-23 22:41，skill-miner 复核）：真源与两处安装位**同名文件哈希全部一致**（SKILL.md 版本 v3.0.1，SHA-256 前缀 `e06641f6…`）；`check_skill_copies.sh dev-collab` 复跑 rc=0（真源唯一、安装位逐字节对齐）。
> - 执行者说明：dshDev 仓库未跟踪 `dev-collab/`（`git ls-files` 计数 0），本次回写无 git commit 留痕；执行者未能从现存会话日志唯一归因，推测为 2026-10-23 晚间本地会话/手动操作。本文档 §7 的 v2.1.0 描述只代表 2026-10-19 时点状态，**不代表当前状态**。

- 任务：NUC-COLLAB-SKILL-001（Issue #7）· 子任务「dev-collab 技能上传 GitHub，供规划席直接维护」
- 角色：DSH_EXECUTOR
- 盘点时刻：2026-10-19（Asia/Shanghai）
- 分支基线：`origin/main` = `003bbeff3c4be749635a3dffaeb9033ef40d0b7d`
- 本分支：`task/nuc-collab-skill-001-source-upload`
- **本轮只做上传与取证：未修改任何技能正文/脚本/验收规则，未部署，未安装，未覆盖本地技能目录，未合并任何 PR。**

---

## 1. 结论速览

| 项目 | 读数 |
|---|---|
| 被检位置 | `~/.agents/skills/dev-collab/` 与 `~/.qoder/skills/dev-collab/` |
| 两处文件数（排除缓存） | 21 / 21 |
| 两处总字节 | 190,272 / 190,272 |
| 两处是否一致 | **逐字节一致（21/21 文件 SHA-256 全等，文件清单亦相同）** |
| 差异 | **无内容差异**；仅 4 个文件的 mtime 存在数分钟差（复制先后所致，见 §5） |
| 已上传 | `skills/dev-collab/`（21 文件）+ 本盘点文件 |
| 敏感文件 | 未上传任何凭证/令牌/配置/日志（排除清单见 §6） |
| 本地上传后校验 | 从 GitHub 重新下载比对（见 PR 描述与 Issue #7 评论） |

**关键提示（请规划席优先看）**：被上传的快照**并非** Issue #7 上一轮 R2 报告所锚定的那份状态——
`scripts/collab_registry.py` 与 `scripts/test_collab_registry.py` 两个文件在 R2 报告之后发生了变更，
测试总数由 **82 → 125**，而 Issue #7 中**没有对应这两处变更的报告**。逐条对账见 §7。

---

## 2. 两份本地副本的实际路径

| 副本 | 绝对路径 | 上传时是否存在 |
|---|---|---|
| A | `/Users/jack/.agents/skills/dev-collab/` | 存在 |
| B | `/Users/jack/.qoder/skills/dev-collab/` | 存在 |

两处均为目录，含 `SKILL.md` + `references/` + `scripts/`。

---

## 3. 文件清单与 SHA-256（21 文件，两处完全相同）

下表的 SHA-256/大小对**副本 A 与副本 B 均成立**（逐文件实测相等，未做任何取舍或覆盖）。

| # | 相对路径 | 字节 | SHA-256 |
|---|---|---|---|
| 1 | `SKILL.md` | 15064 | `1a626899c7709f0c070cc73cf25f9c6c560ad48466afb3862201a0f49c356405` |
| 2 | `references/examples/collab_3seat.json` | 1710 | `92336f9198e8103f1fa9180e8668b2ca03eb4ba14da2c253fc372b24d20e6ae4` |
| 3 | `references/examples/collab_4seat.json` | 2036 | `0f86590e35deb08d8cc772ed4641694cab7147c9fa69a5964e447f38e5de5d69` |
| 4 | `references/examples/collab_5seat.json` | 2429 | `a36fe09a71dc8ad449f6b4778c99d90dae28ea30058fd24ff367b73e1687f380` |
| 5 | `references/examples/collab_6seat.json` | 2847 | `becbb69a3b23bd58136ec710329b993e1a50060a68641721da1430db33127282` |
| 6 | `references/protocol_template.md` | 7635 | `7d8eb3e3e616a9b474c72ce8656fe4dc1db2fab919d7238e3e2728a0d90f9d51` |
| 7 | `references/registry_issue_template.md` | 1223 | `3c69b2986c89269422dae1dc5070c93752431a963dca52ec7a59e5327ca89636` |
| 8 | `references/transport_manual.md` | 7344 | `085b0813946760b703b282a4e2c8cfd3ff99326441e9c3c56be531101000b05c` |
| 9 | `scripts/_fixtures/collab_registry_r2_ac693449.py` | 17763 | `ac693449f6ac5ef57ec187bd610743dbdaeef2938251c4733ae765b3ebaba657` |
| 10 | `scripts/collab_bootstrap.py` | 7096 | `4ad6f92d4bdab2a09f09d7941275730776b7ea5d84080e45249c1b21110232a6` |
| 11 | `scripts/collab_check.py` | 10359 | `d6c01bc0d175c794b1b59788f9d163818bd12b75f13ad8295c092753e31414db` |
| 12 | `scripts/collab_init.py` | 12619 | `888927024daa28030876698875603e49349dbe3f02f5301b00b624490acf7313` |
| 13 | `scripts/collab_registry.py` | 21128 | `4837a06bac369e8669d9b66b7e983a503442dfbe09783684ffcd678e608fde2f` |
| 14 | `scripts/collab_schema.py` | 12566 | `4c1b2c7a9b0e055ae2a1f386c36a9a6df009ea2407b17dd3a8819259157824d3` |
| 15 | `scripts/collab_send.py` | 4315 | `ad245d12d688801945751c847cb81030736331994d5f983a2e141913704a9e5d` |
| 16 | `scripts/collab_watch.py` | 4389 | `e4469982561824294e75909bacfe85df3de72a4ad51774fbae6f85317b9d2f24` |
| 17 | `scripts/probe_collab_registry_status_authority.py` | 7487 | `febf40ee9f7141376745ac7d7018b0769689c49488eeb6515da980a6e7089cad` |
| 18 | `scripts/test_collab_bootstrap.py` | 7472 | `08725ba59146e1124ea54be60f06847073a3a343c33608447509315c421bf6d7` |
| 19 | `scripts/test_collab_check.py` | 9396 | `4ee02d292054ba21c4ccf8a57f10ae62930e114c6e3a56ea36be8b96ee31ee4a` |
| 20 | `scripts/test_collab_config.py` | 11321 | `943ad74aa3e51be742ff4d6c5c5b452a0b3ad8a53c03861193e38986cc0521fc` |
| 21 | `scripts/test_collab_registry.py` | 24073 | `6c3af0e2afb32e99429f122d785e5faba2eb393153a3435b992d4aabfe4bd72a` |

**合计：21 文件 / 190,272 字节。**

**清单聚合指纹**（把上表按 `SHA-256 + 大小 + 路径` 排序拼行后再取 SHA-256）：

```
5c9e3be990bcd9954eb368d3a06d1e4b4e16efcc13c643c7d0cf3a45a3325a3c
```

该指纹用于后续任何一次「这个快照是否被改过」的快速判定。

---

## 4. 两处副本一致性判定（证据）

判定方法：各自 `find` 出文件清单 → 排序 → 排除缓存 → 逐文件 `shasum -a 256` + 大小 →
两份清单做 `diff`。

| 检查 | 结果 |
|---|---|
| 文件清单 diff（A 排序清单 vs B 排序清单） | **空（完全相同）** |
| 逐文件 `SHA-256 + 字节` 清单 diff | **空（完全相同）** |
| 结论 | 两处副本**内容逐字节一致**，无内容差异 |

**因此不触发指令 §2.5 的「差异保留」分支**：既然逐字节相同，不存在「哪一份为正确版本」的取舍问题，
本轮**未**在分支内重复放置两份备份目录（那将是同一内容的三份拷贝，增加漂移面而非降低风险）。
两份原始内容在本地均**原样保留、未被改动**：

| 副本 | 上传前 mtime 最新文件 | 本轮对其做过的写操作 |
|---|---|---|
| A `~/.agents/skills/dev-collab/` | `scripts/probe_collab_registry_status_authority.py` @ 2026-10-17T10:36:11 | 无（仅读取） |
| B `~/.qoder/skills/dev-collab/` | `scripts/collab_registry.py` @ 2026-10-16T23:44:49 | 无（仅读取） |

> 测试是在 `/tmp` 的一份**临时拷贝**上运行的（§8），源目录未被 pytest 写入。
> 源目录中既有的 `.pytest_cache/` 与 `__pycache__/` 未被删除、未被改动。

---

## 5. mtime 差异（非内容差异，仅记录以示未静默处理）

4 个文件的 mtime 在两副本间相差数分钟，**内容哈希完全相同**：

| 相对路径 | 副本 A mtime | 副本 B mtime | 内容 |
|---|---|---|---|
| `scripts/_fixtures/collab_registry_r2_ac693449.py` | 2026-10-17T10:35:47 | 2026-10-17T10:38:38 | 同哈希 |
| `scripts/probe_collab_registry_status_authority.py` | 2026-10-17T10:36:11 | 2026-10-17T10:38:38 | 同哈希 |
| `scripts/collab_registry.py` | 2026-10-16T23:41:04 | 2026-10-16T23:44:49 | 同哈希 |
| `scripts/test_collab_registry.py` | 2026-10-16T23:41:57 | 2026-10-16T23:44:49 | 同哈希 |

判读：典型「先落 A 再同步到 B」的复制先后痕迹，**不构成版本分歧**。
（上传用 A 副本作为暂存源；已用 §3 的哈希清单与暂存结果逐条比对，21/21 相同。）

其余 17 个文件两处 mtime 完全一致。

---

## 6. 排除清单（未上传的内容）

**已排除：缓存与运行时产物（两处共 19 个对象）**

| 排除对象 | 副本 A | 副本 B | 排除理由 |
|---|---|---|---|
| `.pytest_cache/`（整个目录） | 有 | 无 | pytest 运行时缓存，非技能内容；仓库历史已有「清理误提交 `__pycache__`/`.pyc`」的教训 |
| `scripts/__pycache__/`（整个目录，含 8 个 `.pyc`） | 有 | 有 | 编译字节码，平台/解释器相关，且可由源码重建 |
| `scripts/_fixtures/__pycache__/`（含 1 个 `.pyc`） | 有 | 有 | 同上 |
| `.DS_Store` | 无 | 无 | macOS 目录元数据（本次实测不存在，一并列入排除规则） |

**未上传：凭证/令牌/个人配置/运行日志 —— 实测均不在被检目录内**

对 21 个在范围内文件做了模式扫描（`ghp_` / `github_pat_` / `sk-…` / `AKIA…` / `-----BEGIN … PRIVATE KEY` /
`xox[bp]-` / `Bearer …` / `cookie` / `password` / `token=` / `api_key=`）：

```
grep -rInE '(ghp_|github_pat_|sk-[A-Za-z0-9]{16,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY|xox[bp]-|Bearer [A-Za-z0-9._-]{20,}|cookie|password|passwd|token\s*=|api[_-]?key\s*[=:])' SKILL.md references scripts
→ 0 命中
```

另：被检目录为**技能定义目录**，不含 `.collab/config.json`、`.collab/state.json` 等运行期配置
（那些属于各项目工作区，不在 `~/.agents/skills/dev-collab/` 或 `~/.qoder/skills/dev-collab/` 内，
本轮也未被读取或上传）。**本次上传不含任何 GitHub 令牌；推送使用本机 `gh` 既有凭据（账号 `jacjackai`），
凭据未写入仓库。**

---

## 7. 与 Issue #7 既有报告锚点的对账（重要：发现未报告的状态漂移）

Issue #7 的 R2 报告（comment `6213134054`，2026-10-16T10:07Z）在 §4 给出了一份逐文件 SHA-256 清单，
规划席据此作出 REWORK 判词。将本轮快照与之逐条对账：

| 文件 | R2 报告锚定 SHA-256（前 16 位） | 本轮实测（前 16 位） | 判定 |
|---|---|---|---|
| `SKILL.md` | `1a626899c7709f0c` | `1a626899c7709f0c` | 一致 |
| `references/protocol_template.md` | `7d8eb3e3e616a9b4` | `7d8eb3e3e616a9b4` | 一致 |
| `scripts/collab_bootstrap.py` | `4ad6f92d4bdab2a0` | `4ad6f92d4bdab2a0` | 一致 |
| `scripts/collab_check.py` | `d6c01bc0d175c794` | `d6c01bc0d175c794` | 一致 |
| `scripts/collab_init.py` | `888927024daa2803` | `888927024daa2803` | 一致 |
| `scripts/collab_schema.py` | `4c1b2c7a9b0e055a` | `4c1b2c7a9b0e055a` | 一致 |
| `scripts/collab_send.py` | `ad245d12d6888019` | `ad245d12d6888019` | 一致 |
| `scripts/collab_watch.py` | `e446998256182429` | `e446998256182429` | 一致 |
| `scripts/test_collab_bootstrap.py` | `08725ba59146e112` | `08725ba59146e112` | 一致 |
| `scripts/test_collab_check.py` | `4ee02d292054ba21` | `4ee02d292054ba21` | 一致 |
| `scripts/test_collab_config.py` | `943ad74aa3e51be7` | `943ad74aa3e51be7` | 一致 |
| **`scripts/collab_registry.py`** | **`f8642fe60bb7fd75`** | **`4837a06bac369e86`** | **不一致** |
| **`scripts/test_collab_registry.py`** | **`b76b7205734c7d6a`** | **`6c3af0e2afb32e99`** | **不一致** |

**测试总数对账**（R2 报告 §测试矩阵自述「合计 82 OK」，按副本计）：

| 测试文件 | R2 报告（2026-10-16） | 本轮实测（2026-10-19） |
|---|---|---|
| `test_collab_check.py` | 26 | 26 |
| `test_collab_config.py` | 30 | 30 |
| `test_collab_bootstrap.py` | 10 | 10 |
| `test_collab_registry.py` | **16** | **59** |
| **合计** | **82** | **125** |

**可观测事实（不做归因、不做判断）：**

1. `scripts/collab_registry.py` 与 `scripts/test_collab_registry.py` 的 mtime 为 **2026-10-16T23:41**
   （副本 A 侧），**晚于** R2 报告发表时刻（2026-10-16T10:07Z ≈ 18:07 CST）；
2. 目录树文件数由 **20 → 21**：R2 报告 §4 自述为「**全树** SHA256 manifest（20 个文件）」，
   但该清单中**不出现** `scripts/probe_collab_registry_status_authority.py` 与
   `scripts/_fixtures/collab_registry_r2_ac693449.py` 两者中任何一个；这两个文件的 mtime
   分别为 2026-10-17T10:36 与 2026-10-17T10:35，同样晚于 R2 报告时刻。
   （附注：R2 该清单自述 20 个文件，实际列出行数为 19——不影响本节结论，一并如实记录。）
3. Issue #7 当前共 5 条评论，最后一条是规划席 R2 复审（`REWORK`，2026-10-16T10:12Z），
   **其后没有任何 QODER_REPORT 覆盖上述变更**；
4. R2 判词点名的一处冲突（「SUPERSEDED 行不得原行复用」状态转移）与缺口 G-1（代次新鲜度机检缺失）
   是否已由这些变更处置，**本轮不做认定**——需要规划席直接读源码或点名施工席出报告。

> 这条对账是「不得静默覆盖差异」的延伸应用：差异不止存在于两份本地副本之间（无），
> 也存在于**本地快照与规划席此前据以裁决的锚点之间（有）**。本轮如实上报，未替任何一方定性。

---

## 8. 本机实测证据（测试实跑，不替代规划席复核）

在 `/tmp` 的**临时拷贝**上实跑（源目录未被写入）：

```
$ python3 -V
Python 3.13.3
$ python3 -m pytest --version
pytest 9.0.2
$ python3 -m pytest scripts -q
........................................................................ [ 57%]
.....................................................                    [100%]
125 passed in 1.96s
rc=0
```

逐文件采集数（`--collect-only`）：

| 文件 | 采集数 |
|---|---|
| `scripts/test_collab_bootstrap.py` | 10 |
| `scripts/test_collab_check.py` | 26 |
| `scripts/test_collab_config.py` | 30 |
| `scripts/test_collab_registry.py` | 59 |
| **合计** | **125** |

> 说明：这是**本机对快照自身测试套件**的实跑结果，只说明「这套测试在这台机器上通过」，
> **不构成**对 Issue #7 验收标准的验收结论，也不构成对任何功能行为的认证。

---

## 9. 顺带发现：第三个 `dev-collab` 副本（真源声明与实际状态不符）

盘点时在技能目录之外发现第三处同名副本。**本轮未上传、未改动、未同步它**，仅作事实记录：

| 位置 | 版本（frontmatter） | 内容 |
|---|---|---|
| `/Users/jack/myProject/dshDev/dev-collab/` | **2.1.0**（`SKILL.md` sha 前 16 位 `1ae48dd27973e0f2`） | 7 个源文件 + `install.sh`；**缺** v3 新增的 `collab_schema.py` / `collab_registry.py` / `collab_bootstrap.py` / `collab_*seat.json` / 4 个测试文件 |

该目录的 `install.sh` 首行自述：

```
# dev-collab 技能全局安装：真源 dshDev/dev-collab/ → ~/.agents/skills/（跨 harness）+ ~/.qoder/skills/（Qoder CLI）
```

即该目录**自称真源**，其 `install.sh` 会 `cp` 到本轮被检的两处安装位。
而 R2 报告给出的「基线」`SKILL.md = 1ae48dd2…` 恰好等于这一版——即
**v3 的改造直接落在了两处安装副本上，真源目录仍停在 v2.1.0，未见 v3 内容回写。**

可观测影响：若有人现在执行 `dshDev/dev-collab/install.sh`，会以 v2.1.0 覆盖两处安装位的 v3 内容。

**本条与 `~/.dsh/AGENTS.md §22`（「改技能必先改真源…严禁直接改安装副本」）指向的现象一致，但：**
- 归属与处置（哪边才算真源、真源该落在哪个域）**属规划席/制度层裁决**，不在本轮授权内；
- 本轮**不执行任何同步**（会改动技能内容），只在盘点中如实标注，供规划席决策。

---

## 10. 本轮明确未做的事（非声称清单）

以下事项**未发生**，不得从本文件或本分支推断为已完成：

- 未修改任何技能正文、脚本、测试、示例、验收规则；
- 未部署、未安装、未 `/skills reload`，**两处本地技能目录未被写入**；
- 未覆盖、未同步、未删除任何本地副本（含第三处 `dshDev/dev-collab/`）；
- 未运行 `install.sh`，未运行 `collab_bootstrap.py --apply`，未创建/改动任何 GitHub label 或 registry issue；
- 未改动仓库 `main`，未 force push，未合并任何 PR；
- 未触碰用户在 `novelUni` 工作区的未提交改动（施工在独立 `git worktree` 内完成）；
- 未上传任何凭证、令牌、Cookie、个人配置或运行日志。

## 11. 未验证项（UNVERIFIED）

- 快照中的功能行为（GitHub bootstrap 幂等、席位唤醒投递、跨模型端到端闭环、registry 代次握手）
  **本轮未执行验证**——本轮授权仅「上传 + 取证」。
- §7 的漂移是否已被处置、是否满足 R2 判词要求：**未认定**。
- 从 GitHub 下载回读的逐文件比对结果见 PR 描述与 Issue #7 评论（上传后执行）。
---

## 10. 后续闭环留痕（2026-10-23 追加，非 10-19 原快照内容）

> 本节是对 §7「真源漂移」的**后续处置记录**，属追加留痕，不改写上文历史取证内容。

**漂移已闭环**：截至 2026-10-23，`~/myProject/dshDev/dev-collab/` 真源已更新至 v3.0.1，并已通过 `install.sh` 同步到 `~/.agents/skills/dev-collab/` 与 `~/.qoder/skills/dev-collab/`。实测：

- 真源 `SKILL.md`：v3.0.1，mtime 10-23 17:15，SHA-256 前缀 `e06641f6…`
- 真源 `scripts/` / `references/` / `install.sh`：mtime 10-23 21:42
- 全局技能 `~/.agents/skills/dev-collab/SKILL.md`：v3.0.1，mtime 10-23 21:42
- `~/.qoder/skills/dev-collab/SKILL.md`：v3.0.1，mtime 10-23 21:42
- 同名文件逐文件哈希：**全部一致**

**执行者**：现存记录未能 100% 归因到具体会话（dshDev/dev-collab 未被 git 跟踪，回写无 commit 留痕）；最可能为 10-23 晚间本地会话（lead 或工作流）或手动操作。

**本文件定位重申**：本文件仍是 10-19 上传取证快照，上文 §3/§7 的读数是当时状态，**不得用于验证当前 HEAD 或直接部署**；当前真源/安装位一致性以上述 10-23 实测为准。
