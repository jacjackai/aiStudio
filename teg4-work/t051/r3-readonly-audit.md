# R3 只读审查：映射表、脚本风险清单、分项安装方案

> 状态：**未安装**。本文件仅只读审查结果，R3 安装未获授权。

## 一、本轮重大发现：三技能「已安装但仍不收录」

此前判断「未安装 → 不在 catalog → not found」。**本轮实测推翻这个因果链**：

| 技能 | 真实安装位（.agents） | 磁盘与真源 | get_skill |
|---|---|---|---|
| novel-spine-architect | **存在**（13 文件，243 行，11-18 22:17） | ❌ `test_card.py` 差异 | not found |
| novel-dialogue | **存在**（6 文件，155 行，11-16 08:01） | ✅ **完全一致** `e56776055676` | not found |
| general-acceptance-ten-questions | **存在**（1 文件，133 行，11-16 08:01） | ✅ **完全一致** `86497c22d7f6` | not found |

**dialogue 与 ten-questions 的文件已在正确位置、内容与真源逐字节一致，但 `get_skill` 仍返回 not found。**

→ **「装上文件」不能解决 not found。** 这与派工文本「不能把装上文件当作该报错的当然修复」完全吻合。
→ 真实成因在 catalog 注册层，**不在文件分发层**。重装这三个技能**预期不会改变** not found 状态。

## 二、canonical ID 映射表

| 项 | spine | dialogue | ten-questions |
|---|---|---|---|
| 仓库目录名 | `novel-spine-architect` | `novel-dialogue` | `general-acceptance-ten-questions` |
| frontmatter `name` | `novel-spine-architect` | `novel-dialogue` | `general-acceptance-ten-questions` |
| install.sh `NAME` | 同 | 同 | 同 |
| install 目标 | **仅 `.agents`** | `.agents` + `.qoder` | `.agents` + `.qoder` |
| catalog 收录 | ❌ | ❌ | ❌ |
| 调用方引用 | `novel-spine-architect` ×5（collab×2 + templates×3） | `novel-dialogue`（collab L17、review L32） | 全名（collab L18、review L38） |
| **四者一致性** | ✅ 目录/name/NAME/引用 **全一致** | ✅ | ✅ |

### peers-architect 判定

| 证据 | 结果 |
|---|---|
| `skills/*peers*` 目录 | 不存在 |
| frontmatter name 含 peers | 无 |
| install.sh NAME=peers | 无 |
| 全仓引用（除本人证据文件） | **0** |
| git 历史提交 | **0** |

**结论：`novel-chapter-peers-architect` 在代码、历史、安装位均无独立实体，是文本笔误；真身唯一＝`novel-spine-architect`，四层标识完全一致。**
按令**未改名、未建别名**，仅备案待裁。

## 三、安装脚本风险清单

### spine（`skills/novel-spine-architect/install.sh`）

```bash
7: rm -rf "$DST/SKILL.md" "$DST/references" "$DST/scripts" "$DST/templates"
8: cp "$SRC/SKILL.md" "$DST/"
9: cp -R "$SRC/references" "$SRC/scripts" "$SRC/templates" "$DST/"
11: diff -r "$SRC" "$DST" -x install.sh
```

| 风险 | 判定 | 证据 |
|---|---|---|
| **R-a 删除自身源文件？** | **结构上不可达** | ① `install.sh` 只 cp 4 类内容（SKILL.md/references/scripts/templates），**不复制自身**；实测 DST 无 `install.sh`。② 无 install.sh 在 DST ⇒ 无法从 DST 运行 ⇒ SRC≠DST ⇒ 第 7 行只删 DST。 |
| R-b 若人为把 install.sh 拷进 DST 再运行 | 会自毁 | 第 7 行删 SRC/SKILL.md → 第 8 行 cp 失败 → `set -e` 退出，DST 半空。属**人为误操作**，非脚本缺陷。 |
| R-c 删除范围 | 4 项（含 SKILL.md 本身） | 实测：13 文件 → **0 文件**，目录保留 |
| R-d 失败后是否自动回滚 | **否** | 无回滚逻辑，需手动重跑 |
| R-e 重建路径 | **可靠** | 实测：清空后重跑 install.sh → 0 文件恢复 **13 文件**；真源在 git 可 `git checkout` |
| R-f 校验强度 | 强 | `diff -r` 全量递归 + `-x install.sh`（实测 rc=0 证明排除生效） |
| R-g 只装 .agents | 是 | 注释明示「~/.qoder 安装位不存在，不新增」；实测 .qoder 无此技能 |

**风险等级：中（人为误操作可致自毁，但正常路径安全且可重建）**

### dialogue

```bash
8:  rm -rf "$DST/templates" "$DST/scripts"
10: cp -R "$SRC/templates" "$DST/"
11: cp -R "$SRC/scripts" "$DST/"
14: diff -q "$SRC/SKILL.md" "$DST/SKILL.md"
```

| 风险 | 判定 |
|---|---|
| 删除范围 | 仅 templates + scripts（不含 SKILL.md） |
| **R-h 校验不完整** | **`diff -q` 只校验 SKILL.md，不校验 scripts/templates** → 若 `cp -R` 部分失败（磁盘满），脚本仍可能报 ok |
| R-i stale 残留 | 第 8 行先 `rm -rf` 再拷，实测 stale 文件**被正确清除** |

**风险等级：低-中（校验缺口，但不致破坏源）**

### ten-questions

```bash
7: cp "$SRC/SKILL.md" "$DST/SKILL.md"
8: head -1 | grep '^---$'
9: diff -q "$SRC/SKILL.md" "$DST/SKILL.md"
```

| 风险 | 判定 |
|---|---|
| 删除 | **无** |
| 写入 | 仅 SKILL.md |
| 校验 | diff -q 全文件（因为只有 1 文件）→ **完整** |

**风险等级：最低**

## 四、分项安装方案（待授权，未执行）

| 顺序 | 技能 | 目标目录 | 前置检查 | 预期 |
|---|---|---|---|---|
| 1 | ten-questions | `.agents` + `.qoder` | 已存在且与真源一致 → **无需安装** | 状态不变 |
| 2 | dialogue | `.agents` + `.qoder` | 已存在且与真源一致 → **无需安装** | 状态不变 |
| 3 | spine | 仅 `.agents` | 已存在，`test_card.py` 有差异（已登记退役说明） | 覆盖为真源版 |

### 关键判断：安装**不能**解决 not found

dialogue/ten-questions 已证明「文件就位且一致 → 仍 not found」。
因此 **R3 的真实修复点不在安装脚本，而在 catalog 注册机制**。
spine 的安装只能消除 `test_card.py` 一处差异，同样不能让它可加载。

**建议**：R3 若仅为「让三技能可加载」，**执行安装无收益**；应先查明 catalog 收录规则（为何同目录下 collab/review/writer/planner 可收录，而这三者不可）。

## 五、未决

| 项 | 状态 |
|---|---|
| catalog 收录规则 | **UNVERIFIED**（未取得运行时源码，无法判定为何同目录下部分收录部分不收录） |
| 三技能能否被加载 | **当前否**（实测 not found） |
| §2.2—§2.4 | **未执行**，不记 PASS |

## 六、本轮未做的事

- **未安装** spine / dialogue / ten-questions（按令）
- 未改任何 install.sh
- 未改 catalog / 权限配置
- 未重启会话、未 reload
- 未碰 main / 冻结候选 / 正文 / 台账
