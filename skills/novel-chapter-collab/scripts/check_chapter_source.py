#!/usr/bin/env python3
"""来源闸：只允许把 ChatGPT 的完整草稿逐字转载进 manuscript。

完整草稿判据（缺一即拒）：
1. issue 评论内有 QODER_PLAN 块；
2. 块内有章标题行「# 第NN章　标题」；
3. 块内有「## 六列对照表」。
另要求正文去空白字符数 >= --min-chars（默认 1500），防止只贴标题或片段。

用法：
  check_chapter_source.py --issue 19 --chapter 1 --extract manuscript/第一卷/第01章.md
  check_chapter_source.py --issue 19 --chapter 1 --check   manuscript/第一卷/第01章.md
  check_chapter_source.py --issue 19 --chapter 1 --mark-verified manuscript/第一卷/第01章.md
  check_chapter_source.py --issue 19 --chapter 1 --stdout
  check_chapter_source.py --issue 25 --chapter 3 --validate-delivery

交付格式校验（--validate-delivery，issue #25 裁决 P3，2026-11-08）：
  硬闸（rc 2）：
    1. 六列对照表每行恰为 6 个逻辑单元格，首尾竖线齐全（转义竖线不切分）；
    2. 交稿自查里的原文引文锚点「L行号「片段」」须在正文逐字存在且行号一致；
       缺失或行号不符硬失败；同一片段多处命中无法唯一定位时只报歧义，交人工裁定。
    3. 人物核对段（随 --require-selfcheck 对 v9-04 起生效）：须存在、≥2 行、
       每行 5 格、落点「L行号「原文」」命中正文、差异栏非占位。
  报告项（不拦稿）：
    4. 对话任务单声明的纯台词区间与正文行号对账（近似台词行统计，不作硬闸）；
    5. 旧稿兼容诊断：写手自报字数与本机去空白读数对账。新稿不填自报字数
       （交稿自查只写「以机检结果为准」），该项不进入新稿交付、不构成检查项。
  表格解析：转义竖线 `\\|` 不切分；表头后须紧跟同格数的分隔行（`|---|`）。
  锚点约定：行号必须紧邻引文（`L12「…」`／`L12：「…」`／`第12行「…」`）；行号与引文
  之间夹了说明文字的不视为锚点，不参与校验。C1—C7 任一条内的锚点都参与校验。

rc: 0=通过  2=本地与来源不一致／交付格式硬闸未过  3=找不到合规草稿  4=不是完整草稿  5=gh/网络错误
"""
import argparse
import datetime as dt
import difflib
import hashlib
import json
import os
import re
import subprocess
import sys

DEFAULT_REPO = 'jacjackai/gpt-novel'
TITLE_RE = re.compile(r'^#\s*第\s*0*(\d{1,4})\s*章[　\s：]+(.+?)\s*$')
# 写手机读交付标记（敲门模板：「[gpt]｜DONE 任务号」）——卡制提取的正文下边界（2026-11-11 rw01 实测补）
DONE_MARK_RE = re.compile(r'^\[(?:gpt|chatgpt)\]\s*｜\s*DONE\b')
TABLE_RE = re.compile(r'^##\s*六列对照表.*$', re.M)
SELFCHECK_RE = re.compile(r'^##\s*交稿自查', re.M)
H2_RE = re.compile(r'^##\s+')


class DraftError(Exception):
    pass


def gh_comments(repo, issue):
    try:
        raw = subprocess.check_output(
            ['gh', 'api', f'repos/{repo}/issues/{issue}/comments?per_page=100',
             '--paginate', '--slurp'],
            text=True, stderr=subprocess.PIPE)
    except subprocess.CalledProcessError as e:
        raise SystemExit(f'gh api 失败: {e.stderr.strip()}')
    pages = json.loads(raw)
    out = []
    for page in pages:
        out.extend(page)
    return out


