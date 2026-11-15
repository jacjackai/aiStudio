# rc=3 端到端实测（GPT 第四轮放行条件 1）
- bash 3.2.57 ／ locale en_US.UTF-8 ／ 2026-11-15
- 场景：临时移走闸脚本（闸运行失败＝非 JSON 输出）→ 经 chapter_pipeline.sh check 01 → 调用方收到 rc=3（兜底传播未被吞）

## 复现命令
```bash
mv skills/novel-chapter-collab/scripts/acceptance_check.py skills/novel-chapter-collab/scripts/acceptance_check.py.bak
bash skills/novel-chapter-collab/scripts/chapter_pipeline.sh check 01 >/tmp/rc3.out 2>/tmp/rc3.err; echo $?
mv skills/novel-chapter-collab/scripts/acceptance_check.py.bak skills/novel-chapter-collab/scripts/acceptance_check.py
```

## 原始输出
rc: pipeline_rc=3
stdout:
[GATE] 运行验收闸……

[GATE-ERROR] rc=2 verdict=ERR

stderr:

