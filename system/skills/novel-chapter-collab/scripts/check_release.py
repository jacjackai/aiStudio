#!/usr/bin/env python3
"""check_release.py — 收官交付清单（2026-11-13，P2-6）

要阻止的缺陷：版本状态并存、成果只在本地、偏离无人追认、独立判词无记录、
全口径读数缺项，而收官交付定义里没有这几项。

五项只读检查，缺项报 GAP；**只报 GAP，不判退正文、不改任何文件**。
与 system/COLLAB.md 回执协议衔接，不新增席位、不新增写手交付物。

  ① 版本状态声明唯一   project/STATUS.md 存在且不含「候选／待裁决／待作者裁定／待定」
  ② 远端同步           git 有 upstream 且 @{u}..HEAD 为 0
  ③ 偏离追认           --deviations JSON 每条 acknowledged 为真
  ④ 独立判词记录       --verdict 须具五要素：独立判词标记／来源／判词人／未参与声明／日期；
                        含演练占位、自评通过、待独立判词等字样一律报 GAP（**不放宽 B 口径**）
  ⑤ 全口径读数         --readings 为 measure_prose.py --out 的纯 JSON，五项与同比齐全；
                        另兼容 --json 原始「人类报告＋末行 JSON」混合流（G1 接通契约）

通用性：项目路径、判词、读数、偏离清单全部经参数传入，脚本不内置任何作品
专名或路径。任何一项未配置时显式报「未配置」，**不得假装检查通过**。

**2026-11-13 接通契约修订（G1／G2）**：④ 原只查「独立判词」「来源」两个词，
一份自称占位的演练文件即可让收官前置通过；现加要素校验与占位拒绝，工具层
只能验形式，判词人是否真正独立仍由收官判词卡裁定。⑤ 原要求纯 JSON，而
measure_prose.py --json 输出是混合流，两个同批工具直接接不上；现两边都通。

用法：
  check_release.py --project <书目录> [--repo <git仓库>] [--verdict <判词.md>] \
      [--readings <读数.json>] [--deviations <偏离.json>] [--json]
  check_release.py --self-test
rc：0=五项全齐；1=有 GAP；2=参数/格式错；3=文件错
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys
import tempfile

UNDECIDED_WORDS = ('候选', '待裁决', '待作者裁定', '待定')
READING_FIELDS = ('dialogue_weight', 'rounds_per_kchar', 'avg_para_len',
                  'dialogue_start_pct', 'weight_variance')
VERDICT_REQUIRED = ('独立判词', '来源', '判词人')
INDEPENDENCE_RE = re.compile(r'未参与|非施工方|未参加|未介入')
DATE_RE = re.compile(r'20\d{2}\s*[-/年.]\s*\d{1,2}\s*[-/月.]\s*\d{1,2}|20\d{6}')
PLACEHOLDER_RE = re.compile(
    r'演练占位|占位文件|仅供验证|不构成.{0,12}判词|不是.{0,10}判词|'
    r'待独立判词|自评通过|MOCK|mock')


def gap(kind, text):
    return {'kind': kind, 'text': text}


def check_version(project):
    p = os.path.join(project, 'STATUS.md')
    if not os.path.isfile(p):
        return [gap('VERSION_MISSING', f'缺版本状态声明：{p}')]
    with open(p, encoding='utf-8') as f:
        text = f.read()
    out = []
    hits = [w for w in UNDECIDED_WORDS if w in text]
    if hits:
        out.append(gap('VERSION_UNDECIDED', f'版本状态仍含未裁决字样：{hits}'))
    # 目录级核对：存在多份完整卷时，STATUS 必须逐一点名其状态。
    # 只查「未裁决字样」会漏掉「声明 rw 唯一、但新稿目录根本没被提及」的情形。
    mdir = os.path.join(project, 'manuscript')
    if os.path.isdir(mdir):
        for sub in sorted(os.listdir(mdir)):
            subp = os.path.join(mdir, sub)
            if not os.path.isdir(subp):
                continue
            chapters = glob.glob(os.path.join(subp, '第*章.md'))
            if len(chapters) >= 10 and sub not in text:
                out.append(gap('VERSION_UNDECLARED',
                               f'完整稿目录「{sub}」（{len(chapters)} 章）未在 STATUS 声明状态'))
    return out


def check_sync(repo):
    if not repo:
        return [gap('SYNC_NOT_CONFIGURED', '未给 --repo，远端同步未检查（不等于已同步）')]
    try:
        up = subprocess.run(['git', '-C', repo, 'rev-parse', '--abbrev-ref',
                             '--symbolic-full-name', '@{u}'],
                            capture_output=True, text=True, timeout=15)
        if up.returncode != 0:
            return [gap('SYNC_UNKNOWN', '无 upstream 或无法读取，远端同步状态不可确认')]
        cnt = subprocess.run(['git', '-C', repo, 'rev-list', '--count', '@{u}..HEAD'],
                             capture_output=True, text=True, timeout=15)
        if cnt.returncode != 0:
            return [gap('SYNC_UNKNOWN', f'无法计算领先提交数：{cnt.stderr.strip()[:80]}')]
        n = int((cnt.stdout or '0').strip() or 0)
        if n:
            return [gap('UNPUSHED', f'本地领先远端 {n} 个提交，未同步')]
    except (OSError, subprocess.TimeoutExpired, ValueError) as e:
        return [gap('SYNC_UNKNOWN', f'远端同步检查失败：{e}')]
    return []


def check_deviations(path):
    if not path:
        return [gap('DEVIATION_NOT_CONFIGURED', '未给 --deviations，偏离追认未检查')]
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        return [gap('DEVIATION_FILE_ERROR', str(e))]
    if not isinstance(data, list) or not data:
        return [gap('DEVIATION_EMPTY', '偏离清单为空或格式错（顶层须为非空数组）')]
    out = []
    for x in data:
        if not isinstance(x, dict) or x.get('acknowledged') is not True:
            out.append(gap('DEVIATION_UNACKNOWLEDGED',
                           f"偏离 {x.get('id') if isinstance(x, dict) else '?'} 未追认"))
    return out


def check_verdict(path):
    if not path:
        return [gap('INDEPENDENT_VERDICT_MISSING', '未给 --verdict，独立判词记录缺失')]
    try:
        with open(path, encoding='utf-8') as f:
            text = f.read()
    except OSError as e:
        return [gap('INDEPENDENT_VERDICT_MISSING', str(e))]
    # 占位／自评／待判词一律拒绝：B 分级独立的收官前置不能在工具层被绕过。
    if PLACEHOLDER_RE.search(text):
        return [gap('VERDICT_PLACEHOLDER',
                    '判词含演练占位／自评通过／待独立判词等字样，不得作独立判词')]
    missing = [w for w in VERDICT_REQUIRED if w not in text]
    if missing:
        return [gap('VERDICT_NO_SOURCE', f'判词缺要素：{missing}')]
    if not INDEPENDENCE_RE.search(text):
        return [gap('VERDICT_NO_INDEPENDENCE',
                    '判词缺「未参与该版本写作／修复／自我解释」声明')]
    if not DATE_RE.search(text):
        return [gap('VERDICT_NO_DATE', '判词缺出具日期')]
    return []


def load_readings(path):
    """纯 JSON 优先；兼容 measure_prose.py --json 的「人类报告＋末行 JSON」混合流。

    只认最后一个以 { 开头的非空行，避免把报告里的任意片段当读数；后续
    check_readings 仍会校验 current 五项与 delta，格式不合照样报 GAP。
    """
    try:
        with open(path, encoding='utf-8') as f:
            raw = f.read()
    except OSError as e:
        return None, str(e)
    try:
        return json.loads(raw), None
    except ValueError:
        pass
    cands = [ln.strip() for ln in raw.splitlines() if ln.strip().startswith('{')]
    if cands:
        try:
            return json.loads(cands[-1]), None
        except ValueError:
            pass
    return None, '文件不是纯 JSON，末行也无可读 JSON 对象'


def check_readings(path):
    if not path:
        return [gap('READINGS_MISSING', '未给 --readings，全口径读数缺失')]
    data, err = load_readings(path)
    if err:
        return [gap('READINGS_MISSING', err)]
    cur = data.get('current') if isinstance(data, dict) else None
    if not isinstance(cur, dict):
        return [gap('READINGS_INCOMPLETE', '读数缺 current 汇总')]
    miss = [k for k in READING_FIELDS if k not in cur]
    if miss:
        return [gap('READINGS_INCOMPLETE', f'读数缺项：{miss}')]
    if data.get('delta') is None:
        return [gap('READINGS_NO_COMPARE', '读数缺同比，口径不完整（不是判退）')]
    return []


def run(args):
    gaps = []
    gaps += check_version(args.project)
    gaps += check_sync(args.repo)
    gaps += check_deviations(args.deviations)
    gaps += check_verdict(args.verdict)
    gaps += check_readings(args.readings)
    for g in gaps:
        print(f"★{g['kind']}｜{g['text']}")
    print(f'—— 收官交付五项，GAP {len(gaps)} 项（只报 GAP，不判退正文）')
    if args.json:
        print(json.dumps({'gaps': gaps, 'total': len(gaps)}, ensure_ascii=False))
    return 1 if gaps else 0


def self_test():
    d = tempfile.mkdtemp(prefix='release_')
    proj = os.path.join(d, 'book')
    os.makedirs(proj)
    status = os.path.join(proj, 'STATUS.md')
    dev = os.path.join(d, 'dev.json')
    vd = os.path.join(d, 'verdict.md')
    rd = os.path.join(d, 'readings.json')
    open(status, 'w', encoding='utf-8').write('# 版本状态\n\n现行稿 A；B 为候选，待裁决。\n')
    md = os.path.join(proj, 'manuscript', '稿B')
    os.makedirs(md)
    for i in range(1, 13):
        open(os.path.join(md, f'第{i:02d}章.md'), 'w', encoding='utf-8').write('x')
    json.dump([{'id': 'D1', 'acknowledged': True}],
              open(dev, 'w', encoding='utf-8'), ensure_ascii=False)
    good_verdict = ('# 独立判词\n\n来源：独立只读评审席通读全卷。\n'
                    '判词人：独立评审席（登记于收官判词卡）。\n'
                    '未参与：未参与该版本写作、修复与自我解释。\n'
                    '日期：2026-11-13。\n')
    open(vd, 'w', encoding='utf-8').write(good_verdict)
    cur = {k: 1.0 for k in READING_FIELDS}
    payload = {'current': cur, 'delta': {'dialogue_weight': 1.0}}
    json.dump(payload, open(rd, 'w', encoding='utf-8'), ensure_ascii=False)
    repo = os.path.join(d, 'repo')
    os.makedirs(repo)
    subprocess.run(['git', 'init', '-q', repo], capture_output=True)
    open(os.path.join(repo, 'a.txt'), 'w', encoding='utf-8').write('x')
    subprocess.run(['git', '-C', repo, 'add', '.'], capture_output=True)
    subprocess.run(['git', '-C', repo, '-c', 'user.name=t', '-c', 'user.email=t@t',
                    'commit', '-q', '-m', 'init'], capture_output=True)
    a = argparse.Namespace(project=proj, repo=repo, verdict=vd, readings=rd,
                           deviations=dev, json=False)
    rc = run(a)
    kinds = {g['kind'] for g in check_version(proj) + check_sync(repo)}
    open(status, 'w', encoding='utf-8').write(
        '# 版本状态\n\n现行稿 A，唯一权威；稿B 已判废归档。\n')
    rc2 = run(a)
    after = check_version(proj) + check_sync(repo)
    # G2：合格判词过、占位文件被拒、缺要素被拒
    vp = os.path.join(d, 'verdict_placeholder.md')
    open(vp, 'w', encoding='utf-8').write(
        '# 独立判词\n\n来源：演练沙盒。\n本文件为演练占位，不是真实判词。\n')
    v_ok = check_verdict(vd) == []
    v_placeholder = [g['kind'] for g in check_verdict(vp)]
    vi = os.path.join(d, 'verdict_incomplete.md')
    open(vi, 'w', encoding='utf-8').write('# 独立判词\n\n来源：某处。\n')
    v_missing = [g['kind'] for g in check_verdict(vi)]
    # G1：混合流末行 JSON 可读、无 JSON 的文件仍报 GAP
    mixed = os.path.join(d, 'mixed.txt')
    open(mixed, 'w', encoding='utf-8').write(
        '=== 当前版（2 章）===\n  对白字重 %   23.59\n'
        + json.dumps(payload, ensure_ascii=False) + '\n')
    r_mixed = [g['kind'] for g in check_readings(mixed)]
    bad = os.path.join(d, 'bad.txt')
    open(bad, 'w', encoding='utf-8').write('就是一段人类报告，没有 JSON 对象。\n')
    r_bad = [g['kind'] for g in check_readings(bad)]
    ok = (rc == 1 and rc2 == 1 and 'VERSION_UNDECIDED' in kinds
          and 'VERSION_UNDECLARED' in kinds and 'SYNC_UNKNOWN' in kinds
          and len(after) == 1 and v_ok
          and v_placeholder == ['VERDICT_PLACEHOLDER']
          and v_missing == ['VERDICT_NO_SOURCE']
          and r_mixed == [] and r_bad == ['READINGS_MISSING'])
    print(f'SELF-TEST rc={rc}/{rc2} 改状态后GAP={len(after)} '
          f'类型={sorted(kinds)}／G2判词={v_ok},{v_placeholder},{v_missing} '
          f'／G1混合流={r_mixed},坏文件={r_bad}'
          f'（期望 1/1、含三类、改后剩1、判词三类判定正确、混合流通过）', file=sys.stderr)
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description='收官交付清单（只报 GAP）')
    ap.add_argument('--project', help='作品目录（含 STATUS.md）')
    ap.add_argument('--repo', help='git 仓库根目录')
    ap.add_argument('--verdict', help='独立判词 Markdown')
    ap.add_argument('--readings', help='measure_prose.py --json 输出')
    ap.add_argument('--deviations', help='偏离追认 JSON')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()
    if not a.project:
        print('ERR 需 --project', file=sys.stderr)
        return 2
    return run(a)


if __name__ == '__main__':
    if '--self-test' in sys.argv:
        sys.exit(self_test())
    sys.exit(main())