def extract_draft(body, chapter):
    begin = body.find('QODER_PLAN_BEGIN')
    end = body.find('QODER_PLAN_END')
    block = body[begin + len('QODER_PLAN_BEGIN'):end] if begin >= 0 and end > begin else body
    if not TABLE_RE.search(block):
        raise DraftError('缺「## 六列对照表」：判点/方案不是完整草稿')
    lines = block.splitlines()
    candidates = []
    for i, line in enumerate(lines):
        m = TITLE_RE.match(line.strip())
        if m and int(m.group(1)) == int(chapter):
            candidates.append(i)
    if not candidates:
        raise DraftError(f'缺「# 第{int(chapter):02d}章　标题」正文标题行')
    best = None
    for i in candidates:
        stop = len(lines)
        for j in range(i + 1, len(lines)):
            if H2_RE.match(lines[j]) or lines[j].strip() == 'QODER_PLAN_END':
                stop = j
                break
        prose = '\n'.join(lines[i:stop]).strip('\n')
        prose = '\n'.join(l for l in prose.splitlines() if not l.strip().startswith('```'))
        plines = prose.splitlines()
        while plines and (not plines[-1].strip()
                          or re.fullmatch(r'[-*_]{3,}', plines[-1].strip())):
            plines.pop()
        prose = '\n'.join(plines)
        n = len(re.sub(r'(?a:\s)', '', prose))
        if best is None or n > best[0]:
            best = (n, prose)
    if best is None or best[0] < 1500:
        raise DraftError('正文过短，疑似片段或方案')
    return best[1], best[0]


def extract_card_draft(body, chapter, min_chars=1500):
    """卡制模式（2026-11-09 qoder 复盘⑤，章节卡改制配套）：交付评论＝裸正文。
    定位「# 第NN章」标题行，取到 RECEIPT: DONE（不含）或下一个二级标题或结尾；
    剥离代码围栏行与尾部分隔线。"""
    lines = body.splitlines()
    idx = None
    for i, line in enumerate(lines):
        m = TITLE_RE.match(line.strip())
        if m and int(m.group(1)) == int(chapter):
            idx = i
            break
    if idx is None:
        raise DraftError(f'缺「# 第{int(chapter):02d}章　标题」正文标题行')
    stop = len(lines)
    for j in range(idx + 1, len(lines)):
        stripped = lines[j].strip()
        if re.fullmatch(r'RECEIPT:\s*DONE', stripped) or DONE_MARK_RE.match(stripped):
            stop = j
            break
        if H2_RE.match(lines[j]):
            stop = j
            break
    prose = '\n'.join(lines[idx:stop]).strip('\n')
    prose = '\n'.join(l for l in prose.splitlines() if not l.strip().startswith('```'))
    plines = prose.splitlines()
    while plines and (not plines[-1].strip()
                      or re.fullmatch(r'[-*_]{3,}', plines[-1].strip())):
        plines.pop()
    prose = '\n'.join(plines)
    n = len(re.sub(r'(?a:\s)', '', prose))
    if n < min_chars:
        raise DraftError(f'正文过短（去空白 {n} < {min_chars}），疑似片段或方案')
    return prose, n


TABLE_HEAD_RE = re.compile(r'^##\s*六列(?:对照)?表.*$')
COLUMNS = 6
CELL_SEP_RE = re.compile(r'^:?-+:?$')
ANCHOR_RE = re.compile(r'(?:L|第)\s*(\d{1,4})\s*行?\s*[：:]?\s*[「“]([^」”\n]{1,80})[」”]')
INTERVAL_RE = re.compile(r'\bL(\d{1,4})\s*[—–\-~～至]\s*L?(\d{1,4})')
SELFCHECK_HEAD_RE = re.compile(r'^##\s*交稿自查.*$')
SELFCHECK_WORD_RE = re.compile(r'(\d{3,5})\s*字')
VOICE_HEAD_RE = re.compile(r'^##\s*人物核对')
VOICE_COLUMNS = 5
VOICE_PLACEHOLDER = {'', '无', '无差异', '无区别', '相同', '一样', '已区分', '不适用', '待定', '待补', '—', '-', '/'}


def section_slice(lines, head_re):
    """返回首个匹配标题下的行（到下一个二级标题或结尾）。"""
    for i, line in enumerate(lines):
        if head_re.match(line.strip()):
            end = len(lines)
            for j in range(i + 1, len(lines)):
                if H2_RE.match(lines[j]):
                    end = j
                    break
            return lines[i + 1:end]
    return []


def _split_pipes(s):
    """按未转义竖线切分：反斜杠为奇数个时竖线属于内容（`\\|`）。"""
    cells, buf, backslashes = [], [], 0
    for ch in s:
        if ch == '|' and backslashes % 2 == 0:
            cells.append(''.join(buf))
            buf = []
            backslashes = 0
            continue
        buf.append(ch)
        backslashes = backslashes + 1 if ch == '\\' else 0
    cells.append(''.join(buf))
    return cells


