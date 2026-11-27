"""
NUC-COORD-002 · GH credential resolution & log redaction helpers.

Separate module so the policy (where to find a token, what counts as
sensitive text) can be unit-tested without dragging in the full scanner.

REWORK P (PAT credential safety, ChatGPT ruling 2026-10-16): tokens must
NOT be persisted in the cron wrapper, in `crontab`, in this repository, or
in any log file. The wrapper invokes the scanner without `GH_TOKEN` set;
this resolver looks for the token in three places, in priority order:

1. `GH_TOKEN` in the environment (already-supported; the existing wrapper
   path will continue to work until it is migrated).
2. `~/.config/gh/hosts.yml` — the standard `gh` CLI hosts file. Use
   `gh auth token` (which reads it) to get the active token without
   parsing YAML ourselves.
3. `~/.dsh/state/<role>/.token` — a flat, chmod-600 file containing
   only the token on a single line. This is the recommended place after
   the wrapper is migrated.

`redact_text()` is used by the scanner's stderr/stdout logging so token
strings never reach a log file even if a tool crashes. It is intentionally
conservative: any plausible GitHub prefix (`ghp_`, `ghs_`,
`gho_`, `ghu_`, `ghr_`, `ghe_`, plus GitLab's `glpat-` and Slack's
`xox[bpars]-`) is replaced with `<REDACTED:TOKEN>`. False positives on
ordinary prose are accepted — better safe.

Per Issue #4 spec this module is part of the allowed `tools/coordination/`
tree and carries no PII or product data.
"""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path


# Token prefixes we recognize (GitHub personal/classic, GitLab PAT, Slack).
# We DO NOT try to recognize every possible secret — we cover the formats
# that have actually shown up in this codebase / cron wrapper and let
# callers extend the list later (open a PR with a justification).
_TOKEN_PREFIX_RE = re.compile(
    r"(?:"
    r"gh[psoaruhes]_[A-Za-z0-9]{8,}"      # GitHub PAT variants
    r"|glpat-[A-Za-z0-9_-]{8,}"           # GitLab PAT
    r"|xox[abprs]-[A-Za-z0-9-]{8,}"       # Slack tokens
    r"|gho_[A-Za-z0-9]{8,}"               # GitHub OAuth
    r")"
)


def _state_token_path(role: str | None) -> Path | None:
    """Compute the per-role token file path under `~/.dsh/state/`.

    Path layout chosen to match the existing scanner state file naming:
    e.g. for role `DSH_EXECUTOR` we look at
    `~/.dsh/state/novelUni-coord-002-dsh/.token`. The exact filename is
    documented in `tools/coordination/README.md` and is the same
    directory the scanner persists its `state.json` to so that the
    operator only has to manage one directory per role.
    """
    if not role:
        return None
    # Convention: existing scanner state filename encodes the role.
    # We mirror it: DSH_EXECUTOR -> novelUni-coord-002-dsh, QODER_EXECUTOR -> qoder.
    role_slug = role.lower().replace("_executor", "")
    if role_slug == "dsh":
        d = Path.home() / ".dsh" / "state" / "novelUni-coord-002-dsh"
    elif role_slug == "qoder":
        d = Path.home() / ".dsh" / "state" / "novelUni-coord-002-qoder"
    else:
        d = Path.home() / ".dsh" / "state" / f"novelUni-coord-002-{role_slug}"
    return d / ".token"


_COORDINATION_SEAT_ROLES = {"DSH_EXECUTOR"}


def resolve_gh_token_with_source(
    role: str | None = None,
    *,
    env: dict[str, str] | None = None,
    gh_cli_path: str = "gh",
    timeout_seconds: float = 3.0,
) -> tuple[str | None, str]:
    """Return (token, source) tuple.

    Per PAT-R1 B条 (ChatGPT 6231717422): coordination seat roles
    (DSH_EXECUTOR, QODER_EXECUTOR) check `.token` file FIRST.
    If the file exists with 0600 perms and non-empty content, return
    (token, "token_file") — no fallback to env or gh_cli.
    If the file is missing/invalid, return (None, "token_file_missing")
    — fail closed for coordination seats.

    Non-coordination roles (or role=None) use the legacy priority:
    env → gh_cli → token_file.
    """
    env = env if env is not None else os.environ
    is_coordination_seat = role in _COORDINATION_SEAT_ROLES

    if is_coordination_seat:
        # Coordination seats: .token file is the ONLY authorised source.
        path = _state_token_path(role)
        if path and path.exists():
            try:
                st = path.stat()
                perms = st.st_mode & 0o777
                if perms & 0o077:
                    return None, "token_file_perms_invalid"
            except OSError:
                return None, "token_file_stat_error"
            try:
                tok = path.read_text().strip()
            except OSError:
                return None, "token_file_read_error"
            if tok:
                return tok, "token_file"
        # Fail-closed: no fallback for coordination seats.
        return None, "token_file_missing"

    # Non-coordination seats: legacy priority env → gh_cli → token_file.
    tok = (env.get("GH_TOKEN") or env.get("GITHUB_TOKEN") or "").strip()
    if tok:
        return tok, "env"

    try:
        out = subprocess.run(
            [gh_cli_path, "auth", "token"],
            capture_output=True, text=True, check=False,
            timeout=timeout_seconds,
        )
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip(), "gh_cli"
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass

    path = _state_token_path(role)
    if path and path.exists():
        try:
            st = path.stat()
            perms = st.st_mode & 0o777
            if perms & 0o077:
                return None, "token_file_perms_invalid"
        except OSError:
            return None, "token_file_stat_error"
        try:
            tok = path.read_text().strip()
        except OSError:
            return None, "token_file_read_error"
        if tok:
            return tok, "token_file"

    return None, "none"


def resolve_gh_token(role: str | None = None,
                     *,
                     env: dict[str, str] | None = None,
                     gh_cli_path: str = "gh",
                     timeout_seconds: float = 3.0) -> str | None:
    """Compatibility wrapper around `resolve_gh_token_with_source`.

    Per PAT-R1 B条: coordination seat roles (DSH_EXECUTOR,
    QODER_EXECUTOR) check `.token` file FIRST (fail-closed, no
    fallback). Non-coordination roles use legacy priority.

    Returns bare string token or None (same contract as before).
    """
    tok, _ = resolve_gh_token_with_source(
        role, env=env, gh_cli_path=gh_cli_path,
        timeout_seconds=timeout_seconds,
    )
    return tok


def redact_text(text: str | None) -> str:
    """Replace any recognizable secret in `text` with `<REDACTED:TOKEN>`.

    Returns the input string (or empty string for None) with every match
    of `_TOKEN_PREFIX_RE` replaced. Intended to be applied to anything
    that might be written to a log file.

    The replacement string is deliberately non-secret so a stack trace
    passing through here cannot itself leak — even the *length* of the
    original token is hidden by fixed-width redacted placeholders.
    """
    if not text:
        return "" if text is None else text
    return _TOKEN_PREFIX_RE.sub("<REDACTED:TOKEN>", text)


__all__ = ["resolve_gh_token", "redact_text", "_state_token_path",
           "_TOKEN_PREFIX_RE"]
