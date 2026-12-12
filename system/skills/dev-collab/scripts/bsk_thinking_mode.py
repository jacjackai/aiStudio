"""
NUC-COORD-002 · ChatGPT "Reason/Think before responding" auto-enable.

Jack 2026-10-16 22:55 — pointed out the system was sending to ChatGPT
WITHOUT first enabling the extended-reasoning ("思考" / "Reason")
composer toggle. Without that toggle ChatGPT free-tier responds with
short shallow drafts, which materially lowers the quality of any
planner verdict we receive.

This module owns that single concern: when called, it queries the
target ChatGPT tab for the composer's 思考 toggle (aria-pressed) and
clicks it if the toggle is OFF. Idempotent (already-ON is a no-op)
and fail-soft (any failure returns {"ok": False, ...} but does not
raise, so dispatch loops can proceed even when the toggle isn't
available — e.g., on a non-ChatGPT page, or while the extension is
reconnecting).

The toggle is identified conservatively as:
  - a `<button>` element whose textContent matches `思考|Think|Reason`
    (case-insensitive) OR whose data-testid or aria-label matches
  - whose `aria-pressed` attribute is one of `"true"` / `"false"`
    (the toggle is an a11y toggle, not a class-based state)

Behavioural contract:
  enable_thinking_mode(bsk_session="abcd", tab_id=None) -> dict
  - bsk_session: required, the bsk 4-char session code
  - tab_id: optional; default = the agent window's active tab
    (which is what chatgpt_send.sh leaves the conversation in)
"""
from __future__ import annotations

import json
import subprocess
from typing import Optional


_JS_HELPER = r"""(() => {
  const synonyms = /思考|Think|Reason/i;
  const btns = [...document.querySelectorAll('button')].filter(
    b => synonyms.test(b.textContent || '')
        || synonyms.test(b.getAttribute('data-testid') || '')
        || synonyms.test(b.getAttribute('aria-label') || '')
  );
  const obs = [];
  for (const b of btns) {
    const pressed = b.getAttribute('aria-pressed');
    if (pressed === 'true' || pressed === 'false') {
      obs.push({pressed, btn: b});
    }
  }
  if (obs.length === 0) {
    return {found: false};
  }
  const target = obs[0].btn;
  const before = target.getAttribute('aria-pressed');
  if (before === 'true') {
    return {found: true, alreadyOn: true, btnText: (target.textContent||'').slice(0,40)};
  }
  target.click();
  // After click, poll the value once. bsk eval is synchronous so
  // the click handler will have fired by the time we read.
  const after = target.getAttribute('aria-pressed');
  return {
    found: true, alreadyOn: false, before, after,
    btnText: (target.textContent||'').slice(0,40),
  };
})()"""


def _bsk_evaluate(session: str, js: str, tab_id: Optional[str] = None,
                  timeout_seconds: float = 10.0) -> dict:
    """Run `bsk evaluate --session X [--tab-id Y] --json <JS>` and
    return the parsed inner result. `bsk evaluate` wraps IIFE results
    in `{"value": ..., "tab_id": ...}`; we unwrap to return the
    inner dict (or whatever shape the JS produced). Raises on
    subprocess failure."""
    cmd = [
        "bsk", "evaluate",
        "--session", session,
        "--json",
        "--quiet",
    ]
    if tab_id:
        cmd += ["--tab-id", str(tab_id)]
    proc = subprocess.run(
        cmd + [js],
        capture_output=True, text=True, check=False,
        timeout=timeout_seconds,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"bsk evaluate rc={proc.returncode}: "
            f"{proc.stderr.strip()[:200] or proc.stdout.strip()[:200]}"
        )
    text = proc.stdout.strip()
    # bsk's output format: {"ok": true, "tab_id": ..., "value": ...}
    try:
        envelope = json.loads(text)
    except Exception:
        # Older bsk versions may emit raw IIFE output. Fall back.
        return {"raw_stdout": text}
    if isinstance(envelope, dict) and "value" in envelope:
        return envelope["value"]
    return envelope


def enable_thinking_mode(
    *,
    bsk_session: str,
    tab_id: Optional[str] = None,
    timeout_seconds: float = 10.0,
) -> dict:
    """Ensure the ChatGPT composer's 思考 (Reasoning) toggle is ON.

    Returns one of:
      {"found": False, "error": None}    — toggle not present
      {"found": True, "alreadyOn": True,
       "btnText": "..."}                  — toggle already pressed
      {"found": True, "alreadyOn": False,
       "before": "false", "after": "true",
       "btnText": "..."}                  — clicked successfully
      {"found": True, "alreadyOn": False,
       "before": ..., "after": ..., "btnText": "..."} — clicked but aria-pressed didn't change (UI quirk, still proceeded)

    Raises RuntimeError on a bsk subprocess failure (so the caller
    can decide whether to fail-closed or warn-and-continue)."""
    try:
        result = _bsk_evaluate(bsk_session, _JS_HELPER,
                               tab_id=tab_id,
                               timeout_seconds=timeout_seconds)
    except Exception as exc:
        return {"found": False, "error": repr(exc)}
    if not isinstance(result, dict):
        return {"found": False, "error": "unexpected eval result"}
    return result


__all__ = ["enable_thinking_mode"]
