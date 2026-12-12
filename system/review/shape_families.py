#!/usr/bin/env python3
"""shape_families.py — 形态家族匹配内核（2026-11-13，P0-3 共享模块）

只提供能力，不做判断、不内置任何作品词表。家族注册表由作品层经 --families
外置传入；本模块被 check_shape_families.py 与 check_regression.py 共用，
避免两处维护两套匹配实现。

要阻止的缺陷（跨作品可复现的形态）：
  同一句式病换个措辞就复发；逐字禁句清单与单一形状匹配都只能抓登记过的那句。
  修复动作本身还会造新病——删掉旧警句后换上的句子，可能正好落进另一族。

注册表 JSON（顶层数组，作品层自填，通用层不写死）：
[
  {"id": "F1", "label": "对仗／回环警句", "kind": "balanced",
   "scope": "dialogue", "exempt_samples": [], "regression_cases": ["……"]},
  {"id": "F2", "label": "同义复述", "kind": "synonym",
   "markers": ["……"], "min_hits": 3, "scope": "line",
   "exempt_samples": [], "regression_cases": ["……"]},
  {"id": "F3", "label": "复述式顶针问答", "kind": "echo",
   "min_shared": 3, "scope": "dialogue", "require_question_lead": true,
   "noise_baseline": "抽样 7 例／误报 7 例", "regression_cases": ["……"]},
  {"id": "F4", "label": "自定义形态", "kind": "regex",
   "regex": "……", "scope": "line", "regression_cases": ["……"]}
]

可选登记字段（作品层自填，通用层不写死）：
  noise_baseline          该族在真实稿上的抽样误报率／样本数；扫描时提示
                          「候选只供验收侧消化、不下发写手、不作判词」
  exempt_reason           豁免样本的「理由＋谁豁免」；有 exempt_samples 却缺此
                          字段时显式 WARN，防止「全豁免」无痕。**边界**：
                          exempt_samples 只作验收侧留痕，内核不据此过滤候选
                          （字面豁免会被换措辞绕过，且语义豁免须由独立判词人
                          回原文给出），工具不假装已豁免。
  require_question_lead   echo 族专用，默认 true，见下

kind 说明：
  balanced 在句内找「A，B」子串（支持嵌在多分句长台词里）、两半字数相近且共享 ≥3 个不同字 → 对仗／回环候选；共享阈值可经 min_shared_chars 覆盖，默认 3 是实测降噪值（阈值 2 会把普通口语对仗一并捞进来）
  aphorism balanced 全能力＋两个警句窄模板（2026-11-14 警句补形态票，F1 回归 GAP 2/4 实测后加）：
             ①紧凑否定型「A的不是B，是C」（B/C 各 1—4 字）——「你陪的不是笑，是刀」型，
               balanced 因后半过短共享不足而漏；
             ②单句评价型「X是A的不是B的」（无逗号单句 ≤16 字）——「路是走熟的不是好熟的」型，
               balanced 依赖逗号结构必然漏。
             两模板只认短型（长度上限内），自然对白的长否定句不触发。
  synonym  同章内 markers 命中行数 ≥ min_hits → 同义复述候选（字面不重复也抓得到）
  echo     相邻两条对白共享连续片段 ≥ min_shared 字 → 复述顶针候选；**默认只认
           「前轮问句 → 后轮答句」的相邻对**（判据只看问号，不判语义），与
           生产技能「乒乓型＝问句与答句同字回声」保持一致。2026-11-13 端到端
           演练实测：放宽到任意相邻对白时真实稿报 59 项、抽样 7/7 全误报
           （报数复核／称呼简称／追问确认／附和转话题），收窄后只留问句回声。
           设 require_question_lead=false 可回退旧行为。
  regex    自定义正则命中（作品层自带表达式，通用层不提供表达式）

定位非判官：一律只报候选，回原文判语义；豁免须另留「理由＋谁豁免」，
不得只写「全豁免」。
"""
import re
import sys

