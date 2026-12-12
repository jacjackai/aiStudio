---
name: chatgpt-github-connect
description: 把指定 GitHub 仓库授权给 ChatGPT 的 GitHub 连接器（OpenAI「ChatGPT Codex Connector」），做只读可访问性验证与评论写权限探测。触发：给 ChatGPT/GPT 开某仓库权限、把 N2/私有仓库接入 ChatGPT 协同开发、修改 ChatGPT 连接器的仓库访问列表、ChatGPT 读不到 GitHub 仓库、验证 ChatGPT 的 GitHub 权限、验证 ChatGPT 能否在 issue 下回判词。含 bsk 浏览器操作、GitHub sudo 人工协助、安装页仓库选择、ChatGPT 侧只读验证、写探测脚本与撤销路径。
---

# ChatGPT GitHub 连接器授权（给 GPT 开仓库）

## 适用范围与判据

- 前置：Chrome 已登录 chatgpt.com 与 github.com；bsk CLI + 扩展可用；gh CLI 已登录且对目标仓库有访问权。
- 本技能只改「GitHub App 安装的仓库访问列表」，再在 ChatGPT 侧做只读验证与（可选的）评论写探测；不代填密码/OTP，不提取 cookie。
- 最后实测：2026-10-26，ChatGPT 免费版 + GitHub App「ChatGPT Codex Connector」，目标 `jacjackai/N2`。
- 权限口径：应用权限由 GitHub App 固定（checks/metadata 只读；actions/code/issues/PRs/workflows 读写），安装页只能选仓库；「完整给权限」= 把目标仓库加入该安装，不需要也不能在安装页加权限。
- 红线：默认保持「Only select repositories」，只增不减；除非用户明确要求，绝不切「All repositories」。

## 决策不上升（跨模型协作通则；Jack 2026-12-06 定）

协作中的执行层决定**不交用户**：主导方先写下自己的独立意见，只把任务与事实发给对方、请它先独立判断，再对比、定案、直接执行，只向用户报结果。花钱、人选、授权、对外承诺，以及项目机制里明文规定的人审闸门，仍归用户（不催）。完整做法见 `dev-collab` 与 `github-relay-collab` 技能的「决策不上升」一节。

## 0. 预检

```sh
scripts/preflight.sh <owner>/<repo>
```

脚本输出 `repo_id`、`private`、`default_branch`、`head_sha`，并检查 bsk/gh 可用性。`repo_id` 用于后面的仓库选择器，`head_sha` 是最终验证的基线。

浏览器侧：

```sh
bsk browsers
bsk session start --json
```

记下返回的 4 位短码；后续所有命令都用它。会话暴毙是常态，重建新会话即可，不要复用旧短码。

## 1. 进入 GitHub 安装页

1. 打开 `https://chatgpt.com/apps`。
2. 「已安装」→ `GitHub` → `管理`。
3. 「使用的应用」→ 点 `GitHub 访问仓库、议题和 Pull Request…` 这一项。
4. 「代码仓库访问权限」→ `在 GitHub 上配置`。链接会打开
   `https://github.com/settings/installations/<installation_id>`，记下 installation id。

## 2. sudo 验证（必须本人）

GitHub 改安装设置会要求 sudo。若页面出现 `Confirm access` / `sudo mode`：

```sh
bsk request-help --session <短码> --prompt "GitHub 要求 sudo 验证：请按页面提示在 GitHub Mobile / 验证器中确认（网页显示的两位数），完成后回到此窗口继续。"
```

- 不要求用户提供密码/OTP，不代填，不读取凭证。
- 返回 `cancelled` / `timed_out` 就停手报告；返回 `continued` 后重新 `bsk observe`，
  确认标题已是 `Installed GitHub App — ChatGPT Codex Connector`。

## 3. 把目标仓库加入访问列表

1. 确认 radio 仍为 `Only select repositories`；记录现有已选仓库，收尾时核对没有被替换。
2. 点文本为 `Select repositories` 的按钮展开选择器。
3. 在 `input[placeholder="Search for a repository"]` 填入仓库名过滤。
4. 用精确选择器点击结果，**不要**点整块 menuitem 的中心、**不要**按 Enter：

   ```sh
   bsk click --selector 'button.select-menu-item[value="<repo_id>"]' --session <短码>
   ```

   - ref 点击可能落在菜单容器而非按钮，敲 Enter 会提交外层表单（等于直接 Save）。
   - DOM 里出现 `Remove <repo>` 可能只是 `<template>` 惰性模板；以可见的
     `Selected N repositories` 列表为准。
5. 确认 `Selected N repositories` 数量增加且包含目标仓库，再点 `Save`。
6. 等待 alert `Okay, … was updated`，刷新页面复核目标仓库仍在已选列表。

## 4. ChatGPT 侧只读权限验证

本技能在此处只验证 GitHub Connector 的仓库可访问性和读取权限。
不负责 ChatGPT 网页 composer 的定位、文本注入、消息发送或浏览器自动化。

