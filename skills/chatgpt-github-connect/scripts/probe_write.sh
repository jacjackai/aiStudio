#!/usr/bin/env bash
# Probe whether the ChatGPT GitHub connector can WRITE (comment) on a repo.
# This is a capability probe, not identity attestation: the same GitHub
# account can be shared by several seats (G9), so the comment author proves
# "a connector session with write access posted this", not "seat X is who
# you think it is".
set -euo pipefail

usage() {
  cat >&2 <<'EOF'
usage:
  probe_write.sh create <owner/repo>
  probe_write.sh verify <owner/repo> <issue_number> <probe_id>
  probe_write.sh close  <owner/repo> <issue_number> [--pass|--fail]

create  建探测 issue（含唯一 marker），打印 issue 号与投给 ChatGPT 的原话
verify  用 gh 读 issue 评论，找 WRITE_PROBE_ACK <probe_id>；命中 rc=0，未命中 rc=1
close   关闭探测 issue（--fail 保留失败结论）；issue 本身留作审计证据
EOF
}

need_gh() {
  command -v gh >/dev/null || { echo "FAIL: gh CLI missing" >&2; exit 2; }
  gh auth status >/dev/null 2>&1 || { echo "FAIL: gh not authenticated" >&2; exit 2; }
  [[ "$1" == */* ]] || { echo "FAIL: repo 必须是 owner/name" >&2; exit 2; }
}

cmd_create() {
  local repo="$1"
  local probe_id
  probe_id="$(date -u +%Y%m%dT%H%M%SZ)-$RANDOM"
  local title="[PROBE] ChatGPT connector write test ${probe_id}"
  local body
  body="$(cat <<EOF
<!-- CHATGPT_WRITE_PROBE:${probe_id} -->
这是 dev-collab 的评论写权限探测，用于确认 ChatGPT 连接器能否在本仓库 issue 下写评论。
请 ChatGPT 在本 issue 下评论一行：
WRITE_PROBE_ACK ${probe_id}
不要修改其他文件或 issue。
EOF
)"
  local url
  url="$(gh issue create -R "$repo" --title "$title" --body "$body")"
  local number="${url##*/}"
  echo "probe_id=${probe_id}"
  echo "issue=${number}"
  echo "issue_url=${url}"
  echo
  echo "下一步：在 ChatGPT 会话里发送（消息附 GitHub chip）："
  echo "在 ${repo} 的 issue #${number} 下评论：WRITE_PROBE_ACK ${probe_id}（只发这一行，不改其他内容）"
}

cmd_verify() {
  local repo="$1" issue="$2" probe_id="$3"
  [[ -n "$probe_id" ]] || { echo "FAIL: probe_id 为空" >&2; exit 2; }
  local comments
  comments="$(gh issue view "$issue" -R "$repo" --json comments \
    --jq '.comments[] | [.author.login, .body] | @tsv')"
  local hit
  hit="$(printf '%s\n' "$comments" | grep -F "WRITE_PROBE_ACK ${probe_id}" | head -1 || true)"
  if [[ -n "$hit" ]]; then
    local author="${hit%%$'\t'*}"
    echo "PASS: probe ${probe_id} 已写入 issue #${issue}（author=${author}）"
    echo "注意：author 只证明某连接器会话有写权限，不构成席位身份认证（G9）。"
    return 0
  fi
  echo "FAIL: issue #${issue} 未找到 WRITE_PROBE_ACK ${probe_id}"
  echo "排查：连接器仓库列表是否含该仓库、ChatGPT 是否带 GitHub chip、是否被策略拒绝。"
  return 1
}

cmd_close() {
  local repo="$1" issue="$2" mode="${3:---pass}"
  case "$mode" in
    --pass) gh issue close "$issue" -R "$repo" --comment "写权限探测 PASS，留档关闭。" ;;
    --fail) gh issue close "$issue" -R "$repo" --comment "写权限探测 FAIL，保留失败证据。" ;;
    *) echo "FAIL: close 只接受 --pass 或 --fail" >&2; exit 2 ;;
  esac
  echo "closed issue #${issue} (${mode#--})"
}

main() {
  [[ $# -ge 2 ]] || { usage; exit 2; }
  local cmd="$1" repo="$2"
  need_gh "$repo"
  case "$cmd" in
    create) cmd_create "$repo" ;;
    verify) [[ $# -eq 4 ]] || { usage; exit 2; }; cmd_verify "$repo" "$3" "$4" ;;
    close)  [[ $# -ge 3 ]] || { usage; exit 2; }; cmd_close "$repo" "$3" "${4:---pass}" ;;
    *) usage; exit 2 ;;
  esac
}

main "$@"
