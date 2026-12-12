# 涌现登记索引格式（v1）

## 目的与边界

每个项目在 `ledger/emergence_registry.json` 保存一个机器可读索引。索引只负责唯一编号、来源定位、版本绑定、生命周期、结论、影响范围、引用和复评路由；不得复制评估论证。完整论证只放在 `ledger/emergence_assessments/<emergence_id>.md`，使用 `system/templates/emergence-assessment.md`。

项目相对路径以 `projects/<project>/` 为根。索引顶层：

- `schema_version`: 当前为整数 `1`。
- `project_id`: 项目目录路径，例如 `projects/001_空心纪元`。
- `entries`: 涨落候选及已评估条目数组；空项目使用空数组，不伪造占位记录。

## 单条字段

| 字段 | 类型 | 规则 |
|---|---|---|
| `emergence_id` | string | 项目内唯一、稳定、不复用的编号。 |
| `project_id` | string | 必须与索引顶层一致。 |
| `chapter_id` | string | 发现该涌现的章节标识；跨章条目仍保留首次发现章。 |
| `prose_ref` | string | 项目根相对正文文件路径，必须存在。 |
| `prose_version` | string | 正文文件字节内容的 SHA-256（64 位小写十六进制）。 |
| `source_locator` | string | 稳定文本定位，如章节段落 ID、标题＋原文摘录；行号只能作为辅助定位。 |
| `assessment_record_path` | string/null | 项目根相对评估记录路径；结论非空时必填。 |
| `assessment_record_version` | string/null | 评估记录完整文件的 SHA-256；路径非空时必填且必须匹配。 |
| `lifecycle_status` | enum | `draft_candidate` / `under_assessment` / `confirmed` / `superseded` / `stale`。 |
| `verdict` | enum/null | `ACCEPT` / `REJECT` / `HOLD`；评估前为 null。 |
| `impact_scope` | enum | `chapter` / `volume` / `work`。 |
| `related_fact_ids` | string[] | 必须指向当前活跃的 `planning_state.json.facts[].fact_id`；不能指向已退役历史事实。 |
| `related_entities` | object[] | 每项含稳定 `entity_id` 与项目根相对 `source_ref`；源文件必须存在。覆盖人物、物件、承诺或规则。 |
| `review_status` | enum | `not_reviewed` / `pending` / `confirmed` / `review_required`。 |
| `recheck_trigger` | string/null | HOLD 必填；写明什么新证据或事件触发复评。 |
| `evidence_needed` | string/null | 尚缺证据；有 HOLD 时应说明。 |
| `summary` | string | 一句话说明涌现了什么；登记时取自审稿记录，供只读索引的席位判断是否需要展开。 |
| `discovery_review_id` | string/null | 登记该条目所依据的审稿记录编号。 |

评估记录必须有一个 HTML 注释元数据块，标记为 `emergence-metadata`，JSON 至少含 `emergence_id`、`prose_ref`、`prose_version`、`lifecycle_status`、`verdict`、`review_status`。六项必须与索引一致。索引的 `assessment_record_version` 绑定完整评估文件，不放进评估文件自身，避免自引用哈希。

## 生命周期与版本规则

- 发现即登记：`draft_candidate`，verdict=null，review_status=not_reviewed。
- 进入评估：`under_assessment`，verdict=null；可先有评估记录，也可尚无。
- 得出结论并经复核：`confirmed`，verdict 为 ACCEPT / REJECT / HOLD，review_status=confirmed。
- 被更新版本取代：`superseded`，保留旧记录和指向新记录的关系（完整关系写在评估正文）。
- 正文版本变化、评估记录内容变化或复核状态变化，必须同步更新索引。正文变化使条目标为 stale/review_required，重新评估后才可恢复 confirmed。评估文件变化时重算 assessment_record_version。评估元数据与索引状态必须一致。
- HOLD 永不从索引中消失，直到后续评估形成新记录并显式 supersede；HOLD 必须有 recheck_trigger。

## 责任与出卡读取

候选由机器登记：审稿席在正文审查记录的 `emergences` 里逐项列出发现的涌现，`chapter_pipeline.sh check <NN>` 在验收前运行 `system/review/sync_emergence_registry.py` 把每一项登记为 `draft_candidate`，登记不上就不能进入验收。正文路径、正文版本由脚本按文件填写。评估席写评估记录并更新结论，独立复核／验收席确认。写手不填写台账或额外表格，写手交付物仍只有正文。

下一张卡先读完整索引，再展开：所有 draft_candidate / under_assessment / HOLD；影响当前章／卷／依赖的 ACCEPT；当前章同实体或相似变化相关的 REJECT；以及已触发复评、版本失效的条目。只读索引元数据不等于打开全部评估正文。

## 检查器

运行：

```bash
python system/review/check_emergence_registry.py \
  --registry projects/<project>/ledger/emergence_registry.json \
  --project-root projects/<project>
```

退出码：0 结构与版本绑定通过；1 发现结构／引用／版本错误；3 参数、文件或运行环境错误。配套单元测试为 `system/review/tests/test_emergence_registry.py`，必须由 workflow 显式执行。

派工闸（2026-12-10 接入）：`system/review/chapter_pipeline.sh start <NN>` 在写入任何事件之前自动运行上述检查。索引文件缺失、无法解析、结构或引用有误、版本绑定不一致时，该章不进入 `WAIT_DISPATCH`，不得派工。此闸只核对索引自身是否一致；索引里哪些条目需要在出卡时展开阅读，仍按上一节「责任与出卡读取」执行。
