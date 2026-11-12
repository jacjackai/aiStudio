#!/usr/bin/env python3
"""姓名预检：正文只许用现行名，旧名／全名／同音错字命中即拦。

通用性（2026-11-12）：本脚本不内置任何作品旧名表。废名清单由各书自报，
经 --config 或 --forbid 传入；未配置时打 WARN 且 rc 0，**不把空扫当作检查通过**。
与生产技能 §3.5「退役名清单只写在验收变量，脚本不内置作品专名」对齐。

配置格式：纯文本，每行一个词；以 # 开头的行为注释，空行忽略。

用法：
  check_names.py <manuscript 目录或 .md 文件...> --config <书>/废名清单.txt
  check_names.py <章节.md...> --forbid 某旧名,某别名 --json
  check_names.py --self-test
rc：0=干净（含「未配置」但带 WARN）  2=命中  3=路径／配置错  4=用法错
"""
import argparse
import json
import os
import sys
import tempfile


def iter_files(paths):
    for p in paths:
        if os.path.isdir(p):
            for root, _, names in os.walk(p):
                for n in sorted(names):
                    if n.endswith('.md'):
                        yield os.path.join(root, n)
        elif p.endswith('.md') and os.path.isfile(p):
            yield p


def scan_line(line, terms):
    hits = []
    for t in terms:
        start = 0
        while True:
            i = line.find(t, start)
            if i < 0:
                break
            hits.append((i, i + len(t), t))
            start = i + len(t)
    hits.sort(key=lambda x: (x[0], -(x[1] - x[0])))
    out, last_end = [], -1
    for s, e, t in hits:
        if s >= last_end:
            out.append((s, e, t))
            last_end = e
    return out


def load_terms(config, forbid):
    terms = []
    if config:
        try:
            with open(config, encoding='utf-8') as f:
                for line in f:
                    w = line.strip()
                    if w and not w.startswith('#'):
                        terms.append(w)
        except OSError as e:
            return None, f'废名清单读不到：{config}（{e}）'
    terms += [x.strip() for x in forbid.split(',') if x.strip()]
    return sorted(set(terms), key=len, reverse=True), None


def run(paths, config, forbid, as_json):
    terms, err = load_terms(config, forbid)
    if err:
        print(err, file=sys.stderr)
        return 3
    configured = bool(terms)
    if not configured:
        print('WARN 未配置废名清单（--config / --forbid）；本次未做废名检查，'
              'rc 0 不代表检查通过', file=sys.stderr)

    files = list(iter_files(paths))
    if not files:
        missing = [p for p in paths if not os.path.exists(p)]
        if missing:
            print(f'路径不存在：{", ".join(missing)}', file=sys.stderr)
            return 3
        print('没有可读的 .md 文件（目录为空，视为通过）')

    findings = []
    for path in files:
        with open(path, encoding='utf-8') as f:
            for no, line in enumerate(f, 1):
                for s, e, t in scan_line(line, terms):
                    ctx = line[max(0, s - 18):min(len(line), e + 18)].strip()
                    findings.append({'file': path, 'line': no, 'term': t, 'context': ctx})

    if as_json:
        print(json.dumps({'ok': not findings, 'configured': configured,
                          'terms': len(terms), 'files': files, 'findings': findings},
                         ensure_ascii=False))
    else:
        for f in findings:
            print(f"{f['file']}:{f['line']}: 「{f['term']}」 … {f['context']}")
        print(f'扫描 {len(files)} 个文件，废名词 {len(terms)} 个，命中 {len(findings)} 处')
    return 2 if findings else 0


def self_test():
    d = tempfile.mkdtemp(prefix='check_names_')
    chapter = os.path.join(d, '第01章.md')
    cfg = os.path.join(d, 'retired.txt')
    with open(chapter, 'w', encoding='utf-8') as f:
        f.write('# 第01章　测试\n\n旧名出现在这一行。\n\n正常句子。\n')
    with open(cfg, 'w', encoding='utf-8') as f:
        f.write('# 本书废名清单\n旧名\n\n')
    a = run([chapter], cfg, '', True)
    b = run([chapter], None, '', True)
    c = run([chapter], cfg, '另一个词', True)
    print(f'SELF-TEST 命中 rc={a}（期望 2）／未配置 rc={b}（期望 0）／'
          f'叠加 --forbid rc={c}（期望 2）', file=sys.stderr)
    return 0 if (a, b, c) == (2, 0, 2) else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('paths', nargs='*', help='manuscript 目录或章节 .md')
    ap.add_argument('--config', default='', help='作品层废名清单文件（每行一词）')
    ap.add_argument('--forbid', default='', help='额外废名词，逗号分隔')
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not a.paths:
        print('用法错：至少给一个目录或 .md 文件', file=sys.stderr)
        return 4
    return run(a.paths, a.config, a.forbid, a.json)


if __name__ == '__main__':
    sys.exit(main())
