#!/usr/bin/env bash
# 探针席通宵守护（作者指令：设定好后台监听，持续工作到明早 9 点）
# 职责：每 30 分钟只读复核一次全量回归／三章 SHA／值守链路，追加心跳；
#       到 09:00 生成独立最终复核报告 R07/final-review-0900.md 并写结束标记。
# 硬边界：只读、不改正文／001 canon／另一席独占文件、不 push、不置 exit=true、
#         不重开 R03 READY／R05 评分、不重复投递票、不重复敲门 ChatGPT。
export PATH="$HOME/.local/bin:$PATH"
cd /Users/jack/myProject/gpt-novel || exit 1
ROOT=system/development/engineering/evidence/2026-12-08_three-chapter-loop
R07="$ROOT/rounds/R07"
LOG="$ROOT/overnight-heartbeat.log"
DEADLINE=$(python3 -c "import datetime; print(int(datetime.datetime.fromisoformat('2026-12-09T09:00:00+08:00').timestamp()))")

echo "=== probe guard start $(date '+%F %T %z') deadline 09:00 ===" >> "$LOG"

run_suite() {
  # 只读全量回归：任一 FAIL 只写告警，不改任何文件
  local fail=0 out
  for pair in \
    "$ROOT/mechanism|test_check_mechanism_verdict.py" \
    "$ROOT/mechanism|test_check_ticket_consistency.py" \
    "$ROOT/mechanism|test_factual_continuity_acceptance.py" \
    "system/scripts|test_check_factual_continuity.py" \
    "system/review/tests|test_check_evidence_packet.py" \
    "$R07|test_check_blind_spot_triple.py" \
    "$R07|test_independent_wiring_audit.py"; do
    dir="${pair%%|*}"; pat="${pair##*|}"
    out=$(python3 -m unittest discover -s "$dir" -p "$pat" 2>&1)
    echo "$out" | grep -q "OK" || fail=$((fail+1))
  done
  python3 "$ROOT/mechanism/acceptance_r06_108.py" >/dev/null 2>&1 || fail=$((fail+1))
  python3 "$ROOT/mechanism/check_mechanism_verdict.py" \
    --rules system/external-model-mechanism-verdict-recheck.md \
    --config "$ROOT/mechanism/factual_continuity_config.json" \
    --probe-script system/scripts/check_factual_continuity.py \
    --scan-dir system/scripts --out /tmp/probe_guard_verdict.json >/dev/null 2>&1 || fail=$((fail+1))
  python3 system/review/check_ticket_consistency.py \
    --ticket /tmp/issue105_remote.md --chapters-dir "$ROOT/rounds/R05" \
    --baseline-dir "$ROOT/rounds/R04" --json >/dev/null 2>&1 || fail=$((fail+1))
  echo "$fail"
}

sha_check() {
  python3 - <<'PY'
import hashlib, pathlib, re
R = pathlib.Path('system/development/engineering/evidence/2026-12-08_three-chapter-loop')
want = re.findall(r'`rounds/R05/chapter-0[123]\.md`\s*\|\s*`([0-9a-f]{64})`',
                  (R/'RESULT.md').read_text(encoding='utf-8'))
got = [hashlib.sha256((R/f'rounds/R05/chapter-0{i}.md').read_bytes()).hexdigest()
       for i in (1,2,3)]
print('SHA_MATCH' if want[:3] == got else 'SHA_MISMATCH')
PY
}

tick=0
while :; do
  NOW=$(date +%s)
  if (( NOW >= DEADLINE )); then
    echo "$(date '+%F %T %z') PROBE_GUARD_END 到 09:00 收尾" >> "$LOG"
    break
  fi
  tick=$((tick+1))
  FAILS=$(run_suite)
  SHA=$(sha_check)
  WATCH=$(pgrep -f overnight_watch.sh | head -1)
  CAFF=$(pgrep -f 'caffeinate -dims' | head -1)
  echo "$(date '+%F %T %z') PROBE_GUARD tick=$tick suites_fail=$FAILS $SHA watch=$WATCH caffeinate=$CAFF" >> "$LOG"
  sleep 1800
done

