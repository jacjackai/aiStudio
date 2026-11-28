#!/usr/bin/env python3
"""web_committee.py — 编辑委员会 web 席驱动（外部网页版 AI 评审会）v1.9。
（v1.9：跨会话串行锁——写作/coding 多场景共驭一实例，被占排队等候轮到为止，--no-wait 才立即退；
  v1.8：禁言横幅解析+编辑器缺席账号级扫描+每席每日发送上限；v1.7：全席额度台账；v1.6：高端档策略组）

工单：董事长 2026-09-04 拍板「把写好的章节打包给 web 版 chatgpt/claude/deepseek/glm/kimi/grok，
意见读取回来」= ai-panel-debate 三轮辩论模式（Chrome 驱动）的评审化改造。

红线（承 fanqie_publisher R 系）：
  R1 零凭证回显；R2 动作间隔≥5s；R5 评审产出可机读（章程 §4.1）：schema strict/loose/loose2 才入统计，
  parse_fail 只留 raw；R6 账号温养：每席每日一轮起步，顺序执行绝不并发轰炸，缺席记档不重试风暴；
  2026-09-10 起加实例级跨会话串行锁（.run.lock）——被另一会话占用即排队等候，占用方退场/挂掉自动接棒；
  --lock-wait SEC 设排队上限，--no-wait 才立即退（exit 5）。
  R3（2026-09-10 修订）：Chrome 启停统一走 aiCompany/tools/chrome_instance.sh 代管（幂等+身份校验优雅
  关闭）；本脚本只连 CDP，绝不 spawn/kill Chrome；CDP 连不上给友好报错退出（不再裸 traceback）。

额度熔断（2026-09-10 新增，董事长拍板「必须马上纠正」）：
  grok 实拍翻车：额度已耗尽（「距离限制重置还剩 13小时49分钟」横幅），驱动不知情仍反复灌评审包
  = 滥用信号，封号风险。三道闸修复：
    闸1 发送前全页扫额度墙——命中即一封不发；
    闸2 发送后 3s 复扫——命中立即熔断，绝不等收卷超时；
    闸3 跨轮次共享冷却文件 ~/.chrome-profiles/web-committee/quota_cooldown.json（与浏览器 profile
        同址=与账号同生命周期，N2 副本/技能副本共用一份）——冷却期内连页面都不导航，直接缺席记档。
  冷却时长从横幅解析（「还剩 X小时Y分钟」/「resets in Xh Ym」），解析不出默认 12h。
  --ignore-cooldown 可显式越过闸3（闸1/闸2 不可越）。

档位（2026-09-08 董事长拍板）：提交评审包前全席启用各家高端模式（思考/专家档），
不再用快速无思考档发送；实际档位记台账 mode 字段，改档=仪器换代（SKILL.md 模式配置矩阵）。
MODE_PREMIUM 仍为首版适配未实跑——premium:partial/unverified 读数视同 fast 段剔除。

模式边界（北极星 v3 纪律随身）：web 席产出=A 席硬闸 + 选题输入 + 诊断积累（diagnostic_only），
意见驱动系统修正仍需 Kappa≥0.4 × 金标交叉验证（v3 §1/§2）。

退出码：0=至少一席机读入库；2=用法/环境错误（CDP 不通、判据包缺失等）；4=跑完但 0 席入库；
5=串行锁放弃（--no-wait 被占立即退，或排队超 --lock-wait 上限；缺省不限时排队不会 5）。

用法:
  python3 web_committee.py --probe [--deep]               # 逐席体检（--deep 加开菜单探档位入口，仍不点档位）
  python3 web_committee.py --review 1 \
      --source chapter_001.md [--seats deepseek,glm] [--role E] [--out DIR] [--wait 300]
  python3 web_committee.py --seed seed.json [--role SEED]  # seed/doc 模式缺省即 SEED 席
  python3 web_committee.py --doc file.md --role E          # 任意文档：文本注入该角色模板 {chapter_text}
  python3 web_committee.py --selftest                     # 离线自测
"""
import argparse
import json
import os
import random
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

CDP = os.environ.get("WEB_COMMITTEE_CDP", "http://127.0.0.1:9223")
SKILL_DIR = Path(__file__).resolve().parents[1]
# N2 部署位：保持 legacy 日志路径（下游 selfloop 消费者依赖）；技能副本默认 <skill>/runs/
LOG_BASE = Path(os.environ.get(
    "WEB_COMMITTEE_LOG_BASE",
    str(Path(__file__).resolve().parents[3] / "rag/selfloop/logs/editor_committee_20260904")))
# 冷却文件与浏览器 profile 同址 = 与账号同生命周期，两个脚本副本共用一份熔断状态
COOLDOWN_FILE = Path(os.environ.get(
    "WEB_COMMITTEE_COOLDOWN",
    str(Path.home() / ".chrome-profiles/web-committee/quota_cooldown.json")))
DEFAULT_COOLDOWN_MIN = 12 * 60  # 横幅解析不出剩余时间时的保守默认

# 跨会话串行锁（2026-09-10）：实例同一时刻只服务一个驱动会话——写作/coding 等场景共驭 9223，
# 同时驱动=tab 抢占/判词回填错位/台账并发写。锁文件与 quota_cooldown 同址=与实例同生命周期；
# O_CREAT|O_EXCL 原子抢占，PID 活性+命令行身份双核防崩溃残留与 pid 复用。
# 被占默认**排队等候**（大排队，董事长 09-10 拍板）：轮询接棒+每分钟心跳报等待时长，缺省不限时；
# --lock-wait SEC 设上限，--no-wait 才立即退（exit 5）留给流水线自调度重试
LOCK_FILE = Path(os.environ.get(
    "WEB_COMMITTEE_LOCK",
    str(Path.home() / ".chrome-profiles/web-committee/.run.lock")))
LOCK_POLL_S = 10  # 排队轮询间隔

# ── 席位适配表（硬知识承 ai-panel-debate SKILL.md 2026-08-26/27 实战 + 09-04 探针 + 09-10 grok 实拍）──
# send: js=Enter 键击 / btn=点发送按钮（selector 给出）；login_wall/quota_wall=命中即诚实闸（探针/评审通用）
# quota_wall 全小写匹配（页面文本 lowercase 后 contains）；wait_s 已按 2026-09-08 思考档上调
SEATS = {
    "chatgpt": {
        "url": "https://chatgpt.com/",
        "family": "chatgpt",
        "quota_kind": "window",  # 免费档按条数滚动窗，条数不暴露，撞墙才知
        "editor": ['#prompt-textarea', 'textarea'],
        # PB-031（web-committee 附件通道）：composer 回形针=入口，点开弹系统文件对话框（自动化打不开）；
        # 但 composer 有隐藏 <input type="file">（data-testid="upload-files" 或 [type="file"]），可 CDP 直灌。
        # 候选选择器按实拍优先级排列，缺位即 unverified 走截断告警（不静默）。
        "upload": {
            "supported": True,
            "file_input": ['input[type="file"][data-testid="upload-files"]',
                           'input[type="file"]'],
            "note": "09-16 设计候选：chatgpt composer 隐藏 file input（CDP set_input_files 直灌）",
        },
        "send": {"type": "js"},
        "send_btn": ['button[data-testid*="send"]'],
        # 2026-09-11 9223 实拍对表：chatgpt 现网消息节点是 data-testid="assistant-message" /
        # "user-message"（现网 `[data-message-author-role]` 命中 0，旧的 playwright 时代标记已退役），
        # testid 只计助手消息、计数差分最干净，故提为首选；旧标记与 markdown 兜底保留。
        "extract": ['[data-testid="assistant-message"]',
                    '[data-message-author-role="assistant"]',
                    'div[class*="markdown"]'],
        "wait_s": 240,
        "login_wall": ["登录以获取", "免费注册", "Log in"],
        "quota_wall": ["usage limit", "limit reached", "使用上限", "已达上限", "在使用额度"],
        # 软限制横幅（2026-09-17 实拍）：「在使用额度…重置前，文件、图像和数据分析不可用。
        # 你可以继续仅使用文本聊天」——仅禁多模态工具，纯文本评审照跑，不熔断（PB-040）。
        "soft_wall": ["仅使用文本聊天"],
    },
    "claude": {
        # 2026-09-27 董事长令：Claude 浏览器通道（WR + Chrome instance）从系统层面全面删除，
        # 公司不再经浏览器访问 Claude。本席永久退役，enabled=False 不可自行复活，复活须新决议。
        # claude 族评审/干活一律走 API 通道（API 恢复前缺席）。
        # 历史：09-10 挂起 → 09-12 注销 → 09-24 短暂复活 → 09-27 永久退役。
        "enabled": False,
        "url": "https://claude.ai/new",
        # PB-031：账号 09-12 注销期间未实拍附件入口，标 unverified
        "upload": {"supported": False, "note": "unverified：账号 09-12 注销停用期间附件入口未实拍"},
        "fresh_guard": {"url_not_contains": "/chat/", "retry_goto": 3},
        "family": "claude",
        "quota_kind": "window",  # 按消息数窗口
        "disabled_note": "",
        "editor": ['div.ProseMirror[contenteditable="true"]'],
        "send": {"type": "btn"},
        "send_btn": ['button[aria-label="Send message"]'],
        "extract": ['[data-testid="assistant-message"]', 'div.font-claude-message', '[data-testid="transcript-row"]'],
        "wait_s": 300,
        "login_wall": ["Anthropic PBC", "Sign in", "Log in", "account is on hold"],
        "quota_wall": ["usage limit", "limit reached", "使用上限", "已达消息上限", "account is on hold"],
    },
    "deepseek": {
        "url": "https://chat.deepseek.com/",
        "family": "deepseek",
        "quota_kind": "unknown",  # 免费大方，未见窗口横幅文案
        "editor": ['textarea[class*="ds-scroll-area"]'],
        # PB-031：deepseek 09-16 实拍候选——composer 下方回形针/「+」按钮 + 隐藏 file input
        "upload": {
            "supported": True,
            "file_input": ['input[type="file"]'],
            "attach_btn": ['button[aria-label*="上传"]', 'button[aria-label*="attach"]',
                          'button[class*="attach"]', 'button[class*="upload"]'],
            "note": "09-16 设计候选：deepseek composer 回形针+隐藏 input[type=file]（待实拍核实）",
        },
        "send": {"type": "js"},
        "send_btn": ['button[class*="iconLabelPrimary"]:not([disabled])'],
        "extract": ['div.ds-assistant-message-main-content'],
        "wait_s": 420,
        "login_wall": ["发送验证码", "注册登录"],
        "quota_wall": ["请稍后再试", "繁忙", "额度不足", "使用上限", "禁言", "违反用户使用规范"],
    },
    "grok": {
        "url": "https://grok.com/",
        "family": "grok",
        "quota_kind": "weekly_pool",  # 2026-09 调研：免费档改每周用量池（旧 2h/4h 窗口径 2026-06 退役）；撞墙横幅仍给重置倒计时（可解析，语义=周界）
        "editor": ['div[contenteditable="true"].tiptap.ProseMirror', 'div[contenteditable="true"]'],
        "editor_wait_s": 30,
        # PB-031：grok 未实拍上传选择器 → supported=False（字数墙时走截断+告警，不静默）
        "upload": {"supported": False, "note": "unverified：未实拍 grok 附件入口"},
        "send": {"type": "btn"},
        "send_btn": ['[data-testid*="chat-submit"]'],
        "extract": ['.message-bubble'],
        "wait_s": 300,
        "login_wall": ["Sign in", "Sign up"],
        # 2026-09-10 实拍：额度尽时横幅=「距离限制重置还剩 13小时 49分钟 / 等待或升级至 SuperGrok」
        "quota_wall": ["距离限制重置", "升级至 supergrok", "等待或升级", "resets in",
                       "limit exceeded", "usage cap", "rate limit", "需求量高"],
    },
    "kimi": {
        "enabled": True,  # 2026-09-28 董事长令复活试运行（09-06 停用史见 disabled_note；收卷不稳则以实测为准再议）
        "url": "https://www.kimi.com/",
        "family": "kimi",
        "quota_kind": "unknown",  # 停用中；复活后补探
        "disabled_note": "2026-09-06 拍板停用（站点节流收卷不稳）",
        "editor": ['div.chat-input-editor', 'div[contenteditable="true"].ProseMirror', 'textarea'],
        "editor_wait_s": 35,
        # PB-031：kimi 已停用（2026-09-06 拍板）→ unverified，表留作复活用
        "upload": {"supported": False, "note": "unverified：kimi 停用中，复活后补实拍"},
        "send": {"type": "js"},
        "send_btn": ['button[class*="send"], button[aria-label*="发送"]'],
        "extract": ['div[class*="assistant"]', '.assistant-message'],
        "wait_s": 180,
        "login_wall": ["发送验证码", "登录以同步历史会话"],
        "quota_wall": ["登录后", "次数已用完", "今日额度"],
    },
    "glm": {
        "url": "https://chatglm.cn/",
        "family": "glm",
        "quota_kind": "points",  # 积分制（侧栏可读「积分 N」）；GLM-Flash 近零耗，GLM-5.3 烧积分
        "editor": ['div[contenteditable="true"]', 'textarea'],
        "editor_wait_s": 15,
        # PB-031：glm 09-16 实拍候选——chatglm.cn composer 左侧「+」/回形针 + 隐藏 input[type=file]
        "upload": {
            "supported": True,
            "file_input": ['input[type="file"]'],
            "attach_btn": ['button[class*="attach"]', 'button[class*="upload"]',
                          '[aria-label*="上传"]'],
            "note": "09-16 设计候选：glm composer 回形针+隐藏 file input（待实拍核实）",
        },
        "send": {"type": "js"},
        "send_btn": ['button[class*="send"], button[aria-label*="发送"]'],
        "extract": ['div[class*="answer"]', 'div[class*="assistant"]', 'div[class*="message-content"]'],
        "wait_s": 300,
        "login_wall": [],
        "quota_wall": ["次数已用完", "请稍后再试", "暂时无法回答", "今日额度"],
    },
}

