# 2026-11-18 管线契约取证包（历史证据，非现行指令源）

**归属层**：工程验证层的历史执行证据包。现行证据契约只由
[`../../SYSTEM_VALIDATION.md`](../../SYSTEM_VALIDATION.md) 定义，本包不扩展、不覆写该契约。

**来历**：2026-11-18 一天内五轮端到端取证（r9 G 四环链／r10 生命周期／r11 §3 验收／r12 卡先行全链路／r13 集成）
产出在一个临时取证工作目录里并整批入库。2026-12-02 按 LEAD 裁定（issue #83 comment `7353027479`）退役该目录：
结论件、记录件与事件快照迁入本目录，原始 stdout/stderr/rc 捕获物与被取代件删除。

**旧路径口径**：下表「旧路径」一律相对已退役的取证工作目录根（根名见
`system/scripts/check_retired_paths.sh` 的 `RETIRED` 登记表）。恢复命令模板：

> 两份机读清单（`MANIFEST.sha256.txt:1`／`RETAINED.txt:6`）的注释里仍写着 `scripts/check_retired_paths.sh`——
> 那是 2026-12-03 之前的位置。它们由闸门里的 `EXPECTED_MANIFEST_SHA256`／`EXPECTED_RETAINED_SHA256`
> 逐字节钉死，改一个字符就要重签上一轮验收的信任根，所以**按原样留着**，读时自行补 `system/` 前缀。

```sh
git show archive/teg4-work-pre-6cf53d0:<旧路径>
```

## 一、本包保留件（31 件，逐字节迁移，SHA 与退役前一致）

| 轮次 | 旧路径 | 保留理由 |
|---|---|---|
| r9 | `trace-r9-gchain/REPORT_G-CHAIN.md` | G 四环链主报告（结论唯一载体） |
| r9 | `trace-r9-gchain/REPORT_G-CHAIN-CLOSURE.md` | reviewer UNCERTAIN→PASS 闭环报告 |
| r9 | `trace-r9-gchain/frozen-baseline-verify.md` | 冻结基线一致性核验 |
| r9 | `trace-r9-gchain/ring1-writer.md` | 环1 writer 真实运行产物 |
| r9 | `trace-r9-gchain/ring4-collab.md` | 环4 编排产物 |
| r9 | `trace-r9-gchain/production-baseline.txt` | 报告基线 SHA 表的对照本体 |
| r9 | `trace-r9-gchain/teg4_chain_rec.json` | 环4 使用的 review_record（`rv-g4-chain-pass` 孤本） |
| r9 | `trace-r9-gchain/events-after.jsonl` | 环4 后 events 本体（前置态为空，由报告文字承载） |
| r10 | `trace-r10-lifecycle/REPORT_LIFECYCLE-01.md` | §1 resume／§2 评审主报告 |
| r10 | `trace-r10-lifecycle/r1b-before-events.jsonl` | Q2 三条事件快照之一（resume 前 events） |
| r10 | `trace-r10-lifecycle/ring2-prose-mismatch.md` | 报告点名且明示「不作为 §2 验收结论」的那一件 |
| r10 | `trace-r10-lifecycle/ring2-manuscript-review.md` | 第二轮 reviewer 记录（BLOCKED，2 项漏登） |
| r10 | `trace-r10-lifecycle/ring2-manuscript-review-v2.md` | 补登后复审（仍 BLOCKED，新增 2 项）——两轮差额是结论本体 |
| r10 | `trace-r10-lifecycle/production-after.txt` | §1 正文字节未变的对照对象 |
| r11 | `trace-r11-acceptance/REPORT_SECTION3.md` | §3 acceptance_check 主报告 |
| r11 | `trace-r11-acceptance/positive-events.jsonl` | Q2 三条事件快照之一（3 次失败→2 次 PASS） |
| r11 | `trace-r11-acceptance/positive-evidence.json` | 上述快照 run `503598e192f8` 的 evidence 包（缺则快照不可解释） |
| r11 | `trace-r11-acceptance/acceptance-record.md` | 验收记录本体 |
| r11 | `trace-r11-acceptance/production-after.txt` | 正向用例正文对象 |
| r12 | `trace-r12-fullchain/REPORT_LC3-FULLCHAIN.md` | 卡先行全链路（committed 达成）主报告 |
| r12 | `trace-r12-fullchain/card-freeze.json` | 冻结记录（含 `refreeze_history`） |
| r12 | `trace-r12-fullchain/frozen-card.md` | 冻结三件套之一：卡本体 |
| r12 | `trace-r12-fullchain/ring2-freeze-verdict.md` | 冻结环评审判词 |
| r12 | `trace-r12-fullchain/card-integrity-check-v3.md` | 完整性检查终审件（v1/v2 已删） |
| r12 | `trace-r12-fullchain/acceptance-record.md` | 全链路验收记录 |
| r12 | `trace-r12-fullchain/events-final.jsonl` | Q2 三条事件快照之一（含 `committed` 事件） |
| r12 | `trace-r12-fullchain/production-after.txt` | 链路末端正文对象 |
| r13 | `trace-r13-integration/REPORT_INTEGRATION.md` | 集成轮主报告 |
| r13 | `trace-r13-integration/integration-meta.txt` | 集成分支／基线元数据 |
| r13 | `trace-r13-integration/reg-rec.json` | 回归用 review_record（报告点名） |
| r13 | `trace-r13-integration/reg2/REG-N2-REPORT.md` | REG-N2 重造报告（真到 hash gate） |