def split_cells(line):
    """按未转义竖线切分，返回 (cells, 首竖线, 尾竖线)。"""
    s = line.strip()
    leading = s.startswith('|')
    # 尾竖线被转义（`...\|`）时不计为表格边线；按连续反斜杠奇偶判定。
    trailing = s.endswith('|')
    if trailing:
        run = 0
        for ch in reversed(s[:-1]):
            if ch != '\\':
                break
            run += 1
        if run % 2 == 1:
            trailing = False
    inner = s[1:] if leading else s
    if trailing:
        inner = inner[:-1]
    return [c.strip() for c in _split_pipes(inner)], leading, trailing


def validate_table(lines):
    rows = section_slice(lines, TABLE_HEAD_RE)
    if not rows:
        return False, ['缺「## 六列对照表」节']
    # 不按首竖线过滤：缺首竖线的畸形行也必须进校验，否则会被静默跳过
    data = [r for r in rows if '|' in r]
    if not data:
        return False, ['六列对照表无表格行']
    problems = []
    header_seen = False
    header_cells = 0
    sep_seen = False
    checked = 0
    pending_sep = False
    for row in data:
        cells, leading, trailing = split_cells(row)
        if not leading or not trailing:
            where = '首' if not leading else '尾'
            problems.append(f'缺{where}竖线：{row.strip()[:40]}')
        is_sep = bool(cells) and all(CELL_SEP_RE.match(c) for c in cells)
        if is_sep:
            if not header_seen:
                problems.append(f'分隔行出现在表头之前：{row.strip()[:40]}')
            elif not pending_sep:
                problems.append(f'多余分隔行：{row.strip()[:40]}')
            elif len(cells) != header_cells:
                problems.append(f'分隔行 {len(cells)} 格（应 {header_cells}）：{row.strip()[:40]}')
            sep_seen = True
            pending_sep = False
            continue
        if not header_seen:
            header_seen = True
            header_cells = len(cells)
            pending_sep = True
            if len(cells) != COLUMNS:
                problems.append(f'表头 {len(cells)} 格（应 {COLUMNS}）')
            continue
        if pending_sep:
            problems.append(f'表头后缺分隔行：{row.strip()[:40]}')
            pending_sep = False
        checked += 1
        if len(cells) != COLUMNS:
            problems.append(f'{len(cells)} 格（应 {COLUMNS}）：{row.strip()[:40]}')
    if not checked:
        problems.append('无数据行')
    if pending_sep:
        problems.append('表头后缺分隔行')
    if not problems:
        return True, [f'表头＋分隔行＋{checked} 行数据行均为 {COLUMNS} 格且首尾竖线完整']
    return False, problems


def validate_anchors(body_lines, plines):
    """交稿自查里的「L行号「片段」」锚点：逐字存在且行号一致。"""
    section = section_slice(body_lines, SELFCHECK_HEAD_RE)
    anchors = []
    for line in section:
        for m in ANCHOR_RE.finditer(line):
            anchors.append((int(m.group(1)), m.group(2)))
    ok, hard, soft = True, [], []
    for declared, frag in anchors:
        if 0 < declared <= len(plines) and frag in plines[declared - 1]:
            continue
        hits = [i + 1 for i, text in enumerate(plines) if frag in text]
        if not hits:
            ok = False
            hard.append(f'L{declared}「{frag[:24]}」在正文中找不到（疑似跨行拼接或改写）')
        elif len(hits) == 1:
            ok = False
            hard.append(f'L{declared}「{frag[:24]}」行号不符：实际在 L{hits[0]}')
        else:
            soft.append(f'L{declared}「{frag[:24]}」多处命中（L{hits[0]}…），歧义交人工裁定')
    detail = hard + soft
    if not anchors:
        detail = ['交稿自查无锚点（未写「L行号「原文」」或本章无引文）']
    elif not detail:
        detail = [f'{len(anchors)} 处锚点逐字命中且行号一致']
    return ok, detail, len(anchors), len(soft)


def dialogue_lines(plines, start, end):
    lo, hi = max(1, start), min(len(plines), end)
    spans = [l for l in plines[lo - 1:hi] if l.strip()]
    spoken = [l for l in spans if '“' in l or '「' in l]
    return len(spoken), len(spans)


