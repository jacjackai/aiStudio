---
name: opencode-worker
description: opencode CLI 免费模型「工位模式」派工——把机械活派给 opencode 免费大模型跑，主控只拆工单+验收。触发词：CLI工、免费工、opencode 派工、派个免费工、opencode run。
---

# opencode-worker — opencode CLI 免费模型工位模式（双轨 OPENCODE-WORKER 轨道B）

> 用途：凡「机械、可验收、不耗主力模型额度」的活，统一写任务书交 `opencode` CLI 免费模型跑；
> 主控（DSH 会话/总监）只做 **拆工单 → 后台发车 → 验收产物**，不亲自执行工单内容。
> 与 `/scrape` 同族（N2 免费抓取工单），推广为通用工位模式。

## 触发词

CLI工、免费工、opencode 派工、派个免费工、opencode run、免费模型接活。

## 活体模型（2026-10-02 复测，本节以本条为准）

当前在册 free 位共 7 个：`opencode models | grep -i free` 实测清单
（nemotron-3-ultra / nemotron-3.5-lightning / space-bunny / mimo-v2.6-flash /
ling-3.0-flash-fin / longcat-2.5-preview / muse-spark-1.3-contributor）。

**书记员级结构化抽取实测（同一份 8.6KB 中文 prompt，并发跑）：**

| 模型 | 判定 | 耗时 | 实况 |
|---|---|---|---|
| `opencode/space-bunny-free` | ✅ **可用** | 439s | 状态块字段对齐、81 行台账合规，还抓出上一轮 GLM 的 3 处错 |
| `opencode/nemotron-3-ultra-free` | 🔴 **禁派** | 204s | 幻觉 xfiles 老路径；**删了 `shows/xfiles/.../E01/.gitkeep`**（git 恢复）、在项目内造 `shows/xfiles/` 嵌套垃圾（已 rm） |
| `opencode/mimo-v2.6-flash-free` | 🔴 禁派 | >7min 无产出 | 全程 glob 目录跑飞，0 产物 |
| `opencode/nemotron-3.5-lightning-free` | 🔴 禁派 | 422s | 0 字 |

**结论：缺省派单模型 = `opencode/space-bunny-free`**（不再默认 nemotron-3-ultra-free——
那是有破坏力的历史在册项，2026-09-16 的"唯一可用"结论已于 2026-10-02 被实测推翻）。

**free 位三条新增铁律（事故沉淀，违反即工单作废）：**
5. **禁派带工具破坏力的 free 位**：free 位默认挂全工具（read/write/bash/glob），
   会删文件、乱建嵌套目录。派单前先查本节禁派表；派完必须 `git status` 核对。
6. **慢是常态**：实测 free 位 439s，比同任务直连 HTTP 主力路由（GLM-5.2 173s）慢 2.5 倍。
   free 省的是钱不是时间，timeout 一律 ≥600s，别按主力路由的耐心设。
7. **read-only 优先**：能用「输入贴进 prompt + 产物只落 stdout」的任务就别给它写权限，
   从根上掐死删文件/造垃圾的可能。

> 注：registry `providers.json` 与 DSH `settings.yaml` 里的 `opencode-free` 本地代理席（7 模型，
> 127.0.0.1:4096）已在本工单轨道A 摘除（代理坏、免费位实测全灭）。本工单直接用 **opencode CLI**
> 自上游取数，不再走坏掉的本机代理席。

## 标准调用

```bash
cd <工作目录> && opencode run -m opencode/nemotron-3-ultra-free \
  "$(cat 任务书.md)" > /tmp/<工单>.log 2>&1 &
```

- **macOS 无 `timeout` 命令，不用带**；要拿退出码台账 / 超时看门狗，用 `dsh_task.py run` 包壳：
  ```bash
  python3 ~/.dsh/tools/dsh_task.py run --name <工单> --workspace <工作目录> \
    --timeout 1800 -- \
    opencode run -m opencode/nemotron-3-ultra-free "$(cat 任务书.md)" > /tmp/<工单>.log 2>&1
  ```
  （`--timeout` 到点自动记终态并发通知；`--done-when 'test -f 产物'` 在产物已出但进程没退时提前判完成。）