1. 在 ChatGPT 中新开会话。
2. 在消息中启用 GitHub Connector，确认消息携带 GitHub 连接器标记（GitHub chip）。
3. 提交只读验证请求，例如：

   ```text
   只读检查：确认你能访问 GitHub 仓库 <owner>/<repo>，
   并告诉我默认分支、最近一次提交和仓库是否私有。
   不要修改任何文件、不要创建 issue 或 PR、不要发表评论。
   ```

检查回复是否同时满足：

明确识别目标仓库 <owner>/<repo>；

默认分支与 scripts/preflight.sh 输出的 default_branch 一致；

仓库 private 状态与 preflight.sh 输出一致；

最近一次提交 SHA 与 preflight.sh 的 head_sha 一致；

明确说明本次未执行任何写操作。

任一项不符，结果记为 FAIL；不得把“能打开仓库页面”或“能读到部分文件”视为完整权限验证通过。

退役说明：

document.execCommand('insertText') 注入配方已退役，不得再用于 ChatGPT 消息投递。

bsk evaluate 配合 execCommand 的旧注入示例不得作为本技能的备用方案。

旧版通过 .ProseMirror、offsetParent 定位并注入消息的步骤，属于历史浏览器自动化实现，不属于 GitHub Connector 授权或权限验证职责。

需要浏览器 composer 注入、回读和发送时，遵循 chatgpt-web-composer-inject，并使用其指定的现行投递实现。

本节只确认 Connector 的仓库读取能力，不证明评论写权限。


这会把职责边界收窄为：GitHub 安装页授权仓库 → ChatGPT Connector 只读验证。原来的评论写探测保留在 §4.5，不与只读验证混为一谈。
## 4.5 评论写权限探测（协作闭环前置）

只读验证通过后，若该会话要担任规划/验收席（判词必须写在 issue 评论里），再跑一次写探测：

```sh
scripts/probe_write.sh create <owner>/<repo>
# 记下输出的 probe_id / issue 号；新开 ChatGPT 会话，消息附 GitHub chip，发送脚本给出的原话
scripts/probe_write.sh verify <owner>/<repo> <issue#> <probe_id>
scripts/probe_write.sh close  <owner>/<repo> <issue#> --pass   # 失败用 --fail
```

判据：`verify` rc=0（评论正文含 `WRITE_PROBE_ACK <probe_id>`）。

- PASS 只证明「某连接器会话能写评论」；评论 author 不能当席位身份认证（G9 共享身份）。
- FAIL 不等于仓库授权失败：先查连接器仓库列表、消息是否带 GitHub chip、组织策略是否禁评论。
- 探测 issue 留档关闭、不删除；`probe_id` 是审计锚点。

## 5. 收尾与撤销

- `bsk session stop <短码>`；返回的标签页保留在用户窗口。
- 留痕：installation id、已授权仓库列表、验证会话 URL（写入项目 memory/台账）。
- 撤销：GitHub → Settings → Applications → ChatGPT Codex Connector →
  Repository access 移除目标仓库；或 Uninstall。ChatGPT 侧：插件 → GitHub → 管理 → 卸载。

## 坑位速查

| 症状 | 处理 |
| --- | --- |
| `session not registered` | `bsk session start --json` 新开，用新短码 |
| `gh api /user/installations/…` 403 或缺 read:user | 不用该接口；从安装页 URL 取 installation id，走页面操作 |
| 点仓库项没反应 | 用 `--selector 'button.select-menu-item[value="<repo_id>"]'` |
| DOM 有 Remove 但未选中 | 那是 `<template>`；以可见 `Selected N repositories` 为准 |
| Save 后数量没变 | 重新展开 → 搜索 → 精确选择器点击 → 确认数量增加 → Save |
| `bsk fill` 报 target changed | **已退役处置**：evaluate＋execCommand 注入路线自 bsk 0.4.2 起已退役，不得再用；现行投递＝novel-chapter-collab/scripts/nudge.sh（快照引用＋原生 fill/paste fallback），详见 chatgpt-web-composer-inject |
| 页面要求 sudo/2FA | `request-help` 交本人，不代填不提取凭证 |

## 验收线

1. GitHub 安装页可见 `Selected N repositories` 含目标仓库，且已保存（alert updated）。
2. ChatGPT 只读检查 PASS，commit SHA 与 preflight `head_sha` 一致。
3. 若用于判词闭环：写探测 `verify` rc=0（评论含唯一 `WRITE_PROBE_ACK`）。

前两条是授权完成的验收线；第三条是协作席可用的验收线。

## Resources

- `scripts/preflight.sh` — 预检与基线（repo id / private / 默认分支 / head SHA）。
- `scripts/probe_write.sh` — 评论写权限探测（create / verify / close）。
- 同族技能 `chatgpt-web-composer-inject` — ChatGPT composer 双表单、草稿与注入细节。