# ── 高端档入口表·策略组版（2026-09-10 全席实拍重构）──
# 每席=策略列表（依序尝试，前一策略选择器未命中才试下一策略）；每策略=步骤列表；
# 每步=候选选择器列表（按序试点）或 {"verify": [...]}（核对步：只在位核对不点击，glm 用）。
# 每策略最后一步才是真正的模式控件（toggle 语义）：aria-pressed/aria-checked=true 已开启即跳点；
# 点击后收敛验证（读出明确未激活→补点一次），仍读不出查 MODE_PREMIUM_VERIFY 表。
# 非最后一步（菜单/入口）无条件点击——所选控件均为幂等（radio 重选/开菜单）。
# 选择器是消耗品：改版先 dump 页面骨架实拍，再改本表并回写 SKILL.md「模式配置矩阵」段。
MODE_PREMIUM = {
    # chatgpt（2026-09-10 实拍）：composer 直接有「思考」pill（aria-pressed 开关，单步）；
    # 旧「模型切换器→Thinking 菜单」两步留作兜底策略
    "chatgpt": [
        [['button[aria-pressed]:has-text("思考")', 'button:has-text("思考")']],
        [['button[data-testid*="model-switcher"]', 'button[aria-haspopup="menu"]', 'button:has-text("ChatGPT")'],
         ['[role="menuitemradio"]:has-text("Thinking")', '[role="menuitemradio"]:has-text("思考")',
          '[role="menuitem"]:has-text("Thinking")', 'text="Thinking"']],
    ],
    # claude（2026-09-10 账号被挂起停用；两步菜单表留作复活用）
    "claude": [
        [['button[aria-label*="Model"]', 'button[aria-label*="模型"]', 'button:has-text("Claude")'],
         ['[role="menuitem"]:has-text("Extended thinking")', '[role="menuitemradio"]:has-text("Extended thinking")',
          '[role="menuitem"]:has-text("扩展思考")', 'text="扩展思考"']],
    ],
    # deepseek（2026-09-10 实拍修「点了专家模式没点深度思考」）：专家模式=role=radio（已选中重点幂等）；
    # 深度思考=composer 独立 chip（aria-pressed + class ds-toggle-button--selected，激活态可读）
    "deepseek": [
        [['div[role="radio"]:has-text("专家模式")', 'text="专家模式"'],
         ['div.ds-toggle-button:has-text("深度思考")', 'div[aria-pressed]:has-text("深度思考")',
          'button:has-text("深度思考")', 'text="深度思考"']],
    ],
    # grok（2026-09-10 实拍）：模式入口=「Fast」下拉，菜单项 Build/Auto/Expert/Heavy（menuitemradio）；
    # Expert=思考档；Heavy=SuperGrok 付费墙禁点；触发钮文本随选择变（Fast↔Expert），两态都在入口候选里
    # grok（2026-09-12 实拍修正，两边回写）：免费账号上「Expert」已属 SuperGrok 付费墙——
    #   实拍证据：点 Fast 下拉 → 点 Expert 项后页面变 https://grok.com/#subscribe 并弹出
    #   价目弹窗（Lite $10 / SuperGrok $30 / Plus $100 / Heavy $300），收卷必然 timeout。
    #   菜单结构实拍：menuitemradio = Fast / Build / Auto / Expert / Heavy（文本干净，
    #   原选择器只匹配 Expert 一项，并非误点 Heavy——是「点 Expert 本身触发订阅」）。
    #   故 grok 改为只核对不点击：在位且已是 Expert 才认 premium，否则记 premium:unverified
    #   以 Fast 档发送；严禁再点任何档位项，防再次触发付费墙。
    "grok": [
        [{"verify": ['button:has-text("Expert")', 'div[role="button"]:has-text("Expert")']}],
    ],
    # glm（2026-09-10 实拍）：.think-mode-trigger 下拉=GLM-5.3 / GLM-Flash(new) / 思考强度：极致；
    # 当前已是 GLM-Flash+思考强度极致（免费思考顶配）；GLM-5.3 烧积分禁切——只核对不点击
    "glm": [
        [{"verify": ['.think-mode-trigger:has-text("极致")', '.think-label-think']}],
    ],
    # kimi（2026-09-06 停用；表留作复活用）
    "kimi": [
        [['button:has-text("长思考")', 'div[role="button"]:has-text("长思考")',
          'button:has-text("深度思考")', 'text="长思考"']],
    ],
}

# 收敛验证兜底表：最后一步点击后控件消失/状态读不出时，用这些选择器证实档位已生效
# （grok：菜单收起后触发钮文本 Fast→Expert 即为证实）
MODE_PREMIUM_VERIFY = {
    "grok": ['button:has-text("Expert")', 'div[role="button"]:has-text("Expert")'],
}

# ── 评审 prompt 包（判据外置：web_committee_criteria/ 目录=判据包，由调用方传入；
#    N2 默认包判据=番茄审稿官手册 v1 冻结件 md5 1effe10c。换判据改包不改代码）──
CRITERIA_DIR = Path(__file__).resolve().parent / "web_committee_criteria"
args_criteria = [None]      # main() 从 --criteria 装填；None=用内置默认包
args_mode = ["premium"]     # main() 从 --mode 装填：premium=提交前点高端档 / fast=快速档不动开关 / keep=不碰档位开关
args_wait = [None]          # main() 从 --wait 装填：收卷超时秒数覆盖（思考档长文按席默认可能不够时用）
args_ignore_cooldown = [False]  # main() 从 --ignore-cooldown 装填：越过闸3（闸1/闸2 不可越）
args_attach = [None]       # main() 从 --attach 装填：附件文件路径；缺省 None=纯文本路径（完全向后兼容）

VERDICT_MAP = {
    "pass": "pass", "warn": "warn", "reject": "reject",
    "proceed": "proceed", "restructure": "restructure",
    "通过": "pass", "合格": "pass", "警告": "warn", "保留": "warn",
    "拒绝": "reject", "不合格": "reject", "毙": "reject",
    "可开写": "proceed", "需重构": "restructure", "重构": "restructure",
}
ROLE_VERDICTS = {
    "E": {"pass", "warn", "reject"},
    "A": {"pass", "warn", "reject"},
    "SEED": {"proceed", "restructure", "reject"},
}
PLACEHOLDER_RE = re.compile(r"\{([a-z_][a-z_0-9]*)\}")


def load_criteria(role: str):
    """读判据包：返回 (模板文本, 角色配置 dict)。包缺失/角色未注册即报错。"""
    d = Path(args_criteria[0]) if args_criteria[0] else CRITERIA_DIR
    roles = json.loads((d / "roles.json").read_text(encoding="utf-8"))
    if role not in roles:
        raise KeyError(f"判据包未注册角色 {role}（可用：{[k for k in roles if not k.startswith(chr(95))]}）")
    tpl = (d / f"{role}.md").read_text(encoding="utf-8")
    return tpl, roles[role]


def render(tpl: str, **kw) -> str:
    """占位符渲染（.replace 逐键，模板内 JSON 花括号安全）。"""
    for k, v in kw.items():
        tpl = tpl.replace("{" + k + "}", str(v))
    return tpl


def leftover_placeholders(tpl: str):
    """模板渲染后残留的裸 {placeholder} 令牌——有残留=判据包模板与注入值不匹配，发送前必查。"""
    return sorted(set(PLACEHOLDER_RE.findall(tpl)))


def resolve_role(explicit_role, seed_mode: bool) -> str:
    """角色缺省解析：seed/doc 模式缺省 SEED，review 缺省 E（修 2026-09-10 P0：--seed 撞默认 E 发错模板）。"""
    return explicit_role if explicit_role else ("SEED" if seed_mode else "E")


def _assert_filled(payload: str, role: str):
    """按判据包注册表校验：该角色声明的 placeholders 必须全部被填充（注册表字段自此生效，
    不再是死配置）。残留即 raise——带占位符发出去=评审包作废+污染统计。"""
    _, cfg = load_criteria(role)
    leftover = [p for p in cfg.get("placeholders", []) if f"{{{p}}}" in payload]
    if leftover:
        raise RuntimeError(f"判据包 {role} 模板占位符未填充：{leftover}——检查模板/注入值匹配")
    general = leftover_placeholders(payload)
    if general:
        print(f"[payload] ⚠ 模板残留未知占位符 {general}（不在注册表 placeholders 内，请修包）")


def build_payload(role: str, chapter: int, chapter_text: str) -> str:
    tpl, _ = load_criteria(role)
    payload = render(tpl, chapter=chapter, chapter_text=chapter_text,
                     seed_label=f"ch{chapter}", seed_text=chapter_text)
    _assert_filled(payload, role)
    return payload


def build_doc_payload(role: str, label: str, text: str, chapter: int = 0) -> str:
    """seed/doc 共用：种子/文档文本同时填 {seed_text} 与 {chapter_text}，
    哪种占位风格的判据包都能注入（修 --doc+E 模板正文注不进去的 P0）。"""
    tpl, _ = load_criteria(role)
    payload = render(tpl, seed_label=label, seed_text=text, chapter=chapter, chapter_text=text)
    _assert_filled(payload, role)
    return payload