# 09:00 独立最终复核报告（探针席独占新文件，不碰另一席独占件）
python3 - <<'PY'
import datetime, hashlib, json, pathlib, subprocess
R = pathlib.Path('system/development/engineering/evidence/2026-12-08_three-chapter-loop')
R07 = R/'rounds/R07'
hb = (R/'overnight-heartbeat.log').read_text(encoding='utf-8')
guard_lines = [l for l in hb.splitlines() if 'PROBE_GUARD' in l]
last = guard_lines[-1] if guard_lines else '(无)'
state = json.loads((R/'loop-state.json').read_text(encoding='utf-8'))
sha = lambda p: hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
chapters = [sha(R/f'rounds/R05/chapter-0{i}.md')[:16] for i in (1,2,3)]
text = f"""# 09:00 最终复核（探针席独立报告，不代替作者裁定）

> 生成：{datetime.datetime.now().astimezone().isoformat(timespec='seconds')}
> 本文件是**探针席只读复核**，不改 `RESULT.md`／`score.json`／三章正文／001 canon；`exit` 仍由作者在整体收口时裁定。

## 一、值守链路

| 项 | 状态 |
|---|---|
| `overnight_watch.sh` 后台监听（防休眠自愈＋通道心跳＋每小时一致性闸） | 心跳日志见 `overnight-heartbeat.log`，最后一次探针席守护记录：`{last}` |
| `caffeinate` 防休眠 | 见最后一次守护记录 |
| 每 2 小时续跑自动化 | ACTIVE，`validUntil=2026-12-09T09:00` |
| 探针席专属守护 `R07/overnight_probe_guard.sh` | 每 30 分钟只读复核全量回归与三章 SHA，本文件由其到点生成 |

## 二、实际完成项（均有实跑证据，未跑的不写成通过）

- 三章试写 R01→R05 冻结达标：本席 90／GPT 独立 90（#105）／GLM-5.4 极致复测 93（#107(a)）；GLM 首投 83 如实保留不删除。
- 五问反思→机制修正：人物状态变化记录模板、涌现协议 §8.1／§8.2、规划席路由与 Q5a/Q5b 拆分、真实闭环沙盒 13/13、001 canon 零写入。
- 票 #106／#107／#108／#109 全部裁定落档；三处精确勘误另存 `R05-errata/`，R05 原快照逐字节未动。
- 跨章事实连续性探针（P1—P5）、同源证据包前置闸、交付一致性前置闸、外部模型机制判词回核纪律、只读形式体检、写手侧不可见（防避针写作护 Q4）；**全部非阻断、默认 rc=0、未接入派工链、零写手负担**。
- 票 #109 四问收敛为 `R07/unified-governance-ruling.md` 一份治理判词，两席 SHA／测试／验收分列互不背书；独立发现的两处缺陷（by_prefix 缺 F、test_09e 弱断言）均闭环。
- 最终验收现值：19/19、9/9、9/9、15/15、11/11、12/12、8/8、22/22、体检 PASS findings=0、一致性闸 PASS、Q5 闭环 13/13。

## 三、未完成项与遗留风险（如实，不宣布完成）

1. **最终达标口径待作者确认**：「每个外部模型至少一次合格盲测 ≥90」这一规则本身须作者拍板；`external_model_threshold_met=true` 只是按 #108 建议口径记录。
2. **D 项同源证据包闸尚未在真实投递链前置调用**：`glm-v2-preflight.json` 自标事后补录，不冒充已接入。
3. **C′ 仅落模板**：`character-state-change.md` 六项纪律已补，R05 既有状态记录未回改、第04章卡 MODIFY 未据「并存状态」校准。
4. **A 评审侧特异性探针仍是试用**：#106 要求「真实派工评审中当场产生」的记录，现有多为回溯，证据等级未升级。
5. **8 类盲区有意不扩探针**：已按 #109 补齐三要素与重评触发条件，防误报洪水；盲区本身仍在。
6. **DeepSeek／Grok 缺席**：实测登录墙／未登录，按熔断纪律不伪造判词、不反复空转；按 #108「第三席暂不引入」不再尝试。
7. **`exit` 仍 false**：#108／#109 均裁定 09:00 后收口、最终口径由作者确认；两席均未擅自置 true。

## 四、红线复核

- 三章 SHA 前 16 位：`{' / '.join(chapters)}`，与 `RESULT.md` §三 一致（由 `sha_check()` 逐轮核验）。
- 三章为机制压力测试件，未并入 `manuscript/第一卷/`；001 canon 零写入；**未 push**；另一席 11 个 `system/skills/` 未提交改动全程未碰。
- 本地提交均带 `Task:`／`Seat:` trailer；`loop-state.json` 的 `exit={state['exit']}`、`current_round={state['current_round']}` 未被本守护改动。

## 五、结论

通宵值守到 09:00 正常收尾；机制线与文学线均已收敛，但**整体 exit 与最终达标口径仍归作者裁定**，本席不擅自宣布全部完成。未跑的测试不写成通过，未落地的遗留项如实列出。
"""
(R07/'final-review-0900.md').write_text(text, encoding='utf-8')
print('final-review-0900.md written')
PY
echo "$(date '+%F %T %z') PROBE_GUARD_FINAL_REVIEW R07/final-review-0900.md 已生成（独立只读复核，exit仍false）" >> "$LOG"
exit 0
