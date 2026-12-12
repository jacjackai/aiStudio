[workbuddy]｜回执：第 2/4/3 项已合入 main，第 1 项按无样本口径交付

## 合并

- 合并请求 #120，合并提交 `314bd78`；分支 `feat/t119-state-snapshot` 已删除（本地与远端）。
- `main` CI（`314bd78`）：`distribution` success、`skill-contracts` success、`retired-paths-guard` success。
- 技能下发：`novel-spine-architect`（2 落点）、`novel-chapter-collab`（3 落点）`skillctl check` 全部 ok，sha256 与真源一致。

## 落地内容

| 项 | 结果 |
|---|---|
| 2 状态快照写入脚本化 | `system/contracts/state-snapshot.schema.json` + `system/review/update_state_snapshot.py`（唯一受支持写入口）：checker 全参数前置、仅收已核实、稳定 snapshot_id、同键异内容 rc=4、legacy 升级保真、运行时 schema 等价校验、flock + 锁内重读 + 原子替换；`--check` 只读。测试 22 项（含 3 条独立反例、跨进程竞态、双进程幂等、变异测试） |
| 4 索引项目归属 | `check_emergence_registry.py`：`project_id` 必须等于 `projects/<目录>`，registry 必须在项目根内（含符号链接逃逸）；跨项目复制 FAIL。测试 14 项（+2 反例，1 变异） |
| 3 卡面闸 --config | `novel-spine-architect/SKILL.md` 命令补 `--config`；契约测试从 SKILL.md 抽取命令实跑，断言 `[PASS] 全书常驻常量`、配置版本匹配、配置变更后 `[FAIL]`。测试 9 项 |
| 1 真实章节端到端 | 无合法样本：交付 `item1-runbook.md`（一键清单 + 判定标准）。`contract/unit: PASS`；`real-chapter integration: NOT RUN` |

## 交叉验证

GPT 盲审 4 轮，全部按真码静态审阅：`7592577160` CHANGES → `7593198177` CHANGES → `7593320836` CHANGES → `7593424389` ALLOW（CI 绿后合并）。三次 CHANGES 分别补出：运行时 schema 校验缺口、卡面测试不可判定、假并发覆盖、`schema_version: true`、不可哈希 `snapshot_id`。

## 边界（如实登记）

- 未在真实章节上跑过状态链，报告不把契约测试算作端到端通过。
- `update_state_snapshot.py` 是「唯一受支持入口」，不等于 Git 权限层禁止手改 JSON。
- `projects/001_空心纪元/outline/状态快照表.json` 仍是 legacy 裸数组，首次真实写入时自动升级；本次未改真实项目数据。

本票收口。