判定规则（本包不用「可能有用」作理由）：文件须①是 8 份报告之一，或②在报告正文／附录里被**逐件点名**、
非空、且不是本包另一件的字节重复，且其内容正是报告结论所断言的对象。三条事件快照即按②的 events 项选出。

## 二、未迁移件与恢复锚点

| 类别 | 数量 | 处置 | 恢复锚点（已在远端） |
|---|---|---|---|
| 原始捕获 `.out`／`.err`／`.rc` | 43／40／42 | 删除（结论已进报告表格） | `archive/teg4-work-pre-6cf53d0`（185 blob 全量） |
| 被 v3 取代的 `card-integrity-check.md`、`-v2.md` | 2 | 删除 | 同上 |
| 首轮 `ring2-reviewer.md`、`ring3-planner.md` | 2 | 删除（终轮件已保留） | 同上 |
| 字节重复件 `ring2-real-prose-verdict.md` | 1 | 删除（与 `ring2-prose-mismatch.md` 同为 `cf7a9163…`） | 同上 |
| 字节重复件 `ring2-review-record.md`、`ring3-planner-record.md` | 2 | 未迁移——与夹具内同名件逐字节相同（`072ca12a…`／`09ae1f62…`），随夹具 tag 保全 | `archive/teg4-work-fixture-g-pre-untrack` |
| 空文件（0 字节，含 `chain-events-final.jsonl`、`events-before.jsonl`、`frozen-events-final.jsonl`、`teg4_39d_before.jsonl`、`reg2/N2-before-ledger.bin` 等） | 35 件中未点名者 | 删除；「该产物为空」由报告文字承载，逐件 SHA 见 `MANIFEST.sha256.txt` | `archive/teg4-work-pre-6cf53d0` |
| 未获 Q2 保留资格的 `.jsonl`／`.json` | 18 件 | 删除（前置态快照，报告只按 glob 提及） | `archive/teg4-work-pre-6cf53d0` |
| `reg2/reg2-comment.md`、`reg2/card-after-tamper.md`、`reg2/N2-before.jsonl`、`reg2/reg2-rec.json` | 4 | 删除（tamper／before 属原始捕获，结论在 REG-N2 报告内） | `archive/teg4-work-pre-6cf53d0` |
| `projects/FIXTURE-G/` 8 件夹具 | 8 | 不复制进当前树（Q3），只由 tag 固定 | `archive/teg4-work-fixture-g-pre-untrack` |
| `t051/` 9 件 | 9 | 工作树里早已是空目录，本次不伪装成"修复" | `archive/fix-T-EXEC-051-02-skill-runtime` |