def validate_intervals(body_lines, plines):
    section = section_slice(body_lines, re.compile(r'^##\s*对话任务单')) + \
        section_slice(body_lines, SELFCHECK_HEAD_RE)
    reports, seen = [], set()
    for line in section:
        if '纯台词' not in line:
            continue
        for m in INTERVAL_RE.finditer(line):
            a, b = int(m.group(1)), int(m.group(2))
            if a > b:
                a, b = b, a
            if (a, b) in seen:
                continue
            seen.add((a, b))
            got, total = dialogue_lines(plines, a, b)
            note = f'声明 L{a}—L{b}；区间内台词行 {got}/{total}'
            before = [l for l in plines[max(1, a - 5):a - 1] if l.strip()]
            if before and all('“' in l or '「' in l for l in before):
                note += f'；紧邻前文 L{max(1, a - 5)}—L{a - 1} 也全是台词行，起点可能偏低，请人工核对'
            reports.append(note)
    return reports


def validate_voice_section(body_lines, plines):
    """人物核对段：段存在、≥2 行、每行 5 格、落点锚点命中正文、差异栏非占位。"""
    section = section_slice(body_lines, VOICE_HEAD_RE)
    if not section:
        return False, ['缺「## 人物核对」段（每个有台词的具名人物一行）']
    rows = []
    for line in section:
        s = line.strip()
        if not s.startswith('|'):
            continue
        cells, _, _ = split_cells(s)
        if all(CELL_SEP_RE.match(c) for c in cells):
            continue
        rows.append((s, cells))
    if not rows:
        return False, ['人物核对段无表格行']
    header, data = rows[0], rows[1:]
    problems = []
    if len(header[1]) != VOICE_COLUMNS:
        problems.append(f'表头 {len(header[1])} 格（应 {VOICE_COLUMNS}）')
    if len(data) < 2:
        problems.append(f'数据行 {len(data)} 行（应 ≥2：至少两位具名人物）')
    for n, (raw, cells) in enumerate(data, 1):
        if len(cells) != VOICE_COLUMNS:
            problems.append(f'第 {n} 行 {len(cells)} 格（应 {VOICE_COLUMNS}）：{raw[:40]}')
            continue
        who, _anchor, spot, diff, _verdict = cells
        if not who:
            problems.append(f'第 {n} 行缺人物名')
        anchors = [(int(m.group(1)), m.group(2)) for m in ANCHOR_RE.finditer(spot)]
        if not anchors:
            problems.append(f'第 {n} 行落点无「L行号「原文」」锚点')
        for declared, frag in anchors:
            if 0 < declared <= len(plines) and frag in plines[declared - 1]:
                continue
            problems.append(f'第 {n} 行 L{declared}「{frag[:20]}」未命中正文或行号不符')
        if diff.strip(' 　。；;，,') in VOICE_PLACEHOLDER:
            problems.append(f'第 {n} 行差异栏为占位（须写至少一项句法差异）')
    if not problems:
        return True, [f'{len(data)} 行人物核对：锚点命中、差异栏非占位']
    return False, problems


def validate_delivery(body, chapter, plines, n, comment_id, require_voice=False):
    print(f'== DELIVERY VALIDATION comment={comment_id} chapter={chapter}')
    body_lines = body.splitlines()
    hard_fail = False
    ok, detail = validate_table(body_lines)
    print(f'[{"PASS" if ok else "FAIL"}] 六列对照表格数')
    for d in detail:
        print('   ' + d)
    hard_fail |= not ok

    ok, detail, count, ambiguous = validate_anchors(body_lines, plines)
    print(f'[{"PASS" if ok else "FAIL"}] 原文引文锚点（{count} 处）')
    for d in detail:
        print('   ' + d)
    hard_fail |= not ok

    if require_voice:
        ok, detail = validate_voice_section(body_lines, plines)
        print(f'[{"PASS" if ok else "FAIL"}] 人物核对段')
        for d in detail:
            print('   ' + d)
        hard_fail |= not ok

    reports = validate_intervals(body_lines, plines)
    print('[报告] 纯台词区间对账（不拦稿）')
    for r in reports or ['未声明纯台词区间']:
        print('   ' + r)

    section = section_slice(body_lines, SELFCHECK_HEAD_RE)
    reported = [int(x) for line in section for x in SELFCHECK_WORD_RE.findall(line)]
    print('[报告·旧稿兼容] 字数自报对账（新稿不填自报字数；字数只认机检）')
    if reported:
        last = reported[-1]
        print(f'   旧稿自报 {last}；本机去空白 {n}' +
              ('（一致）' if last == n else '（不一致，以本机为准）') +
              '；仅旧稿诊断，不进入新稿交付')
    else:
        print('   未自报字数（新稿口径）')
    print('RESULT: ' + ('FAIL（交付格式硬闸未过）' if hard_fail else 'PASS（报告项见上）'))
    return 2 if hard_fail else 0


