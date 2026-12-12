# 通用创作规则与系统模块

本目录存放跨作品通用规则与系统级模块。具体作品的世界观、人物、剧情与专属文风要求，放在对应项目目录。

## 文件与系统模块

- Distribution：跨客户端技能分发工具。其实现与开发文档属单独开发线，**未纳入当前 main 基线**（作者裁定，见仓库 issue #51）；本文件不留仓内链接。
- [写作总则](writing-rules.md)：叙事质量与正文写作的通用要求。
- [大纲比对规则](outline-comparison-rules.md)：每章写作与验收的大纲比对闸（定位/对照表/偏离分类/回归闸）。
- [创作协作规则](creation-collaboration-rules.md)：ChatGPT 与作者的分工、决策及交付方式。
- [资料维护规则](material-maintenance-rules.md)：资料分类、状态标记与版本维护。
- [Vocabulary／规范术语表](vocabulary/README.md)：跨作品通用术语的唯一规范定义入口；当前先定义作品级、分卷级、章节级三个规划层级。
- [Creative Emergence Evaluation Protocol](creative-emergence-evaluation-protocol.md)：跨规划、写作、审稿与编排技能的涌现评估、事实状态和权限边界协议。

## 适用边界

若通用规则与某部作品明确确认的专属设定冲突，以作品专属设定为准；若作品资料内部冲突，先标记冲突，不擅自抹平。

- **通用层边界（2026-11-12）**：`system/` 与 `system/skills/` 只放跨作品的方法、判据、执行路由与角色名；作品专名、章号、文件路径、默认词表一律落作品目录或 `<书>/验收变量.md`，经参数／配置传入（执行细则见 [写作总则](writing-rules.md) §5）。历史实测案例与测试 fixture 里的示例词是证据、不是规则，按生产技能 §2.10 不回改；但不得把案例里的专名当作规则的生效条件。
- **档案件区分**：`dialogue-skill-draft-v0.md`／`dialogue-skill-convergence-v2.md`／`dialogue-skill-probe-record-v1.md` 是某一部作品的对话技能设计档案与实测记录，**不是跨作品通用规则真源**；通用规则真源是上面「文件」一节列出的通用规则与规范术语表。读档案时不要把其中的作品专属口径外推到新作品。
