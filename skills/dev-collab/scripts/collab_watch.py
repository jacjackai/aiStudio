#!/usr/bin/env python3
"""collab_watch — wait for new plan/verdict from GitHub.

Two modes (both required by design):
  --wait     blocking poll: return as soon as new content arrives or timeout.
             For on-duty loops (agent calls it between rounds; zero token burn).
  --daemon   long-running poll loop (for nohup/launchd). On new content:
             macOS notification (--notify) + optional --on-new CMD hook,
             then keeps watching.

Exit codes mirror collab_check: 0 timeout/quiet, 10 new plan, 11 new verdict,
2 channel error (channel errors abort --wait immediately; daemon logs and retries).
"""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def notify(title, msg):
    script = f'display notification "{msg}" with title "{title}" sound name "Glass"'
    try:
        subprocess.run(["osascript", "-e", script], capture_output=True, timeout=10, check=False)
    except Exception:
        pass


def run_check(config):
    proc = subprocess.run(
        [sys.executable, str(HERE / "collab_check.py"), "--config", str(config)],
        capture_output=True, text=True, check=False, timeout=120)
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=None)
    ap.add_argument("--wait", action="store_true", help="block until new plan/verdict or timeout")
    ap.add_argument("--timeout", type=int, default=None, help="wait timeout seconds (default from config)")
    ap.add_argument("--daemon", action="store_true", help="long-running watch loop")
    ap.add_argument("--interval", type=int, default=None, help="poll interval override (seconds)")
    ap.add_argument("--notify", action="store_true", help="macOS notification on new content")
    ap.add_argument("--on-new", default=None, help="shell command hook executed on new content")
    args = ap.parse_args()

    if not args.wait and not args.daemon:
        print("collab_watch: 用法 —— --wait（当班阻塞等）或 --daemon（离班守护），二选一")
        return 2

    cfg_path = Path(args.config) if args.config else _find_config()
    if not cfg_path or not cfg_path.exists():
        print("collab_watch: FAIL —— 找不到 .collab/config.json，先跑 collab_init.py")
        return 2
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    interval = args.interval or cfg.get("poll_interval_sec", 120)
    timeout = args.timeout or cfg.get("wait_timeout_sec", 1800)

    if args.wait:
        deadline = time.time() + timeout
        while time.time() < deadline:
            rc, out = run_check(cfg_path)
            if rc in (10, 11):
                print(out.strip())
                return rc
            if rc == 2:
                print(out.strip())
                print("collab_watch: 通道故障，--wait 立即退出（不盲目重试）")
                return 2
            time.sleep(min(interval, max(5, int(deadline - time.time()))))
        print(f"collab_watch: TIMEOUT —— {timeout}s 内无新计划/判词（GitHub 通道一直正常）")
        return 0

    if args.daemon:
        print(f"collab_watch: DAEMON 启动 —— repo={cfg['repo']} interval={interval}s（Ctrl-C 退出）", flush=True)
        while True:
            rc, out = run_check(cfg_path)
            stamp = time.strftime("%H:%M:%S")
            if rc in (10, 11):
                first = next((l for l in out.splitlines() if l.startswith("collab_check:")), "")
                print(f"[{stamp}] {first}", flush=True)
                if args.notify:
                    kind = "新计划" if rc == 10 else "新判词"
                    notify("web-dev-collab", f"{kind}到达：{cfg['repo']}")
                if args.on_new:
                    subprocess.run(args.on_new, shell=True, check=False)
            elif rc == 2:
                first = next((l for l in out.splitlines() if l.startswith("collab_check:")), "")
                print(f"[{stamp}] CHANNEL_ERROR {first}", flush=True)
            time.sleep(interval)
    return 0


def _find_config():
    here = Path.cwd()
    for cand in [here / ".collab" / "config.json", here / "collab.json"]:
        if cand.exists():
            return cand
    return None


if __name__ == "__main__":
    sys.exit(main())
