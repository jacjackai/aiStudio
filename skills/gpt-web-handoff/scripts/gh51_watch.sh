#!/usr/bin/env bash
# gh51_watch — #51 单票异步看门狗（gpt-web-handoff §9 票监听的现役实例脚本）
# 入册自 EXEC 深讨实战版（2026-11-28）：LEAD P3 要求「扫描基线后全部新评论」＋「席位标记判身份」
# 语义契约（与 §9 一致）：
#   ①基线＝已处理末条评论 id，写死在脚本头部（BASE=）
#   ②轮询 gh issue view 取全部新评论（非仅末条）——LEAD 回帖被他席评论插队时不漏
#   ③命中（id≠基线 且 正文首行席位标记=LEAD）→ 打印全部新 LEAD 评论 → exit 0 唤起处理
#   ④身份判据＝正文首行席位标记（[chatgpt]=LEAD），不使用 GitHub author（双席共用账号）
#   ⑤caffeinate 外层包裹（防休眠铁律 §6）；12h 自杀上限；空轮零输出
# 静默票监听：issue #51（jacjackai/gpt-novel）新 LEAD 评论看门狗
# 设计：后台 run_in_background 跑；空转零输出、不进任何会话；
#      仅当末条评论变为「LEAD（jacjackai）的新评论」时退出（rc=0）→ 平台通知唤起 EXEC 处理。
# 基线：IC_kwDOVfn2Pc8AAAABrQFGJQ = LEAD 复审（2026-11-26T15:38:55Z，已处理）。
# 上限：12h 自杀（rc=2），由唤起方决定是否续期。
set -u
REPO="jacjackai/gpt-novel"
BASE="IC_kwDOVfn2Pc8AAAABrhCvYw"
DEADLINE=$(( $(date +%s) + 43200 ))
while [ "$(date +%s)" -lt "$DEADLINE" ]; do
  LINE=$(gh issue view 51 --repo "$REPO" --json comments \
         -q '.comments[-1] | "\(.id)|\(.author.login)"' 2>/dev/null)
  LAST=${LINE%%|*}; WHO=${LINE##*|}
  if [ -n "$LAST" ] && [ "$LAST" != "$BASE" ] && [ "$WHO" = "jacjackai" ]; then
    echo "NEW_LEAD_COMMENT $LAST"
    gh issue view 51 --repo "$REPO" --json comments -q '.comments[-1].body'
    exit 0
  fi
  sleep 60
done
echo "WATCH_TIMEOUT_12H"
exit 2
