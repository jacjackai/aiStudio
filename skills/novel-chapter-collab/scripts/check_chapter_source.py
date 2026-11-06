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

rc: 0=通过  2=本地与来源不一致  3=找不到合规草稿  4=不是完整草稿  5=gh/网络错误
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


def pick_comment(comments, chapter, comment_id):
    if comment_id:
        for c in comments:
            if str(c.get('id')) == str(comment_id):
                return c
        raise SystemExit(f'找不到评论 {comment_id}')
    usable = []
    for c in comments:
        body = c.get('body') or ''
        if '[gpt]' not in body[:80] and 'QODER_PLAN_BEGIN' not in body:
            continue
        try:
            prose, n = extract_draft(body, chapter)
        except DraftError:
            continue
        usable.append((c.get('updated_at') or c.get('created_at') or '', c, prose, n))
    if not usable:
        raise SystemExit(f'issue 内找不到第 {int(chapter):02d} 章的完整草稿（标题+正文+六列对照表）')
    usable.sort(key=lambda x: x[0])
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
                    help='交付须含「## 交稿自查」栏（v9-04 起的章节启用；旧章复验不加）')
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument('--extract', action='store_true', help='从评论逐字提取并写本地文件+sidecar')
    g.add_argument('--stdout', action='store_true', help='只打印提取正文，不写文件')
    g.add_argument('--check', action='store_true', help='核对本地文件与最新草稿逐字一致')
    g.add_argument('--mark-verified', action='store_true', help='核对通过后把 sidecar 标为 verified')
    a = ap.parse_args()

    chapter = a.chapter
    if not chapter:
        m = re.search(r'第\s*0*(\d{1,4})\s*章', a.path or '')
        if not m:
            raise SystemExit('无法从路径推断章号，请加 --chapter')
        chapter = int(m.group(1))

    comments = gh_comments(a.repo, a.issue)
    c = pick_comment(comments, chapter, a.comment_id)
    body = c.get('body') or ''
    if not SELFCHECK_RE.search(body):
        if a.require_selfcheck:
            print('不是完整交付: 缺「## 交稿自查」栏（C1—C5 五条必答）', file=sys.stderr)
            sys.exit(4)
        print('WARN 该评论缺「## 交稿自查」栏（旧章可忽略；v9-04 起须加 --require-selfcheck）',
              file=sys.stderr)
    try:
        prose, n = extract_draft(c.get('body') or '', chapter)
    except DraftError as e:
        print(f'不是完整草稿: {e}', file=sys.stderr)
        sys.exit(4)
    if n < a.min_chars:
        print(f'正文过短: {n} < {a.min_chars}', file=sys.stderr)
        sys.exit(4)
    src_sha = sha(prose)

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
