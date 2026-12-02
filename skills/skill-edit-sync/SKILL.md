---
name: skill-edit-sync
description: 安全修改「已安装技能」的三步管线——先机器判定真源，改真源，再由真源同步到安装位并逐字节校验。当用户要求修改/增补/重命名一个已经装好的 skill（改 SKILL.md、改 scripts/、两处安装位不一致、改完技能不生效、rsync 误删 install.sh 需恢复），或问「这个技能的真源到底在哪个目录」时使用。只管已装技能的定位与同步；从零新建技能走 skill-creator，发现/安装走 find-skills。
---

# skill-edit-sync · 改已装技能先找真源

## Overview

一个技能在本机往往同时存在 **1 份真源 + 2 处安装位**（`~/.agents/skills/`、`~/.qoder/skills/`）。
直接改安装位 = 白改：下一次 `install.sh` 跑起来就把它覆盖掉。所以第一步不是编辑，是**判定真源**。

本技能把「判定 → 改 → 同步 → 校验」压成一条机查命令加三步动作，判据来自 `install.sh` 的自述，不靠记忆猜路径。

## 第 0 步·定真源（机查，不许猜）

```bash
bash ~/.agents/skills/skill-edit-sync/scripts/check_skill_copies.sh <skill-name>
```

退出码即结论：

| rc | 含义 | 下一步 |
|---|---|---|
| 0 | 真源唯一、安装位逐字节对齐 | 只改真源 |
| 1 | 有漂移 | 先按「第 1 步」判哪侧新，回填真源 |
| 2 | 真源无法机器判定 | 按脚本给出的三条人工裁定走，别挑一个顺眼的当源 |
| 3 | 扫过的根里没有 | 这只是**覆盖不完整**，不是「不存在」；把候选根作第 2 参数重跑 |

判据（脚本内部逻辑，也是人工复核的顺序）：

1. `install.sh` 第 2 行自述 `真源 X/ → 安装位 Y/`。**谁的物理路径包含 X，谁就是真源**——实测 `~/.agents/skills/` 下 9 份 `install.sh` 全带这行声明，且都在第 2 行。
2. 写法变体也认：`把**主干**（本目录 ~/path）同步到…`（wechat-chat 实测），`~` 会展开成绝对路径再比对。两种写法都对不上 → 脚本回 rc=2 **不给结论**，不要挑一个顺眼的当源。
3. 安装位**也可能带一份 `install.sh`**（keynote-automation 明确写了「安装位也要自带，避免残留旧版死副本」），所以「有 install.sh」不等于真源，必须做第 1 条的包含性自洽校验。
4. 真源目录名可能与技能名不同（`web-recruit` 的真源是 `dshDev/webRecruit`）。按名搜不到时，脚本会解析指针再定位；解析不到会打 `UNRESOLVED`，此时**先问归属再动手**。
5. 只有一份物理副本、且没有指针指向他处 → 无处漂移，改它就是改真源。
6. **指定真源表优先于自述**（2026-11-28 LEAD 裁定，#51 评论 7224944905）：`scripts/truth_sources.conf` 登记的技能（dev-collab、chatgpt-github-connect、chatgpt-web-composer-inject，以及 2026-11-29 从安装位收进仓库的 web-committee、web-llm-probe、coder、opencode-worker）以 `gpt-novel/skills/<name>/` 为唯一真源，别处的同名副本（如 `~/myProject/collab/` 下那几份）降级为**历史副本**——仍列出，但不参与漂移判定、不要回填它。表指定的目录不存在 → rc=2，不退回按自述判定。增补登记须有 LEAD/作者裁定的出处并写在条目旁，不凭印象登记。
7. **判「某技能有没有真源」先跑校验器，别按目录名搜**（2026-11-29 教训）：安装位上旧 `install.sh` 的自述会把真源指到一个名字完全不同的目录（web-recruit → `~/myProject/humanResource/Web/code`，是个 git 仓库）。`check_skill_copies.sh <name>` 的「指针解析」一行就是干这个的；按目录名搜会漏。

## 第 1 步·读现状与判新旧（漂移未清零前不要编辑）