def parse_reset_minutes(text: str):
    """从额度横幅解析剩余分钟数。锚定「重置/reset」关键词再取时间，防把正文里的「3小时」误当重置时刻。"""
    t = (text or "").lower()
    for kw in ("距离限制重置还剩", "限制重置还剩", "重置还剩", "resets in", "reset in", "reset(s)? in"):
        i = t.find(kw)
        if i < 0:
            continue
        window = t[i:i + 60]
        hm = re.search(r"(\d+)\s*(?:个)?小时|(\d+)\s*h(?:ours?)?(?![a-z])", window)
        mm = re.search(r"(\d+)\s*(?:个)?分钟|(\d+)\s*m(?:inutes?)?(?![a-z])", window)
        h = next((g for g in (hm.groups() if hm else ()) if g), None)
        m = next((g for g in (mm.groups() if mm else ()) if g), None)
        if h or m:
            return (int(h or 0)) * 60 + (int(m or 0))
        return None
    return None


def parse_ban_until(text: str):
    """账号级禁言/封禁截止时刻（实拍：deepseek「你的账号已被禁言至 2026 年 9 月 11 日 10:10」）。"""
    m = re.search(r"(?:禁言|封禁)[^0-9]{0,8}(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日\s*(\d{1,2})[:：](\d{2})",
                  text or "")
    if m:
        try:
            return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4)), int(m.group(5)))
        except Exception:
            return None
    return None


def match_quota(text: str, seat: str):
    """纯函数：文本命中该席额度墙标记列表（小写 contains）。"""
    marks = SEATS[seat].get("quota_wall") or []
    low = (text or "").lower()
    return [m for m in marks if m in low]


def soft_limit_text_ok(body, seat: str):
    """PB-040（2026-09-17）：软限制横幅在位且本席明确「文本聊天可用」时，
    纯文本评审（E/A/SEED 全部纯文本）不熔断，只记台账事件。"""
    softs = SEATS[seat].get("soft_wall") or []
    return bool(softs) and any(s in (body or "") for s in softs)


# ── 额度台账（2026-09-10 v1.7：冷却文件升级为全席额度记录本，董事长拍板）──
# 每席一行：免费版额度语义（window/weekly_pool/points/unknown）+ 当前状态 + 重置时刻/剩余额度 + 最近事件与证据。
# 状态机：exhausted 且未到 until_ts → 拒跑；过了 until_ts → 自动翻 available（待发送验证）；
# weekly_pool（grok，2026-09 温养 v2 配套调研口径）：until_ts 语义=「本周池耗尽标记/周界」而非短冷却时刻；
#   台账打印行对 weekly_pool 显示周口径而非时刻口径（见 ledger_render）。
# unusable（账号挂起/未登录）/disabled（用户拍板停用）→ 拒跑；unknown/available → 放行。
# 更新时机：probe 体检、每席尝试后（成功/熔断/失败）、撞墙瞬间、手工 --ledger-set；每次运行结束打印整表。
# 不编数字：平台不暴露余额的席位如实标「未探明/待发送验证」。文件与 profile 同址，技能/N2 副本共用。
LEDGER_FILE = Path(os.environ.get(
    "WEB_COMMITTEE_LEDGER",
    str(Path.home() / ".chrome-profiles/web-committee/quota_ledger.json")))
LEDGER_STATUSES = ("available", "exhausted", "unusable", "unknown", "disabled")
# 温养纪律 v2（2026-09-16 董事长拍板，推翻 09-10 计数器制）：
# 缺省 0 = 不设每日计数上限，额度与否交给熔断三道闸读平台信号自动管；
# sends_today 仍照记（台账读数不断）。要试验性限流时用 env 设正整数。
DAILY_SEND_LIMIT = int(os.environ.get("WEB_COMMITTEE_DAILY_LIMIT", "0"))


def _default_entry(seat):
    return {
        "plan": "free",
        "quota_kind": SEATS[seat].get("quota_kind", "unknown"),
        "status": "unknown",
        "until_ts": None,
        "remaining": None,
        "reset_note": None,
        "last_checked_ts": None,
        "last_event": "初始建档",
        "evidence": None,
        "source": "seed",
    }


def ledger_load():
    """读台账；首次缺失时从旧 quota_cooldown.json 迁移，并为全部席位建档（停用席→disabled）。"""
    d = {}
    try:
        d = json.loads(LEDGER_FILE.read_text(encoding="utf-8"))
    except Exception:
        try:
            old = json.loads(COOLDOWN_FILE.read_text(encoding="utf-8"))
        except Exception:
            old = {}
        d = {"_comment": "web_committee 全席额度台账（免费版口径）。status: available/exhausted/unusable/unknown/disabled",
             "seats": {}}
        for seat in SEATS:
            ent = _default_entry(seat)
            if not SEATS[seat].get("enabled", True):
                ent.update(status="disabled", last_event="席位停用（用户拍板）")
            if seat in old:
                ent.update(status="exhausted", until_ts=old[seat].get("until_ts"),
                           reset_note=old[seat].get("reason"), last_event="自旧冷却文件迁移",
                           evidence=old[seat].get("reason"), source="import")
            d["seats"][seat] = ent
        ledger_save(d)
    changed = False
    for seat in SEATS:
        if seat not in d.get("seats", {}):
            d.setdefault("seats", {})[seat] = _default_entry(seat)
            changed = True
    if changed:
        ledger_save(d)
    return d


def ledger_save(d):
    d["updated_ts"] = datetime.now().isoformat(timespec="seconds")
    LEDGER_FILE.parent.mkdir(parents=True, exist_ok=True)
    LEDGER_FILE.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def ledger_update(seat, status=None, until=None, remaining=None, reset_note=None,
                  event=None, evidence=None, source=None, checked=True):
    """按字段更新一席；status=None 保持原状态；状态非 exhausted 时清 until_ts。"""
    d = ledger_load()
    ent = d["seats"].setdefault(seat, _default_entry(seat))
    if status is not None:
        ent["status"] = status
    if until is not None:
        ent["until_ts"] = until.isoformat(timespec="seconds") if isinstance(until, datetime) else until
    elif ent.get("status") != "exhausted":
        ent["until_ts"] = None
    if remaining is not None:
        ent["remaining"] = remaining
    if reset_note is not None:
        ent["reset_note"] = reset_note
    if event is not None:
        ent["last_event"] = str(event)[:160]
    if evidence is not None:
        ent["evidence"] = str(evidence)[:160]
    if source is not None:
        ent["source"] = source
    if checked:
        ent["last_checked_ts"] = datetime.now().isoformat(timespec="seconds")
    ledger_save(d)
    return ent


def parse_flex_until(s):
    """'2026-09-10 22:41' / ISO / '13小时49分钟' / '13h49m' / '90m' → datetime；解析不出 None。"""
    s = (s or "").strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(s, fmt)
        except Exception:
            pass
    mins = parse_reset_minutes(s)
    if mins is None:  # 裸时长（CLI 手工输入无「重置」锚点）
        h = next((int(m.group(1)) for m in (re.search(r"(\d+)\s*(?:个)?小时", s),
                                            re.search(r"(\d+)\s*h(?![a-z])", s, re.I)) if m), 0)
        mi = next((int(m.group(1)) for m in (re.search(r"(\d+)\s*(?:个)?分钟", s),
                                             re.search(r"(\d+)\s*m(?![a-z])", s, re.I)) if m), 0)
        mins = h * 60 + mi if (h or mi) else None
    return datetime.now() + timedelta(minutes=mins) if mins else None


def ledger_check(seat):
    """跑前判定 → (usable, reason)。exhausted 过期自动翻 available（待发送验证）。"""
    ent = ledger_load()["seats"].get(seat) or {}
    st = ent.get("status", "unknown")
    if st == "exhausted":
        until = None
        try:
            until = datetime.fromisoformat(ent["until_ts"]) if ent.get("until_ts") else None
        except Exception:
            pass
        if until and datetime.now() < until:
            return False, f"额度耗尽，{until:%m-%d %H:%M} 解封（台账）"
        ledger_update(seat, status="available", event="冷却期满自动恢复（待发送验证）", source="auto")
        return True, "冷却期满，自动恢复待验"
    if st == "unusable":
        return False, f"不可用：{ent.get('last_event', '')}"
    if st == "disabled":
        return False, "席位停用"
    return True, "台账可用" if st == "available" else "未探明，发送即验证"


def _extract_evidence(text, markers):
    """取第一条命中额度标记的整行（截 80 字）作证据。"""
    for ln in (text or "").splitlines():
        ln = ln.strip()
        if not ln:
            continue
        low = ln.lower()
        if any(m in low for m in markers):
            return ln[:80]
    return None


def ledger_mark_exhausted_from_page(page, seat, why):
    """撞墙瞬间落台账：解析剩余时间+证据行。返回解封时刻。"""
    try:
        body = page.evaluate("document.body.innerText")
    except Exception:
        body = ""
    mins = parse_reset_minutes(body)
    until = datetime.now() + timedelta(minutes=(mins or DEFAULT_COOLDOWN_MIN) + 5)
    ledger_update(seat, status="exhausted", until=until,
                  reset_note=f"{'解析 ' + str(mins) + 'min' if mins else '默认 12h'}（{why}）",
                  event=f"额度墙命中：{why}",
                  evidence=_extract_evidence(body, SEATS[seat].get("quota_wall") or []),
                  source="run")
    print(f"[{seat}] ⛔ 额度熔断（{why}）：台账记 exhausted 至 {until:%m-%d %H:%M}"
          + ("" if mins else "（默认值）"))
    return until


def _glm_points(page, seat):
    """积分制席位（glm）读侧栏「积分 N」余额；读不到 None（不编数）。"""
    if SEATS[seat].get("quota_kind") != "points":
        return None
    try:
        m = re.search(r"积分\s*([0-9][0-9,.*]*)", page.evaluate("document.body.innerText"))
        return f"积分 {m.group(1)}" if m else None
    except Exception:
        return None


def _fmt_width(s, w):
    """CJK 宽度感知的定宽左对齐。"""
    import unicodedata
    s = str(s if s is not None else "")
    pad = max(0, w - sum(2 if unicodedata.east_asian_width(ch) in "FW" else 1 for ch in s))
    return s + " " * pad


def ledger_render(d=None):
    """人读整表：看到即知道各席还有没有空间。"""
    d = d or ledger_load()
    header = ("席位", "状态", "剩余/重置", "今日发送", "最近事件", "最近核查", "来源")
    widths = (9, 10, 24, 8, 40, 17, 8)
    lines = [f"额度台账（更新于 {d.get('updated_ts', '')} · 免费版口径）",
             " | ".join(_fmt_width(h, w) for h, w in zip(header, widths))]
    for seat in SEATS:
        ent = d.get("seats", {}).get(seat, {})
        st = ent.get("status", "unknown")
        if SEATS[seat].get("quota_kind") == "weekly_pool":
            # 周池席位显示周口径而非时刻口径（2026-09-16 温养 v2 配套）
            if st == "exhausted":
                q = "本周池耗尽（等待周重置）"
            elif ent.get("remaining"):
                q = str(ent["remaining"])
            else:
                q = {"available": "本周池有空间（额度未验证）", "unknown": "未探明（周池）"}.get(st, "-")
        elif st == "exhausted" and ent.get("until_ts"):
            try:
                q = "至 " + datetime.fromisoformat(ent["until_ts"]).strftime("%m-%d %H:%M")
            except Exception:
                q = str(ent.get("until_ts"))
        elif ent.get("remaining"):
            q = str(ent["remaining"])
        else:
            q = {"available": "有空间（额度未验证）", "unknown": "未探明"}.get(st, "-")
        sent = (ent.get("sends_today") or 0) if ent.get("last_send_date") == datetime.now().strftime("%F") else 0
        row = (seat, st, q, f"{sent}/日" if DAILY_SEND_LIMIT <= 0 else f"{sent}/{DAILY_SEND_LIMIT}", ent.get("last_event", ""),
               (ent.get("last_checked_ts") or "")[5:16], ent.get("source", ""))
        lines.append(" | ".join(_fmt_width(c, w) for c, w in zip(row, widths)))
    return "\n".join(lines)