def normalize(text):
    lines = [l.rstrip() for l in text.replace('\r\n', '\n').split('\n')]
    out = []
    blanks = 0
    for l in lines:
        if l == '':
            blanks += 1
            if blanks > 2:
                continue
        else:
            blanks = 0
        out.append(l)
    return '\n'.join(out).strip('\n') + '\n'


def sha(text):
    return hashlib.sha256(normalize(text).encode('utf-8')).hexdigest()


def pick_comment(comments, chapter, comment_id, card_mode=False):
    if comment_id:
        for c in comments:
            if str(c.get('id')) == str(comment_id):
                return c
        raise SystemExit(f'找不到评论 {comment_id}')
    usable = []
    for c in comments:
        body = c.get('body') or ''
        if card_mode:
            # 卡制模式：裸正文交付——含「# 第NN章」标题行即可（交付评论可能以
            # PATCH/定点修正段开头，正文在 `---` 之后；前置前缀过滤会把这类
            # 评论整体跳过，导致 fallback 到旧脊椎同章号评论——2026-11-11 实测）。
            # 是否真含本章标题行由 extract_card_draft 判定。
            try:
                prose, n = extract_card_draft(body, chapter)
            except DraftError:
                continue
            usable.append((c.get('updated_at') or c.get('created_at') or '', c, prose, n))
            continue
        # 写手标记白名单：本仓 gpt 席历史用 [gpt]，gen 系网页会话用 [chatgpt]
        # （2026-11-11 实测口径）；两者都认，避免同型前缀过滤漏掉现役交付。
        if ('[gpt]' not in body[:80] and '[chatgpt]' not in body[:80]
                and 'QODER_PLAN_BEGIN' not in body):
            continue
        try:
            prose, n = extract_draft(body, chapter)
        except DraftError:
            continue
        usable.append((c.get('updated_at') or c.get('created_at') or '', c, prose, n))
    if not usable:
        miss = '裸正文卡（含 # 第NN章 标题行）' if card_mode else '标题+正文+六列对照表'
        raise SystemExit(f'issue 内找不到第 {int(chapter):02d} 章的完整草稿（{miss}）')
    usable.sort(key=lambda x: x[0])
    if len(usable) > 1:
        # 多候选：自动选最新，但把候选亮出来供人工复核（2026-11-11 实测
        # 静默 fallback 曾错抓旧脊椎评论；显式指定用 --comment-id）。
        print('多候选同章号评论（已自动选最新；如需指定用 --comment-id）：', file=sys.stderr)
        for ts, c, _, _n in usable[-3:]:
            print(f"  id={c.get('id')} {ts} {(c.get('body') or '')[:40]!r}", file=sys.stderr)
    return usable[-1][1]


def sidecar_path(path):
    root, _ = os.path.splitext(path)
    return root + '.source.json'


def read_sidecar(path):
    p = sidecar_path(path)
    if not os.path.exists(p):
        return {}
    return json.load(open(p, encoding='utf-8'))


