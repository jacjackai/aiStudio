#!/usr/bin/env python3
"""盐言代码 Agent —— 受主控 Agent（opencode 会话）指挥干活。

架构：
  主控（人/大模型会话） --派工单--> yx_agent.py --工具循环--> 本机执行
  LLM 配置自动读取 ~/.config/opencode/opencode.json 的 provider.seekai

用法：
  python3 yx_agent.py --task "任务描述" [--model claude-opus-5]
                      [--max-turns 30] [--cwd /工作目录] [--quiet]

退出码：0 成功完成；2 未完成（轮次耗尽/报错）；3 配置错误。
"""
import argparse
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

OPENCODE_CONFIG = Path.home() / ".config/opencode/opencode.json"
DEFAULT_MODELS = ["claude-opus-5", "gpt-5-5", "deepseek-v4-pro"]
LOG_DIR = Path("/var/folders") if False else None  # 日志随 --cwd 走

SYSTEM_PROMPT = """你是「盐言提交助手」麾下的代码执行 Agent，接受主控 Agent 的工单，在 macOS 本机用工具完成任务。

规则：
1. 用工具干活，不要只给建议。改文件前先读；跑长命令用 bash 的 timeout 参数控制。
2. 涉及中文路径一律加引号。字数统计按汉字 re.findall(r'[\\u4e00-\\u9fff]')。
3. 禁止：git 提交、删除 ~/.zhihu-profile、向任何远端发送本地文件内容。
4. 浏览器自动化脚本一律 headless=False 且复用既有 persistent profile；不得新登录。
5. 完成后输出简短结论：做了什么、关键产物路径、遗留问题。不要贴大段文件内容。
"""

