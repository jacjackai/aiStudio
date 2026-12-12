# 迁移记录：四个在用技能从安装位收进仓库（2026-11-29）

机器可读清单：`used-skills-2026-11-29.manifest.json`（本文所有数字都取自它）。预审口径：LEAD（ChatGPT）issue #51 评论 7242316413；授权：作者 2026-11-28「只要仓库有用就都进来」。

## 判据与范围

判据＝仓库的操作文本（AGENTS.md、COLLAB.md、skills 下的 SKILL.md 与脚本、seat-operations-manual.md）把技能当工具或依赖引用。按此判据被引用且无 git 真源的候选共 5 个，其中 web-recruit 经校验器核验改判为有真源，最终入库 4 个。

入库条件（三条同时满足）：①仓库的操作文本（AGENTS.md、COLLAB.md、skills 下的 SKILL.md 与脚本、seat-operations-manual.md）把技能当工具或依赖引用；②它没有任何 git 真源；③凭据扫描零命中。入库内容＝安装位现状逐字节，不改一个字节。

## 一处更正

最初候选是五个（多一个 web-recruit）。校验器顺着它安装位上旧 install.sh 的自述，解析出真源在 `~/myProject/humanResource/Web/code`（git 仓库 `humanResource/Web`，42 个文件受跟踪，最后提交 2026-11-06，工作区干净）；安装位只是它发布的旧快照。它和 dsh-control 同类——真源在别的仓库，不往 gpt-novel 再搬一份。此前按目录名搜索漏掉了它：真源目录名不叫 web-recruit。这条教训已写进 skills/skill-edit-sync/SKILL.md 第 0 步第 7 条。

## 入库的四个技能

### coder

- 来源安装位：`~/.agents/skills/coder/`；采集时间：2026-11-29T00:37:46+08:00
- 文件数 2，共 12,345 字节；软链 0 个；与来源逐字节不一致 0 个文件，mode 不一致 0 个

| 相对路径 | 字节数 | SHA-256 | mode |
|---|---:|---|---|
| `SKILL.md` | 2,555 | `73d01fa1007d1e69aae0cdf5d35d8e60a224d5ba818ac47f5d123e05af36194c` | 0644 |
| `agent/coder.py` | 9,790 | `147ec794b5cd8eb783d0adf7832343965b3a3b2a35fc8554fcdd596a766a34cf` | 0644 |

不取的条目（1 项，逐项）：

| 相对路径 | 字节数 | 原因 |
|---|---:|---|
| `agent/__pycache__/yx_agent.cpython-313.pyc` | 14,454 | Python 运行期缓存 |

权限：来源里没有带执行位的文件；全部 0644。安装器按 `install.sh` 里的权限表 `MODES` 逐文件 `chmod` 并核对完整权限（见下「权限保真」）。

外部前置（仓库外依赖，未随技能入库）：

- 入口：`python3 ~/.agents/skills/coder/agent/coder.py --task … --model … --cwd … --must …`（只用 Python 标准库）
- 模型密钥运行时读 `~/.config/opencode/opencode.json` 的 `provider.seekai`（本机配置，不入库；缺了直接退出，不硬编码）
- 默认工作目录 `~/Documents/myBook/转运汉`（脚本里的个人默认值，调用时可用 --cwd 覆盖）

仓库用到它的证据（`git grep -n -w -F <技能名> -- AGENTS.md COLLAB.md skills seat-operations-manual.md` 的原句；dev-collab 的 description 一行不列）：

```
skills/dev-collab/SKILL.md:89:| **Executor 执行席（可多名异构）** | 读计划 → 范围内施工 → **本机真实验证** → QODER_REPORT | 本机 Qoder（self）、coder、opencode、DSH、Codebuddy、Trae… | GitHub 评论收件箱（通用）/ dshctl / hook |
skills/dev-collab/SKILL.md:216:- **施工席派工**：`self` → 本 Qoder 直接干；`coder` → coder 技能拆工单派活+主控验收；
skills/dev-collab/references/examples/collab_5seat.json:66:      "vendor": "coder",
skills/dev-collab/references/examples/collab_5seat.json:69:      "wakeup": {"type": "hook_command", "params": {"argv": ["coder", "dispatch", "--task", "{task_id}"]}},
skills/dev-collab/references/protocol_template.md:5:> 任何能改代码跑测试的执行者（本机 Qoder/coder/opencode/DSH 会话/WorkBuddy）。
skills/dev-collab/scripts/collab_init.py:55:BUILDER_KINDS = ["self", "coder", "opencode", "dsh_session", "workbuddy"]
skills/dev-collab/scripts/collab_init.py:196:        br = br or ask("施工席 runner（coder/opencode/dsh_session/workbuddy 时填）")
skills/dev-collab/scripts/collab_schema.py:131:            "self", "coder", "opencode", "dsh_session", "workbuddy"):
```