def write_sidecar(path, data):
    with open(sidecar_path(path), 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write('\n')


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('path', nargs='?', help='本地章节文件（--stdout 时可省）')
    ap.add_argument('--issue', type=int, required=True)
    ap.add_argument('--chapter', type=int, default=0, help='章号；缺省从文件名推断')
    ap.add_argument('--repo', default=DEFAULT_REPO)
    ap.add_argument('--comment-id', default=None)
    ap.add_argument('--min-chars', type=int, default=1500)
    ap.add_argument('--require-selfcheck', action='store_true',
                    help='交付须含「## 交稿自查」栏（C1—C7）与「## 人物核对」段（v9-04 起的章节启用；旧章复验不加）')
    ap.add_argument('--card', action='store_true',
                    help='卡制模式（章节卡改制）：交付＝裸正文评论（# 第NN章 起头，至 RECEIPT: DONE/二级标题/结尾）；'
                         '与 --validate-delivery/--require-selfcheck 互斥（旧制格式闸随五件套退役）')
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument('--extract', action='store_true', help='从评论逐字提取并写本地文件+sidecar')
    g.add_argument('--stdout', action='store_true', help='只打印提取正文，不写文件')
    g.add_argument('--check', action='store_true', help='核对本地文件与最新草稿逐字一致')
    g.add_argument('--mark-verified', action='store_true', help='核对通过后把 sidecar 标为 verified')
    g.add_argument('--validate-delivery', action='store_true',
                   help='交付格式校验：六列表格数＋引文锚点＋人物核对段硬闸，纯台词区间与字数对账只报告')
    a = ap.parse_args()

    chapter = a.chapter
    if not chapter:
        m = re.search(r'第\s*0*(\d{1,4})\s*章', a.path or '')
        if not m:
            raise SystemExit('无法从路径推断章号，请加 --chapter')
        chapter = int(m.group(1))

    comments = gh_comments(a.repo, a.issue)
    if a.card and (a.validate_delivery or a.require_selfcheck):
        raise SystemExit('--card 与 --validate-delivery/--require-selfcheck 互斥（旧制格式闸已退役）')
    c = pick_comment(comments, chapter, a.comment_id, card_mode=a.card)
    body = c.get('body') or ''
    if not a.card and not SELFCHECK_RE.search(body):
        if a.require_selfcheck:
            print('不是完整交付: 缺「## 交稿自查」栏（C1—C7 七条必答）', file=sys.stderr)
            sys.exit(4)
        print('WARN 该评论缺「## 交稿自查」栏（旧章可忽略；v9-04 起须加 --require-selfcheck）',
              file=sys.stderr)
    try:
        if a.card:
            prose, n = extract_card_draft(body, chapter, min_chars=a.min_chars)
        else:
            prose, n = extract_draft(body, chapter)
    except DraftError as e:
        print(f'不是完整草稿: {e}', file=sys.stderr)
        sys.exit(4)
    if n < a.min_chars:
        print(f'正文过短: {n} < {a.min_chars}', file=sys.stderr)
        sys.exit(4)
    src_sha = sha(prose)

    if a.validate_delivery:
        sys.exit(validate_delivery(c.get('body') or '', chapter,
                                   prose.splitlines(), n, c.get('id'),
                                   require_voice=a.require_selfcheck))

    if a.stdout:
        print(prose)
        return

    if not a.path:
        raise SystemExit('需要本地章节路径')

    meta = {
        'author': 'chatgpt',
        'repo': a.repo,
        'issue': a.issue,
        'comment_id': c.get('id'),
        'comment_created_at': c.get('created_at'),
        'comment_updated_at': c.get('updated_at'),
        'source_sha256': src_sha,
        'source_chars_no_ws': n,
    }

    if a.extract:
        os.makedirs(os.path.dirname(os.path.abspath(a.path)), exist_ok=True)
        with open(a.path, 'w', encoding='utf-8') as f:
            f.write(normalize(prose))
        meta.update({'local_sha256': src_sha, 'extracted_at':
                     dt.datetime.now(dt.timezone.utc).isoformat(),
                     'status': 'pending', 'verified_at': None, 'verified_by': None})
        write_sidecar(a.path, meta)
        print(json.dumps(meta, ensure_ascii=False))
        print(f'EXTRACT OK {a.path} chars={n} comment={c.get("id")}')
        return

    local = open(a.path, encoding='utf-8').read()
    local_sha = sha(local)
    ok = local_sha == src_sha
    if not ok:
        diff = list(difflib.unified_diff(
            normalize(prose).splitlines(), normalize(local).splitlines(),
            fromfile=f'chatgpt-comment-{c.get("id")}', tofile=a.path, lineterm='', n=2))
        print('\n'.join(diff[:40]), file=sys.stderr)
        print(f'SOURCE MISMATCH local={local_sha[:16]} source={src_sha[:16]}', file=sys.stderr)
        sys.exit(2)

    if a.mark_verified:
        old = read_sidecar(a.path)
        old.update(meta)
        old.update({'local_sha256': local_sha, 'status': 'verified',
                    'verified_at': dt.datetime.now(dt.timezone.utc).isoformat(),
                    'verified_by': 'qoder'})
        write_sidecar(a.path, old)
        print(f'MARK VERIFIED {a.path}')
    print(json.dumps({**meta, 'local_sha256': local_sha, 'match': True},
                     ensure_ascii=False))
    print(f'SOURCE OK {a.path} comment={c.get("id")}')


if __name__ == '__main__':
    main()
