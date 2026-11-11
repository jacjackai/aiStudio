#!/usr/bin/env python3
"""check_regression.py — 历史定点回归检查（2026-11-12，长腿句教训沉淀）

背景：整章交付会回滚此前的定点修正（r02「长腿句」删除被 D4/D5 整章交付回滚两次）。
本脚本维护「已应用定点清单」，每次整章交付后逐条验证定点内容未回归。

定点清单格式（JSON 文件，默认 <章节目录>/定点回归清单.json）：
[
  {"id": "r02-S1", "chapter": 2, "file": "projects/.../第02章.md",
   "banned": ["账不会因为你睡一晚就自己长腿"],
   "note": "删对仗警句"},
  ...
]

判定：banned 中任一字符串出现在当前正文 → 回归（rc 1）；全部通过 → rc 0。

用法：
  check_regression.py --list <清单.json>                    # 检查清单内全部定点
  check_regression.py --list <清单.json> --chapter 2        # 只查某章
  check_regression.py --add <清单.json> --id r02-S1 --chapter 2 \
      --file <正文.md> --banned "词1" --banned "词2" --note "说明"   # 登记定点
rc：0=全部通过；1=有回归；2=文件/清单错；3=参数错
"""
import argparse
import json
import sys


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


def main():
    ap = argparse.ArgumentParser(description="历史定点回归检查")
    ap.add_argument("--list", required=True, help="定点清单 JSON 路径")
    ap.add_argument("--add", action="store_true", help="登记模式")
    ap.add_argument("--id", default="")
    ap.add_argument("--chapter", type=int, default=None)
    ap.add_argument("--file", default="")
    ap.add_argument("--banned", action="append", default=[], help="禁归回字符串，可多次")
    ap.add_argument("--note", default="")
    a = ap.parse_args()
    if a.add:
        if not (a.id and a.chapter and a.file and a.banned):
            print("ERR --add 需要 --id --chapter --file --banned", file=sys.stderr)
            return 3
        return cmd_add(a)
    return cmd_check(a)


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
        print(f"SELF-TEST rc={rc}（期望 1：检出回归）", file=sys.stderr)
        sys.exit(0 if rc == 1 else 1)
    sys.exit(main())