- 后台跑；完成靠 `dsh_task` 通知 / 收件箱，**别裸 `&` 然后靠人反复查**（2026-09-12 三连失约根因）。

## 四条铁律（抄 N2 /scrape 实战教训，任务书必写死）

1. **工作目录内才能写文件**：opencode 对启动目录之外的一切读写 auto-reject
   （`permission requested: external_directory ... auto-rejecting`），一次被拒可能整单中断。
   任务书写死：所有产物一律落 **启动目录内**（如 `<工作目录>/out/<工单>/`），主控验收后自己搬外部。
   需要外部输入时也先把输入搬进启动目录再派单（权限墙是双向的）。
2. **请求超时看门狗必挂**：免费模型死请求无内置超时，进程能僵尸挂 3h 不退。
   外层必套 `dsh_task.py --timeout`（或 session 时间戳 40min 不动即判死）；任务书内 curl/抓取
   加 `--max-time 30` 重试 2-3 次、间隔 sleep 1-2s。
3. **单例锁防双开抢写**：被拒过的进程可能没死透，稍后复活与新发单并发写同一 `out/`。
   派单前查有无同目录存活的 opencode 进程；验收必查文件数 vs 报告计数、编号连续性。
4. **产物写入后主控亲自验收，不信自述**：读日志尾部 + 数产物 + 抽查内容，不合格把问题写进
   任务书让 opencode 续跑（`opencode run -s <session_id> --continue "修改意见"`，session id 从
   `sqlite3 ~/.local/share/opencode/opencode.db "SELECT id FROM session ORDER BY time_updated DESC LIMIT 5"` 取）。

## 决策不上升（跨模型协作通则；Jack 2026-12-06 定）

协作中的执行层决定**不交用户**：主导方先写下自己的独立意见，只把任务与事实发给对方、请它先独立判断，再对比、定案、直接执行，只向用户报结果。花钱、人选、授权、对外承诺，以及项目机制里明文规定的人审闸门，仍归用户（不催）。完整做法见 `dev-collab` 与 `github-relay-collab` 技能的「决策不上升」一节。

## 任务书模板（四条铁律段照抄 N2）

```markdown
# <工单名>（opencode 免费工执行版）

你是 <角色：数据抓取 / 批量处理 / 代码骨架 …> agent。工作目录：<绝对路径>。

## 铁律（违反任何一条=工单作废）
1. 先写脚本、Bash 一次跑完；禁止把逐条处理做成一轮轮对话轮次（烧上下文与时间）
2. 所有产物落 <工作目录>/out/<工单>/（外部目录权限墙 auto-reject）；禁 git commit；禁动禁区目录
3. 脚本内 curl 加 --max-time 30、重试 2-3 次 sleep 1-2s；单源连挂 3 次才记失败（站慢≠死）
4. 产物落盘 + 脚本可重跑（断点续跑）；逐字实做，留痕进 meta

## 背景
<根目录/格式惯例/断点日志位置/已锁定候选——能续则续不重找>

## 任务
<优先级排序的具体目标 + 每目标的量级要求>

## 产出
- 产物：<工作目录>/out/<工单>/…
- 报告：<out>/report.md（逐条：对象/状态/佐证一句）
- 脚本：<out>/<工单>_run.py 可重跑
```

## 验收清单（主控收工必查）

- [ ] 读 `/tmp/<工单>.log` 尾部 + `dsh_task` 台账终态（退出码 / 超时标记）
- [ ] 产物计数与报告一致；抽查 2-3 条内容非代写（字分布正常 / 可交叉验证）
- [ ] 脚本可重跑（重跑不重复入库 / 不冲突）；未触碰禁区（`git status` 核对）
- [ ] 双开抢写排查：同 out/ 无并发写残留（文件数 vs meta、编号连续性）

## 边界

- 不适用：需要判断力 / 裁判 / 涉密 / 多步自我纠错的活（留主力模型）；单页临时查询（直接 Web 更快）。
- 首跑新类型任务验收从严，合格后再定型。
