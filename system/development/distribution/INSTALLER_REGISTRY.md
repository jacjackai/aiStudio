# install.sh 安装语义对账表（#85 阶段 3b）

> 出处：LEAD 在 [#85 阶段 3 设计门判词](https://github.com/jack-jyy/N2/issues/85)（评论 `7370728746`）裁定 A——
> 「仓库中只能有一套安装语义……**逐项登记**；不能由薄壳继续保留第二套复制/删除逻辑。」
> 3b-2 开工令＝同票评论 `7372357527` 的 G1／G4／G5。
>
> 状态：**3b-2 已落地**——18 份 `install.sh` 改为调用 `system/distribution/skillctl.py` 的兼容薄壳，
> 载荷／权限／清旧件／保留件／落点全部住在 `system/distribution/packages.json`。
> 本文件随之从「安装器行为登记表」改为**对账表**：表 1 证明薄壳里一件语义都不剩，
> 表 2—8 摊开规格与真源登记的现状，表 9 是硬违例（非空即 CI 红）。
> 第 3—4 节保留 3b-1 的判定原文（那是 LEAD 出 G1/G4/G5 的依据），阅读时按 §2 的映射对照。

## 1. 这份表怎么来的（可复验）

表 1—9 由生成器机械解析，不手写、不凭印象：

```bash
python3 system/distribution/installer_registry.py --check   # 现状对不上 或 表 9 非空 → rc=1（CI 跑）
python3 system/distribution/installer_registry.py --json    # 结构化事实（含 violations）
python3 system/distribution/installer_registry.py --write   # 重新写入生成段
```

解析口径（也是这张表的边界，如实声明）：

| 维度 | 怎么认出来的 | 已知盲区 |
|---|---|---|
| 薄壳残留语义 | 剔整行注释后匹配 12 条 `FORBIDDEN_SEMANTICS`（`cp`／`rm -r*`／`chmod`／`mkdir`／`ln -s`／`PAYLOAD=`／`KEEP=(`／`MODES=(`／`install.exclude`／truth 自述／`cmp -s`／`diff -[qr]`／自行解析依赖） | 把构造藏进 `eval`、函数别名或外部脚本的写法认不出；但那样的薄壳过不了「18 份去名后逐字同构」这一列 |
| 薄壳契约四件 | 四条正则各认一行（定位引擎路径／引擎缺失即停／包名与目录一致／`exec … sync --skill`），外加 `NAME=` 的值必须等于目录名 | 认「写法」不认「效果」——引擎被换成别的文件不会被这里抓住，会被 `--check` 的 `skillctl.py` 路径校验抓住 |
| 载荷／权限／落点／保留 | 直接读 `system/distribution/packages.json`，逐条过 `package_spec.validate_entry` + `resolve_payload`（fail-closed） | 规格自身错→整包进表 9，不会静默降级 |
| truth／personal／runtime | 读 `system/skills/skill-edit-sync/scripts/truth_sources.conf` | 行写法不合规由 `registry_rows` 抛错并点名 |
| 依赖 | 读各包 `dependencies.json` | 无清单的包＝「未声明依赖」，不等于「没有依赖」 |
| 客户端根对账 | `clients.json` 的 `~` 写法归一为 HOME 相对后与规格落点比 | 只在 `path` 上归一，别的字段不参与 |

**检测器自证**（#89 陷阱 6：任何「零/无」结论先证明检测器够得着）：
`system/distribution/test_installer_registry.py` 里 `DetectorSelfProofTests` 造一份把 12 类第二套语义全用上的假薄壳，逐项断言都被点名；
另逐件拆掉契约四件、把 `NAME` 写歪、缺 truth 行／指错 truth 行／deny 过期／`install.exclude` 残留各造一次反例。
`RegistryDriftGateTests` 证明改规格不重生成时 `--check` rc=1，**且重生成洗不掉违例**。这两组绿了，表 1 的「无」才读作「真的没有」。

**变异矩阵**（2026-12-03 本轮实测：逐条改生成器再复跑 27 项测试，六条全被杀，改后还原复跑 OK）：

| 注入的缺陷 | 是否被抓（红在哪条测试） |
|---|---|
| 删掉 `cp` 这条违例正则 | rc=1（`test_4_regen_does_not_wash_out_a_violation`——删规则会缩小「声称检测的集合」，自证那条反而看不见，故必须有独立违例闸） |
| 匹配改用含注释的全文（「提到过」当成「做到了」） | rc=1（`test_4_mention_in_comments_is_not_a_violation`） |
| 违例只核规格、不看薄壳残留 | rc=1（`test_2_violations_name_the_fat_shell` ＋ 重生成洗不掉那条） |
| `--check` 里去掉「表 9 非空即失败」 | rc=1（`test_4_regen_does_not_wash_out_a_violation`） |
| truth 行只判「有没有」不判指向 | rc=1（`test_8_truth_row_pointing_elsewhere_is_a_violation`） |
| `--check` 退化为只比首行（细节漂移放行） | rc=1（`test_2_spec_change_without_rewriting_the_doc_fails` ＋ `test_3_new_installer_appears_after_regen`） |

3b-1 那轮（登记四套手写安装器差异时）的口径与变异矩阵见 `git show 6a9b52d:system/development/distribution/INSTALLER_REGISTRY.md`。

## 2. 生成段（规格 ↔ 薄壳 对账）

> 3b-2 之后本段换了表。与 3b-1 的对照：旧表 1（目标根/建根）→ 今表 3；旧表 2（载荷怎么定）→ 今表 2（只剩正向 PAYLOAD ＋ deny 差额一种口径）；
> 旧表 3（KEEP/权限/清旧件）→ 今表 4 ＋ 表 5；旧表 4（怎么验怎么闸）→ 今表 4 末三列（这些校验已收进 `skillctl.py`，不再逐安装器登记）；
> 旧表 5（四套语义族）→ 今表 1（族只剩一份薄壳）；旧表 8（truth 交集）→ 今表 7。

<!-- BEGIN GENERATED: installer_registry -->

### 表 1 · 薄壳对账（安装语义只能有一套）

| 包 | 行 | 与其余薄壳 | 契约四件 | 残留的第二套语义 | install.exclude 文件 |
|---|---|---|---|---|---|
| chatgpt-github-connect | 35 | 同构 | 齐 | 无 | 无 |
| chatgpt-web-composer-inject | 35 | 同构 | 齐 | 无 | 无 |
| coder | 35 | 同构 | 齐 | 无 | 无 |
| dev-collab | 35 | 同构 | 齐 | 无 | 无 |
| evidence-acceptance | 35 | 同构 | 齐 | 无 | 无 |
| general-acceptance-ten-questions | 35 | 同构 | 齐 | 无 | 无 |
| gpt-web-handoff | 35 | 同构 | 齐 | 无 | 无 |
| novel-chapter-collab | 35 | 同构 | 齐 | 无 | 无 |
| novel-chapter-planner | 35 | 同构 | 齐 | 无 | 无 |
| novel-chapter-review | 35 | 同构 | 齐 | 无 | 无 |
| novel-chapter-writer | 35 | 同构 | 齐 | 无 | 无 |
| novel-dialogue | 35 | 同构 | 齐 | 无 | 无 |
| novel-spine-architect | 35 | 同构 | 齐 | 无 | 无 |
| opencode-worker | 35 | 同构 | 齐 | 无 | 无 |
| skill-edit-sync | 35 | 同构 | 齐 | 无 | 无 |
| teammate | 35 | 同构 | 齐 | 无 | 无 |
| web-committee | 35 | 同构 | 齐 | 无 | 无 |
| web-llm-probe | 35 | 同构 | 齐 | 无 | 无 |

### 表 2 · 载荷集合（正向 PAYLOAD ＋ deny 差额，G1）

| 包 | 分发 | PAYLOAD 顶层项 | 展开件数 | deny 差额 |
|---|---|---|---|---|
| chatgpt-github-connect | client | SKILL.md scripts | 3 | — |
| chatgpt-web-composer-inject | client | SKILL.md scripts | 4 | — |
| coder | client | SKILL.md agent | 2 | — |
| dev-collab | client | SKILL.md references scripts source-inventory.md | 52 | — |
| evidence-acceptance | client | SKILL.md | 1 | — |
| general-acceptance-ten-questions | client | SKILL.md | 1 | — |
| gpt-web-handoff | client | SKILL.md scripts | 11 | — |
| novel-chapter-collab | client | SKILL.md dependencies.json scripts templates | 19 | — |
| novel-chapter-planner | client | SKILL.md dependencies.json scripts | 3 | — |
| novel-chapter-review | client | SKILL.md dependencies.json scripts | 3 | — |
| novel-chapter-writer | client | SKILL.md dependencies.json scripts | 3 | — |
| novel-dialogue | client | SKILL.md templates scripts | 5 | — |
| novel-spine-architect | client | SKILL.md dependencies.json references scripts templates history/decision-index-2026-11-18.md | 23 | — |
| opencode-worker | client | SKILL.md | 1 | — |
| skill-edit-sync | client | SKILL.md scripts | 3 | scripts/test_check_skill_copies.py、scripts/test_installers.py |
| teammate | client | SKILL.md scripts | 3 | — |
| web-committee | client | SKILL.md scripts | 7 | — |
| web-llm-probe | client | SKILL.md CHANGELOG.md | 2 | — |

### 表 3 · 落点与建根策略（G3 现状，不改行为）

| 包 | 落点 id | 缺根时 | 对应 clients.json 客户端 |
|---|---|---|---|
| chatgpt-github-connect | agents-standard + qoder-legacy | create + create | agents-standard、qoder、**.qoder/skills 未登记** |
| chatgpt-web-composer-inject | agents-standard + qoder-legacy | create + create | agents-standard、qoder、**.qoder/skills 未登记** |
| coder | agents-standard + qoder-legacy | create + create | agents-standard、qoder、**.qoder/skills 未登记** |
| dev-collab | agents-standard + qoder-legacy | create + create | agents-standard、qoder、**.qoder/skills 未登记** |
| evidence-acceptance | agents-standard + qoder-legacy + raccoon-runtime | create + create + skip | agents-standard、qoder、**.qoder/skills 未登记**、office-raccoon |
| general-acceptance-ten-questions | agents-standard + qoder-legacy + raccoon-runtime | create + create + skip | agents-standard、qoder、**.qoder/skills 未登记**、office-raccoon |
| gpt-web-handoff | agents-standard + qoder-legacy + raccoon-runtime | skip + skip + skip | agents-standard、qoder、**.qoder/skills 未登记**、office-raccoon |
| novel-chapter-collab | agents-standard + qoder-legacy + raccoon-runtime | create + create + skip | agents-standard、qoder、**.qoder/skills 未登记**、office-raccoon |
| novel-chapter-planner | agents-standard + raccoon-runtime | create + skip | agents-standard、qoder、office-raccoon |
| novel-chapter-review | agents-standard + qoder-legacy + raccoon-runtime | create + create + skip | agents-standard、qoder、**.qoder/skills 未登记**、office-raccoon |
| novel-chapter-writer | agents-standard + qoder-legacy + raccoon-runtime | create + create + skip | agents-standard、qoder、**.qoder/skills 未登记**、office-raccoon |
| novel-dialogue | agents-standard + qoder-legacy + raccoon-runtime | create + create + skip | agents-standard、qoder、**.qoder/skills 未登记**、office-raccoon |
| novel-spine-architect | agents-standard + raccoon-runtime | create + skip | agents-standard、qoder、office-raccoon |
| opencode-worker | agents-standard + qoder-legacy | create + create | agents-standard、qoder、**.qoder/skills 未登记** |
| skill-edit-sync | agents-standard + qoder-legacy + raccoon-runtime | create + create + skip | agents-standard、qoder、**.qoder/skills 未登记**、office-raccoon |
| teammate | agents-standard + qoder-legacy | create + create | agents-standard、qoder、**.qoder/skills 未登记** |
| web-committee | agents-standard + qoder-legacy | create + create | agents-standard、qoder、**.qoder/skills 未登记** |
| web-llm-probe | agents-standard + qoder-legacy | create + create | agents-standard、qoder、**.qoder/skills 未登记** |

### 表 4 · 权限与清旧件（G2 现状，只登记不改值）

| 包 | perm.policy | modes 条数 | exec_globs | prune | 依赖预检 | 外部闭包 |
|---|---|---|---|---|---|---|
| chatgpt-github-connect | exec | 0 | scripts/*.py、scripts/*.sh | stale | — | none |
| chatgpt-web-composer-inject | exec | 0 | scripts/*.py、scripts/*.sh | stale | — | none |
| coder | modes | 2 | — | stale | — | none |
| dev-collab | exec | 0 | scripts/*.py、scripts/*.sh | stale | — | none |
| evidence-acceptance | source | 0 | — | none | — | none |
| general-acceptance-ten-questions | source | 0 | — | none | — | none |
| gpt-web-handoff | exec | 0 | scripts/*.sh | items(scripts) | — | none |
| novel-chapter-collab | exec | 0 | scripts/*.sh、scripts/*.py | items(scripts,templates) | — | none |
| novel-chapter-planner | source | 0 | — | items(*) | 有 | preflight-only |
| novel-chapter-review | source | 0 | — | items(scripts) | 有 | preflight-only |
| novel-chapter-writer | source | 0 | — | items(scripts) | 有 | preflight-only |
| novel-dialogue | exec | 0 | scripts/*.sh、scripts/*.py | items(templates,scripts) | — | none |
| novel-spine-architect | source | 0 | — | items(SKILL.md,references,scripts,templates) | 有 | preflight-only |
| opencode-worker | modes | 1 | — | stale | — | none |
| skill-edit-sync | exec | 0 | scripts/*.sh、scripts/*.py | items(scripts) | — | none |
| teammate | modes | 3 | — | stale | — | none |
| web-committee | modes | 7 | — | stale | — | none |
| web-llm-probe | modes | 2 | — | stale | — | none |

### 表 5 · 保留件三来源（spec keep / personal / runtime，G6）

| 包 | spec keep | keep 与载荷重叠 | personal 登记 | runtime 登记 |
|---|---|---|---|---|
| chatgpt-github-connect | — | 无 | — | — |
| chatgpt-web-composer-inject | — | 无 | — | — |
| coder | — | 无 | — | — |
| dev-collab | scripts/scheduler/com.jack.nue-wake-watchdog.plist | 无 | scripts/scheduler/com.jack.nue-wake-watchdog.plist | — |
| evidence-acceptance | — | 无 | — | — |
| general-acceptance-ten-questions | — | 无 | — | — |
| gpt-web-handoff | — | 无 | — | — |
| novel-chapter-collab | — | 无 | — | — |
| novel-chapter-planner | — | 无 | — | — |
| novel-chapter-review | — | 无 | — | — |
| novel-chapter-writer | — | 无 | — | — |
| novel-dialogue | — | 无 | — | — |
| novel-spine-architect | legacy/card-v2-history-20261118.md、legacy/test_card-20261109.py | 无 | — | — |
| opencode-worker | — | 无 | — | — |
| skill-edit-sync | — | 无 | — | — |
| teammate | — | 无 | — | — |
| web-committee | scripts/cdp_compat.py.bak_pre_sync、scripts/web_committee.py.bak_prose_20261001、scripts/web_committee.py.bak-grokpaywall-20260912-071230 | 无 | chrome_profile | runs |
| web-llm-probe | — | 无 | — | — |

### 表 6 · 依赖声明与载荷（dependencies.json 谁下发）

| 包 | dependencies.json 在 PAYLOAD | 声明依赖 | required | optional | 已声明 dest | 引用其它包 |
|---|---|---|---|---|---|---|
| novel-chapter-collab | 是 | 26 | 24 | 2 | 21 | general-acceptance-ten-questions、novel-dialogue |
| novel-chapter-planner | 是 | 5 | 5 | 0 | 2 | novel-chapter-collab |
| novel-chapter-review | 是 | 4 | 2 | 2 | 0 | general-acceptance-ten-questions、novel-dialogue、novel-spine-architect |
| novel-chapter-writer | 是 | 1 | 1 | 0 | 0 | — |
| novel-spine-architect | 是 | 5 | 3 | 2 | 2 | novel-chapter-collab |

### 表 7 · 真源登记对账（G5：无 truth 行即拒绝）

| 包 | truth 行 | truth 与包名一致 |
|---|---|---|
| chatgpt-github-connect | system/skills/chatgpt-github-connect | 一致 |
| chatgpt-web-composer-inject | system/skills/chatgpt-web-composer-inject | 一致 |
| coder | system/skills/coder | 一致 |
| dev-collab | system/skills/dev-collab | 一致 |
| evidence-acceptance | system/skills/evidence-acceptance | 一致 |
| general-acceptance-ten-questions | system/skills/general-acceptance-ten-questions | 一致 |
| gpt-web-handoff | system/skills/gpt-web-handoff | 一致 |
| novel-chapter-collab | system/skills/novel-chapter-collab | 一致 |
| novel-chapter-planner | system/skills/novel-chapter-planner | 一致 |
| novel-chapter-review | system/skills/novel-chapter-review | 一致 |
| novel-chapter-writer | system/skills/novel-chapter-writer | 一致 |
| novel-dialogue | system/skills/novel-dialogue | 一致 |
| novel-spine-architect | system/skills/novel-spine-architect | 一致 |
| opencode-worker | system/skills/opencode-worker | 一致 |
| skill-edit-sync | system/skills/skill-edit-sync | 一致 |
| teammate | system/skills/teammate | 一致 |
| web-committee | system/skills/web-committee | 一致 |
| web-llm-probe | system/skills/web-llm-probe | 一致 |

### 表 8 · 带 SKILL.md 但没有安装器的包

| 包 | 规格里怎么标 | 后果 |
|---|---|---|
| person-calibrate | none | skillctl 可打包，但 install.sh 路线永远装不到它 |

### 表 9 · 违例清单（非空即 --check 失败）

| 违例 |
|---|
| 无 |

<!-- END GENERATED: installer_registry -->

## 3. 判定：薄壳化要吸收 / 要合并掉的东西（3b-1 原文，保留备查）

> 本节是**薄壳化之前**对着当时那张表写的判定，也是 LEAD 出 G1／G4／G5 的依据。文中「表 N」指 3b-1 版本的表（映射见 §2 前言）；
> 「现在」「尚未」都是 3b-1 时点，落地结果看第 5 节。原文一字未改，只加本框。

下面每条都以第 2 节的表为据，并给出「建议」——**建议不是裁定**，等 LEAD 判。

### 3.1 仓库里现在有四套安装语义（表 5）

| 族 | 件数 | 独有的输入 | 独有的一步 |
|---|---|---|---|
| 权限表族 | 5 | `PAYLOAD/KEEP/MODES` 三表 | `cp -p` 后按表 `chmod`，逐文件 `cmp -s` |
| 数组载荷族 | 3 | `PAYLOAD/KEEP` 两表 | `find` 枚举逐文件拷，`diff -r` 整目录比 |
| 排除表族 | 2 | `PAYLOAD` 字符串 + `install.exclude` | 先验真源（frontmatter／exclude 路径合法性／软链）再写，写后逐文件 `cmp -s` |
| 手抄族 | 8 | 无声明，顶层项写死在 `cp` 行里 | 逐文件 `diff -q` / 整树 `diff -r` |

薄壳化＝这四套合一套。**要合进 `skillctl.py` 的行为清单**（现在 `skillctl` 一件都不认，见 `system/distribution/skillctl.py:59` 的 `package_files()` 只剔缓存）：

| # | 行为 | 现由谁表达 | skillctl 现状 | 建议 |
|---|---|---|---|---|
| 1 | `PAYLOAD`（包内哪些顶层项下发） | 10 个安装器声明，8 个硬列 | 整包全发（`package_files`） | 吸收：进 `install.exclude` 同族机制（负向表），正向表不引入 |
| 2 | `install.exclude`（2 包 / 3 件） | 技能根下的文件 | 不读 | 吸收：`package_files()` 读它，digest 同步扣掉 |
| 3 | `KEEP`（安装位保留件，2 包 / 4 件） | 安装器数组 | 无概念 | 与 `truth_sources.conf` 的 `personal` 合并成一处登记（见 3.4） |
| 4 | `MODES`（0600/0644/0755，5 包 / 15 项） | 安装器数组 | 无概念，`copy_package` 用 `shutil.copy2` 保留源权限 | 吸收：登记进包清单并由 `verify` 校验；`0600:SKILL.md`（opencode-worker、web-llm-probe）丢了就是凭据面回归 |
| 5 | 建根策略（缺根即建 15 / 缺根跳过 3） | 安装器循环头 | `validate_target` 只验安全，不建根 | 吸收为客户端属性（`create_if_absent`）；G2/G3 裁定后 raccoon-runtime 共 10 包，均走「客户端在位才发」 |
| 6 | `chmod +x`（7 包） | 安装器行尾 `\|\| true`（失败不报） | 无 | 与 #4 合并处理；`\|\| true` 这种「设不上就算了」不该进薄壳 |
| 7 | frontmatter 校验（16 包）／依赖闭包预检（4 包）／根标记校验（4 包） | 安装器内联 | `verify` 只看字节 | 吸收为**发布前**闸（`skillctl install` 准入），不再逐安装器重复实现 |

### 3.2 目标根与 `clients.json` 打架（表 1 最后一列）

- 16 个安装器写 `~/.qoder/skills`，但 `system/distribution/clients.json` **没有这个客户端根**——它把 `qoder` 指向 `~/.agents/skills`，并在 notes 里写「legacy `~/.qoder/skills` 不再默认安装」。
- 后果：`skillctl verify --client qoder` 与 `--client agents-standard` 校的是同一个目录（表 1 里两处都报 `agents-standard、qoder`），而安装器真正维护的第二份落点没有任何登记，也没人校验。
- 另外 `~/.qoder/skills` 下现有 15 个软链（今日 `find -maxdepth 1 -type l` 实测，另有 20 个真目录），`skillctl install --mode symlink` 的客户端默认是 `copy`，一次 `--force` 会把软链摊平成目录。

**建议**：薄壳化前由 LEAD 定一件事——`~/.qoder/skills` 到底是「在册落点」还是「退役落点」。在册就进 `clients.json` 并给 `qoder` 改路径；退役就删这 16 处写入并把软链的处置写进迁移记录。**UNCERTAIN**：我没有 Qoder Desktop 实际发现路径的运行时证据，只有 `clients.json` 的 notes 与本机目录现状。

**取证（2026-12-03 本机实测，只读）**：

| 事实 | 读数 |
|---|---|
| `~/.qoder/skills` 条目 | 35 个＝20 真目录 + 15 软链 |
| 软链指向 | 14 条指 `../../.agents/skills/<名>`，1 条指已删除的外部仓库（`/Users/jack/Project/moocollege/…`） |
| 断链 | 3 条（`bailian-cli`、`bailian-docs-llm-wiki`、`skill-create`——目标在 `.agents` 里也不存在） |
| `.qoder` 独有的真目录 | **0 个**（每个真目录在 `~/.agents/skills` 下都有同名目录） |
| 逐字节对照（剔 `__pycache__`/`.pyc`） | 32 个可比条目里 **31 个完全一致**；唯一有差的是 `web-committee`，差的 15 件全在 `runs/web_seeds/` 下＝运行产物，不是载荷 |

**结论边界（不夸大）**：这组读数证明「`.qoder` 上没有独一份的内容」，但**既不能证明也不能否证 Qoder Desktop 会读它**——本会话可见的技能全部也能从 `~/.agents/skills` 解释。两种解释下要做的动作不同，而**有一件事已经确定**：`verify --client qoder` 现在校的是 `~/.agents/skills`，所以只要 `.qoder` 在册，它就和 `agents-standard` 校同一个目录，那份真实落点**没有任何东西在校验它**——16 个安装器写它、却没人管它是否漂移。所以 G3 的裁定不以「客户端到底读哪个」为前提。

### 3.3 阶段 4 前置「三客户端 verify 全 rc=0」现在到不了，原因分两类

今天实测（`skillctl verify`）：`agents-standard` rc=2、`qoder` rc=2（同目录，同一批）、`office-raccoon` rc=1。逐件指名后：

| 类别 | 件 | 是不是薄壳化要解决的 |
|---|---|---|
| **结构性口径差**（`skillctl` 按整包算，安装器按载荷发，永远不会相等） | collab `install.exclude` + `scripts/test_install.py`（45 vs 43）；skill-edit-sync `install.exclude` + 两份测试（6 vs 3）；spine `history/`、`legacy/` 三件（25 vs 22） | **是**——就是表 5 里 #1/#2 两条，落到 digest 口径才能收敛 |
| **安装位过期**（重跑对应 `install.sh` 即消，非结构问题） | dev-collab 4 件不同字节；evidence-acceptance `SKILL.md`；gpt-web-handoff 2 件测试 | 否——但我没有当场重跑：一次批量 `skillctl install` 会把上表的结构性差额**写成安装位现状**，把待裁的问题变成既成事实 |
| **安装位独有件** | dev-collab 的个人 plist（52 vs 53） | 是——3.4 的登记合并 |
| **包无安装器** | `system/skills/person-calibrate` 永久 `MISSING`（表 6） | 是——薄壳化要么给它补声明，要么判它不入库 |

**顺带查出的一个真缺陷**（与薄壳化无关，属载荷集合硬列的必然后果）：
`system/skills/novel-spine-architect/SKILL.md:16,75,248` 三处让读者去看 `history/decision-index-2026-11-18.md`，而该包的 `PAYLOAD` 里没有 `history/`——
安装位上这条指针是悬空的，席按 SKILL.md 去找文件必然找不到。**建议**：随薄壳化一并判「`history/` 该下发」或「SKILL.md 该去掉这句」。

### 3.4 「保留安装位文件」现在有三套互不知情的机制

| 机制 | 谁在用 | 判定效果 |
|---|---|---|
| 安装器 `KEEP=(…)` | dev-collab（1）、web-committee（3 个 `.bak`） | 清旧件不删、比对不计 |
| `truth_sources.conf` 的 `personal` | dev-collab 的 plist、web-committee 的 `chrome_profile` | 校验器不判定漂移 |
| 校验器全局通配 `--exclude='*.bak*'` | `check_skill_copies.sh:296` | **任何** `.bak` 文件在任何安装位都自动免检 |

dev-collab 的 plist 恰好两处都登记了（一致）；web-committee 的 3 个 `.bak` 只被通配兜住，`personal` 里没有——
今天是「碰巧名字带 bak 所以两边都不报」，不是「登记过所以豁免」。而通配反过来还有个洞：**任何人往安装位扔一个 `*.bak` 就永久隐形**。
另有一处口径冲突：dev-collab 的 `PAYLOAD` 包含 `source-inventory.md`（确实下发到安装位，实测在位），
而校验器把它列进「两侧互斥件」全局排除（`check_skill_copies.sh:297`）——**下发件被排除在比对之外**。

**建议**：薄壳化时保留语义只留一处（`truth_sources.conf` 的 `personal`／或 skillctl 的 manifest 字段），
`*.bak*` 全局通配收窄为「显式登记的 runtime 目录」，并让校验器的排除集**由登记推导**，不再硬列文件名。

### 3.5 唯一真源登记只覆盖 8/18（表 8）

`truth_sources.conf` 有 `truth` 行的只有 8 个包，且集中在 2026-11-28/29 迁入的那批；
本仓原生的 novel-* 与 skill-edit-sync、evidence-acceptance 等 10 个包**没有 truth 行**——
校验器对它们走的是「install.sh 自述真源＋自洽」这条推定路径。裁定 A 之后薄壳只留一层壳，
「自述」这个信息来源就没了（壳里不再写复制清单），所以**表 8 里 **未登记** 的 10 个包需要补登记，否则阶段 3b 之后真源无从判定**。
**建议**：补 10 行 `truth`（出处写本判词），或明确「仓库根唯一真源，无需逐包登记」并把推定逻辑改成默认拒绝。

### 3.6 依赖闭包：声明了 5 包 16 件，下发 0 件（表 7）

5 个包有 `dependencies.json`（共 20 条，其中 14 条 `required`），引用到 4 个别的技能包；
`skillctl` 侧 `dep_closure.py` 已支持 `dest` 映射（阶段 3a），但**没有一个安装器把闭包发下去**，
且 20 条里 0 条声明了 `dest`。也就是说：安装位上的 `check_dependencies.py` 只能靠 `--repo-root` 回仓库核验，
纯安装位（席上没仓库）就退化成逐文件存在性检查。
另外 novel-chapter-collab 声明了 5 条依赖却没有 `check_dependencies.py`，其安装器不做闭包预检（表 4 该行 `—`）。

**建议**：闭包下发只由 `skillctl` 做（`stage_closure_package` 路线），安装器一律不碰——薄壳化正好把这件事写死；
`dest` 由 LEAD 逐条判「这条依赖在席上该落在哪」，缺 `dest` 的 14 条 `required` 现在都还没判。

## 4. 需要 LEAD 判的六件事（编号即可回「1 同意 / 2 改为…」）

| # | 事项 | 我的建议 |
|---|---|---|
| G1 | 四套安装语义合成一套时，`PAYLOAD` 正向表与 `install.exclude` 负向表**保留哪一种** | 只保留负向表（`install.exclude`），载荷＝整包减排除；表 2 里 8 个硬列包随之变成「整包下发」，需 LEAD 确认可接受 |
| G2 | `MODES`（15 项，含两个 `0600:SKILL.md`）进 `skillctl` 的哪一层 | 进包清单并由 `verify` 校验；`chmod` 失败必须报错，不接受 `|| true` |
| G3 | `~/.qoder/skills` 是在册落点还是退役落点（**UNCERTAIN**，见 3.2） | 先取证 Qoder Desktop 实际发现路径再定；本轮不动它 |
| G4 | `install.exclude`／`history`／`legacy` 这类「包内有、安装位无」的件，`verify` 的 digest 该按整包还是按载荷 | 按载荷（即 #1+#2 落地后 digest 自动一致），阶段 4 的「三客户端 rc=0」才是可达判据 |
| G5 | `truth_sources.conf` 是否升为唯一真源登记（补 10 行还是默认拒绝） | 补登记，出处写本判词；「自述」在薄壳后不再存在 |
| G6 | spine 的 `history/` 悬空指针：补下发还是删引用 | 倾向补 `history/`（SKILL.md 三处指向它），`legacy/` 不下发 |

**判词与落差（2026-12-03，评论 `7372357527`）**：G1 **否决了我这条建议**——不留负向表，改采正向 `PAYLOAD` 白名单为唯一载荷定义，
`install.exclude` 的两包三件迁成 `deny` 差额后文件删除；G4 判「按实际安装载荷算摘要」；G5 判「补登记 ＋ 无 truth 行即拒绝」；
G6 的 `history/decision-index-2026-11-18.md` 纳入 PAYLOAD、`legacy/` 不下发。G2（权限）与 G3（`.qoder` 落点）**明令本轮不得改**，
只做搬运。落地逐条见第 5 节。

## 5. 3b-2 落地记录（薄壳 ＋ 统一引擎）

### 5.1 语义搬去了哪里

| 原来住在 install.sh | 现在住在哪里 | 由谁执行 |
|---|---|---|
| `PAYLOAD=`／逐文件 `cp` 硬列 | `packages.json` 的 `payload`（正向白名单）＋ `deny` | `package_spec.resolve_payload` 展开，`skillctl` 拷贝 |
| `install.exclude` 文件（2 包 3 件） | 同包的 `deny` 数组；两个文件已 `git rm` | 同上（`deny` 只作差额，不构成第二套排除语义） |
| `KEEP=(…)` | `packages.json` 的 `keep` ＋ `truth_sources.conf` 的 `personal`／`runtime` | `skillctl.is_retained`（三来源并集，逐件精确／前缀） |
| `MODES=(…)`／`chmod +x \|\| true` | `perm.policy`＝`modes`（逐件四位八进制）或 `exec`（glob） | `skillctl.write_position` 逐件 `os.chmod`，失败即报错（不再 `\|\| true`） |
| `rm -rf "$DST/<项>"` 清旧件 | `prune.mode`＝`items`／`stale`／`none` | `skillctl.write_position`（`stale` 只扫 `payload_tops`，不碰保留件） |
| `for DST_ROOT in …` 建根策略 | `landings[].{id,path,on_absent}` | `skillctl.resolve_landings`（`skip` 的根不存在就打印跳过、不新建） |
| `cmp -s`／`diff -r` 写后核验 | 无（不需要声明） | `verify_position` 按同一份载荷集合分别算 `files` 摘要与 `perms` 摘要，逐项指名「缺失／漂移／权限不一致／多出未登记文件」 |
| frontmatter／`--repo-root` 闭包预检／根标记校验 | 无（`dep_preflight`、`external_closure` 声明保留） | `build_plan` 先验真源与 truth 行 → `check_repo_identity` → `run_dep_preflight`，全部在写盘之前 |

薄壳本体只剩四件事：定位 `skillctl.py`、核引擎在位、核目录名＝包名、`exec … sync --skill …`。表 1 就是这四件事与「残留语义为零」的证明。

### 5.2 G4 摘要口径

`sync` 与 `check` 用同一份规范化相对路径集合（源端＝目标端）分别算三个量：文件数、字节摘要、权限摘要。
载荷内缺失／字节不同／权限不同 → 逐项报告并非零退出；载荷外的额外文件只有落在登记的 personal（精确）／runtime（前缀）／`keep` 里才豁免，其余报 drift。
`install.sh`、`install.exclude`（已废）、`.gpt-novel-deps.json` 一类元数据不算载荷，但它们各自的闸还在：薄壳由表 1 核，闭包件由 `dep_closure` 在写盘前核。

### 5.3 G5 truth 行差额

本轮补 10 行 `truth <name> system/skills/<name>`（`evidence-acceptance`、`general-acceptance-ten-questions`、`gpt-web-handoff`、
`novel-chapter-collab`、`novel-chapter-planner`、`novel-chapter-review`、`novel-chapter-writer`、`novel-dialogue`、
`novel-spine-architect`、`skill-edit-sync`），18 个安装器包逐包在册（表 7）。
校验器与 `skillctl` 一律**没有 truth 行就拒绝**，不再回退「install.sh 自述」或「目录位置自洽」推定；
`person-calibrate` 仍按表 8 单独标 `distribution=none`，没借补齐顺带入册。

### 5.4 已知遗留（不在本轮授权内，须 LEAD 裁定后才动）

- **安装位上那 18 份旧安装器不会被清掉**：`install.sh` 恒不在载荷内、也不是载荷顶层项，`stale` 扫描够不着它。
  仓库里是一套语义了，**席上仍躺着一份可执行的第二套**。删安装位的文件属破坏性动作，本轮未做，等 3b-3 判。
- 表 3 的 `.qoder/skills 未登记`：legacy 落点照旧写、照旧没人校验（G3 明令本轮不动，也不清理 `~/.qoder/skills`）。
- 客户端运行时是否真的按 `packages.json` 的载荷发现技能，属运行证据，另见 [CLIENT_REPORT.md](CLIENT_REPORT.md)；本节一条都没宣称已验。

## 6. 本登记的边界

- 登记的是**安装器行为**，不是席上运行结果。「装上去之后客户端是否发现并加载了技能」属运行证据，另见
  [CLIENT_REPORT.md](CLIENT_REPORT.md)；本表一条都没有宣称那部分已验。
- 事实基线＝分支 `chore/system-converge` 的当前工作区；`--check` 随 CI 跑，改任一 `install.sh` 而不重生成，CI 红。
- 本轮**未**运行批量 `skillctl install`、**未**开 PR、**未**动 `main`（依裁定 C 与作者令「只 push 分支，不开 PR」）。
