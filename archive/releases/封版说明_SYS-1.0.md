# 封版说明：生产系统基线 SYS-1.0

> ⚠️ **历史档案声明（2026-11-26 加注）**
>
> 1. **对应历史基线**：`3b2cc1e953a8943bfef1527ec41943e90fd4c0b0`（分支 `ci/minimal-current-tree`，该远端分支已被删除）。
> 2. **该提交不属于当前 HEAD 的祖先链**。实测 `git merge-base --is-ancestor 3b2cc1e HEAD` 返回否；`3b2cc1e` 有 4 个独有提交，落后当前 HEAD 78 个提交。因此本文描述的基线**已不在任何活跃分支的祖先链上**。
> 3. **原封版说明中的 ahead/behind 数据存在偏差**：原文 §1 记「相对 main：ahead 4 / behind 0」，实测 `git rev-list --left-right --count origin/main...3b2cc1e` 为 **behind 1 / ahead 4**。此处以实测为准，原文数据保留不改（留痕）。
> 4. **本文仅作为历史档案，不代表当前系统状态。** 引用本文结论时须同时声明其基线已脱离主线。
> 5. 本文仍被 `scripts/check_ci_coverage.py` 与 `席位运维手册.md` 引用为制度依据；该两处引用已同步核对（见文件末尾"引用位置"节）。
>
> 正文以下内容为 2026-11-20 原始封版记录，未作任何改写。

---


> 出具席：本地执行席
> 日期：2026-11-20
> 裁定依据：LEAD 封版决定（issue #51 讨论轮）＋ 基线不改·如实披露（作者选项①）
> 状态：**已批准封版，但带一处已披露缺陷**

## 0. 版本命名：为什么不是「v4.0」

`v4` 在本项目中**已有确定含义**——小说稿本的代数，非系统版本。

`projects/001_空心纪元/STATUS.md` 记录的起稿沿革：

> v8（仅写 10 章）→ v9（28 章）→ r 序（28 章）→ rw 重写版（22 章）→ v2 新机制重写版（22 章）→ **v4（现行）**。共 6 次起稿。

若把生产系统基线命名为 `v4.0`，将造成两处歧义：

1. 数字撞车：系统首次封版却被读作「第 4 代」，而稿本 v4 才是第 6 代正文。
2. 后续冲突：正文迭代到 v5 时，系统版本与稿本代数无法在同一命名空间内共存。

另经核实：`skills/*/SKILL.md` **全部没有 `version` 字段**，系统层面此前不存在任何版本号，`v4.0` 是临时新造。

**本说明采用 `SYS-1.0`**（系统第 1 个封版基线），与稿本代数脱钩。若 LEAD 另有定名，以 LEAD 为准；本文件内所有 `SYS-1.0` 可整体替换。

## 1. 封版基线

| 项 | 值 |
|---|---|
| **基线 commit** | `3b2cc1e953a8943bfef1527ec41943e90fd4c0b0` |
| 分支 | `ci/minimal-current-tree` |
| 相对 main | ahead 4 / behind 0（`abe994e..3b2cc1e`） |
| 基线独有提交 | `3b2cc1e`（CI workflow）、`827e199`、`446f9e6`、`9273d07` |
| CI | Actions run `44425918185` success |
| 技能数 | **9 个**：novel-chapter-collab / novel-chapter-review / novel-chapter-writer / novel-spine-architect / novel-dialogue / evidence-acceptance / general-acceptance-ten-questions / person-calibrate / skill-edit-sync |

① `novel-chapter-planner` **不在**该基线 `skills/` 树内（`git ls-tree 3b2cc1e -- skills/` 实测 9 项，无 planner）。运行时目录里有它，但那是本机安装位状态，不是本基线的仓库内容。

## 2. 验收表（含本轮修正）