def ledger_apply_set(spec):
    """手工改台账：'seat=status[:细节]'。exhausted 细节=ISO 时刻/相对时长（缺省 12h）；
    available 细节=余额备注。返回错误串或 None。"""
    seat, _, rest = (spec or "").partition("=")
    seat = seat.strip()
    if seat not in SEATS:
        return f"未知席位 {seat}（可选：{'/'.join(SEATS)}）"
    st, _, detail = rest.partition(":")
    st = st.strip().lower()
    detail = detail.strip()
    if st not in LEDGER_STATUSES:
        return f"非法状态 {st!r}（可选：{'/'.join(LEDGER_STATUSES)}）"
    until = None
    reset_note = None
    if st == "exhausted":
        until = parse_flex_until(detail)
        if until is None:
            until = datetime.now() + timedelta(minutes=DEFAULT_COOLDOWN_MIN)
        reset_note = f"至 {until:%m-%d %H:%M}（手工）"
    ledger_update(seat, status=st, until=until, reset_note=reset_note,
                  remaining=(detail if st == "available" and detail else None),
                  event=f"手工设置：{detail or st}", source="manual")
    return None


def scan_enforcement(page, seat, why):
    """编辑器缺席等异常路径的账号级扫描：禁言横幅/额度墙命中即落台账（exhausted+until 语义）。
    返回人读描述或 None。"""
    try:
        body = page.evaluate("document.body.innerText")
    except Exception:
        return None
    ban = parse_ban_until(body)
    if ban and datetime.now() < ban:
        ledger_update(seat, status="exhausted", until=ban,
                      reset_note=f"禁言至 {ban:%m-%d %H:%M}", event=f"{why}：命中禁言横幅",
                      evidence=_extract_evidence(body, ("禁言", "封禁", "违反用户使用规范")),
                      source="probe" if why.startswith("probe") else "run")
        return f"禁言横幅（至 {ban:%m-%d %H:%M}）"
    hits = match_quota(body, seat)
    if hits:
        if soft_limit_text_ok(body, seat):
            ledger_update(seat, status="available",
                          event=f"软限制在位（{'，'.join(hits)}），纯文本任务放行",
                          evidence=_extract_evidence(body, SEATS[seat].get("soft_wall") or []),
                          source="probe" if why.startswith("probe") else "run")
            return None
        ledger_mark_exhausted_from_page(page, seat, why)
        return "额度墙标记（已落台账）"
    return None


def daily_limit_hit(seat):
    """温养上限 v2：仅当 WEB_COMMITTEE_DAILY_LIMIT 显式设正整数时生效；0=信号驱动不计数拦。"""
    if DAILY_SEND_LIMIT <= 0:
        return None
    ent = ledger_load()["seats"].get(seat) or {}
    today = datetime.now().strftime("%F")
    if ent.get("last_send_date") == today and int(ent.get("sends_today") or 0) >= DAILY_SEND_LIMIT:
        return f"今日已发送 {ent.get('sends_today')} 次，达试验限流上限 {DAILY_SEND_LIMIT}（env WEB_COMMITTEE_DAILY_LIMIT）"
    return None


def quota_wall_hit(page, seat: str):
    """全页扫额度墙（老版只扫尾部 3000 字会漏横幅）。"""
    marks = SEATS[seat].get("quota_wall") or []
    if not marks:
        return None
    try:
        body = page.evaluate("document.body.innerText")
    except Exception:
        return None
    return match_quota(body, seat) or None


def parse_response(text: str, role: str):
    """解析 web 判词 → (grade, dict)。strict=整体 json.loads；loose=键值抽取；loose2=正则兜底；fail=不入统计。
    必备键/loose 键/中文别名全部读判据包 roles.json（换判据不改代码）。"""
    _, cfg = load_criteria(role)
    required, loose_keys = cfg["required"], cfg["loose_keys"]
    aliases = cfg.get("loose_aliases", {})
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.M)
    a, b = t.find("{"), t.rfind("}")
    if a == -1 or b <= a:
        # 纯散文判词（全无花括号）：strict/loose 无门，loose2 直接扫全文——这正是兜底的主战场
        body = t
    else:
        body = t[a:b + 1]
    for grade, candidate in (("strict", body), ("loose", body.replace("\n", "\\n"))):
        try:
            d = json.loads(candidate)
            if all(k in d for k in required):
                return grade, d
        except Exception:
            continue
    # loose2：正则抽关键字段（散文判词兜底，字段齐才算 loose；支持中文别名）
    scores = {}
    for k in loose_keys:
        for cand in [k] + [a for a, v in aliases.items() if v == k]:
            m = re.search(rf"{re.escape(cand)}[^0-9]{{0,12}}(\d+)", body)
            if m:
                scores[k] = int(m.group(1))
                break
    if len(scores) == len(loose_keys):
        vm = re.search(r"verdict[^a-z]{0,8}(pass|warn|reject|proceed|restructure)", body)
        vv = VERDICT_MAP.get(vm.group(1), "warn") if vm else "warn"
        return "loose2", {"scores": scores, "verdict": vv}
    return "fail", None


def sanitize_verdict(d: dict, role: str):
    """判词归一化：大小写/同义词映射进标准值域；scores 强转 int。异常值打标不丢弃（保留 raw 真相）。"""
    v = d.get("verdict")
    if isinstance(v, str):
        nv = VERDICT_MAP.get(v.strip(), VERDICT_MAP.get(v.strip().lower(), v.strip().lower()))
        d["verdict"] = nv
        if nv not in ROLE_VERDICTS.get(role, set()):
            d["verdict_nonstandard"] = True
    sc = d.get("scores")
    if isinstance(sc, dict):
        for k, x in list(sc.items()):
            try:
                sc[k] = int(x)
            except Exception:
                pass
    return d


def pace(page, sec=5.0, why=""):
    print(f"    [pace] {why} 前停 {sec:.1f}s（R2 ≥5s）")
    page.wait_for_timeout(sec * 1000)


def find_editor(page, seat):
    """按席等待期轮询全部候选选择器（kimi 水合 ~20-30s 实测，故按截止时间轮询）。"""
    deadline = time.time() + SEATS[seat].get("editor_wait_s", 12)
    while time.time() < deadline:
        for sel in SEATS[seat]["editor"]:
            try:
                page.wait_for_selector(sel, timeout=2000)
                return sel
            except Exception:
                continue
    return None


def _toggle_is_active(loc):
    """模式控件状态嗅探：True=已开启 False=明确关闭 None=读不出（无 aria 且 class 无信号）。"""
    try:
        for attr in ("aria-pressed", "aria-checked"):
            v = loc.get_attribute(attr)
            if v is not None:
                return v.strip().lower() == "true"
        cls = (loc.get_attribute("class") or "").lower()
        if "unchecked" in cls or "inactive" in cls:
            return False
        if any(k in cls for k in ("active", "checked", "selected")):
            return True
        return None
    except Exception:
        return None


def _find_first(page, sels):
    """按序试选择器，返回 (sel, locator.first) 或 (None, None)。"""
    for sel in sels:
        try:
            loc = page.locator(sel)
            if loc.count() > 0:
                return sel, loc.first
        except Exception:
            continue
    return None, None


def _escape_quiet(page):
    try:
        page.keyboard.press("Escape")
        page.wait_for_timeout(5000)
    except Exception:
        pass


def _premium_verified(page, sels):
    """档位生效证实：候选选择器在位且状态非明确关闭（aria 可读时要求已激活，纯存在性验证型
    控件——如 grok 触发钮/glm 极致标签——在位即算）。"""
    if not sels:
        return False
    for sel in sels:
        try:
            loc = page.locator(sel)
            if loc.count() == 0:
                continue
            if _toggle_is_active(loc.first) is False:
                continue
            return True
        except Exception:
            continue
    return False


def enable_premium_mode(page, seat):
    """提交前启用该席高端档（思考/专家模式）。策略组依序尝试；命中失败诚实降级
    （partial/unverified）照发但台账可筛，不阻塞评审（缺席宽容红线）。
    最后一步（toggle）：已开启跳点；点击后收敛验证——读出明确未激活补点一次（防点击被吞），
    仍读不出查 MODE_PREMIUM_VERIFY 表。核对步（{"verify": ...}）只在位核对不点击。"""
    strategies = MODE_PREMIUM.get(seat) or []
    if not strategies:
        return "premium:unconfigured"
    tried = []
    for si, strategy in enumerate(strategies, 1):
        notes = []
        toggle_sels = None
        verify_sels = None
        failed = False
        for i, step in enumerate(strategy):
            is_toggle = i == len(strategy) - 1
            if isinstance(step, dict) and "verify" in step:
                sel, _ = _find_first(page, step["verify"])
                if sel:
                    notes.append(f"step{i + 1}:verify·{sel}")
                    verify_sels = step["verify"]
                else:
                    _escape_quiet(page)
                    failed = True
                break
            sel, loc = _find_first(page, step)
            if sel is None:
                _escape_quiet(page)  # 菜单可能开了一半，收掉防后续注入误触
                failed = True
                break
            if is_toggle and _toggle_is_active(loc) is True:
                notes.append(f"step{i + 1}:{sel}·已开启跳点")
                toggle_sels = step
                verify_sels = MODE_PREMIUM_VERIFY.get(seat) or step
                break
            loc.click(timeout=2500)
            notes.append(f"step{i + 1}:{sel}")
            # R2 v2：动作间隔随机化 5–12s（治行为风控的拟人化，替代固定 5s 的机械节奏）
            page.wait_for_timeout(int(random.uniform(5000, 12000)))
            if is_toggle:
                toggle_sels = step
                verify_sels = MODE_PREMIUM_VERIFY.get(seat) or step
                break
        if failed:
            tried.append(f"策略{si}未命中")
            continue
        if _premium_verified(page, verify_sels):
            return "premium(" + ";".join(notes) + ")"
        # 收敛补点：控件在位且读出明确未激活→再点一次（防点击被吞/初始态翻转）
        if toggle_sels:
            sel, loc = _find_first(page, toggle_sels)
            if sel and _toggle_is_active(loc) is False:
                loc.click(timeout=2500)
                notes.append("补点一次")
                page.wait_for_timeout(5000)
                if _premium_verified(page, verify_sels):
                    return "premium(" + ";".join(notes) + ")"
        return "premium:unverified(" + ";".join(notes) + ")"
    return "premium:partial(" + ";".join(tried) + ")"


def probe_mode(page, seat, deep=False):
    """体检：探高端档入口是否在位。deep=真点首策略第一步入口（幂等控件：radio/开菜单）核对
    后续步选择器在位（菜单项只看不点，Escape 收掉），修两步席位菜单项探不到的假信心。"""
    strategies = MODE_PREMIUM.get(seat) or []
    if not strategies:
        return "未配置高端档"
    strategy = strategies[0]
    first = strategy[0]
    first_sels = first.get("verify") if isinstance(first, dict) and "verify" in first else first
    entry, _ = _find_first(page, first_sels)
    if entry is None:
        return "入口未命中（改版嫌疑：dump 骨架实拍→改 MODE_PREMIUM→回写 SKILL.md）"
    if len(strategy) == 1:
        tag = "（verify 核对型）" if isinstance(first, dict) and "verify" in first else ""
        return f"入口在位（{entry}）{tag}"
    if not deep:
        return f"入口在位（{entry}）；后续 {len(strategy) - 1} 步未核（--deep 开菜单核对）"
    try:
        page.locator(entry).first.click(timeout=2500)
        page.wait_for_timeout(5000)
        nxt = strategy[1]
        nxt_sels = nxt.get("verify") if isinstance(nxt, dict) and "verify" in nxt else nxt
        for sel in nxt_sels:
            try:
                if page.locator(sel).count() > 0:
                    return f"入口+下一步在位（{entry} → {sel}）"
            except Exception:
                continue
        return f"入口在位（{entry}）但下一步未命中（改版嫌疑，dump 实拍后改表）"
    except Exception as e:
        return f"入口在位（{entry}）开菜单失败 {str(e)[:60]}"
    finally:
        _escape_quiet(page)


