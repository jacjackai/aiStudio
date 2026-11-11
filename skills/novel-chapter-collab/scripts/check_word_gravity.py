#!/usr/bin/env python3
"""check_word_gravity.py — 词汇引力定位器（2026-11-11，源头改造配套，规划席内部工具）

用途：报全章高频实词（双字组合），定位「出卡端概念词 → 写手正文复读」的词汇引力。
只给规划席看，不设写手阈值——引力源头在出卡端（梗概铺概念词），修在源头。

定位非判官：高频≠病（主角名、世界观核心词天然高频）；看的是「同一概念词在
叙述与对话中反复出现且承载主题扣题」的形状。人工判。

方法：中文双字组合（bigram）频次统计，过滤停用与常见组合；可 --focus 指定
关注词（只报该词分布）。

用法：check_word_gravity.py <章节.md...> [--top 15] [--focus 词1,词2] [--json]
rc：0=完成（无论有无高频——本脚本只报告不判罚）
"""
import argparse
import json
import re
import sys
from collections import Counter

STOP = set("的了是在我有和他这那不上人们一来没就去说时要对于自己着个中之中到那以为着们没有这说到一个什么就是让也是你怎么可是被把将并且但是因此所以如果因为虽然然而于是然后还是只是已经可能这样那样一个一些没有我们你们他们她们它们自己什么怎么为什么这个那个这些那些这样那样一个两个第一第二开始最后已经正在将要总是常常经常突然终于只是不过而是而且或者因此所以于是然后就是就是说是说是可以说可能会可能可以应该应当需要需要".replace("需要需要","")) if False else set()
# 简化停用：按单字过滤（的双是在我有和他不上了没有人这那中要就来去说到着个对于自己）
STOP_CHARS = set("的了是在我有和他不上了没有人这那中要就来去说着个对与自己们吗呢吧啊呀哦嗯呗嗨哟哇嘛")

def bigrams(text):
    # 去引号内容保留（对话也是词汇引力对象）；去标点与停用字符后取双字滑窗
    cleaned = re.sub(r'\s+', '', text)
    cleaned = re.sub(r'[“”\'\'《》【】（）()、，。！？：；——…\-—0-9A-Za-z]', '', cleaned)
    cleaned = ''.join(ch for ch in cleaned if ch not in STOP_CHARS)
    return [cleaned[i:i+2] for i in range(len(cleaned) - 1)]

def analyze(path, top, focus):
    try:
        text = open(path, encoding="utf-8").read()
    except OSError as e:
        return None, str(e)
    counts = Counter(bigrams(text))
    for bg, n in list(counts.items()):
        if n < 3:
            del counts[bg]
    focus_res = None
    if focus:
        focus_res = {w: text.count(w) for w in focus}
        counts = Counter({bg: n for bg, n in counts.items() if any(f in bg for f in focus)}) or counts
    top_list = counts.most_common(top)
    return {"file": path, "focus": focus_res, "top": [{"word": w, "count": n} for w, n in top_list]}, None

def main():
    ap = argparse.ArgumentParser(description="词汇引力定位器（规划席内部，只报告不判罚）")
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--top", type=int, default=15)
    ap.add_argument("--focus", default="", help="逗号分隔关注词（只报这些词的全章频次）")
    ap.add_argument("--banned", default="", help="逗号分隔禁用词——报告每个词的全章频次（验证概念清除；0=通过）")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    focus = [w.strip() for w in a.focus.split(",") if w.strip()]
    banned = [w.strip() for w in (a.banned or "").split(",") if w.strip()]
    report, any_err = [], False
    for p in a.paths:
        r, err = analyze(p, a.top, focus)
        if err:
            report.append({"file": p, "error": err}); any_err = True; continue
        if banned:
            try:
                text = open(p, encoding="utf-8").read()
            except OSError as e:
                report.append({"file": p, "error": str(e)}); any_err = True; continue
            r["banned"] = {w: text.count(w) for w in banned}
        report.append(r)
    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for r in report:
            if "error" in r:
                print(f"[ERR] {r['file']}: {r['error']}"); continue
            print(f"== {r['file']}")
            if r.get("focus") is not None:
                print("   关注词:", r["focus"])
            print("   高频双字组合（≥3 次）:")
            for item in r["top"]:
                print(f"     {item['word']} × {item['count']}")
            if "banned" in r:
                bad = {w: n for w, n in r["banned"].items() if n > 0}
                print("   禁用词:", bad if bad else "全部为 0 ✓（概念清除验证通过）")
    return 3 if any_err else 0

if __name__ == "__main__":
    if "--self-test" in sys.argv:
        import tempfile
        f = tempfile.NamedTemporaryFile('w', suffix='.md', delete=False, encoding='utf-8')
        f.write('# 测试\n\n“账先记着。”\n\n“账说不清。”\n\n“账在我名下。”\n\n“你怕账？”\n\n正常句子放在这里。\n')
        f.close()
        sys.argv = ['check_word_gravity.py', f.name, '--top', '5']
        main()
        print('SELF-TEST 完成（应见「账X」组合高频）', file=sys.stderr)
        sys.exit(0)
    sys.exit(main())