QUOTE_RE = re.compile(r'“([^”]*)”')
# 按逗号取相邻两半做子串匹配：警句常嵌在多分句长台词里，整行锚定会漏。
BALANCED_FIND_RE = re.compile(r'([^，,。！？；;]{2,12})[，,]([^，,。！？；;]{2,12})')
# 警句窄模板（aphorism 族专用，2026-11-14）：只认短型，长度上限内才触发。
COMPACT_NEG_RE = re.compile(r'([^，,。！？；;]{2,10}的不是[^，,。！？；;]{1,4})[，,]是([^，,。！？；;]{1,4})')
EVAL_CLAUSE_RE = re.compile(r'^(.{1,6})是(.{1,6})的不是(.{1,6})的$')
MIN_SHARED_DEFAULT = 3
MIN_SHARED_CHARS_DEFAULT = 3
MIN_HITS_DEFAULT = 3


def load_families(data):
    if not isinstance(data, list):
        return None, '家族注册表顶层须为数组'
    for f in data:
        if not isinstance(f, dict) or not f.get('id') or not f.get('kind'):
            return None, '每条家族须含 id 与 kind'
        if f['kind'] not in ('balanced', 'aphorism', 'synonym', 'echo', 'regex'):
            return None, f"未知 kind：{f['kind']}"
        if f['kind'] == 'regex' and not f.get('regex'):
            return None, f"{f['id']}：regex 族须给 regex"
        if f['kind'] == 'synonym' and not f.get('markers'):
            return None, f"{f['id']}：synonym 族须给 markers"
    return data, None


def dialogue_units(lines, quotes_only=False):
    """[(行号, 对白文本)]：优先取中文引号内内容；无引号行在 quotes_only=False 时退回整行。"""
    out = []
    for no, text in lines:
        found = QUOTE_RE.findall(text)
        if found:
            for s in found:
                out.append((no, s))
        elif not quotes_only:
            out.append((no, text.strip()))
    return out


def short_units(units, max_len=40):
    """按句读切成短句。长段落整行扫描会把任意「A，B」都算成警句，
    实测 22 章噪声过半；切短句后只保留真正成型的短对仗。"""
    out = []
    for no, text in units:
        for seg in re.split(r'[。！？；;]', text):
            s = seg.strip()
            if s and len(s) <= max_len:
                out.append((no, s))
    return out


def _balanced(text, min_shared=MIN_SHARED_CHARS_DEFAULT):
    """在整句内找「A，B」子串；两半共享 ≥min_shared 个不同字且长度相近才算。

    共享阈值默认 3：实测阈值 2 会把普通口语对仗（「齐了好啊，齐了省心」）
    一并捞进来，22 章噪声过半；阈值 3 保留回环警句而滤掉多数口语。
    """
    for m in BALANCED_FIND_RE.finditer(text.strip()):
        a, b = m.group(1), m.group(2)
        shared = set(a) & set(b)
        if len(shared) >= min_shared and abs(len(a) - len(b)) <= 3:
            return f'两半共享 {len(shared)} 字：{a}｜{b}'
    return None


def _aphorism_extras(text):
    """aphorism 族附加检测：紧凑否定型＋单句评价型（balanced 漏的两类）。

    只认短型：compact 限定「的不是B」与「是C」各 1—4 字且无内嵌标点；
    eval 限定无逗号单句 ≤16 字。自然对白的长否定句（「不是临时凑的」类）
    无 ，是 尾、无 不是…的 双尾，均不触发。
    """
    d = []
    m = COMPACT_NEG_RE.search(text.strip())
    if m:
        d.append(f'紧凑否定型「…的不是A，是B」：{m.group(0)}')
    for seg in re.split(r'[，,]', text.strip()):
        seg = seg.strip()
        m2 = EVAL_CLAUSE_RE.match(seg)
        if m2:
            d.append(f'单句评价型「X是A的不是B的」：{seg}')
    return '；'.join(d) if d else None