### opencode-worker

- 来源安装位：`~/.agents/skills/opencode-worker/`；采集时间：2026-11-29T00:37:46+08:00
- 文件数 1，共 6,792 字节；软链 0 个；与来源逐字节不一致 0 个文件，mode 不一致 0 个
- 注：~/myProject/humanResource/API/scripts/opencode_worker/SKILL.md 是 287 字节的旧存根（2026-09-16），不在任何 git 仓库里，内容与安装位不同；不是真源。

| 相对路径 | 字节数 | SHA-256 | mode |
|---|---:|---|---|
| `SKILL.md` | 6,792 | `8c634409735c7dcdc7714418b76854cf22a0ecc7096d75d1e54f63b0becc8520` | 0600 |

不取的条目（0 项，逐项）：

| 相对路径 | 字节数 | 原因 |
|---|---:|---|

权限：来源里没有带执行位的文件；除 `SKILL.md` 0600 外都是 0644。安装器按 `install.sh` 里的权限表 `MODES` 逐文件 `chmod` 并核对完整权限（见下「权限保真」）。

外部前置（仓库外依赖，未随技能入库）：

- `opencode` CLI 及其状态库 `~/.local/share/opencode/opencode.db`
- `~/.dsh/tools/dsh_task.py`（DSH 侧任务工具）

仓库用到它的证据（`git grep -n -w -F <技能名> -- AGENTS.md COLLAB.md skills seat-operations-manual.md` 的原句；dev-collab 的 description 一行不列）：

```
skills/dev-collab/SKILL.md:217:  `opencode` → opencode-worker；`dsh_session` → dshctl 调度；`workbuddy` → llmRouter/hr。
```

### web-committee

- 来源安装位：`~/.agents/skills/web-committee/`；采集时间：2026-11-29T00:37:46+08:00
- 文件数 7，共 139,082 字节；软链 1 个；与来源逐字节不一致 0 个文件，mode 不一致 0 个
- 注：第一次卫生检查只扫了普通文件，漏掉这个目录项符号链接；复制后按 find -type l 复查时发现并移除。

| 相对路径 | 字节数 | SHA-256 | mode |
|---|---:|---|---|
| `SKILL.md` | 23,259 | `6d4334ee2bcd1ef6407f7d87cb01f11d2dce24b4b32753e46103727c9df5d698` | 0644 |
| `scripts/cdp_compat.py` | 14,657 | `3822054d4fec5b897cad3fbb312ecab2dbfb17022e77271187b91fba81563cd2` | 0644 |
| `scripts/web_committee.py` | 95,847 | `52fc68cfa5ffd4e58f6a26a5ca1c9fe024d6515a7e29ca815f7cd8e534518f19` | 0644 |
| `scripts/web_committee_criteria/A.md` | 904 | `c08e70fdef725cb26f585d5997e370c16652d7fe9674fb5b068e5cf37373a53a` | 0644 |
| `scripts/web_committee_criteria/E.md` | 1,486 | `7f4e95895b9b8e2bd15c27f5eb5f96fd9a9c1071375bd779808762f0b89a682b` | 0644 |
| `scripts/web_committee_criteria/SEED.md` | 1,057 | `5593e62cd13cc7946940e02509b94f96d9518ad718aed986280f4db5dcba5c97` | 0644 |
| `scripts/web_committee_criteria/roles.json` | 1,872 | `2c5afb482cbb0d07eee053dfdb9a4db8d5708b33cc722bc791ed23d4e4244847` | 0644 |

软链（不随技能入库）：