def send_payload(page, seat, payload, ed_sel=None):
    """注入+发送。ed_sel=上游已定位的编辑器选择器（避免二次查找撞上重渲染脱钩）。"""
    cfg = SEATS[seat]
    if not ed_sel:
        ed_sel = find_editor(page, seat)
    if not ed_sel:
        raise RuntimeError("editor 未定位")
    ed = page.locator(ed_sel).first
    ed.click()
    page.wait_for_timeout(800)
    ed.evaluate("(el, txt) => document.execCommand('insertText', false, txt)", payload)
    page.wait_for_timeout(1500)
    if cfg["send"]["type"] == "js":
        ed.press("Enter")
    else:
        for bsel in cfg["send_btn"]:
            try:
                page.locator(bsel).first.click(timeout=4000)
                break
            except Exception:
                continue
    page.wait_for_timeout(2000)


def composer_still_full(page, ed_sel):
    """发送回执验证：True=composer 仍留有文本（发送未生效：静默失败/IME 吃掉 Enter/超字数上限）。"""
    try:
        return bool(page.locator(ed_sel).first.inner_text().strip())
    except Exception:
        return False


def composer_char_wall(seat):
    """各站 composer 字数墙（经验值，超限即静默不发送）。"""
    return SEATS[seat].get("char_wall", 6000)


def upload_attachment(page, seat, attach_path, ed_sel=None):
    """PB-031 附件通道：把 .md/.txt 文件经 CDP set_input_files 灌进该席隐藏 file input。

    返回 (ok: bool, note: str)。失败不 raise（走调用方降级逻辑），note 说明原因。
    - 该席 upload.supported=False → 不支持附件，返回 False+「站点未实测附件入口」
    - 逐候选 file_input 选择器试点命中即灌；全无命中 → False+「file input 未定位」
    - 灌入后等附件解析：轮询 3s 内出现附件卡片/文件名 chip 再认 ok；解析中不算无回复
    """
    up = (SEATS[seat].get("upload") or {})
    if not up.get("supported"):
        return False, f"{seat} 未实测附件入口（supported=False）"
    if not attach_path or not os.path.exists(attach_path):
        return False, f"附件文件不存在 {attach_path}"
    for fsel in up.get("file_input", []):
        try:
            inp = page.locator(fsel).first
            inp.set_input_files(attach_path, timeout=4000)
        except Exception as e:
            continue
        # 等附件解析完成：文件 chip/卡片名 或 input.files 计数
        parsed = False
        for _ in range(12):  # 最长 ~12s
            page.wait_for_timeout(1000)
            try:
                if int(page.evaluate(
                    "(s) => { const i = document.querySelector(s); "
                    "return i && i.files ? i.files.length : 0; }", fsel) or 0) > 0:
                    parsed = True
                    break
            except Exception:
                continue
            # 附件卡片（文件名 chip）出现也算解析完
            try:
                if page.locator(f'[class*="attach"], [class*="upload"], '
                                 f'[aria-label*="{os.path.basename(attach_path)}"]').count() > 0:
                    parsed = True
                    break
            except Exception:
                continue
        if parsed:
            return True, f"{seat} 附件已灌入（{os.path.basename(attach_path)}）"
        # PB-031 卡点（deepseek 9223 实拍 2026-09-17）：CDP DOM.setFileInputFiles 成功但
        # input.files 计数恒 0——框架 JS 拦截原生赋值（React 受控 input / change 事件未触发）。
        # 回形针按钮走系统文件对话框，自动化打不开。结论：deepseek 附件通道暂不可用，
        # 回退截断路径。后续需 Playwright 真实文件选择器（set_input_files 走 UI 层）重试。
        return False, f"{seat} 附件灌入后未观察到解析完成（CDP DOM 直灌被框架 JS 拦截，files.count=0）"
    return False, f"{seat} file input 未定位（候选 {up.get('file_input')}）"


def decide_payload_path(payload, attach_path, seat):
    """PB-031 字数墙判定：返回 (mode, note)。
    - 无附件 或 该站不支持附件 → ("text", ...)：仍走纯文本截断路径
    - payload 超字数墙 且 该站支持附件 → ("attach", ...)：正文走附件，composer 只留评审指令
    - payload 未超墙 → ("text", ...)：纯文本路径（向后兼容默认）
    """
    wall = composer_char_wall(seat)
    sup = bool((SEATS[seat].get("upload") or {}).get("supported"))
    if attach_path and len(payload) > wall and sup:
        return "attach", f"payload {len(payload)} 字符超 {seat} 字数墙 {wall}，切附件路径"
    if attach_path and len(payload) > wall and not sup:
        return "text", f"payload {len(payload)} 超 {seat} 字数墙 {wall} 但该站不支持附件——仍走截断（告警不静默）"
    return "text", "纯文本路径（向后兼容）"


# 散文判词完成标记（2026-10-01 fresh_loop 试点）：思考档在「我的判断：」后常停顿 >15s，
# 长度三轮稳定把半截散文当成品收走（111/5 两章连截实证）。散文协议（末行 概率：N%）下，
# 命中末行标记才算收完；JSON 判词流程不受影响（True/False 分支原样）。
PROSE_DONE_RE = re.compile(r'概率[：:]\s*\d+(?:\.\d+)?\s*%\s*$', re.M)

def looks_complete_json(text):
    """判词完整性守卫（2026-09-12 实拍事故）：返回 True/False/None。

    None  = 不是 JSON 起点（散文判词，交给 loose 抽取，不做完整性要求）；
    True  = 花括号配平且字符串闭合（可交付解析）；
    False = 半截（流式未收完 / 思考档长停顿）——**不许当收卷完成**。

    事故实证：chatgpt premium(带思考) 一轮里，模型先吐 `{"schema":"editor_committee_v1",
    "seat_role":"E","_` 50 字符就进入长时间思考，收卷的"长度三轮稳定(15s)"判据在此把半截稿
    当成品收走 → parse_fail（raw 只 50 字节）。故长度稳定不再单独构成完成条件。
    """
    s = (text or "").strip()
    if not s or not s.startswith("{"):
        return None
    depth, in_str, esc = 0, False, False
    for ch in s:
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return not in_str
    return False


def collect_response(page, seat, base_counts, wait_s=None):
    """轮询收卷：新节点出现 + 文本长度三轮稳定 + **判词完整性**（JSON 配平）。

    长度稳定只说明"没在变"，不说明"收完了"（思考档会长时间静默）——所以完整时立即交付，
    只稳定但半截时继续等（保留最长候选），到点仍不完整则返回最长候选交解析层记 parse_fail。
    """
    cfg = SEATS[seat]
    deadline = time.time() + (wait_s or cfg["wait_s"])
    last_len, stable = -1, 0
    text, used, best = "", None, ""
    while time.time() < deadline:
        for sel in cfg["extract"]:
            try:
                loc = page.locator(sel)
                n = loc.count()
                if n > base_counts.get(sel, 0):
                    text = loc.nth(n - 1).inner_text()
                    used = sel
                    break
            except Exception:
                continue
        body_now = page.evaluate("document.body.innerText")
        if match_quota(body_now, seat):
            if soft_limit_text_ok(body_now, seat):
                ledger_update(seat, status="available",
                              event="软限制在位，纯文本评审放行",
                              source="run")
            else:
                return None, "quota_wall"
        if len(text or "") > len(best):
            best = text
        if text:
            if len(text) == last_len:
                stable += 1
                if stable >= 3:
                    _done = looks_complete_json(text)
                    if _done is False or (_done is None and not (text and PROSE_DONE_RE.search(text))):
                        stable = 0        # 半截：继续等（思考档静默不再误判完成；散文见末行概率标记才算收完）
                    else:
                        return text, used
            else:
                stable = 0
            last_len = len(text)
        page.wait_for_timeout(5000)
    # 到点仍未完整：返回最长候选（解析层会记 parse_fail 并留 raw，便于事后定性）
    cand = best if len(best or "") > len(text or "") else text
    return (cand, used) if cand else (None, "timeout")


