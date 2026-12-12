#!/usr/bin/env bash
# 六补丁端到端接通演练 —— 纯只读复现脚本
# 不改 projects/、不改 system/、不改 skills/；只在 readings/ 写原始读数。
# 用法：本脚本已于 2026-12-03 随包迁至 system/development/engineering/evidence/2026-11-13_mechanism-drill/，
#       输入稿目录已不存在，默认拒绝运行（见下方失活保护闸）；现行执行链在 skills/novel-chapter-collab/scripts/。
set -u

BOX="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# 仓库根按 git 判定，不按脚本所在目录的深度反推：本包 2026-12-03 由仓库根 reviews/ 迁到
# development/，同日 #87 阶段 2 又整体下沉到 system/ 下——两级反推早已对不上，而深度反推错了不报错。
ROOT="$(git -C "$BOX" rev-parse --show-toplevel 2>/dev/null)"
[ -f "$ROOT/AGENTS.md" ] || { echo "FATAL: 仓库根判定失败（'${ROOT:-空}'）" >&2; exit 3; }
echo "仓库根：$ROOT"
PRE="$BOX/preload"
OUT="$BOX/readings"
S="$ROOT/skills/novel-chapter-collab/scripts"
PROJ="$ROOT/projects/001_空心纪元"
V2="$PROJ/manuscript/第一卷_重写版v2"
RW="$PROJ/manuscript/第一卷_重写版"

# 失活保护闸（迁入时新增）：不拦的话下面的重定向会把 readings/ 的历史读数覆盖成报错文本。
if [ ! -d "$V2" ] || [ ! -d "$RW" ]; then
  echo "SKIP：演练输入稿目录已不在当前树内（${V2} ／ ${RW}），拒绝重跑以保护 readings/ 内的历史读数。"
  echo "要看当时结论：读本包 机制效能与接通报告.md；要跑同类验证：用 skills/novel-chapter-collab/scripts/ 的六个检查器。"
  exit 0
fi

mkdir -p "$OUT"
CHAPS=("$V2"/第*章.md)
echo "演练目标：v2 ${#CHAPS[@]} 章／比对基线 rw 现行稿；输出目录 $OUT"
echo "红线：全程只读 projects/，不写回作品层"
echo

run() { # run <序号> <输出文件> <命令...>
  local no="$1" file="$2"; shift 2
  "$@" > "$OUT/$file" 2>&1
  local rc=$?
  printf '  [%s] %-38s rc=%s\n' "$no" "$file" "$rc"
  return 0
}
lastjson() { # 从「人类报告＋末行 JSON」混合输出里抽出纯 JSON
  tail -n 1 "$OUT/$1" > "$OUT/$2"
}

# ① 收官基线：不喂任何可选输入，复现 5 项 GAP
run 1 "01_收官基线.txt" python3 "$S/check_release.py" --project "$PROJ" --repo "$ROOT"

# ② 全口径读数：v2 vs rw 真实同比；--out 写纯 JSON（G1 修后的正式交接路径）
run 2 "02_读数原始.txt" python3 "$S/measure_prose.py" "${CHAPS[@]}" --compare "$RW" --json \
  --out "$OUT/全口径读数_v2.json"
lastjson "02_读数原始.txt" "02_末行JSON对照.json"
python3 -c "
import json, sys
a = json.load(open(sys.argv[1], encoding='utf-8'))
b = json.load(open(sys.argv[2], encoding='utf-8'))
print('  [2b] --out 与末行 JSON 一致：', a == b)
" "$OUT/全口径读数_v2.json" "$OUT/02_末行JSON对照.json"

# ③ 状态快照双通道（结构 + 正文）
run 3 "03_状态快照原始.txt" python3 "$S/check_state_transition.py" \
  --state-table "$PRE/状态快照表_演练样例.json" \
  --chapters-dir "$V2" --config "$PRE/正文词表_演练样例.json" --json
lastjson "03_状态快照原始.txt" "状态快照_候选.json"

# ④ 形态家族扫描 + 修复副作用 + 回归用例自检
run 4 "04_形态家族原始.txt" python3 "$S/check_shape_families.py" "${CHAPS[@]}" \
  --families "$PRE/形态家族注册表_演练样例.json" \
  --fixes "$PRE/修复记录_演练样例.json" --json
lastjson "04_形态家族原始.txt" "形态家族_候选.json"

# ⑤ 回归用例强制自检（尺子失灵不得标收敛）
run 5 "05_回归自检.txt" python3 "$S/check_regression.py" --families "$PRE/形态家族注册表_演练样例.json"

# ⑥ 正向三行证据形式校验（含一个故意缺行的负例）
run 6 "06_正向证据原始.txt" python3 "$S/check_positive_evidence.py" \
  --verdict "$PRE/正向判词_演练样例.md" --chapters-dir "$V2" --json
lastjson "06_正向证据原始.txt" "正向证据_GAP.json"

# ⑦ 喂齐四件输入后的收官清单
run 7 "07_收官接通后.txt" python3 "$S/check_release.py" --project "$PROJ" --repo "$ROOT" \
  --verdict "$PRE/独立判词_演练占位.md" \
  --readings "$OUT/全口径读数_v2.json" \
  --deviations "$PRE/偏离追认_演练样例.json"

# ⑧ 兼容路径：把 ② 的原始混合输出直接喂 --readings（G1 修后应能读到，不再报缺）
#    第 ⑦ 步的占位判词在 G2 修后会被明确拒绝，GAP 多一项是机制生效，不是回归。
run 8 "08_读数原始直喂.txt" python3 "$S/check_release.py" --project "$PROJ" --repo "$ROOT" \
  --verdict "$PRE/独立判词_演练占位.md" \
  --readings "$OUT/02_读数原始.txt" \
  --deviations "$PRE/偏离追认_演练样例.json"

echo
echo "=== 关键读数 ==="
grep -E '^★|^——|^WARN|^ERR' "$OUT/01_收官基线.txt" | sed 's/^/  基线 /'
grep -E '^★|^——|^WARN|^ERR' "$OUT/07_收官接通后.txt" | sed 's/^/  接通 /'
echo
echo "  基线 GAP 数：$(grep -c '^★' "$OUT/01_收官基线.txt")"
echo "  接通后 GAP 数：$(grep -c '^★' "$OUT/07_收官接通后.txt")"
echo "  --out 正式路径：$(test -s "$OUT/全口径读数_v2.json" && echo 已生成 || echo 缺失)"
echo "  混合流兼容：$(grep -c 'READINGS_MISSING' "$OUT/08_读数原始直喂.txt") 项 READINGS_MISSING（G1 修后期望 0）"
echo "  占位判词：$(grep -c 'VERDICT_PLACEHOLDER' "$OUT/07_收官接通后.txt") 项（G2 修后期望 1）"
echo
echo "演练结束（脚本恒 rc 0；各工具 rc 见上表，定位器报候选不算失败）。"