**可达性实测（2026-12-02 本机）**：夹具 8/8、t051 9/9 可由各自 tag 逐件取回；#44/#47/#51 评论里
24 条指向具体文件的引用全部落在上述三个 tag 之一内（脚本化 `git cat-file -e` 逐条验过）。
tag 均先推送、后删除工作树副本。

## 三、GitHub 历史引用登记（不改写、不删除）

守卫只扫描仓库内容，不声称能拦截 GitHub 历史评论。以下 12 条评论保留了退役前的路径写法，
按 LEAD 判词原样留存，此处逐条登记来源与恢复方式。

| issue | comment | 性质 | 引用形式 | 恢复 |
|---|---|---|---|---|
| #44 | `6965158663` | EXEC 回执 | r9 报告＋ring1/2/3/4 单件 | 本包（8 份报告齐）；ring2-reviewer／ring3-planner 走 `archive/teg4-work-pre-6cf53d0` |
| #44 | `6965830795` | EXEC 回执 | r9 闭环报告＋`g_neg`／`g_pos` 捕获组 | 报告在本包；捕获组走 tag |
| #44 | `6966640678` | EXEC 回执 | r10 报告＋`r1a..`／manuscript 两轮 | 报告＋两轮记录在本包；捕获走 tag |
| #44 | `6967134049` | EXEC 回执 | r11 报告＋acceptance-record＋positive-evidence | 全部在本包 |
| #44 | `6967585029` | EXEC 回执 | r12 报告＋card 三件＋`committed` 捕获组 | 报告与卡件在本包；捕获走 tag |
| #44 | `6967827790` | EXEC 回执 | 整目录级引用 | 本包＋tag |
| #44 | `6967880014` | EXEC 报备 | 夹具误提交与 `trace-*/` | 夹具 tag＋pre tag |
| #44 | `6968808208` | EXEC 回执 | r13 reg2 报告＋before／tamper 件 | 报告在本包；其余走 tag |
| #44 | `6971826639` | EXEC 回执 | `trace-r9..r13` 目录级 | 本包＋tag |
| #47 | `6965101272` | LEAD 授权核对 | `trace-r9-gchain/` 目录级 | 本包 |
| #51 | `7002588795` | EXEC 回执 | `t051/identity-table.md`、`t051/sha256-manifest.txt` | `archive/fix-T-EXEC-051-02-skill-runtime`（9 件内） |
| #51 | `7003954119` | EXEC 回执 | `t051/CATALOG-01.md` | 同上 |

## 四、复现口径

本包记录的是 2026-11-18 那次运行的读数，不是当前产线的门禁。要复现结论：
按各报告「复现命令」小节在当前代码上重跑，而不是拿本包的文件当现行证据。
`MANIFEST.sha256.txt` 用于核对「某个未迁移的读数当时到底是什么」，逐行 sha256 可对
tag 里的对象重算验证。

`RETAINED.txt` 是本包 31 件应保留证据的**必需路径集合**：闸门逐件要求它在工作区和 tip
commit 两侧都存在且 SHA 与 MANIFEST 一致，件数由 `EXPECTED_RETAINED=31` 硬断言，通过核验的
件数还须等于 31；清单自身的内容指纹钉在脚本常量 `EXPECTED_RETAINED_SHA256` 上，并检测重复行。
只校验「已存在的件 SHA 对不对」防得住改写、防不住删除——删一件证据仍会 PASS；而只数清单行数
又防不住「重复一行换掉一条路径」，所以三者缺一不可
（LEAD 复核 issue #83 comment 7353489720 与 7354011904）。

`MANIFEST.sha256.txt` 是上面那条 SHA 比对的**基准**，因此它自己也被钉住：脚本常量
`EXPECTED_MANIFEST_SHA256` 对工作区与 tip 两侧校验（LEAD 复核 comment 7365269396）。
不钉基准就留着一组成对篡改的路子——改一行 MANIFEST 的 SHA，同时把对应证据件换成匹配的新内容，
两侧互相命中、清单不变，闸门照样 PASS。两份钉住的指纹都在脚本里，合法更新必须同步改常量并进 diff。