| 验收项 | 裁定 | 依据 |
|---|---|---|
| 技能结构与依赖契约 | **PASS** | `test_spine_contract.py` rc=0、`test_card.py` rc=0（基线内实测） |
| Dispatch / Spine 自测 | **PASS（仅自测）** | `test_dispatch_checks.py` rc=0、`test_delivery_checks.py` rc=0、`test_review_record_gate.py` rc=0（基线内实测，正确取 rc） |
| CI 候选分支运行 | **PASS** | Actions run `44425918185` success |
| 应用官方技能导入入口 | **PASS**（静态代码契约） | `installDirectoryBatch` + `conflictPolicy:"overwrite"` + 事务式落盘；UI 键 `headerActions.installLocal`、`upload.title`；`localInstall ?? true` 默认开 |
| 导入目标与覆盖机制 | **PASS**（静态代码契约） | `getUserSkillsBasePath()` → `agent/skills`；覆盖语义与回滚链完整 |
| 仓库技能自动同步 | **不支持** | 无源路径登记、无 watch；导入为一次性拷贝，改后须重新导入 |
| 运行时导入／加载／调用 | **BLOCKED（未验证）** | #51 评论 `7015390244`：`computer-use` disabled、屏幕录制权限不稳定、AX 树塌缩 |
| 本次验证副作用 | **PASS** | 探针从未安装，runtime root 技能数 10→10，仓库未改 |
| **真实卡卡面闸** | **FAIL（已披露）** | 见 §3 |

## 3. 已披露缺陷：基线自带的卡面闸与项目真实卡不兼容

### 3.1 事实

| 来源 | `check_dispatch.py` 要求段名 | 真实 v4 卡实际段名 | 结果 |
|---|---|---|---|
| **基线 `3b2cc1e`** | `执行边界与创作自由` | `其余自由` | **v4-01/02/03 全部 rc=2** |
| `main`（`abe994e`） | `其余自由` | `其余自由` | v4-01/02/03 全部 rc=0 |

实测命令与结果（正确取 rc，先存 `rc=$?` 再输出）：

```
$ python3 <基线>/skills/novel-chapter-collab/scripts/check_dispatch.py <真实卡>
  v4-01.md rc=2
  v4-02.md rc=2
  v4-03.md rc=2

$ python3 <main>/skills/novel-chapter-collab/scripts/check_dispatch.py <真实卡>
  v4-01.md rc=0
  v4-02.md rc=0
  v4-03.md rc=0

$ python3 <基线>/skills/novel-chapter-collab/scripts/verify_chapter.py <真实正文> --min 2000 --max 5200
  第01章.md rc=0
  第02章.md rc=0
  第03章.md rc=0
```

### 3.2 根因

段名改名由基线独有提交 `9273d07`「integrate: combine verified spine and dispatch skills」引入，而**项目侧章节卡未同步改名**——三张真实卡（v4-01/02/03）与第 04 章卡至今仍写 `## 其余自由`。

基线与 main 的 `check_dispatch.py` 差异规模：**102 insertions / 170 deletions（272 行变动）**，不是单点改名。

### 3.3 影响面（已界定）

| 受影响 | 不受影响 |
|---|---|
| `check_dispatch.py` 卡面结构闸（对真实卡全 FAIL） | `verify_chapter.py` 字数／硬边界词（真实正文 rc=0） |
| 依赖卡面闸的出卡流程 | 正文内容质量、验收记录机制、状态机主体 |
| — | 基线自带自测（用自身 `GOOD_CARD` 样张，rc=0，故自测不暴露此缺陷） |

### 3.4 为什么自测没拦住

`test_dispatch_checks.py` 的样例卡是按**改名后**的规范构造的（`GOOD_CARD` 含 `## 执行边界与创作自由`），因此自测恒绿。**自测通过只能证明「checker 与自己的规范一致」，不能证明「checker 与项目真实卡一致」**——这正是 `evidence-acceptance` 所警示的「测的是不是目标」问题。

### 3.5 处置

按 LEAD 选项①：**基线不改，如实披露**。本缺陷**不阻断封版**，但有以下使用约束：