- `chrome_profile` → `/Users/jack/.chrome-profiles/web-committee`：不随技能入库（指向本机 Chrome 配置目录）；安装位上原样保留，安装器不触碰

不取的条目（18 项，逐项）：

| 相对路径 | 字节数 | 原因 |
|---|---:|---|
| `runs/web_seeds/chatgpt_DESIGN_pitboss_plan_fail.png` | 15,773 | 技能运行产物（2026-09-12/13 的评审输出） |
| `runs/web_seeds/deepseek_BIZ_腾讯企点策划方案_简报.json` | 5,287 | 技能运行产物（2026-09-12/13 的评审输出） |
| `runs/web_seeds/deepseek_BIZ_腾讯企点策划方案_简报.raw.txt` | 5,050 | 技能运行产物（2026-09-12/13 的评审输出） |
| `runs/web_seeds/deepseek_BIZ_腾讯企点策划方案_简报_fail.png` | 386,055 | 技能运行产物（2026-09-12/13 的评审输出） |
| `runs/web_seeds/deepseek_DESIGN_pitboss_plan_fail.png` | 399,944 | 技能运行产物（2026-09-12/13 的评审输出） |
| `runs/web_seeds/glm_BIZ_腾讯企点策划方案_简报.json` | 286 | 技能运行产物（2026-09-12/13 的评审输出） |
| `runs/web_seeds/glm_BIZ_腾讯企点策划方案_简报.raw.txt` | 4,622 | 技能运行产物（2026-09-12/13 的评审输出） |
| `runs/web_seeds/glm_DESIGN_pitboss_plan.json` | 286 | 技能运行产物（2026-09-12/13 的评审输出） |
| `runs/web_seeds/glm_DESIGN_pitboss_plan.raw.txt` | 4,463 | 技能运行产物（2026-09-12/13 的评审输出） |
| `runs/web_seeds/grok_DESIGN_pitboss_plan.json` | 288 | 技能运行产物（2026-09-12/13 的评审输出） |
| `runs/web_seeds/grok_DESIGN_pitboss_plan.raw.txt` | 2,864 | 技能运行产物（2026-09-12/13 的评审输出） |
| `runs/web_seeds/web_seed_ledger.jsonl` | 3,410 | 技能运行产物（2026-09-12/13 的评审输出） |
| `scripts/__pycache__/cdp_compat.cpython-313.pyc` | 23,075 | Python 运行期缓存 |
| `scripts/__pycache__/web_committee.cpython-313.pyc` | 114,197 | Python 运行期缓存 |
| `scripts/cdp_compat.py.bak_pre_sync` | 14,567 | 编辑备份文件 |
| `scripts/web_committee.py.bak-grokpaywall-20260912-071230` | 80,092 | 编辑备份文件 |
| `scripts/web_committee.py.bak_prose_20261001` | 95,291 | 编辑备份文件 |
| `chrome_profile` | — | 符号链接，指向本机 Chrome 配置目录，不随技能入库 |

权限：来源里没有带执行位的文件；全部 0644。安装器按 `install.sh` 里的权限表 `MODES` 逐文件 `chmod` 并核对完整权限（见下「权限保真」）。

外部前置（仓库外依赖，未随技能入库）：

- 调试版 Chrome（CDP 端口 9223）：由 `~/myProject/aiCompany/tools/chrome_instance.sh start web-committee` 拉起（SKILL.md 前置 1）
- `~/.chrome-profiles/web-committee/`：Chrome 配置目录，额度台账 `quota_ledger.json`、运行锁 `.run.lock`、`quota_cooldown.json` 都在这里（不入库）
- `~/.agents/skills/web-committee/chrome_profile`：安装位上指向上面的配置目录的符号链接（2026-09-09 建；不入库，已登记为 personal）
- Python 包 playwright（scripts/web_committee.py 驱动页面）；`scripts/cdp_compat.py` 是 CDP 兼容层
- 下游 selfloop 消费者依赖默认输出路径 `<技能>/runs/`（脚本内「N2 部署位」注释）

仓库用到它的证据（`git grep -n -w -F <技能名> -- AGENTS.md COLLAB.md skills seat-operations-manual.md` 的原句；dev-collab 的 description 一行不列）：