def _longest_shared(a, b):
    best = 0
    for i in range(len(a)):
        for j in range(i + best + 1, len(a) + 1):
            if a[i:j] in b:
                best = max(best, j - i)
            else:
                break
    return best


def scan_lines(lines, families, relaxed=False):
    """lines=[(行号, 文本)]；relaxed=True 时 synonym 族按单行命中即报（用于修复文本复扫）。"""
    hits = []
    units = dialogue_units(lines)
    quotes = dialogue_units(lines, quotes_only=True)
    shorts = short_units(units)
    for fam in families:
        fid, kind = fam['id'], fam['kind']
        label = fam.get('label', '')
        scope = fam.get('scope', 'line')
        pool = units if scope == 'dialogue' else lines
        if kind in ('balanced', 'aphorism'):
            # 警句常嵌在多分句长台词里，按句读切短句再找「A，B」。
            # 整段无引号时（如独立的回归用例文本）退回逐行短句，避免尺子失灵。
            pool = short_units((quotes or units) if scope == 'dialogue' else lines)
        elif kind == 'echo':
            # 顶针只认引号内的相邻对白轮；叙述段落不算轮次。
            pool = quotes or units

        if kind == 'regex':
            rx = re.compile(fam['regex'])
            for no, text in pool:
                if rx.search(text):
                    hits.append({'family': fid, 'label': label, 'kind': kind,
                                 'line': no, 'detail': '自定义形态命中',
                                 'text': text.strip()[:120]})
        elif kind in ('balanced', 'aphorism'):
            need_shared = int(fam.get('min_shared_chars', MIN_SHARED_CHARS_DEFAULT))
            for no, text in pool:
                d = _balanced(text, need_shared)
                if d:
                    hits.append({'family': fid, 'label': label, 'kind': kind,
                                 'line': no, 'detail': d, 'text': text.strip()[:120]})
                elif kind == 'aphorism':
                    d2 = _aphorism_extras(text)
                    if d2:
                        hits.append({'family': fid, 'label': label, 'kind': kind,
                                     'line': no, 'detail': d2, 'text': text.strip()[:120]})
        elif kind == 'synonym':
            markers = fam['markers']
            matched = [(no, [m for m in markers if m in text])
                       for no, text in pool
                       if any(m in text for m in markers)]
            if relaxed:
                for no, ms in matched:
                    hits.append({'family': fid, 'label': label, 'kind': kind,
                                 'line': no, 'detail': f'词素命中 {ms}',
                                 'text': dict(lines).get(no, '')[:120]})
            else:
                need = int(fam.get('min_hits', MIN_HITS_DEFAULT))
                if len(matched) >= need:
                    for no, ms in matched:
                        hits.append({'family': fid, 'label': label, 'kind': kind,
                                     'line': no,
                                     'detail': f'同章命中 {len(matched)} 行 ≥ {need}：{ms}',
                                     'text': dict(lines).get(no, '')[:120]})
        elif kind == 'echo':
            need = int(fam.get('min_shared', MIN_SHARED_DEFAULT))
            qlead = fam.get('require_question_lead', True)
            for (n1, t1), (n2, t2) in zip(pool, pool[1:]):
                # 只认「前轮问句 → 后轮答句」：报数复核／称呼简称／追问确认／
                # 附和转话题在真实稿上全是噪声。判据只看问号，不做语义判定。
                if qlead and not re.search(r'[？?]', t1):
                    continue
                shared = _longest_shared(t1.strip(), t2.strip())
                if shared >= need and t1.strip() and t2.strip():
                    hits.append({'family': fid, 'label': label, 'kind': kind,
                                 'line': n2, 'detail': f'与前轮共享 {shared} 字',
                                 'text': t2.strip()[:120]})
    return hits


def scan_text(text, families, relaxed=False):
    lines = [(i, ln.strip()) for i, ln in enumerate(text.splitlines(), 1) if ln.strip()]
    return scan_lines(lines, families, relaxed)