- 比 `SKILL.md` 的 mtime 与内容，**不用 `git diff`**：`git diff` 相对最后一次 commit，分不清本轮改动与历史改动，未 commit 时会把主控前几轮的改动算到别人头上。
- 查真源目录是否在版本控制里：`git -C <真源> status --short`。真源常是**未跟踪**的（dev-collab 实测 `?? dev-collab/`），此时 `git restore` / `git checkout` **救不回来**，别把 git 当安全网。
- 安装位比真源新是常态而非例外（dev-collab 实测：真源停在 v2.1.0，两处安装位已到 v3.0.1，v3 改造直接落在了安装副本上）。处理顺序固定为**先把最新内容回写真源，再从真源下发**，不要在安装位上继续叠加。

## 第 1.5 步·归位：并入、references 还是新建

改技能前先判归属，不要默认新建，也不要默认并入：

1. **同一触发、同一交付物** → 并入现有技能的正确章节；跨层规则写回真正的主人（如传输层归传输技能），原技能只留一行指针。
2. **同一触发但正文过长** → 不新建；把案例与细节移入 `references/`，`SKILL.md` 只留执行脊柱与指针。经验线：`SKILL.md` 接近 200 行或 25KB 时，新增细节默认进 `references/`。
3. **不同触发、不同交付物** → 才新建；新技能必须有独立入口、独立产物、独立验收，否则就是无人调起的死文档。
4. 判据不是「技能数量」，而是「规则是否挂在负责该触发的技能上」；塞进不负责该触发的技能，等于制造第二份真源。

## 第 2 步·改真源

编辑 `<真源>/SKILL.md` 与 `<真源>/scripts/`。命名/结构要求按 skill-creator 的规范（frontmatter 的 `name` 与目录名一致）。

## 第 3 步·同步与校验

**有 `install.sh` 就只跑它**，不要手写复制命令——它自带 `cp` + 清 `__pycache__` + `chmod +x` + frontmatter 检查 + `diff -q` 回执：

```bash
bash <真源>/install.sh          # 输出 ok synced → 每一处安装位
bash ~/.agents/skills/skill-edit-sync/scripts/check_skill_copies.sh <skill-name>   # 复跑应 rc=0
```

无 `install.sh` 时才手工同步，并优先把 `~/.qoder/skills/<name>` 改成软链（单一物理副本，永不漂移）：

```bash
rm -rf ~/.qoder/skills/<name> && ln -s ../../.agents/skills/<name> ~/.qoder/skills/<name>
[ -L ~/.qoder/skills/<name> ] && [ -e ~/.qoder/skills/<name> ] && echo 软链可达
```

校验三件（`/skills reload` 或重启会话后才生效）：

```bash
diff -rq --exclude=__pycache__ --exclude=.pytest_cache --exclude='*.bak*' <真源> <安装位>
grep -c '^---$' <安装位>/SKILL.md      # ≥2 即 frontmatter 闭合（第二个 --- 在 body 之前，不在文件末尾）
```

## 已知坑（都有实测读数，不是推测）

- **`find ~` 不能用**。它超过 120s 前台超时被挪进后台；即使跑完，命中的 10 份 `dev-collab` 里混着 1 份 `.backups/`、3 个 `.worktrees/`（各含 `docs/` 与 `skills/`），反而看不出哪个是源。有界扫描（`~/.agents` + `~/.qoder` + `~/myProject` maxdepth 4 + 剪枝）0.4~2.8s 就够。
- **`rsync --delete` 两个方向都会删东西**，互斥件是**一对**，不是一侧独有：

  | 文件 | 实际归属 | 后果 |
  |---|---|---|
  | `install.sh` | 常为真源专属 | 装位→真源 `--delete` 会删掉它（实测删过，真源又未跟踪，只能照原样重建） |
  | `source-inventory.md` | 装位专属 | 真源→装位 `--delete` 会删掉取证档案 |
  | `archive/`、`notes/`、`fakeWs/` | 真源专属工作件 | 同上，属正常不同步项 |

  要用 rsync 就 `--dry-run` 先看删什么，且 `--exclude` 上述全部；或者直接改跑 `install.sh`（它用 `cp`，不删）。
- **别在两个安装位之间互相同步就收工**——那正是「真源你没改吗」的来历，两处都改齐了真源仍是旧的，下次 install 全白干。

## 恢复件·install.sh 模板

`install.sh` 被误删且真源未跟踪时，照此重建后跑它即可对齐（dev-collab 实测恢复路径）：