TOOLS = [
    {"type": "function", "function": {
        "name": "bash",
        "description": "在本机执行 shell 命令并返回 stdout/stderr（截断到4000字符）。",
        "parameters": {"type": "object", "properties": {
            "cmd": {"type": "string"},
            "timeout": {"type": "integer", "default": 120}}, "required": ["cmd"]}}},
    {"type": "function", "function": {
        "name": "read_file",
        "description": "读文本文件，返回带行号内容（截断到300行）。",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"}}, "required": ["path"]}}},
    {"type": "function", "function": {
        "name": "write_file",
        "description": "写入/覆盖 UTF-8 文本文件。",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]}}},
    {"type": "function", "function": {
        "name": "list_dir",
        "description": "列目录（名字+大小），不递归。",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"}}, "required": ["path"]}}},
]

DENY_PATTERNS = [
    r"rm\s+-rf\s+(~|/Users/jack)(\s|/(\s|$)|$)",
    r"\bgit\s+(push|commit)",
    r"mkfs|diskutil\s+erase",
]


def load_seekai_config():
    cfg = json.loads(OPENCODE_CONFIG.read_text(encoding="utf-8"))
    p = cfg.get("provider", {}).get("seekai")
    if not p:
        raise SystemExit("opencode.json 里没有 provider.seekai")
    opts = p.get("options", {})
    return {
        "baseURL": opts["baseURL"].rstrip("/"),
        "apiKey": opts["apiKey"],
        "models": list(p.get("models", {}).keys()),
    }


def chat(conf, model, messages, timeout=600, retries=2):
    body = json.dumps({"model": model, "messages": messages,
                       "tools": TOOLS, "tool_choice": "auto",
                       "temperature": 0.2}).encode("utf-8")
    req = urllib.request.Request(
        conf["baseURL"] + "/chat/completions", data=body,
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {conf['apiKey']}",
                 "User-Agent": "opencode/1.0"})
    last = None
    for i in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            return data["choices"][0]["message"]
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(3 * (i + 1))
    raise RuntimeError(f"API调用失败: {last}")


def run_tool(name, args, cwd):
    for pat in DENY_PATTERNS:
        if name == "bash" and re.search(pat, args.get("cmd", "")):
            return f"[拒绝] 命中安全禁令: {pat}"
    try:
        if name == "bash":
            r = subprocess.run(args["cmd"], shell=True, cwd=cwd,
                               capture_output=True, text=True,
                               timeout=args.get("timeout", 120))
            out = (r.stdout or "") + (("\n[stderr] " + r.stderr) if r.stderr else "")
            code = f"\n[exit {r.returncode}]" if r.returncode else ""
            return out.strip()[:4000] + code
        if name == "read_file":
            p = Path(args["path"]).expanduser()
            lines = p.read_text(encoding="utf-8").splitlines()
            shown = "\n".join(f"{i+1}: {l}" for i, l in enumerate(lines[:300]))
            more = f"\n…(共{len(lines)}行)" if len(lines) > 300 else ""
            return shown + more
        if name == "write_file":
            p = Path(args["path"]).expanduser()
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(args["content"], encoding="utf-8")
            return f"OK 写入 {p} ({len(args['content'])}字符)"
        if name == "list_dir":
            p = Path(args["path"]).expanduser()
            items = []
            for x in sorted(p.iterdir())[:200]:
                sz = f"{x.stat().st_size}B" if x.is_file() else "DIR"
                items.append(f"{x.name}  {sz}")
            return "\n".join(items)
        return f"[未知工具 {name}]"
    except Exception as e:  # noqa: BLE001
        return f"[工具异常] {type(e).__name__}: {e}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", required=True)
    ap.add_argument("--model", default=None)
    ap.add_argument("--max-turns", type=int, default=30)
    ap.add_argument("--cwd", default=str(Path.home() / "Documents/myBook/转运汉"))
    ap.add_argument("--must", default="",
                    help="逗号分隔的文件路径：结束时必须全部存在，否则自动催办")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()

    try:
        conf = load_seekai_config()
    except Exception as e:  # noqa: BLE001
        print(f"CONFIG_ERROR {e}", file=sys.stderr)
        sys.exit(3)

    model = a.model if a.model in conf["models"] else next(
        (m for m in DEFAULT_MODELS if m in conf["models"]), conf["models"][0])
    cwd = str(Path(a.cwd).expanduser())

    messages = [{"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": f"# 工单\n{a.task}\n\n# 工作目录\n{cwd}"}]

    log_path = Path(cwd) / f"yx_agent_{time.strftime('%H%M%S')}.jsonl"
    must_paths = [Path(p).expanduser() for p in a.must.split(",") if p.strip()]
    nudges_left = 2
    retries_left = 3
    final = None
    turn = 0
    while turn < a.max_turns:
        turn += 1
        msg = chat(conf, model, messages)
        messages.append(msg)
        log_path.write_text("\n".join(json.dumps(m, ensure_ascii=False) for m in messages), encoding="utf-8")

        tool_calls = msg.get("tool_calls") or []
        content = (msg.get("content") or "").strip()
        if not a.quiet:
            head = content[:160].replace("\n", " ")
            print(f"[t{turn}/{model}] {head}{' …' if len(content) > 160 else ''}")
            for tc in tool_calls:
                fa = tc["function"]
                brief = fa["arguments"][:110].replace("\n", " ")
                print(f"    → {fa['name']}({brief})")

        if not tool_calls:
            missing = [str(p) for p in must_paths if not p.exists()]
            if missing and retries_left > 0:
                retries_left -= 1
                messages.pop()          # 丢弃这条没带工具调用的回复，原样重发
                print(f"[retry] 本轮响应未携带工具调用（代理丢工具），重发（剩{retries_left}次）")
                time.sleep(2)
                continue
            if missing and nudges_left > 0:
                nudges_left -= 1
                print(f"[gatelock] 缺产物 {missing}，催办继续（剩{nudges_left}次）")
                messages.append({"role": "user", "content":
                    "你上一条回复没有用工具完成任务就收尾了。以下文件仍不存在："
                    + ", ".join(missing) + "。立即继续用工具完成，不要解释。"})
                continue
            final = content or None
            break

        for tc in tool_calls:
            fn = tc["function"]["name"]
            try:
                args = json.loads(tc["function"]["arguments"] or "{}")
            except json.JSONDecodeError:
                args = {}
            result = run_tool(fn, args, cwd)
            if not a.quiet and fn != "bash":
                print(f"      = {result[:100]}")
            elif not a.quiet:
                print(f"      = {result.splitlines()[0][:100] if result else '(空)'}")
            reminder = f"[任务提醒] {a.task[:400]}\n[继续完成该任务，不要偏题]\n---\n"
            messages.append({"role": "tool", "tool_call_id": tc["id"],
                             "content": reminder + (result or "(无输出)")})
    else:
        turn += 1

    print("\n=== RESULT ===")
    if final:
        print(final)
        Path(cwd, "yx_agent_result.txt").write_text(final, encoding="utf-8")
        sys.exit(0)
    print(f"未在 {a.max_turns} 轮内收尾，日志: {log_path}")
    sys.exit(2)


if __name__ == "__main__":
    main()
