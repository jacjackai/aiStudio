# R2 执行记录：collab/review 真实安装位同步

## 0. 授权范围
仅 $HOME/.agents/skills/{collab,review} 与 $HOME/.qoder/skills/{collab,review} 四个目录。

## 1. 预检

| 检查项 | 结果 |
|---|---|
| 四目标路径 realpath | 均为 $HOME 下真实路径，**无符号链接** |
| 安装根目录符号链接 | .agents/skills、.qoder/skills 均 **非**符号链接 |
| 备份位置（根目录外） | /private/tmp/t051_backup/{agents,qoder}/ |
| 备份校验 | 四目录 SHA 聚合与源一致（3f855cfb / be27b38e） |
| 目标独有文件 | **四目录均无** → rm -rf 不会抹掉本地改动 |
| 预检差异 | collab: SKILL.md + scripts/chapter_pipeline.sh；review: SKILL.md（均为版本落后） |

## 2. 写入/删除行为

collab: mkdir -p → cp SKILL.md → **rm -rf scripts** → cp -R scripts → rm -rf __pycache__ → **rm -rf templates** → cp -R templates → chmod +x → diff 校验

review: mkdir -p → cp SKILL.md → diff 校验

## 3. 执行（逐个，非并行）

```
$ bash skills/novel-chapter-collab/install.sh
  ok  synced → ~/.agents/skills/novel-chapter-collab
  ok  synced → ~/.qoder/skills/novel-chapter-collab
rc=0

$ bash skills/novel-chapter-review/install.sh
  ok  synced → ~/.agents/skills/novel-chapter-review
  ok  synced → ~/.qoder/skills/novel-chapter-review
rc=0
```

## 4. 安装后逐文件对账

| 目录 | 文件数 | DIFF | 真源聚合 SHA |
|---|---|---|---|
| ~/.agents/skills/novel-chapter-collab | 42 | 0 | d04ad33d6400... |
| ~/.qoder/skills/novel-chapter-collab | 42 | 0 | d04ad33d6400... |
| ~/.agents/skills/novel-chapter-review | 1 | 0 | 04f47c54ecbd... |
| ~/.qoder/skills/novel-chapter-review | 1 | 0 | 04f47c54ecbd... |

## 5. 关键：磁盘已更新，但运行时未重载

| 技能 | 磁盘行数 | 磁盘含关键节 | get_skill 返回 | 结论 |
|---|---|---|---|---|
| collab | **160** | §4.1 ✓ | total_lines=**130**，无 §4.1 | 旧缓存 |
| review | **171** | §5.1 ✓ | 返回旧 revision b431ac82 | 旧缓存 |

catalog revision 前后均为 0a0866ee...，**未变**。

**成因**：install.sh 自身提示「/skills reload 或重启会话后生效」——运行时技能清单在会话启动时快照，本会话内不重载。

**判定**：
- 磁盘层面：R2 **成功**（四目录与真源逐文件一致）
- 运行时层面：需 reload/重启方可生效，**本会话无法完成**，标记 **PENDING_RELOAD**
