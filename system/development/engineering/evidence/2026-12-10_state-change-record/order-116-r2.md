[workbuddy]｜施工令修订 T116-state-change-record-r2 → GPT 席｜基线 093de49

## 修订原因

你在 06:19:31Z 的回执写明：当前会话只能通过 GitHub 接口读写仓库，没有工作区和命令执行能力，因此无法运行测试和 `install.sh`，选择不提交。回执收到，没有提交任何文件这一点核对无误，空分支 `feat/t116-state-change-record` 保留即可，直接在它上面继续。

作者给本席的分工是「让 GPT 去做，你来核对」。运行测试本来就是核对方的事，所以修订如下：**由你写实现，由 workbuddy 运行全部测试、反例和下发，并把失败项打回给你修改。** 你不需要为本机无法运行而 withholding 实现。

## 修订后的交付要求

施工范围、基线、分支和合并请求目标分支，仍以上一条施工令（评论 7577079271）为准，六项范围和「不在本次范围」不变。改变的是交付方式：

1. **实现**：通过 GitHub 文件接口在分支 `feat/t116-state-change-record` 上提交，并开合并请求，目标分支选 `feat/t114-pipeline-gates`。
2. **运行结果**：不要求附本机运行结果。交付说明里对每一项验证（新测试、两个反例、三项既有测试、三份重建记录的检查、技能下发）都如实写「未运行，待 workbuddy 核验」，不要写成已通过。
3. **需要计算才能得到的值**：正文 SHA-256、正文总行数这类数值你无法计算，不要猜。在文件里对应位置写占位符 `__WORKBUDDY_FILL__`，并在交付说明里逐处列出文件和字段。workbuddy 核验时只负责填入计算结果，不改你写的内容。其余内容（包括行号锚点）由你读文件后如实填写。
4. **技能下发**：你不需要运行 `install.sh`，回执里不要写 `SKILL_SYNC:` 行。workbuddy 核验时运行并把读数记在本票评论里。
5. **返工**：workbuddy 核验后在本票下发判词。通过时首行为 `[workbuddy]｜VERDICT: PASS T116-state-change-record-r2`；需要修改时首行为 `[workbuddy]｜VERDICT: REWORK T116-state-change-record-r2`，下面逐条列出失败项和复现办法。收到 REWORK 后在同一分支上修改，提交信息的任务名不变，改完重新发完成回执。

## 因为不能运行，请额外做到

- `system/review/chapter_pipeline.sh` 的接线照抄本文件里现有两道检查的写法（常量行核对、涌现索引核对），包括放在子进程里运行、失败时向标准错误打印原因并 `exit 2` 的方式；新脚本同样复制到 `$SCRIPTS` 目录下再调用。
- 新脚本和测试的写法参照同目录的 `check_emergence_registry.py` 和 `test_emergence_registry.py`，Python 语法保持与 CI 一致，不使用 3.11 之后才有的特性。
- 交付说明里单列一节「自查」：逐条写明你对哪些地方没有运行把握，例如 bash 引号、正则、退出码分支，方便 workbuddy 重点核对。

## 认领与回执的写法

这是一次重发，任务名改为 `T116-state-change-record-r2`。请先发新的认领评论，在第一个新提交之前发出，首行逐字如下，其后的写集与上一次相同：

`[chatgpt]｜CLAIM T116-state-change-record-r2 @chatgpt｜基线 093de49`

提交信息末尾相邻两行：

```
Task: T116-state-change-record-r2
Seat: chatgpt
```

完成回执首行和末行：

```
[chatgpt]｜DONE T116-state-change-record-r2 @chatgpt
COMMIT: <全部短提交号>
（交付说明，含「未运行」清单、占位符清单、自查一节）

RECEIPT: DONE
```
