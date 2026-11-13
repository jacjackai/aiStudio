#!/usr/bin/env python3
"""check_regression.py — 历史定点回归检查（2026-11-12，长腿句教训沉淀）

背景：整章交付会回滚此前的定点修正（r02「长腿句」删除被 D4/D5 整章交付回滚两次）。
本脚本维护「已应用定点清单」，每次整章交付后逐条验证定点内容未回归。

**2026-11-13 扩展（P0-3「修复即登记」）**：逐字 banned 清单只能抓登记过的那一句，
换措辞的同义形态抓不到。新增 `--families <json>` 读外置形态家族注册表，
强制自检「每条 regression_cases 必须能被本族重新抓到」；报不出＝尺子失灵
（通道故障），不得标收敛。家族匹配内核与 `check_shape_families.py` 共用
`shape_families.py`，不维护第二套实现。家族注册表格式见该模块头部。

定点清单格式（JSON 文件，默认 <章节目录>/定点回归清单.json）：
[
  {"id": "r02-S1", "chapter": 2, "file": "projects/.../第02章.md",
   "banned": ["账不会因为你睡一晚就自己长腿"],
   "note": "删对仗警句"},
  ...
]

判定：banned 中任一字符串出现在当前正文 → 回归（rc 1）；全部通过 → rc 0。
      --families 下任一回归用例抓不到 → 用例 GAP（rc 1）。

用法：
  check_regression.py --list <清单.json>                    # 检查清单内全部定点
  check_regression.py --list <清单.json> --chapter 2        # 只查某章
  check_regression.py --add <清单.json> --id r02-S1 --chapter 2 \
      --file <正文.md> --banned "词1" --banned "词2" --note "说明"   # 登记定点
  check_regression.py --families <家族.json>                # 只做回归用例自检
  check_regression.py --list <清单.json> --families <家族.json>        # 两者都跑
rc：0=全部通过；1=有回归／用例 GAP；2=文件/清单错；3=参数错
"""
import argparse
import json
import sys

from shape_families import load_families, check_regression_cases


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, list):
            return None, "清单格式错：顶层须为数组"
        return data, None
    except FileNotFoundError:
        return [], None
    except Exception as e:
        return None, str(e)


def save(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def cmd_add(args):
    data, err = load(args.list)
    if err and "Unable" not in err:
        if err != "清单格式错：顶层须为数组" and data is None and "No such file" not in err:
            pass
    if data is None:
        data = []
    entry = {
        "id": args.id, "chapter": args.chapter, "file": args.file,
        "banned": args.banned or [], "note": args.note or "",
    }
    data = [x for x in data if x.get("id") != args.id] + [entry]
    save(args.list, data)
    print(f"定点已登记: {args.id}（banned {len(entry['banned'])} 项）")
    return 0


def cmd_check(args):
    data, err = load(args.list)
    if err:
        print(f"[ERR] {err}")
        return 2
    items = [x for x in data if args.chapter is None or x.get("chapter") == args.chapter]
    if not items:
        print("无待检定点。")
        return 0
    regress = 0
    for item in items:
        path = item.get("file", "")
        try:
            text = open(path, encoding="utf-8").read()
        except OSError as e:
            print(f"[ERR] {path}: {e}")
            regress += 1
            continue
        hits = [w for w in item.get("banned", []) if w in text]
        if hits:
            regress += 1
            print(f"★回归 {item['id']}（{path}）：{hits}")
        else:
            print(f"ok {item['id']}（{path}）")
    print(f"—— {len(items)} 项定点，回归 {regress} 项")
    return 1 if regress else 0


def cmd_families(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        print(f"[ERR] 家族注册表读取失败：{e}")
        return 2
    families, err = load_families(data)
    if err:
        print(f"[ERR] {err}")
        return 2
    gaps, total = check_regression_cases(families)
    for g in gaps:
        print(f"★用例 GAP 族{g['family']}｜{g['reason']}｜{g['case'][:60]}")
    if gaps:
        print(f"—— {len(families)} 族／{total} 条回归用例，抓不到 {len(gaps)} 条："
              f"尺子失灵，不得标收敛")
        return 1
    print(f"—— {len(families)} 族／{total} 条回归用例，全部可复现")
    if total == 0:
        print("WARN 注册表未登记任何回归用例：不能据此判「无病」，只说明尺子未被测过")
    return 0


def main():
    ap = argparse.ArgumentParser(description="历史定点回归检查＋形态家族用例自检")
    ap.add_argument("--list", help="定点清单 JSON 路径")
    ap.add_argument("--families", help="外置形态家族注册表 JSON")
    ap.add_argument("--add", action="store_true", help="登记模式")
    ap.add_argument("--id", default="")
    ap.add_argument("--chapter", type=int, default=None)
    ap.add_argument("--file", default="")
    ap.add_argument("--banned", action="append", default=[], help="禁归回字符串，可多次")
    ap.add_argument("--note", default="")
    a = ap.parse_args()
    if not a.list and not a.families:
        print("ERR 需 --list 或 --families", file=sys.stderr)
        return 3
    if a.add:
        if not (a.list and a.id and a.chapter and a.file and a.banned):
            print("ERR --add 需要 --list --id --chapter --file --banned", file=sys.stderr)
            return 3
        return cmd_add(a)
    rc = 0
    if a.list:
        rc = cmd_check(a)
    if a.families:
        rc2 = cmd_families(a.families)
        if rc2 == 2:
            return 2
        if rc2 == 1:
            rc = 1
    return rc


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        import tempfile, os
        d = tempfile.mkdtemp()
        chapter = os.path.join(d, "第01章.md")
        open(chapter, "w", encoding="utf-8").write("正文。账不会因为你睡一晚就自己长腿。结束。")
        lst = os.path.join(d, "reg.json")
        sys.argv = ["check_regression.py", "--list", lst, "--add", "--id", "t1",
                    "--chapter", "1", "--file", chapter, "--banned", "长腿", "--note", "测试"]
        main()
        sys.argv = ["check_regression.py", "--list", lst]
        rc = main()
        fam = os.path.join(d, "families.json")
        good = [{"id": "F1", "label": "对仗回环", "kind": "balanced",
                 "scope": "dialogue", "regression_cases": ["甲不挑乙，乙不挑甲。"]}]
        broken = good + [{"id": "F2", "label": "尺子失灵", "kind": "regex",
                          "regex": "ZZZ_NEVER_MATCH",
                          "regression_cases": ["普通一句话。"]}]
        json.dump(broken, open(fam, "w", encoding="utf-8"), ensure_ascii=False)
        bad_rc = cmd_families(fam)
        json.dump(good, open(fam, "w", encoding="utf-8"), ensure_ascii=False)
        good_rc = cmd_families(fam)
        print(f"SELF-TEST rc={rc} 用例失效={bad_rc} 用例全过={good_rc}"
              f"（期望 1／1／0）", file=sys.stderr)
        sys.exit(0 if (rc, bad_rc, good_rc) == (1, 1, 0) else 1)
    sys.exit(main())
