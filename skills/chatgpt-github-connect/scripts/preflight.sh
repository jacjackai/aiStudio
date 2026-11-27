#!/usr/bin/env bash
set -euo pipefail

repo="${1:-}"
if [[ -z "$repo" || "$repo" != */* ]]; then
  echo "usage: preflight.sh <owner/repo>" >&2
  exit 2
fi

command -v bsk >/dev/null || { echo "FAIL: bsk CLI missing" >&2; exit 1; }
command -v gh >/dev/null || { echo "FAIL: gh CLI missing" >&2; exit 1; }
gh auth status >/dev/null 2>&1 || { echo "FAIL: gh not authenticated" >&2; exit 1; }

echo "== bsk browsers =="
bsk browsers

echo "== repo baseline =="
gh api "repos/$repo" --jq '"repo=\(.full_name)\nrepo_id=\(.id)\nprivate=\(.private)\ndefault_branch=\(.default_branch)"'
gh api "repos/$repo/commits?per_page=1" --jq '"head_sha=\(.[0].sha)"'

echo "== note =="
echo "GitHub 安装页: https://github.com/settings/installations/<installation_id>"
echo "installation_id 从 ChatGPT → 插件 → GitHub → 管理 → 在 GitHub 上配置 的跳转 URL 取。"