def review_seat(ctx, seat, role, label, payload, out_dir, attach_path=None):
    cfg = SEATS[seat]
    ts = datetime.now().strftime("%F %T")
    # ── 闸3：台账拦截——冷却/停用/不可用席连页面都不导航（不 goto、不登录态触碰，零足迹）──
    if not args_ignore_cooldown[0]:
        usable, why = ledger_check(seat)
        if not usable:
            print(f"[{seat}/{role}] ⛔ 台账拦截：{why}——直接缺席，不导航不发送"
                  f"（--ignore-cooldown 可显式越过）")
            return {"seat": seat, "family": cfg["family"], "role": role, "label": label, "ts": ts,
                    "status": "ledger_skip", "ledger_reason": why}
        why = daily_limit_hit(seat)
        if why:
            print(f"[{seat}/{role}] ⛔ 温养上限：{why}——直接缺席（WEB_COMMITTEE_DAILY_LIMIT 可调）")
            return {"seat": seat, "family": cfg["family"], "role": role, "label": label, "ts": ts,
                    "status": "daily_limit", "ledger_reason": why}
    page = ctx.new_page()
    rec = {"seat": seat, "family": cfg["family"], "role": role, "label": label, "ts": ts,
           "status": "error"}
    ed = None
    try:
        page.goto(cfg["url"], timeout=35000, wait_until="domcontentloaded")
        page.wait_for_timeout(6000)
        fg = cfg.get("fresh_guard")
        if fg:
            for _ in range(fg.get("retry_goto", 3)):
                if fg["url_not_contains"] not in page.url:
                    break
                print(f"[{seat}/{role}] 线程不新鲜（落在旧会话），重navigate取全新线程")
                page.goto(cfg["url"], timeout=35000, wait_until="domcontentloaded")
                page.wait_for_timeout(5000)
        wall = login_wall_hit(page, seat)
        if wall:
            ledger_update(seat, status="unusable", event=f"未登录（墙标记：{'/'.join(wall)}）",
                          source="run")
            raise RuntimeError(f"未登录（墙标记：{'/'.join(wall)}）——跳过不硬塞")
        ed = find_editor(page, seat)
        if not ed:
            # 粘滞态恢复：站点把 base URL 落进欢迎页/上一会话时，点「新聊天」类控件重建编辑器
            for t in ("新聊天", "New chat", "新建对话", "新对话"):
                try:
                    page.locator(
                        f'a[aria-label*="{t}"], button[aria-label*="{t}"], '
                        f'a:has-text("{t}"), button:has-text("{t}")'
                    ).first.click(timeout=2500)
                    page.wait_for_timeout(3000)
                    ed = find_editor(page, seat)
                    if ed:
                        print(f"[{seat}/{role}] 粘滞态恢复：点「{t}」重建编辑器")
                        break
                except Exception:
                    continue
        if not ed:
            # 最后韧性：整页重载一次（编辑器偶发不挂载=站点侧限流/懒渲染，重载常能唤回）
            try:
                page.reload(timeout=30000, wait_until="domcontentloaded")
                page.wait_for_timeout(SEATS[seat].get("editor_wait_s", 12) * 1000 + 4000)
                ed = find_editor(page, seat)
                if ed:
                    print(f"[{seat}/{role}] 重载后编辑器在位")
            except Exception:
                pass
        if not ed:
            hit = scan_enforcement(page, seat, "编辑器缺席")
            if hit:
                rec["status"] = "quota_wall"  # 台账已落，except 不再覆盖事件
                raise RuntimeError(f"editor 缺席——{hit}")
            raise RuntimeError("editor 缺席（含新聊天恢复+重载尝试，留人查）")
        # ── 闸1：发送前全页扫额度墙，命中即一封不发 ──
        q = quota_wall_hit(page, seat)
        if q:
            until = ledger_mark_exhausted_from_page(page, seat, "发送前额度墙")
            rec.update(status="quota_wall", cooldown_until=until.isoformat(timespec="seconds"))
            raise RuntimeError(f"发送前即见额度墙（{'/'.join(q)}）——未发送，熔断至 {until:%m-%d %H:%M}")
        if len(payload) > 6000:
            print(f"[{seat}/{role}] ⚠ payload {len(payload)} 字符，超各站 composer 常见上限，"
                  f"发送失败风险高（超限会静默不发送）")
        # PB-031 字数墙切附件：超墙且该站支持附件 → 正文走附件，composer 只留评审指令
        path_mode, path_note = decide_payload_path(payload, attach_path, seat)
        if path_mode == "attach":
            print(f"[{seat}/{role}] {path_note}")
            ok_up, up_note = upload_attachment(page, seat, attach_path, ed_sel=ed)
            if not ok_up:
                print(f"[{seat}/{role}] ⚠ 附件通道失败（{up_note}），回退纯文本截断路径")
                path_mode = "text"
        if args_mode[0] == "premium":
            pace(page, 5, "启用高端档")
            rec["mode"] = enable_premium_mode(page, seat)
            print(f"[{seat}/{role}] 档位：{rec['mode']}")
        else:
            rec["mode"] = args_mode[0]  # fast=明确快速档不动开关；keep=旧行为不碰档位
        base_counts = {}
        for sel in cfg["extract"]:
            try:
                base_counts[sel] = page.locator(sel).count()
            except Exception:
                base_counts[sel] = 0
        pace(page, 5, "注入评审包")
        if path_mode == "attach":
            short_instr = (f"评审以下已上传文档（全文见附件）：角色 {role}，"
                           f"标签 {label}。只输出判词 JSON。")
            send_payload(page, seat, short_instr, ed_sel=ed)
            rec["payload_path"] = "attach"
        else:
            send_payload(page, seat, payload, ed_sel=ed)
            rec["payload_path"] = "text"
        page.wait_for_timeout(3000)
        # ── 发送回执验证：composer 清空才算发出（防静默失败白等超时、防正文滞留误发）──
        if composer_still_full(page, ed):
            raise RuntimeError("发送未生效（composer 仍留评审包文本：疑似超字数上限/Enter 被吃）——"
                               "不重试防轰炸，留人查")
        # ── 闸2：发送后复扫额度墙（横幅多在提交后才出现，如 2026-09-10 grok 实拍）──
        q = quota_wall_hit(page, seat)
        if q:
            until = ledger_mark_exhausted_from_page(page, seat, "发送后额度墙")
            rec.update(status="quota_wall", cooldown_until=until.isoformat(timespec="seconds"))
            raise RuntimeError(f"额度墙（{'/'.join(q)}）——已熔断至 {until:%m-%d %H:%M}，本轮缺席")
        # ── 温养计数：发送成功即记当日次数（v2：只记读数不拦截，除非 env 显式设限）──
        _d = ledger_load()
        _ent = _d["seats"].setdefault(seat, {})
        _today = datetime.now().strftime("%F")
        _ent["sends_today"] = (int(_ent.get("sends_today") or 0) + 1
                               if _ent.get("last_send_date") == _today else 1)
        _ent["last_send_date"] = _today
        ledger_save(_d)
        print(f"[{seat}/{role}] 已发送，收卷（≤{args_wait[0] or cfg['wait_s']}s）…")
        text, info = collect_response(page, seat, base_counts, args_wait[0])
        # 生成被平台中断（如内容过滤）：点「重新回答」重收一次
        if text and any(m in text for m in ("回答已被终止", "重新生成")):
            print(f"[{seat}/{role}] 回答被中断，点「重新回答」重收一次")
            try:
                page.locator('button:has-text("重新回答"), button:has-text("重新生成")').first.click(timeout=5000)
                base_counts = {}
                for sel in cfg["extract"]:
                    try:
                        base_counts[sel] = page.locator(sel).count()
                    except Exception:
                        base_counts[sel] = 0
                text, info = collect_response(page, seat, base_counts, args_wait[0])
            except Exception:
                pass
        if text is None:
            if info == "quota_wall":
                until = ledger_mark_exhausted_from_page(page, seat, "收卷中额度墙")
                rec.update(status="quota_wall", cooldown_until=until.isoformat(timespec="seconds"))
                raise RuntimeError(f"额度墙（收卷中命中）——已熔断至 {until:%m-%d %H:%M}")
            raise RuntimeError(f"收卷失败：{info}")
        raw_path = out_dir / f"{seat}_{role}_{label}.raw.txt"
        raw_path.write_text(text, encoding="utf-8")
        grade, data = parse_response(text, role)
        rec["parse_grade"] = grade
        rec["raw_file"] = str(raw_path)
        if grade != "fail":
            data.setdefault("schema", load_criteria(role)[1]["schema"])
            data.setdefault("seat_role", role)
            data["model_family"] = cfg["family"]
            if role == "SEED":
                data["seed"] = label
            elif str(label).startswith("ch") and str(label)[2:].isdigit():
                data["chapter"] = int(str(label)[2:])
            else:
                data["label"] = label
            data["web_seat"] = seat
            sanitize_verdict(data, role)
            jp = out_dir / f"{seat}_{role}_{label}.json"
            jp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            rec["json_file"] = str(jp)
            rec["status"] = "ok"
            ledger_update(seat, status="available", remaining=_glm_points(page, seat),
                          event=f"{grade} 入库", source="run")
            print(f"[{seat}/{role}] {grade} 入库 → {jp.name}")
        else:
            rec["status"] = "parse_fail"
            ledger_update(seat, status="available", event="发送/收卷成功但 parse_fail（raw 留档）",
                          source="run")
            print(f"[{seat}/{role}] parse_fail（raw 已留档，不入统计）")
    except Exception as e:
        rec["error"] = str(e)[:200]
        if rec.get("status") != "quota_wall":  # 熔断路径台账已记，不覆盖事件
            ledger_update(seat, event=f"FAIL：{str(e)[:80]}", source="run")
        try:
            page.screenshot(path=str(out_dir / f"{seat}_{role}_{label}_fail.png"))
            rec["screenshot"] = f"{seat}_{role}_{label}_fail.png"
        except Exception:
            pass
        print(f"[{seat}/{role}] FAIL：{rec['error']}")
    finally:
        page.close()
        time.sleep(3)
    return rec


def login_wall_hit(page, seat):
    marks = SEATS[seat].get("login_wall") or []
    if not marks:
        return None
    body = page.evaluate("document.body.innerText.slice(0,3000)")
    hit = [m for m in marks if m in body]
    return hit or None


def cmd_probe(ctx, deep=False):
    for seat, cfg in SEATS.items():
        if not cfg.get("enabled", True):
            ledger_update(seat, status="disabled",
                          event=cfg.get("disabled_note", "席位停用（用户拍板）"),
                          source="probe", checked=False)
            print(f"[{seat}] 已停用（跳过）")
            continue
        usable, why = ledger_check(seat)
        if not usable:
            print(f"[{seat}] ⛔ 台账：{why}——跳过探查（--ledger-set / --ignore-cooldown 可改）")
            continue
        page = ctx.new_page()
        try:
            page.goto(cfg["url"], timeout=35000, wait_until="domcontentloaded")
            page.wait_for_timeout(8000)
            ed = find_editor(page, seat)
            wall = login_wall_hit(page, seat)
            if wall:
                ledger_update(seat, status="unusable", event=f"未登录（墙标记：{'/'.join(wall)}）",
                              source="probe")
                print(f"[{seat}] 未登录（墙标记：{'/'.join(wall)}）——请在 9223 Chrome 本实例内完成登录")
                continue
            enforce = None
            if not ed:
                enforce = scan_enforcement(page, seat, "probe 编辑器缺席")
            if ed:
                print(f"[{seat}] 登录OK 编辑器在位（{ed}）")
            elif enforce:
                print(f"[{seat}] ⛔ 编辑器缺席，账号级原因：{enforce}")
            else:
                # 编辑器缺席=瞬时现象（间歇挂载/水合慢），只记事件不动状态——
                # 账号级 unusable 仅留给登录墙/挂起（2026-09-10 修：误标会自锁，台账反拦复测）
                print(f"[{seat}] 编辑器缺席（瞬时嫌疑，下轮复探；连续缺席再查布局改版）")
            print(f"[{seat}] 高端档入口：{probe_mode(page, seat, deep=deep)}")
            # 台账回写：能解析到重置倒计时→exhausted；积分制顺手读余额；否则仅刷新体检记录
            body = page.evaluate("document.body.innerText")
            mins = parse_reset_minutes(body)
            ev = _extract_evidence(body, cfg.get("quota_wall") or [])
            points = _glm_points(page, seat)
            if mins:
                until = datetime.now() + timedelta(minutes=mins + 5)
                ledger_update(seat, status="exhausted", until=until,
                              reset_note=f"解析 {mins}min（probe）", event="probe 解析到重置倒计时",
                              evidence=ev, source="probe")
                print(f"[{seat}] ⛔ 额度墙（probe）：{mins}min 后重置")
            elif enforce:
                pass  # scan_enforcement 已落台账，勿覆盖
            else:
                ledger_update(seat, remaining=points,
                              event=("probe：登录OK 编辑器在位（额度未验证）" if ed
                                     else "probe：编辑器缺席（瞬时嫌疑，未动状态）"),
                              evidence=ev, source="probe")
        except Exception as e:
            print(f"[{seat}] ERROR {str(e)[:100]}")
            ledger_update(seat, event=f"probe ERROR：{str(e)[:70]}", source="probe")
        finally:
            page.close()
            time.sleep(2)
    print()
    print(ledger_render())


def _pid_cmdline(pid: int) -> str:
    try:
        return subprocess.run(["ps", "-o", "command=", "-p", str(pid)],
                              capture_output=True, text=True, timeout=5).stdout.strip()
    except Exception:
        return ""


def acquire_run_lock(who: str, wait_s=None, no_wait=False):
    """抢跨会话串行锁。被占默认排队等候（轮询接棒，wait_s=上限秒数，缺省不限时）；
    no_wait=True 退化为 fail-fast（返回 None，调用方 exit 5）。"""
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    announced = False
    last_pid = None
    last_beat = t0
    while True:
        # 排队上限在每次轮询开头对表——即使醒来发现锁已空，预算烧完也不许接棒（诚实语义）
        now0 = time.time()
        if wait_s is not None and now0 - t0 > wait_s:
            print(f"[锁] 排队 {int(now0 - t0)}s 超上限 {wait_s}s 仍未轮到，放弃（exit 5）")
            return None
        try:
            fd = os.open(LOCK_FILE, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            break
        except FileExistsError:
            pass
        try:
            info = json.loads(LOCK_FILE.read_text(encoding="utf-8"))
        except Exception:
            info = {}
        pid = info.get("pid")
        alive = False
        if isinstance(pid, int) and pid > 0:
            try:
                os.kill(pid, 0)
                alive = True
            except ProcessLookupError:
                alive = False
            except PermissionError:
                alive = True
            if alive and "web_committee" not in _pid_cmdline(pid):
                alive = False  # pid 已复用给别的进程 → 视同 stale（承 .autostop.pid 身份核对惯例）
        if alive:
            if no_wait:
                print(f"[锁] 实例正被占用，--no-wait 不排队（exit 5）：\n"
                      f"      占用方：{info.get('who', '?')}（pid {pid}，起于 {info.get('started_at', '?')}，"
                      f"cmd: {info.get('cmd', '?')}）\n"
                      f"      确认占用方已死/挂死再清：核实 pid 后 rm {LOCK_FILE}")
                return None
            if not announced or info.get("pid") != last_pid:
                print(f"[锁] 实例被占，排队等候（占用方 {info.get('who', '?')}，pid {pid}，"
                      f"起于 {info.get('started_at', '?')}；每 {LOCK_POLL_S}s 轮询，"
                      f"对方退场/挂掉自动接棒" + (f"；上限 {wait_s}s" if wait_s else "；不限时") + "）")
                announced = True
                last_pid = info.get("pid")
                last_beat = time.time()
            now = time.time()
            if now - last_beat >= 60:
                print(f"[锁] 排队中…已等 {int(now - t0)}s")
                last_beat = now
            time.sleep(LOCK_POLL_S)
            continue
        print(f"[锁] 清理 stale 锁（pid {pid} 不在或非本驱动进程），接管")
        try:
            LOCK_FILE.unlink()
        except FileNotFoundError:
            pass
    info = {"pid": os.getpid(), "who": who, "started_at": datetime.now().strftime("%F %T"),
            "cmd": " ".join(sys.argv[1:])[:200]}
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False)
    waited = int(time.time() - t0)
    print(f"[锁] 取得实例串行锁（占用方 {who}）" + (f"，排队 {waited}s 后轮到" if waited else ""))
    return info