```
skills/dev-collab/SKILL.md:25:| `web-committee` | 多席并行出判词 | 不做长程施工 |
```

### web-llm-probe

- 来源安装位：`~/.agents/skills/web-llm-probe/`；采集时间：2026-11-29T00:37:46+08:00
- 文件数 2，共 45,857 字节；软链 0 个；与来源逐字节不一致 0 个文件，mode 不一致 0 个

| 相对路径 | 字节数 | SHA-256 | mode |
|---|---:|---|---|
| `CHANGELOG.md` | 3,466 | `c3e797331bb1d313ed07b7e8f6a603e1667b23ebdd4bbfa3b01f782a3d1d6829` | 0644 |
| `SKILL.md` | 42,391 | `7720fd234a82c45f4c29146e01ae3847b2cbdec83a1ae911027d6a9b3fd72840` | 0600 |

不取的条目（0 项，逐项）：

| 相对路径 | 字节数 | 原因 |
|---|---:|---|

权限：来源里没有带执行位的文件；除 `SKILL.md` 0600 外都是 0644。安装器按 `install.sh` 里的权限表 `MODES` 逐文件 `chmod` 并核对完整权限（见下「权限保真」）。

外部前置（仓库外依赖，未随技能入库）：

- 纯文档技能（SKILL.md＋CHANGELOG.md），本身无脚本
- 流程里用到 bsk、dshctl（dsh-control，真源在 ~/myProject/dshDev）、web-recruit（真源在 ~/myProject/humanResource/Web/code）、web-committee
- 文中引用的历史记录在 `~/myProject/novelStudio/runs/` 下（取证链接，不是运行依赖）

仓库用到它的证据（`git grep -n -w -F <技能名> -- AGENTS.md COLLAB.md skills seat-operations-manual.md` 的原句；dev-collab 的 description 一行不列）：

