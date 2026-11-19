# R3 只读核实：三依赖技能的 canonical ID 与安装范围

## 1. spine vs peers-architect 身份判定

| 项 | 值 |
|---|---|
| 真源目录 | skills/novel-spine-architect（存在） |
| skills/*peers* | **不存在** |
| frontmatter name | novel-spine-architect |
| install.sh NAME | novel-spine-architect |
| install 目标 | $HOME/.agents/skills/novel-spine-architect（仅 .agents） |
| 调用方引用 | 5 处，全为 novel-spine-architect |
| catalog 收录 | 无 |
| peers-architect 全仓引用 | **0**（除本证据文件自身） |

**判定**：peers-architect 无任何独立实体、无 frontmatter、无 install.sh、无调用引用、无历史提交。
它只出现在 LEAD 派工文本中，属**文本笔误**。
但按令：**不擅自改名、不建别名**，仅提交映射表供裁定。

## 2. 三技能身份表

| 规范 ID | 真源 | 文件数 | install 目标 | frontmatter | 调用引用 |
|---|---|---|---|---|---|
| novel-spine-architect | skills/novel-spine-architect | 13 | .agents only | 一致 | collab×2 + templates×3 |
| novel-dialogue | skills/novel-dialogue | 6 | .agents + .qoder | 一致 | collab×1 + review×1 |
| general-acceptance-ten-questions | skills/general-acceptance-ten-questions | 1 | .agents + .qoder | 一致 | collab×1 + review×1 |

## 3. 安装脚本写入范围

| 技能 | 删除 | 写入 | 校验 |
|---|---|---|---|
| spine | rm -rf DST/{SKILL.md,references,scripts,templates} | cp SKILL.md + cp -R references/scripts/templates | diff -r |
| dialogue | rm -rf DST/{templates,scripts} | cp SKILL.md + cp -R templates/scripts + chmod +x | diff -q (仅 SKILL.md) |
| ten-questions | 无 | cp SKILL.md | diff -q |

**风险点**：spine 的 rm -rf 范围最宽（含 SKILL.md 本身）；dialogue 的 diff 只校验 SKILL.md，不校验 scripts/templates；ten-questions 最小。

## 4. 结论

- 三技能真源齐全、frontmatter 合规、安装脚本可执行（临时 HOME 已验证 62 文件零 DIFF）
- canonical ID 与目录名、frontmatter、调用引用**四者一致**（spine 一名除外，peers-architect 为笔误）
- **R3 未获批则不安装**，等待单独授权