```bash
#!/usr/bin/env bash
# <name> 技能全局安装：真源 <真源相对路径>/ → ~/.agents/skills/（跨 harness）+ ~/.qoder/skills/（Qoder CLI）
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"; NAME="<name>"
for DST_ROOT in "$HOME/.agents/skills" "$HOME/.qoder/skills"; do
  DST="$DST_ROOT/$NAME"; mkdir -p "$DST"
  cp "$SRC/SKILL.md" "$DST/SKILL.md"
  cp -R "$SRC/references" "$SRC/scripts" "$DST/" 2>/dev/null || true
  rm -rf "$DST/scripts/__pycache__"; chmod +x "$DST"/scripts/*.py 2>/dev/null || true
  head -1 "$DST/SKILL.md" | grep -q '^---$' || { echo "  FAIL 缺 frontmatter → $DST"; exit 1; }
  diff -q "$SRC/SKILL.md" "$DST/SKILL.md" >/dev/null && echo "  ok  synced → $DST" || { echo "  FAIL 漂移 → $DST"; exit 1; }
done
echo "<name> installed（重启会话或 /skills reload 后生效）"
```

## 边界·本技能不管的

- 从零新建 → `skill-creator`；找/装别人写的技能 → `find-skills`。
- 脚本 rc=2 时**不给结论**：真源归属是业务判断（通用件→`dshDev/` 或 `~/.agents` 本身；专有件→对应业务项目），需要人拍板后补一份 `install.sh` 固化，别让下一次再猜一遍。
- 未登记在 `install.sh` 里的第三方安装位（插件市场、`~/.claude/skills` 之类）不在扫描根内；怀疑存在时显式传根目录参数再扫。
- Local Agent（商汤小浣熊）运行时位 `~/Library/Application Support/office-raccoon/agent/skills/<name>/` **在判定范围内**（2026-11-28 起）：它是实际活动的安装目标，漏掉它，「安装位对齐」就是假结论。经 `install.sh` 写入该位只是文件级部署，不等于 Local Agent 内官方导入的验收（席位运维手册 §7.4）。
- 不判定、也不动的三类：历史备份区 `~/myProject/_skill-backups/`（剪枝不扫）；**登记过的**安装位个人配置（`scripts/truth_sources.conf` 的 `personal` 行，逐个写全路径：dev-collab 的 `scripts/scheduler/com.jack.nue-wake-watchdog.plist`、web-committee 的 `chrome_profile` 符号链接）；**登记过的**运行产物目录（`runtime` 行，整目录豁免：目前只有 web-committee 的 `runs/`——它的脚本按设计把评审输出写进自己所在的目录）。个人配置的豁免不按 `*.plist` 通配，也只对登记的那个技能生效——其他安装位独有件照旧算硬漂移；运行产物目录同理，没登记的照旧硬漂移，目录同时出现在真源里或行格式不合法 → rc=2。
- 从安装位收进仓库的技能（2026-11-29）：入库内容＝安装位现状逐字节，安装器只把 `PAYLOAD` 里的条目写下去，技能根下别的条目（运行产物目录、符号链接）不写、不删、不比对；用 `cp -p` 保留可执行位，不给别的文件加执行位；保留项按整相对路径逐文件比对。来源、逐文件 SHA-256、排除项与外部前置见 `development/distribution/skill-migrations/used-skills-2026-11-29.md`。
- 安装器声明不下发的开发件不算「真源独有」：真源技能根下的 `install.exclude`，每行一个相对路径。它只用来登记依赖仓库布局的测试件，**逐个写明，不按 `test_*.py` 一刀切**（`scripts/` 下其余自检工具照常下发）；没写明的真源独有件照旧是软差异。校验器只读清单文件，不执行安装器。（LEAD 2026-11-28 运行时终验，#51 评论 7226130289）

## Resources

- `scripts/check_skill_copies.sh` — 候选枚举 + 真源判定 + 分级漂移报告（内容不同 / 安装位独有件 / 真源独有件）。实测 0.69s，退出码 0/1/2/3 可直接当 gate 用。
- `scripts/truth_sources.conf` — 真源、个人配置与运行产物目录的登记表：`truth` 行指定真源（见第 0 步第 6 条），`personal` 行登记安装位个人配置（逐文件），`runtime` 行登记技能运行时写进安装位的产物目录（整目录）。
- `scripts/test_check_skill_copies.py` — 校验器契约测试（假 HOME，不碰真实安装位），CI 每次运行。
- `scripts/test_installers.py` — 四个安装器的隔离测试（dev-collab、chatgpt-github-connect、chatgpt-web-composer-inject、skill-edit-sync；假 HOME）。本技能自己的 `install.sh` 会把 ③ Local Agent 运行时位列为目标（根不存在则跳过），见运维手册 §7.2。