def release_run_lock(info):
    if not info:
        return
    try:
        with open(LOCK_FILE, encoding="utf-8") as f:
            cur = json.load(f)
        if cur.get("pid") != info["pid"]:
            print(f"[锁] 释放跳过：锁内容已被他人改写（{LOCK_FILE}）")
            return
        LOCK_FILE.unlink()
        print("[锁] 已释放")
    except FileNotFoundError:
        pass
    except Exception as e:
        print(f"[锁] 释放异常（不遮蔽主流程结果）：{e}")


def run_seats(ctx, seats, role, label, payload, out_dir, ledger_name, attach_path=None):
    out_dir.mkdir(parents=True, exist_ok=True)
    ledger = []
    for seat in seats:
        ledger.append(review_seat(ctx, seat, role, label, payload, out_dir, attach_path=attach_path))
    stamp = datetime.now().strftime("%F %T")
    with open(out_dir / ledger_name, "a", encoding="utf-8") as f:
        for r in ledger:
            f.write(json.dumps({**r, "run_ts": stamp}, ensure_ascii=False) + "\n")
    ok = sum(1 for r in ledger if r.get("status") == "ok")
    stat = {}
    for r in ledger:
        stat[r.get("status", "?")] = stat.get(r.get("status", "?"), 0) + 1
    print(f"[done] {ok}/{len(ledger)} 席机读入库（{stamp}）| 明细 {stat}")
    print()
    print(ledger_render())
    return 0 if ok > 0 else 4


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--deep", action="store_true", help="probe 加开菜单核对档位菜单项选择器（菜单项只看不点）")
    ap.add_argument("--review", type=int, metavar="N")
    ap.add_argument("--seed", type=str, metavar="SEED_JSON")
    ap.add_argument("--doc", type=str, metavar="TEXT_FILE", help="任意文本文档评审（配合 --role+--criteria 判据包）")
    ap.add_argument("--label", type=str, default=None, help="文档评审的标签（缺省=文件名）")
    ap.add_argument("--source", type=str)
    ap.add_argument("--role", default=None, help="角色由判据包注册表决定；缺省：seed/doc=SEED，review=E")
    ap.add_argument("--seats", default=",".join(k for k in SEATS if SEATS[k].get("enabled", True)))
    ap.add_argument("--out", type=str, default=None)
    ap.add_argument("--criteria", default=None, metavar="DIR", help="判据包目录（缺省=脚本旁 web_committee_criteria/）")
    ap.add_argument("--mode", choices=("premium", "fast", "keep"), default="premium",
                    help="提交前档位（2026-09-08 拍板默认 premium=点高端思考/专家档；fast=快速档；keep=不碰档位开关）")
    ap.add_argument("--wait", type=int, default=None, metavar="SEC",
                    help="收卷超时秒数覆盖（思考档长文可按席默认上调，如 --wait 420）")
    ap.add_argument("--ignore-cooldown", action="store_true",
                    help="越过台账闸3（显式点名才用；发送前/后两道额度闸不可越）")
    ap.add_argument("--who", default=os.environ.get("WEB_COMMITTEE_WHO") or f"pid:{os.getpid()}",
                    metavar="TAG",
                    help="占用方标识写入 .run.lock（如 writing/audit-run、coding/N2），供排队方/他场指认")
    ap.add_argument("--lock-wait", type=int, default=None, metavar="SEC",
                    help="串行锁排队上限秒数（缺省不限时，轮询到轮到为止）")
    ap.add_argument("--no-wait", action="store_true",
                    help="串行锁被占不排队，立即退出（exit 5）——流水线自调度重试才用")
    ap.add_argument("--ledger", action="store_true",
                    help="打印全席额度台账并退出（各席剩余/重置时刻/最近事件一眼可见）")
    ap.add_argument("--ledger-set", metavar="SEAT=STATUS[:细节]",
                    help="手工改台账，如 grok=exhausted:13小时49分钟 / claude=unusable:账号挂起 / glm=available:积分863")
    ap.add_argument("--attach", type=str, default=None, metavar="FILE",
                    help="PB-031 附件通道：.md/.txt 全文文件。payload 超字数墙时正文走附件，"
                         "composer 只发短指令。缺省 None=纯文本路径（向后兼容）")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    args_criteria[0] = args.criteria
    args_mode[0] = args.mode
    args_wait[0] = args.wait
    args_ignore_cooldown[0] = args.ignore_cooldown
    args_attach[0] = args.attach

    if args.ledger_set:
        err = ledger_apply_set(args.ledger_set)
        print(err or ledger_render())
        return 2 if err else 0
    if args.ledger:
        print(ledger_render())
        return 0
    if args.selftest:
        return cmd_selftest()

    from contextlib import nullcontext

    from cdp_compat import CDPBrowser  # 裸 CDP 页面级传输（Chrome 152 拒浏览器级 attach，见模块头）

    lock = acquire_run_lock(args.who, wait_s=args.lock_wait, no_wait=args.no_wait)
    if lock is None:
        return 5
    try:
        with nullcontext():  # 原 sync_playwright 上下文壳保留，分支缩进不动
            try:
                browser = CDPBrowser(CDP)
            except Exception as e:
                print(f"[CDP] 连不上 {CDP}：{str(e)[:120]}\n"
                      f"      先跑 aiCompany/tools/chrome_instance.sh start web-committee\n"
                      f"      （或手工：\"Google Chrome\" --remote-debugging-port=9223 "
                      f"--user-data-dir=~/.chrome-profiles/web-committee --no-first-run）")
                return 2
            ctx = browser.contexts[0]
            if args.probe:
                cmd_probe(ctx, deep=args.deep)
                return 0
            if args.seed or args.doc:
                role = resolve_role(args.role, seed_mode=True)
                if args.seed:
                    seed_path = Path(args.seed)
                    seed = json.loads(seed_path.read_text(encoding="utf-8"))
                    label = seed.get("system_seed") or seed_path.stem
                    text = json.dumps(seed, ensure_ascii=False, indent=1)
                else:
                    label = args.label or Path(args.doc).stem
                    text = Path(args.doc).read_text(encoding="utf-8").strip()
                ch = args.review or (int(label[2:]) if re.fullmatch(r"ch\d+", label) else 0)
                payload = build_doc_payload(role, label, text, chapter=ch)
                out_dir = Path(args.out) if args.out else LOG_BASE / "web_seeds"
                seats = [s.strip() for s in args.seats.split(",") if s.strip() in SEATS]
                return run_seats(ctx, seats, role, label, payload, out_dir, "web_seed_ledger.jsonl",
                                 attach_path=args.attach)
            if args.review:
                if not args.source:
                    print("[用法] --review N 必须搭配 --source FILE")
                    return 2
                role = resolve_role(args.role, seed_mode=False)
                out_dir = Path(args.out) if args.out else LOG_BASE / "web1"
                out_dir.mkdir(parents=True, exist_ok=True)
                text = Path(args.source).read_text(encoding="utf-8").strip()
                payload = build_payload(role, args.review, text)
                (out_dir / f"payload_role{role}_ch{args.review}.txt").write_text(payload, encoding="utf-8")
                seats = [s.strip() for s in args.seats.split(",") if s.strip() in SEATS]
                return run_seats(ctx, seats, role, f"ch{args.review}", payload, out_dir,
                                 "web_ledger.jsonl", attach_path=args.attach)
    except KeyError as e:
        print(f"[判据包] {e.args[0] if e.args else e}")
        return 2
    finally:
        release_run_lock(lock)
    print(__doc__)
    return 0


