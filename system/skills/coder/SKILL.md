---
name: coder
description: 可指挥的通用 AI 劳动力——stdlib 直连 seekai 大模型（配置自动读 opencode.json），带 bash/读写文件/列目录工具循环，能真正在本机执行任务。主控拆工单派活并验收，模型负责执行。触发：/coder 或需要把机械批量工作外包给大模型执行时。
trigger: /coder
---

# coder：可指挥的大模型执行器

`agent/coder.py` 把 seekai 平台的大模型变成一个能动手的代码 Agent：
模型只负责"想"（决定下一步调哪个工具），本机脚本负责"做"（真跑命令、真写文件）。

与任何具体项目无耦合，任何批量、机械、可验收的活都可以派给它。

## 用法

```bash
python3 ~/.agents/skills/coder/agent/coder.py \
  --model gpt-5-5 \
  --max-turns 12 \
  --cwd /工作目录 \
  --must "/path/必须存在的产物1,/path/产物2" \
  --task "工单内容"
```

| 参数 | 说明 |
|---|---|
| `--model` | 默认 gpt-5-5；可选 claude-opus-5 / gemini-3-pro 等 opencode.json provider.seekai 里列的 |
| `--must` | 完成门禁：这些文件不存在就自动催办/重发，防模型光说不练 |
| `--cwd` | 工作目录，也是日志落点 |
| `--max-turns` | 工具循环轮次上限 |

退出码：0 完成；2 轮次耗尽未收尾；3 配置错误。

## 决策不上升（跨模型协作通则；Jack 2026-12-06 定）

协作中的执行层决定**不交用户**：主导方先写下自己的独立意见，只把任务与事实发给对方、请它先独立判断，再对比、定案、直接执行，只向用户报结果。花钱、人选、授权、对外承诺，以及项目机制里明文规定的人审闸门，仍归用户（不催）。完整做法见 `dev-collab` 与 `github-relay-collab` 技能的「决策不上升」一节。

## 指挥经验（实测教训）

1. **工单要小**：单文件、单目标、≤3 步。长工单会被 API 代理截断，模型就开始跑偏
2. **必带 `--must`**：代理间歇性丢工具定义或丢早期上下文；harness 内置自动重发×3＋催办×2 兜底
3. **模型选择**：gpt-5-5 工具遵循最稳（默认）；claude-opus-5 执行力好但收尾易幻觉；deepseek-v4-pro 网关常 502
4. **验收永远主控自己做**：py_compile / 运行冒烟 / 抽查内容。模型会自信交付错误实现（编造库签名、路径写成 `/root/...`）
5. 工单里路径给全 `/Users/jack/...` 或 `~/...`，别让模型猜

## 架构

- stdlib only（urllib 直连 OpenAI-compatible `/chat/completions`），无 venv 无第三方依赖
- 密钥不硬编码：启动时读 `~/.config/opencode/opencode.json` 的 `provider.seekai`
- 每次会话落 JSONL 日志到 cwd，可审计模型每轮做了什么
- 安全黑名单拦截 `rm -rf ~`、`git push` 等

## 典型分工

- **主控（你/会话 Agent）**：拆任务 → 写工单 → 跑命令 → 验收产物 → 决定返工
- **Agent（seekai 模型）**：按工单机械执行——写文件、跑编译、批量转换、生成文档初稿