```
seat-operations-manual.md:28:- ⚠️失效：web-llm-probe §3.7 选择器（`textarea#pending-*-input`/`div#prompt-textarea`）——fill 对 ProseMirror 全长度段报 fill_focus_lost；逐键 press 对中文不可用。真源注记见 web-llm-probe SKILL §3.7bis。
skills/dev-collab/SKILL.md:26:| `web-llm-probe` | 一方逐题追问讨论收敛 | 不施工不建仓 |
```

## 凭据扫描

- 范围：仓库里 `skills/<上述四个技能>/` 下的全部文件（即入库内容）。
- 规则（10 条正则）：私钥块；`sk-` 前缀密钥；GitHub 令牌（ghp/gho/ghu/ghs/ghr_）；GitHub 细粒度令牌；AWS `AKIA`；Google 刷新令牌；JWT；Slack 令牌；赋值形态的密钥变量（api_key/secret/access_token/auth_token/client_secret/password/cookie 后接 12 位以上的值）；Bearer 头。
- 结果：零命中。**零命中不等于证明不存在所有形式的秘密**——规则没覆盖的形态（自定义编码、拆分拼接、未命名的字段）查不出来；LEAD 复审时仍应独立过目。
- 另：web-committee 的 SKILL.md 与脚本里有指向本机 Chrome 配置目录的路径（`~/.chrome-profiles/web-committee/…`）。那是路径不是凭据；配置目录本身没有入库，指向它的符号链接也没有入库。
## 仓库用到、但不搬的（真源在别的 git 仓库）

| 技能 | 真源 | 与仓库的关系 |
|---|---|---|
| web-recruit | 核验发现它有 git 真源：~/myProject/humanResource/Web/code（仓库 ~/myProject/humanResource/Web，42 个文件受跟踪，最后提交 2026-11-06，工作区干净，无远端） | dev-collab 的外部前置（transport_manual 委托 web_worker.py --seat 与席位配置） |
| cli-seat-bus | 真源在 ~/myProject/collab 仓库（AGENTS.md 与 COLLAB.md 写明），仓库在用但不搬 | 仅措辞示例 |
| dsh-control | 真源在 ~/myProject/dshDev 仓库（其 SKILL.md 自述主干仓库），dev-collab 的 wake_seats.py 运行时从安装位加载 dshctl.py，属外部前置 | 仅措辞示例 |
| pit-boss | 真源在 ~/myProject/dshDev 仓库；仓库只在注释里当措辞示例提到它 | 仅措辞示例 |
| keynote-automation | 真源在 aiKeyNote 仓库；仓库只在 skill-edit-sync 里当措辞示例提到它 | 仅措辞示例 |

## 仓库没用到的（不搬）

- ai-panel-debate：仓库操作文本里零引用；作者 2026-11-27 曾把它列在「暂不给 GPT」里，2026-11-28 改口「只要仓库有用就都进来」——按判据它不算仓库在用。
- novel-seat-pipeline：仓库只在 check_skill_copies.sh 的注释里当措辞示例提到它；章节生产现行走 novel-chapter-writer / review / planner / spine-architect。
- novel-work-architect / novel-volume-architect：skills/novel-chapter-review/SKILL.md 明写「不另设缺失的」这两个技能，规划统一走 novel-spine-architect。
- anti-ai-style / revise-loop / audit-05 / audit-06 / novel-audit：只在 system/ 下的对话技能草稿里作为取材来源被引用，不是操作依赖。
- wechat-chat / keynote-automation / pit-boss：仓库只把它们当 install.sh 措辞的例子提到。
- find-skills：skill-edit-sync 里一句「找/装别人写的技能 → find-skills」的指路，不是依赖。
- 其余约 100 个：仓库操作文本里没有引用。

## 随本次入库改动的机制

- `skills/skill-edit-sync/scripts/truth_sources.conf`：新增 4 行 `truth`、1 行 `personal`（web-committee 的 chrome_profile）、新行型 `runtime`（web-committee 的 runs/）；文件头「增补规则」改为「登记须有 LEAD/作者裁定的出处并写在条目旁」。
- `skills/skill-edit-sync/scripts/check_skill_copies.sh`：支持 `runtime` 行（运行产物目录单列、不计漂移；目录同时出现在真源里、或行格式不合法 → rc=2）。
- 四个技能各一份仓库同款 `install.sh`：只写 `.agents` 与 `.qoder`；复制后按权限表 `MODES` 逐文件 `chmod`，比对时权限必须与表完全一致；保留项按整相对路径逐文件 cmp；技能根下不在 PAYLOAD 里的条目不写、不删、不比对。
- 测试：`test_installers.py`（每技能 12 条，web-committee 另加 1 条保留项与运行产物不动；另有 1 条把四个技能的权限表与本文清单钉在一起）、`test_check_skill_copies.py`（runtime 行 7 条）。

## 权限保真（LEAD 复审 PR #75 指出的唯一阻塞）

git 只保存可执行位，不保存 0600 与 0644 的区别：`web-llm-probe/SKILL.md` 与 `opencode-worker/SKILL.md` 在安装位上是 0600，入库后是 `100644`，干净 checkout 出来就是 0644——只靠 `cp -p` 会把这两份文件装成 0644，等于悄悄扩大可读范围。第一版迁移记录里「都是 0644」的说法是错的：当时只查了执行位。

修法：每个 `install.sh` 带一张权限表 `MODES=(四位八进制:相对路径 …)`，逐个登记全部载荷文件（本清单里记录的 mode 就是它的出处，有测试钉住两者一致）。安装器预检「表恰好覆盖全部载荷文件、条目格式合法」，不过就在动安装位之前拒绝；复制后按表 `chmod`，设置失败明确报错；比对时权限必须与表完全一致，不只比可执行位。

验证（`test_installers.py`）：模拟干净 checkout（真源一律摊成 0644）后安装，0600 按表还原；假 `chmod` 把权限设成别的值，安装器报 FAIL 不报 ok；权限表少一个文件、多一个条目、格式坏，一律在动安装位之前拒绝；权限表与本文清单逐文件一致。对权限机制做 6 处变异（不 chmod、不比对、不预检），各自被对应用例杀掉。


## 部署前后应当看到什么

入库内容就是安装位现状，所以部署 `.agents` 这一处时安装器不该改动任何字节（只是多出一份 install.sh 之外的比对）。例外两处：`~/.qoder/skills/web-llm-probe/SKILL.md` 是 1KB 的旧文件（2026-11-08），部署后更新为 42KB 的现行版；`web-committee` 安装位上的旧 `install.sh` 本来就没有，不变。