def cmd_selftest():
    import tempfile
    failures = []

    def check(name, cond):
        print(f"  [{'PASS' if cond else 'FAIL'}] {name}")
        if not cond:
            failures.append(name)

    print("[selftest] 离线自测")
    # 1. 高端档策略组结构 + 硬知识（2026-09-10 实拍）
    for s, c in SEATS.items():
        if not c.get("enabled", True):
            continue
        strat = MODE_PREMIUM.get(s)
        assert strat, f"高端档策略缺席位：{s}"
        for strategy in strat:
            for step in strategy:
                assert isinstance(step, (list, dict)) and (
                    not isinstance(step, dict) or "verify" in step), f"{s} 策略步骤格式非法"
    print("  [PASS] 高端档策略组结构合法（启用席全覆盖）")
    # PB-031 附件通道（离线可判部分；实拍核实 deepseek/glm/chatgpt 三家在 --selftest 外的 live 实拍）
    check("PB-031 各席 upload 字段齐备（supported 布尔或 unverified）",
          all(isinstance(c.get("upload"), dict) and "supported" in c["upload"]
              for c in SEATS.values()))
    check("PB-031 启用席 upload 配置：chatgpt/deepseek/glm supported 有 file_input 候选",
          SEATS["chatgpt"]["upload"].get("supported") and SEATS["chatgpt"]["upload"].get("file_input")
          and SEATS["deepseek"]["upload"].get("supported") and SEATS["deepseek"]["upload"].get("file_input")
          and SEATS["glm"]["upload"].get("supported") and SEATS["glm"]["upload"].get("file_input"))
    check("PB-031 未实拍席标 unverified（grok/kimi supported=False）",
          SEATS["grok"]["upload"].get("supported") is False
          and SEATS["kimi"]["upload"].get("supported") is False)
    # 字数墙切附件路径判据
    check("PB-031 字数墙超上限且支持附件→切附件路径",
          decide_payload_path("x" * 7000, "/tmp/a.md", "chatgpt")[0] == "attach")
    check("PB-031 字数墙超上限但不支持附件→仍走截断（告警不静默）",
          decide_payload_path("x" * 7000, "/tmp/a.md", "grok")[0] == "text")
    check("PB-031 未超字数墙→纯文本路径（向后兼容）",
          decide_payload_path("x" * 3000, "/tmp/a.md", "chatgpt")[0] == "text")
    check("PB-031 无附件→纯文本路径（向后兼容）",
          decide_payload_path("x" * 7000, None, "chatgpt")[0] == "text")
    # 附件上传收卷判据（离线可测桩：mock 的 page/upload_attachment 的失败分支）
    check("PB-031 upload_attachment 不支持席直接拒（不静默）",
          upload_attachment(None, "grok", "/tmp/a.md")[0] is False)
    check("PB-031 upload_attachment 文件不存在拒（不静默）",
          upload_attachment(None, "chatgpt", "/tmp/does_not_exist_pb031.md")[0] is False)
    ds_steps = MODE_PREMIUM["deepseek"][0]
    check("deepseek 两步：专家模式→深度思考（2026-09-10 实拍修）",
          len(ds_steps) == 2 and any("深度思考" in x for x in ds_steps[1])
          and any("专家模式" in x for x in ds_steps[0]))
    check("grok 首策略=只核对不点击 Expert（2026-09-12 付费墙修正）",
          isinstance(MODE_PREMIUM["grok"][0][0], dict) and "verify" in MODE_PREMIUM["grok"][0][0]
          and any("Expert" in x for x in MODE_PREMIUM["grok"][0][0]["verify"])
          and "grok" in MODE_PREMIUM_VERIFY)
    check("chatgpt 首策略=思考 pill 单步（aria-pressed）",
          len(MODE_PREMIUM["chatgpt"][0]) == 1 and "思考" in MODE_PREMIUM["chatgpt"][0][0][0])
    check("glm=verify 核对型（GLM-Flash+极致 已默认，不乱切 GLM-5.3）",
          isinstance(MODE_PREMIUM["glm"][0][0], dict) and "verify" in MODE_PREMIUM["glm"][0][0])
    check("claude 已重新启用（2026-09-24 用户拍板账号恢复）", SEATS["claude"].get("enabled") is True)
    check("kimi 已停用（2026-09-06 拍板）", SEATS["kimi"].get("enabled") is False)
    # 2. 角色缺省解析（P0 修复：--seed 不再撞默认 E）
    check("seed 模式缺省 SEED", resolve_role(None, True) == "SEED")
    check("review 模式缺省 E", resolve_role(None, False) == "E")
    check("显式角色优先", resolve_role("A", True) == "A")
    # 3. 占位符注入（P0 修复：doc/seed 文本注得进任意角色模板）
    p = build_payload("E", 1, "测试正文")
    check("review+E 模板注入正文", "测试正文" in p and "theme_direction" in p)
    check("review+E 无残留占位符", not leftover_placeholders(p))
    p = build_doc_payload("E", "doc1", "文档正文XYZ", chapter=0)
    check("doc+E 模板注入正文（旧版注不进）", "文档正文XYZ" in p and not leftover_placeholders(p))
    p = build_doc_payload("SEED", "s1", "种子内容ABC")
    check("doc+SEED 注入", "种子内容ABC" in p and not leftover_placeholders(p))
    p = build_doc_payload("A", "d", "AI痕迹正文")
    check("doc+A 注入", "AI痕迹正文" in p and not leftover_placeholders(p))
    # 4. 解析链 strict/loose/fail + loose2 中文别名
    g1, d1 = parse_response('```json\n{"scores":{"theme_direction":5}, "verdict":"pass"}\n```', "E")
    check("strict 解析", g1 == "strict" and d1["verdict"] == "pass")
    g2, _ = parse_response('前面的话 {"scores":{"theme_direction":5,"hook_300chars":6,'
                           '"character":7,"mainline_clarity":8,"pacing":6,"text_defects":9}, '
                           '"verdict":"warn"} 后面的话', "E")
    check("loose 解析", g2 in ("strict", "loose"))
    g3, _ = parse_response("完全不是 JSON", "E")
    check("fail 判定", g3 == "fail")
    prose = ("题材方向 7 分。开篇代入感 6。人设 7。主线清晰度 8。节奏 6。文本硬伤 9。"
             "判定：警告（warn）。")
    g4, d4 = parse_response(prose, "E")
    check("loose2 中文散文兜底", g4 == "loose2" and d4["scores"]["theme_direction"] == 7
          and d4["verdict"] == "warn")
    # 5. 判词归一化
    d5 = sanitize_verdict({"verdict": "通过", "scores": {"pacing": "6"}}, "E")
    check("中文 verdict 归一化+分数强转", d5["verdict"] == "pass" and d5["scores"]["pacing"] == 6
          and "verdict_nonstandard" not in d5)
    d6 = sanitize_verdict({"verdict": "大概还行"}, "E")
    check("野 verdict 打标不丢弃", d6.get("verdict_nonstandard") is True)
    # 6. 额度横幅解析（2026-09-10 grok 实拍）
    mins = parse_reset_minutes("距离限制重置还剩 13小时 49分钟\n等待或升级至 SuperGrok。")
    check("grok 中文横幅解析=829min", mins == 13 * 60 + 49)
    mins = parse_reset_minutes("Usage limit reached. Resets in 2h 5m.")
    check("英文横幅解析=125min", mins == 125)
    check("正文干扰不误解析（无锚点关键词）",
          parse_reset_minutes("他在便利店等了 3小时 20分钟，门缝里有什么东西。") is None)
    # 7. 额度墙标记命中（实拍横幅全文）
    banner = ("距离限制重置还剩 13小时 49分钟\n等待或升级至 SuperGrok 以获取更高上限和高级功能。")
    hits = match_quota(banner, "grok")
    check("grok 实拍横幅命中额度墙", "距离限制重置" in hits and "升级至 supergrok" in hits)
    check("正常正文不误命中额度墙", match_quota("这一章节奏很稳，额度之内正常发挥。", "grok") == [])
    # 8. 额度台账：迁移/状态机/自动翻面/手工设置/渲染（临时目录，不碰共享状态）
    global LEDGER_FILE, COOLDOWN_FILE
    real_ledger, real_cooldown = LEDGER_FILE, COOLDOWN_FILE
    try:
        with tempfile.TemporaryDirectory() as td:
            LEDGER_FILE = Path(td) / "ledger.json"
            COOLDOWN_FILE = Path(td) / "old_cooldown.json"
            COOLDOWN_FILE.write_text(json.dumps(
                {"grok": {"until_ts": (datetime.now() + timedelta(minutes=30)).isoformat(timespec="seconds"),
                          "reason": "旧冷却文件迁移自检"}}), encoding="utf-8")
            d = ledger_load()
            check("旧冷却文件迁移为 exhausted（kimi 建档为 disabled）",
                  d["seats"]["grok"]["status"] == "exhausted"
                  and d["seats"]["kimi"]["status"] == "disabled")
            check("未到期 exhausted 拦截", ledger_check("grok")[0] is False)
            check("unknown 状态放行（发送即验证）", ledger_check("chatgpt")[0] is True)
            ledger_update("grok", status="exhausted", until=datetime.now() - timedelta(minutes=1),
                          event="自检：已过期")
            ok, _ = ledger_check("grok")
            check("过期自动翻 available", ok is True
                  and ledger_load()["seats"]["grok"]["status"] == "available")
            ledger_update("claude", status="unusable", event="账号挂起")
            check("unusable 拦截", ledger_check("claude")[0] is False)
            check("--ledger-set 相对时长解析", ledger_apply_set("glm=exhausted:13小时49分钟") is None
                  and ledger_load()["seats"]["glm"]["status"] == "exhausted")
            check("parse_flex_until ISO", parse_flex_until("2026-09-10 22:41") is not None)
            check("parse_flex_until 非法返回 None", parse_flex_until("随便") is None)
            check("非法席位报错", ledger_apply_set("foo=available") is not None
                  and ledger_apply_set("glm=badstatus") is not None)
            check("台账表格渲染", "席位" in ledger_render() and "grok" in ledger_render()
                  and "exhausted" in ledger_render())
            ban = parse_ban_until("由于违反用户使用规范，你的账号已被禁言至 2026 年 9 月 11 日 10:10，"
                                  "如有疑问请联系我们。")
            check("deepseek 禁言横幅解析（2026-09-10 实拍）",
                  ban is not None and (ban.year, ban.month, ban.day, ban.hour, ban.minute)
                  == (2026, 9, 11, 10, 10))
            d = ledger_load()
            d["seats"]["glm"].update({"last_send_date": datetime.now().strftime("%F"), "sends_today": 1})
            ledger_save(d)
            check("温养上限命中（env 显式限流时）",
                  daily_limit_hit("glm") is None if DAILY_SEND_LIMIT <= 0
                  else daily_limit_hit("glm") is not None)
            d = ledger_load()
            d["seats"]["glm"].update({"last_send_date": "2000-01-01", "sends_today": 9})
            ledger_save(d)
            check("昨日计数不拦截", daily_limit_hit("glm") is None)
    finally:
        LEDGER_FILE, COOLDOWN_FILE = real_ledger, real_cooldown
    # 8a. 判词完整性守卫（2026-09-12 实拍：chatgpt 思考档半截稿被"长度稳定"误收）
    check("完整性守卫：半截 JSON 判未完成", looks_complete_json('{"schema":"x","_') is False)
    check("完整性守卫：配平 JSON 判完成（含转义花括号）",
          looks_complete_json('{"a":"}}"}') is True and looks_complete_json('{"a":[1,2]') is False)
    check("完整性守卫：散文判词返回 None（不做完整性要求，交 loose 抽取）",
          looks_complete_json("这一章节奏稳") is None)
    # 8b. 传输层垫片契约（2026-09-11 收卷 timeout 事故回归锁）：Locator 上 nth 必须是可调用
    #     方法而不是被同名实例属性遮蔽的 int——事故实证：self.nth = nth 遮蔽方法，收卷循环
    #     loc.nth(n-1) 抛 TypeError 被 except 吞掉，席位应答在位也永远收不到票（三席全 timeout）。
    #     垫片依赖 websocket-client，缺库的解释器上跳过（不误判为失败）。
    try:
        import sys as _sys
        _sys.path.insert(0, str(Path(__file__).resolve().parent))
        import cdp_compat as _cc
        _loc = _cc.Locator(None, ".x", 2)
        check("垫片契约：Locator.nth 是可调用方法（非被属性遮蔽）", callable(getattr(_loc, "nth", None)))
        check("垫片契约：nth(i) 返回同选择器的新 Locator 且索引正确",
              isinstance(_loc.nth(3), _cc.Locator) and _loc.nth(3)._nth == 3
              and _loc._nth == 2 and _loc.first._nth == 0)
        check("垫片契约：各席 extract 选择器非空且可解析",
              all(SEATS[s].get("extract") for s in SEATS)
              and all(_cc.parse_selector(sel) for s in SEATS for sel in SEATS[s]["extract"]))
    except ImportError as _e:
        print(f"  [skip] 垫片契约检查跳过（{_e}：该解释器无 websocket-client）")
    # 9. 跨会话串行锁（2026-09-10）：抢占/排队接棒/限时放弃/no-wait/stale 接管/释放（临时目录，不碰真实锁）
    global LOCK_FILE, LOCK_POLL_S
    real_lock, real_poll = LOCK_FILE, LOCK_POLL_S
    LOCK_POLL_S = 0.5
    try:
        with tempfile.TemporaryDirectory() as td:
            LOCK_FILE = Path(td) / ".run.lock"
            info = acquire_run_lock("selftest")
            check("抢锁成功且文件含占用方", info is not None
                  and json.loads(LOCK_FILE.read_text(encoding="utf-8"))["who"] == "selftest")
            check("no-wait 二次抢占立即 fail-fast", acquire_run_lock("other", no_wait=True) is None)

            import threading

            def _free_later():
                time.sleep(1.2)
                LOCK_FILE.unlink()
            threading.Thread(target=_free_later, daemon=True).start()
            tq = time.time()
            info = acquire_run_lock("selftest", wait_s=30)
            check("排队接棒：占用方退场后轮到", info is not None and time.time() - tq >= 1.0)
            release_run_lock(info)

            LOCK_FILE.write_text(json.dumps({"pid": os.getpid(), "who": "live-me"}),
                                 encoding="utf-8")
            check("排队超上限放弃（wait_s=1）", acquire_run_lock("other", wait_s=1) is None)
            LOCK_FILE.unlink()

            LOCK_FILE.write_text(json.dumps({"pid": 1, "who": "ghost"}), encoding="utf-8")
            info = acquire_run_lock("selftest")
            check("pid 复用（1=launchd 非本驱动）视同 stale 接管",
                  info is not None and info["who"] == "selftest")
            release_run_lock(info)
            check("释放后锁文件消失", not LOCK_FILE.exists())
    finally:
        LOCK_FILE, LOCK_POLL_S = real_lock, real_poll
    if failures:
        print(f"[selftest] {len(failures)} 项失败：{failures}")
        return 1
    print("[selftest] 全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