def check_regression_cases(families):
    """「修复即登记」的可执行校验：每条回归用例必须能被本家族重新抓到。

    返回 (gaps, total)。报不出＝尺子失灵（通道故障），不得标收敛。
    """
    gaps, total = [], 0
    for fam in families:
        cases = fam.get('regression_cases') or []
        for case in cases:
            total += 1
            hits = scan_text(case, [fam], relaxed=True)
            if not any(h['family'] == fam['id'] for h in hits):
                gaps.append({'family': fam['id'], 'case': case,
                             'reason': '回归用例未被本族命中，尺子失灵或用例登记有误'})
    return gaps, total


def self_test():
    """共享内核自测：echo 收窄／回退／四族基本能力／回归用例自检。

    两个消费者（check_shape_families.py、check_regression.py）都 import 本模块，
    自测放内核里，避免维护第二套尺子测试实现。
    """
    echo = [{'id': 'E', 'label': '顶针', 'kind': 'echo',
             'scope': 'dialogue', 'min_shared': 3}]
    yes = scan_text('“就一枚？”\n“就一枚。”', echo)
    no_report = scan_text('“十五瓶。”\n“十五瓶。”', echo)
    no_ask = scan_text('“留两瓶。”\n“留两瓶？”', echo)
    legacy = [dict(echo[0], require_question_lead=False)]
    back = scan_text('“十五瓶。”\n“十五瓶。”', legacy)
    bal = scan_text('甲不挑乙，乙不挑甲。',
                    [{'id': 'B', 'kind': 'balanced', 'scope': 'dialogue'}])
    aphi_fam = [{'id': 'A', 'kind': 'aphorism', 'scope': 'dialogue'}]
    aphi_hit = sum(len(scan_text(c, aphi_fam)) for c in (
        '纸在你手里，话就在你嘴里。',
        '活不挑人，人挑不了路。',
        '路是走熟的不是好熟的。',
        '你陪的不是笑，是刀。'))
    aphi_benign = scan_text('“这不是临时凑的。”', aphi_fam)
    aphi_benign2 = scan_text('“他不是从镇上来的。”', aphi_fam)
    syn = scan_text('没有人答。\n也没有答。\n她没有答。',
                    [{'id': 'S', 'kind': 'synonym', 'scope': 'line',
                      'markers': ['答'], 'min_hits': 3}])
    rx = scan_text('任意一句。',
                   [{'id': 'R', 'kind': 'regex', 'scope': 'line', 'regex': '任意'}])
    reg = [{'id': 'E2', 'kind': 'echo', 'scope': 'dialogue', 'min_shared': 3,
            'regression_cases': ['“就一枚？”\n“就一枚。”']},
           {'id': 'A2', 'kind': 'aphorism', 'scope': 'dialogue',
            'regression_cases': ['纸在你手里，话就在你嘴里。',
                                 '路是走熟的不是好熟的。']}]
    gaps, total = check_regression_cases(reg)
    ok = (len(yes) == 1 and not no_report and not no_ask and len(back) == 1
          and len(bal) == 1 and len(syn) == 3 and len(rx) == 1
          and aphi_hit == 4 and not aphi_benign and not aphi_benign2
          and not gaps and total == 3)
    print(f'SELF-TEST 问句回声={len(yes)} 陈述噪声={len(no_report)}/{len(no_ask)} '
          f'回退旧行为={len(back)} balanced={len(bal)} aphorism={aphi_hit}/4 '
          f'良性误报={len(aphi_benign)}/{len(aphi_benign2)} synonym={len(syn)} '
          f'regex={len(rx)} 用例GAP={len(gaps)}/{total}', file=sys.stderr)
    return 0 if ok else 1


if __name__ == '__main__':
    if '--self-test' in sys.argv or len(sys.argv) == 1:
        sys.exit(self_test())
    print('shape_families.py 是共享内核，只提供 --self-test', file=sys.stderr)
    sys.exit(4)
