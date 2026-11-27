#!/usr/bin/env python3
"""LEGACY NUC-COORD-ONLY BSK delivery/migration wrapper.


STATUS:
  - Scope: NUC-COORD task-pool wake delivery only.
  - Lifecycle: legacy compatibility path; migration required.
  - NOT a general-purpose ChatGPT delivery tool.
  - NOT the current standard composer injection implementation.


IMPORTANT SAFETY NOTICE:
  This wrapper delegates message injection to bsk_gpt_nudge.py, whose
  current implementation still uses the retired document.execCommand
  injection path.


  Do not use this wrapper for ordinary ChatGPT message delivery.
  Do not treat automatic session migration as authorization to revive or
  reuse the retired execCommand transport.


CALLER:
  dev-collab/scripts/planner_wake_hook.py
    -> this wrapper
      -> dev-collab/scripts/bsk_gpt_nudge.py


MIGRATION REQUIREMENT:
  The NUC-COORD wake path must be moved to a supported native composer
  transport before this wrapper can be removed or described as fully
  retired. Preserve EVENT_ID idempotency, delivery readback, bounded retry,
  and session lifecycle behavior during that migration.


The implementation below is retained temporarily for its existing caller.

"""
import json
import subprocess
import sys
import time
from pathlib import Path

NUDGE_SCRIPT = Path(__file__).parent / "bsk_gpt_nudge.py"
MAX_RETRIES = 2


def create_new_chatgpt_session(browser: str = "66a21a28") -> tuple[str, str] | None:
    """Create a new ChatGPT conversation by sending an init message.
    Returns (short_code, url) tuple."""
    import base64
    
    # Start new bsk session
    p = subprocess.run(
        ["bsk", "session", "start", "--browser", browser, "--no-focus"],
        capture_output=True, text=True, timeout=30
    )
    if p.returncode != 0:
        print(f"[Migration Debug] Session start failed: rc={p.returncode}", file=sys.stderr)
        return None
    short_code = p.stdout.strip().splitlines()[-1].strip()
    if not short_code:
        print("[Migration Debug] No short code returned", file=sys.stderr)
        return None
    print(f"[Migration Debug] Session started: {short_code}", file=sys.stderr)

    # Navigate to ChatGPT home
    p = subprocess.run(
        ["bsk", "navigate", "https://chatgpt.com/", "--session", short_code],
        capture_output=True, text=True, timeout=30
    )
    if p.returncode != 0:
        print(f"[Migration Debug] Navigate failed: rc={p.returncode}", file=sys.stderr)
        return None

    time.sleep(3)  # Wait for page to fully load
    
    # Send a minimal init message to create the conversation
    init_msg = "Session initialized for task coordination."
    b64 = base64.b64encode(init_msg.encode()).decode()
    
    # Inject init message
    js_inject = f"""
    (() => {{
      const el = document.querySelector('div[contenteditable=true][role=textbox]');
      if (!el) return {{err: 'no composer'}};
      el.focus();
      const ok = document.execCommand('insertText', false, atob('{b64}'));
      return {{exec: ok, len: el.innerText.length}};
    }})()
    """
    p = subprocess.run(
        ["bsk", "evaluate", "--session", short_code, "--json", js_inject],
        capture_output=True, text=True, timeout=30
    )
    if p.returncode != 0:
        print(f"[Migration Debug] Inject failed: rc={p.returncode}", file=sys.stderr)
        return None
    
    time.sleep(2)  # Wait for injection to settle
    
    # Click send button
    p = subprocess.run(
        ["bsk", "click", "--session", short_code, 
         "--selector", 'button[aria-label="发送"]', "--json"],
        capture_output=True, text=True, timeout=30
    )
    if p.returncode != 0:
        print(f"[Migration Debug] Send click failed: rc={p.returncode}", file=sys.stderr)
        return None
    
    # Wait for conversation to be created
    time.sleep(4)
    
    # Get the new conversation URL
    p = subprocess.run(
        ["bsk", "evaluate", "--session", short_code, "--json",
         "window.location.href"],
        capture_output=True, text=True, timeout=30
    )
    if p.returncode != 0:
        print(f"[Migration Debug] URL fetch failed: rc={p.returncode}", file=sys.stderr)
        return None

    try:
        result = json.loads(p.stdout.strip())
        url = result.get("value", "")
        if "/c/" in url:
            print(f"[Migration Debug] New conversation URL: {url}", file=sys.stderr)
            return (short_code, url)
        else:
            print(f"[Migration Debug] URL missing /c/: {url}", file=sys.stderr)
    except json.JSONDecodeError as e:
        print(f"[Migration Debug] JSON parse failed: {e}", file=sys.stderr)
    return None


def update_config(config_path: Path, new_url: str) -> None:
    """Update the config file with the new session URL."""
    cfg = json.loads(config_path.read_text())
    target = cfg.get("GPT_PLANNER_BSK_TARGET", {})
    target["url"] = new_url
    target["canonical_url"] = new_url
    target["status_measured_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    cfg["GPT_PLANNER_BSK_TARGET"] = target
    config_path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False))


def main() -> int:
    """Run nudge with automatic retry on context exhaustion."""
    args = sys.argv[1:]
    
    # Extract config path from args
    config_path = None
    for i, arg in enumerate(args):
        if arg == "--config" and i + 1 < len(args):
            config_path = Path(args[i + 1])
            break
    
    if not config_path:
        print("ERROR: --config required", file=sys.stderr)
        return 6

    for attempt in range(MAX_RETRIES + 1):
        # Run the nudge script
        result = subprocess.run(
            [sys.executable, str(NUDGE_SCRIPT), *args],
            capture_output=True, text=True
        )
        
        # Print output
        if result.stdout:
            print(result.stdout, end="")
        if result.stderr:
            print(result.stderr, end="", file=sys.stderr)
        
        # Check if we should retry
        if result.returncode in (4, 7):  # SEND_FAILED or CHANNEL_ERROR_THREAD_EXHAUSTED
            if attempt < MAX_RETRIES:
                reason = "context exhausted" if result.returncode == 7 else "send failed"
                print(f"\n[Migration] {reason}, creating new session (attempt {attempt + 1}/{MAX_RETRIES})...", 
                      file=sys.stderr)
                
                # Read config to get browser ID
                cfg = json.loads(config_path.read_text())
                browser = cfg.get("GPT_PLANNER_BSK_TARGET", {}).get("browser_instance_id", "66a21a28")
                
                # Create new session
                session_info = create_new_chatgpt_session(browser)
                if not session_info:
                    print("[Migration] Failed to create new session", file=sys.stderr)
                    return 7
                
                new_short_code, new_url = session_info
                print(f"[Migration] New session: {new_short_code} -> {new_url}", file=sys.stderr)
                
                # Update config with new URL
                update_config(config_path, new_url)
                print(f"[Migration] Config updated", file=sys.stderr)
                
                # Update args to use new session and new target URL
                new_args = []
                i = 0
                while i < len(args):
                    if args[i] == "--session" and i + 1 < len(args):
                        new_args.extend(["--session", new_short_code])
                        i += 2
                    elif args[i] == "--target-url" and i + 1 < len(args):
                        new_args.extend(["--target-url", new_url])
                        i += 2
                    else:
                        new_args.append(args[i])
                        i += 1
                args = new_args
                
                # Wait a moment for the session to stabilize
                time.sleep(2)
                continue
            else:
                print(f"\n[Migration] Max retries ({MAX_RETRIES}) exceeded", file=sys.stderr)
        
        # Return the result
        return result.returncode
    
    return 1


if __name__ == "__main__":
    sys.exit(main())