1. **在基线上直接跑 `check_dispatch.py` 会误判真实卡为不合格**。判定真实卡是否合规时，须用 `main` 版本或手工放宽段名，且须在记录中注明所用版本。
2. 若后续要修复，正确方向是把**真实卡**改为 `执行边界与创作自由`（跟基线），或把**基线 checker** 改回 `其余自由`（跟 main）——**二选一，不可两边并存**。此项已超出封版范围，留待实际使用中按缺陷处理。
3. `S-1／S-2／S-3／B-1…B-5`（ch04 验收遗留）与 `F-1` 承诺登记，均在 `work/T-20261119-01-v4-ch04` 分支，**不在本基线内**。

## 4. 基线覆盖边界（必须一并声明）

| 项 | 是否在基线 `3b2cc1e` 内 |
|---|---|
| 第 01—03 章正文 | 是 |
| 第 04 章正文 | **否**（实测 `第04章` 命中 0） |
| 章节卡 v4-01～03 | 是 |
| 章节卡 v4-04 | **否** |
| ch04 验收报告与 v3 复审包 | **否**（在 `work/T-20261119-01-v4-ch04`） |

即：本基线是**系统层（技能与 CI）**基线，不含 ch04 及其验收制品。

## 5. 运行时使用方式（唯一受支持路径）

1. 应用内「能力中心 → 技能 → 本地 → Install from Local」，选择技能目录导入。
2. 落到 `~/Library/Application Support/office-raccoon/agent/skills/`（runtime discovery root）。
3. **技能改动后必须重新导入**——该入口是一次性拷贝，不具备自动同步、无 revision 追踪。
4. 项目 `install.sh` 目前写 `~/.agents` 与 `~/.qoder`，**这两个目录不被运行时读取**；此为已知目标错位，使用时应改指 runtime root 或手工重放导入。

## 6. 停止条件（封版后生效）

- 不再增加结构性优化
- 不再新增验收门、同步器或测试框架
- 不再为追求形式完整重复尝试桌面自动化
- 只修复实际使用中发现的缺陷
- 不擅自合并 main、打 tag 或部署

## 7. 未验证项（不阻止封版，但不得标记 PASS）

| 项 | 状态 |
|---|---|
| 应用内端到端导入 → list → detail → 运行时调用 | **未验证**（BLOCKED，环境阻断） |
| 上述 §3 缺陷的修复 | **未做**（超出封版范围） |

## 8. 本轮自查中我犯的错（留痕）

在核验 §3 时，我两次报出「真实卡 rc=0」的错误结论，原因是写成：

```bash
python3 chk.py "$f" >/dev/null 2>&1; echo "  $(basename $f) rc=$?"
```

`$?` 在 `$(basename …)` 之后取值，取到的是 `basename` 的退出码（恒 0）。改为 `rc=$?` 先存后输出，结果立刻变为 `rc=2`。

此坑已记录在 `general-acceptance-ten-questions` §4「退出码不能被管道吃掉」，我在自己的验收报告中引用过该条，仍然踩中。**本文件 §3.1 的全部 rc 均为正确写法所得。**

---

## 引用位置（2026-11-26 核对）

| 文件 | 引用内容 | 状态 |
|---|---|---|
| `scripts/check_ci_coverage.py` | 注释「2026-11-20 SYS-1.0 阶段 4」 | 仅提及阶段编号，**不含文件路径**，无需改路径 |
| `席位运维手册.md` | §7「技能部署边界（2026-11-20 建，SYS-1.0 阶段 5）」 | 仅提及阶段编号与结论，**不含本文文件路径**，无需改路径 |

> 结论：两处引用均为**制度性引用（阶段编号与结论）**，不是对本文件路径的引用，因此本文件从仓库文档目录（该目录已于 2026-12-02 退役）移至 `archive/releases/` **不会产生失效路径引用**。已逐行核对确认。（2026-12-02 引用改写：原句以字面目录路径表述，现改为不含该字面的等价说法，封版结论未变。）
