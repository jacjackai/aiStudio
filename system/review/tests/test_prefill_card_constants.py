#!/usr/bin/env python3
"""prefill_card_constants.py 回归；全部使用合成卡和临时配置，不读写项目正文或真实配置。"""
import importlib.util
import json
import pathlib
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
TOOL = HERE.parent / "prefill_card_constants.py"
CHECKER = HERE.parent / "check_dispatch.py"

_spec = importlib.util.spec_from_file_location("dispatch_checks", HERE / "test_dispatch_checks.py")
dispatch_checks = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dispatch_checks)
GOOD_CARD = dispatch_checks.GOOD_CARD
RETIRED = dispatch_checks.RETIRED

OLD_LINE = "1. 废名不出现：废名甲、废名乙、废名丙、废名丁、废名戊、废名己、废名庚；无色情描写。"
assert OLD_LINE in GOOD_CARD, "合成卡红线行变了，本测试需要同步"


def card_with(line):
    return GOOD_CARD.replace(OLD_LINE, line)


def write_config(dirpath, names, words="禁词甲,禁词乙"):
    path = pathlib.Path(dirpath) / "pipeline_config.json"
    path.write_text(json.dumps({"forbid_names": names, "banned_words": words}, ensure_ascii=False), encoding="utf-8")
    return path


def run(cards, *args):
    return subprocess.run([sys.executable, str(TOOL), *[str(c) for c in cards], *args],
                          capture_output=True, text=True)


def temp_card(dirpath, text):
    path = pathlib.Path(dirpath) / "card.md"
    path.write_text(text, encoding="utf-8")
    return path


def main():
    checks = []

    def check(name, passed, output=""):
        checks.append((name, passed, output))

    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        config = write_config(tmp, "废名甲,废名乙，废名丙")
        generated = "废名旧名＝废名甲、废名乙、废名丙；禁词＝禁词甲、禁词乙"

        # 1 占位符 → 生成；写出内容含配置版本，且重复运行不再改动
        card = temp_card(tmp, card_with("1. 全书常驻：〈废名旧名清单〉\n2. 无色情描写。"))
        r1 = run([card], "--config", config)
        text1 = card.read_text(encoding="utf-8")
        r2 = run([card], "--config", config)
        check("占位符被替换为配置常量", r1.returncode == 0 and generated in text1, r1.stdout + r1.stderr)
        check("生成行标注来源与配置版本", "来源 ledger/pipeline_config.json，配置版本 " in text1, text1)
        check("重复运行不改动文件", r2.returncode == 0 and card.read_text(encoding="utf-8") == text1, r2.stdout)
        check("配置之外的约束不被脚本触碰", "2. 无色情描写。" in text1, text1)

        # 2 生成的卡仍能通过卡面闸（废名只在红线段）
        r = subprocess.run([sys.executable, str(CHECKER), str(card), "--retired", RETIRED],
                           capture_output=True, text=True)
        check("生成后的卡通过 check_dispatch", r.returncode == 0, r.stdout + r.stderr)

        # 3 --check：写入前不一致 → 2；写入后一致 → 0；核对模式不写文件
        card = temp_card(tmp, card_with("1. 全书常驻：〈废名旧名清单〉\n2. 无色情描写。"))
        before = card.read_bytes()
        r_before = run([card], "--config", config, "--check")
        unchanged = card.read_bytes() == before
        run([card], "--config", config)
        r_after = run([card], "--config", config, "--check")
        check("--check 对未生成的卡返回 2 且不写入", r_before.returncode == 2 and unchanged, r_before.stdout)
        check("--check 对已生成的卡返回 0", r_after.returncode == 0, r_after.stdout)

        # 4 配置变更后重新生成，版本随之变化
        run([card], "--config", config, "--check")
        old_text = card.read_text(encoding="utf-8")
        config = write_config(tmp, "废名甲,废名乙,废名丙,废名丁")
        r = run([card], "--config", config)
        new_text = card.read_text(encoding="utf-8")
        check("配置变更后常量更新", r.returncode == 0 and "废名丁" in new_text and "废名丁" not in old_text, r.stdout)
        old_ver = old_text.split("配置版本 ")[1].split("〕")[0]
        new_ver = new_text.split("配置版本 ")[1].split("〕")[0]
        check("配置变更后版本标注变化", old_ver != new_ver, f"{old_ver} / {new_ver}")

        # 5 脚本无法识别的内容 → 拒绝，文件逐字节不变
        for label, line in [
            ("模板占位符里带额外约束", "1. 全书常驻：〈废名旧名清单；无色情描写〉"),
            ("手抄的名单", "1. 全书常驻：废名甲、无色情描写"),
        ]:
            card = temp_card(tmp, card_with(line))
            before = card.read_bytes()
            r = run([card], "--config", config)
            check(f"拒绝：{label}", r.returncode == 3 and card.read_bytes() == before, r.stdout + r.stderr)

        # 6 没有「全书常驻」行 → 拒绝，文件不变
        card = temp_card(tmp, card_with("1. 废名不得出现。"))
        before = card.read_bytes()
        r = run([card], "--config", config)
        check("拒绝：卡面没有全书常驻行", r.returncode == 3 and card.read_bytes() == before, r.stdout + r.stderr)

        # 7 多张卡里有一张被拒绝 → 所有卡都不写
        good = temp_card(tmp, card_with("1. 全书常驻：〈废名旧名清单〉"))
        bad = temp_card(tmp, card_with("1. 全书常驻：手抄内容"))
        good_before, bad_before = good.read_bytes(), bad.read_bytes()
        r = run([good, bad], "--config", config)
        check("多卡时任一被拒绝则全部不写",
              r.returncode == 3 and good.read_bytes() == good_before and bad.read_bytes() == bad_before,
              r.stdout + r.stderr)

        # 8 配置缺键或词表为空 → 拒绝，不写
        card = temp_card(tmp, card_with("1. 全书常驻：〈废名旧名清单〉"))
        before = card.read_bytes()
        for label, cfg in [
            ("缺 forbid_names", tmp / "no_names.json"),
            ("forbid_names 为空", tmp / "empty_names.json"),
        ]:
            if label == "缺 forbid_names":
                cfg.write_text(json.dumps({"banned_words": "禁词甲"}), encoding="utf-8")
            else:
                cfg.write_text(json.dumps({"forbid_names": " ,", "banned_words": "禁词甲"}), encoding="utf-8")
            r = run([card], "--config", cfg)
            check(f"拒绝：配置{label}", r.returncode == 3 and card.read_bytes() == before, r.stdout + r.stderr)

    failed = 0
    for name, passed, output in checks:
        print(f"[{'PASS' if passed else 'FAIL'}] {name}")
        if not passed:
            failed += 1
            print(output)
    print(f"{len(checks)-failed}/{len(checks)} 通过")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
