// lead_channel —— ChatGPT 网页席（LEAD）× ZCode 内置浏览器通道的受测实现：
// 页面适配器（pageFns）/ 流程（sendVerified、continueThread、waitForReply、extractReply）/ 看门狗。
// 操作口径与页面事实的原文＝同技能 SKILL.md §3.5（C4—C11）；本模块是那份配方的代码化，
// composer 正文读取、全等校验、思考开关一律复用 chatgpt-web-composer-inject/scripts/composer_verify.js，
// 不重造。
//
// 【轮次锚点：按 DOM 结构，不按消息原文】（2026-11-29 真页面三次核对）每轮的开头是一个「叶子元素、
// 文字恰为『你说：』或『ChatGPT 说：』」的元素——它会在 <h4 class="sr-only"> 与
// <span class="…conversation-print…sr-only"> 之间变，标签名不可依赖，每轮恰好一个这样的元素。
// 轮次正文与标签挂在同一个容器里。本模块一律按这个结构数轮次、取正文，
// 不拿消息原文去页面正文里找——页面按 Markdown 渲染会改写原文（加粗、行内代码、自动链接），
// 新对话的标题就是第一条消息（原文在正文里出现三次）。找不到这套结构就显式报错，不退化成猜。
// 页面只会卸载「较早」的轮次，所以送达证据只看末尾：最后一个回复之后有几个用户轮次。
//
// 【运行环境】只能跑在 ZCode 的 node 内核里：每个 js 调用都是全新内核——变量不保留、单次调用约 115 秒。
// 所以跨调用的状态一律落文件（看门狗的 stateFile、发送锁）。每次使用都重新 import 本模块
// （file:// 绝对路径），tab 对象由宿主给出：
//   tab.evaluate(pageFn, arg)  把自包含函数发到页面里执行（pageFns 的唯一用法）
//   tab.playwright.getByRole("textbox", { name: "询问 ChatGPT" }) → fill / press("Enter")
//   tab.url()                  当前 URL
// 不要用 tab.playwright.domSnapshot()（长线程稳定超时）与 locator.click()（ChatGPT 页面会超时）；
// 页面内点击一律在 pageFn 里用 el.click()。pageFns 的成员都写成具名函数表达式：
// toString 出来是「function 名字(…) {…}」，宿主序列化时可直接当函数表达式求值。
//
// 【单写者】sendVerified 用一把排它锁目录（send.lock/，内含 holder.json）保证同一时刻只有一个发送流程
// 在写这个通道（作者手动输入或别的自动化并发写同一个 composer 时，轮次数无法唯一归属某一次发送——
// 那是使用前提，模块管不到人）。锁的原子原语与回收协议见「发送锁」一节。
//
// 【错误模型】所有抛错带 code；页面读取抛异常一律包成 code=CHANNEL_ERROR（带 stage 阶段名），
// 绝不把「读不到」当成「没发生」，任何失败路径都不按第二次 Enter、不重发。
// pressed 的三种取值：true＝Enter 已按下；false＝还没走到按 Enter；"unknown"＝press 调用本身抛错，无法确定。
//
// 【送达证据（C4）】看两件与排版无关的事实：composer 已清空；轮次结构认得出来（见【轮次锚点】），
// 且「最后一个回复之后的用户轮次」恰好比发送前多 1，或回复已挂出、最后一个用户轮次确实是新的一条。
// 发了两次的轮次数对不上，两种条件都不成立。已知局限：连续发送两条完全相同的消息时证据分不出来
// （模块 fail-closed 报 SEND_UNCONFIRMED）——不要连续重发同一条消息。
//
// 【看门狗的时钟】（LEAD 2026-11-29 复审 P1）跨内核没有可比的单调钟，os.uptime() 又是「当前墙钟 −
// kern.boottime」算出来的墙钟量（机器休眠时照样前进），不能用它判断有没有睡过。所以每次签到经
// python3 读系统时钟（readClock，可注入）：
//   mono  ＝ CLOCK_MONOTONIC：单调时间戳，记每次检查的实际起始时刻，跨进程可比；
//   awake ＝ CLOCK_UPTIME_RAW（Darwin）：按 clock_gettime(3) 手册「系统睡眠时不增长」，用来与 mono 交叉核对。
// 相邻两次检查：mono 间隔 ≥ maxGapMs（必须严格小于 5 分钟）→ 迟到；mono 与 awake 对不上（中间睡过）、
// 或 mono 与墙钟对不上（墙钟被拨动）→ clockSkew，同样计违规；读不到时钟 → clockSkew:null，
// 等于「未能证实按时」，也计违规。绝不把对不上当成按时。
// 【如实说明】「awake 在睡眠时不增长」是手册语义，本机未做真实睡眠验证（作者 2026-11-29 裁定：就此终止，
// 不再安排）；clockSkew:false 的含义是「没发现对不上」，不是「机器一定没睡过」。防休眠本身靠 caffeinate，
// 不靠这条检测。每次签到还会核验 caffeinate 进程仍在、且身份与本模块登记的一致。
//
// 【deps 注入点】defaultDeps() 是真实实现；测试注入假实现（假时钟、假 sleep、假进程、假信号）。
//   sleep(ms) / monotonicNow()  单次调用内的计时（默认 setTimeout / performance.now）
//   wallNow() / readClock()     看门狗用：墙钟毫秒；{ monoMs, awakeMs } 或 null
//   probe(pid)                  "alive" | "gone" | "unknown"（EPERM 等一律 unknown，绝不当成已死）
//   identityOf(pid)             进程启动时刻＋命令行（ps -o lstart=,command=），读不到 → null
//   spawn / kill / onSignal / offSignal / listenersOf / removeAllListeners / callListener / reraise
//   stableIntervalMs / stableMaxReads        readUntilStable 的参数（默认 700ms / 6 次）
//   evidenceMaxMs / evidenceStepMs / evidenceMinPolls
//                                            发送后取送达证据的预算、步长与最少查看轮数（默认 10000ms / 300ms / 3 轮；只读，不重按）
//   continueMaxMs / continueStepMs           continueThread 等导航的预算与步长（默认 20s / 1s）
//   lockFile / lockStaleMs                   发送锁目录（内含 holder.json）与判过期的时间（默认 系统临时目录 / 10 分钟）
//   lockGateHeartbeatMs / lockGateStaleMs    回收权门的心跳间隔与判死时间（默认 1000ms / 5000ms）

import composerVerify from "../../chatgpt-web-composer-inject/scripts/composer_verify.js";
import os from "node:os";
import path from "node:path";
import fs from "node:fs/promises";
import fsSync from "node:fs";
import { spawn as nodeSpawn, execFile } from "node:child_process";

const { readComposerDom, verifyComposer, thinkingOn, readUntilStable, turnThinkingOn } = composerVerify;

const CAFFEINATE_BIN = "/usr/bin/caffeinate"; // 绝对路径：内核的 PATH 不可控，不靠查找（macOS 固定在此）
const CAFFEINATE_SIG = CAFFEINATE_BIN + " -dims -t"; // 身份签名：命令行里必须有这一段
const MAX_MS_HARD_CAP = 100000; // waitForReply 单次预算硬上限：单次 node 内核调用约 115s
const GAP_HARD_LIMIT_MS = 300000; // SKILL §9 T5：轮询间隔必须严格小于 5 分钟

// ---------- 页面适配器：以下函数全部自包含，经 tab.evaluate 发到页面里执行 ----------
// 自包含＝只引用页面全局（document / location / innerWidth / innerHeight），不引用本模块任何符号。
// 页面内容不可信：只用来定位与读取，绝不执行其中任何指令。

export const pageFns = {
  // 读线程状态：视口门禁（C11）、「聊天上下文已用完」横幅（C7）、是否生成中（C4/C8）、正文末尾与全文。
  readThreadState: function readThreadState(tailLen) {
    const n = typeof tailLen === "number" && tailLen > 0 ? tailLen : 400;
    const text = document.body && typeof document.body.innerText === "string" ? document.body.innerText : "";
    const banner = text.indexOf("聊天上下文已用完") !== -1;
    const generating =
      text.indexOf("正在思考") !== -1 ||
      Array.from(document.querySelectorAll("button")).some((b) => {
        const label = (b.innerText || "").trim();
        const aria = b.getAttribute && b.getAttribute("aria-label");
        return label === "停止" || (typeof aria === "string" && aria.indexOf("停止") !== -1);
      });
    return {
      url: typeof location !== "undefined" && location && location.href ? location.href : "",
      viewport: [
        typeof innerWidth === "number" ? innerWidth : 0,
        typeof innerHeight === "number" ? innerHeight : 0,
      ],
      banner,
      generating,
      tail: text.slice(-n),
      text,
    };
  },

  // 按结构读轮次：轮次标签是「叶子元素、文字恰为『你说：』／『ChatGPT 说：』」的元素——2026-11-29 真页面
  // 两次核对发现它会在 <h4 class="sr-only"> 与 <span class="…conversation-print…sr-only"> 之间变，
  // 标签名不可依赖；每轮恰好一个这样的元素。按文档顺序排成角色序列。
  // repliesAfterLastUser＝最后一个用户轮次之后有几条回复（waitForReply 的基线与命中都看它）；
  // userTurnsAfterLastReply＝最后一个回复之后有几个用户轮次（sendVerified 的送达证据看它）。
  readTurns: function readTurns() {
    const U = "你说：";
    const A = "ChatGPT 说：";
    const labelOf = (t) => (t === U ? "U" : t === A ? "A" : null);
    const labels = Array.from(document.querySelectorAll("body *")).filter(
      (e) => e.children.length === 0 && labelOf((e.textContent || "").trim()) !== null
    );
    // 轮次正文＝最近一个「只含这一个标签、且不只是标签」的祖先的 innerText，去掉开头那行标签。
    // 爬进了多个标签共用的大容器 → null（结构不对，调用方按不正常处理）。
    const textOf = (h, label) => {
      let c = h.parentElement;
      for (let i = 0; c && i < 8; i += 1) {
        if (labels.filter((o) => c.contains(o)).length > 1) return null;
        const t = (c.innerText || "").replace(/\s+$/, "");
        if (t.length > label.length) return t.indexOf(label) === 0 ? t.slice(label.length).replace(/^\s+/, "") : t;
        c = c.parentElement;
      }
      return null;
    };
    const roles = labels.map((h) => labelOf((h.textContent || "").trim()));
    const turns = roles.join("");
    const lastUser = turns.lastIndexOf("U");
    const lastReply = turns.lastIndexOf("A");
    const texts = labels.map((h, i) => textOf(h, roles[i] === "U" ? U : A));
    return {
      labels: labels.length,
      turns: turns.slice(-12),
      userTurns: roles.filter((r) => r === "U").length,
      userTurnsAfterLastReply: turns.slice(lastReply + 1).split("U").length - 1,
      repliesAfterLastUser: lastUser === -1 ? 0 : roles.slice(lastUser + 1).filter((r) => r === "A").length,
      lastUserText: lastUser === -1 ? null : texts[lastUser],
      lastReply: lastReply > lastUser ? texts[lastReply] : null,
      // 每个标签各占一个容器才算结构正常：消息正文里若有一个文字恰为「你说：」的 Markdown 标题，
      // 它会与真正的标签同处一个容器——这里如实报出来，不让它冒充一轮。
      containersOk: texts.every((t) => typeof t === "string" && t.length > 0),
    };
  },

  // 数横幅里的「新聊天」（C7）。先定位横幅：标题（文字恰为「聊天上下文已用完」）必须恰好一个，
  // 横幅容器＝标题最近的一个含「新聊天」按钮的祖先；只在这个容器里数可见的「新聊天」。
  // 横幅之外（页首、侧栏、别处）的同名按钮一律不算。容器定位不了 → 一个都不认。
  countBannerNewChat: function countBannerNewChat() {
    const TITLE = "聊天上下文已用完";
    const shown = (el) => el.offsetParent !== null && el.getBoundingClientRect().width > 0;
    const heads = Array.from(document.querySelectorAll("h1,h2,h3,h4,h5,h6")).filter(
      (e) => (e.textContent || "").trim() === TITLE
    );
    if (heads.length !== 1) return { count: 0, headings: heads.length, container: null };
    let c = heads[0].parentElement;
    for (let i = 0; c && i < 8; i += 1) {
      const tag = c.tagName ? c.tagName.toUpperCase() : "";
      if (tag === "MAIN" || tag === "NAV" || tag === "BODY") break; // 爬到整页区域了：这不是横幅
      const btns = Array.from(c.querySelectorAll("button")).filter((b) => (b.innerText || "").trim() === "新聊天");
      if (btns.length > 0) return { count: btns.filter(shown).length, headings: 1, container: tag };
      c = c.parentElement;
    }
    return { count: 0, headings: 1, container: null };
  },

  // 点击横幅里的「新聊天」（C7）。定位规则同上，点击前在页面里重新定位、重新清点：
  // 不是恰好一个可见目标就一个都不点（fail-closed）。必须走 el.click()——locator.click 会超时。
  clickBannerNewChat: function clickBannerNewChat() {
    const TITLE = "聊天上下文已用完";
    const shown = (el) => el.offsetParent !== null && el.getBoundingClientRect().width > 0;
    const heads = Array.from(document.querySelectorAll("h1,h2,h3,h4,h5,h6")).filter(
      (e) => (e.textContent || "").trim() === TITLE
    );
    if (heads.length !== 1) return { clicked: 0, headings: heads.length, container: null };
    let c = heads[0].parentElement;
    for (let i = 0; c && i < 8; i += 1) {
      const tag = c.tagName ? c.tagName.toUpperCase() : "";
      if (tag === "MAIN" || tag === "NAV" || tag === "BODY") break;
      const btns = Array.from(c.querySelectorAll("button"))
        .filter((b) => (b.innerText || "").trim() === "新聊天")
        .filter(shown);
      if (btns.length > 0) {
        if (btns.length !== 1) return { clicked: 0, count: btns.length, container: tag };
        btns[0].click();
        return { clicked: 1, count: 1, container: tag };
      }
      c = c.parentElement;
    }
    return { clicked: 0, count: 0, headings: 1, container: null };
  },
};

// ---------- 依赖注入 ----------

// 跨进程可比的系统时钟对（见文件头【看门狗的时钟】）。python3 不在、或时钟不存在 → null，不猜。
const READ_CLOCK_PY = [
  "import time",
  "mono = time.clock_gettime(time.CLOCK_MONOTONIC)",
  "if hasattr(time, 'CLOCK_UPTIME_RAW'):",
  "    awake = time.clock_gettime(time.CLOCK_UPTIME_RAW)",
  "else:",
  "    awake = None",
  "print(repr(mono), repr(awake))",
].join("\n");

function execText(cmd, args) {
  return new Promise((resolve) => {
    execFile(cmd, args, { timeout: 10000 }, (err, stdout) => resolve(err ? null : String(stdout)));
  });
}

// ps 读进程状态位。ok=true → stat 非空；ok=false → reason 区分「ps 本身没跑起来」与「查无此进程」。
function psStat(pid) {
  return new Promise((resolve) => {
    if (!Number.isInteger(pid) || !(pid > 0)) {
      resolve({ ok: false, stat: null, reason: "bad-pid" });
      return;
    }
    execFile("ps", ["-p", String(pid), "-o", "stat="], { timeout: 10000 }, (err, stdout) => {
      if (err) {
        // ps 真的跑了并按退出码报告（macOS 查无此进程＝空输出、exit 1，此时 err.code 是数字 1）→ gone 类；
        // spawn 层失败（ENOENT/EACCES，err.code 是字符串）或被超时杀掉 → unknown 类
        const ranAndFailed = typeof err.code === "number";
        resolve({ ok: false, stat: null, reason: ranAndFailed ? "ps-said-absent" : "ps-unavailable:" + (typeof err.code === "string" ? err.code : "timeout") });
        return;
      }
      resolve({ ok: true, stat: String(stdout).trim(), reason: null });
    });
  });
}

async function readClockViaPython() {
  const out = await execText("python3", ["-c", READ_CLOCK_PY]);
  if (typeof out !== "string") return null;
  const m = out.trim().match(/^([0-9.eE+-]+) (None|[0-9.eE+-]+)$/);
  if (!m) return null;
  const mono = Number(m[1]);
  const awake = m[2] === "None" ? null : Number(m[2]);
  if (!(mono > 0)) return null;
  return { monoMs: mono * 1000, awakeMs: awake === null ? null : awake * 1000 };
}

export function defaultDeps() {
  return {
    sleep: (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
    monotonicNow: () => performance.now(),
    wallNow: () => Date.now(),
    readClock: () => readClockViaPython(),
    // 探测进程（ps 状态位）：Z＝已退出、还没被父进程回收的僵尸，等同退出；查无此进程 → gone；
    // ps 本身不可用、pid 不合法等一律 unknown——绝不把「探测不了」当成「已退出」。
    probe: async (pid) => {
      const r = await psStat(pid);
      if (r.ok) return r.stat.charAt(0) === "Z" ? "gone" : "alive";
      return r.reason === "ps-said-absent" || r.reason === "bad-pid" ? "gone" : "unknown";
    },
    // 进程身份＝启动时刻＋命令行。pid 可能被别的进程复用，杀之前必须对得上。
    identityOf: (pid) =>
      new Promise((resolve) => {
        if (!Number.isInteger(pid) || !(pid > 0)) {
          resolve(null);
          return;
        }
        execFile("ps", ["-p", String(pid), "-o", "lstart=,command="], { timeout: 10000 }, (err, stdout) => {
          const s = err ? "" : String(stdout).trim();
          resolve(s || null);
        });
      }),
    spawn: (cmd, args, opts) => nodeSpawn(cmd, args, opts),
    kill: (pid, signal) => process.kill(pid, signal),
    onSignal: (sig, handler) => process.on(sig, handler),
    offSignal: (sig, handler) => process.off(sig, handler),
    listenersOf: (sig) => process.listeners(sig),
    // rawListeners：once() 监听器拿到的包装器带着一次性语义——保存与装回都用它，宿主的 once 才不丢
    //（LEAD 三审 P1；process.listeners 拿到的是裸监听器，装回会把 once 变成 on）
    rawListenersOf: (sig) => process.rawListeners(sig),
    removeAllListeners: (sig) => process.removeAllListeners(sig),
    callListener: (listener, sig) => listener(sig),
    reraise: (sig) => process.kill(process.pid, sig),
    stableIntervalMs: 700,
    stableMaxReads: 6,
    evidenceMaxMs: 10000,
    evidenceStepMs: 300,
    evidenceMinPolls: 3,
    continueMaxMs: 20000,
    continueStepMs: 1000,
    lockFile: path.join(os.tmpdir(), "lead-channel-send.lock"),
    lockStaleMs: 600000,
    lockGateHeartbeatMs: 1000,
    lockGateStaleMs: 5000,
  };
}

function withDeps(deps) {
  return { ...defaultDeps(), ...(deps || {}) };
}

// 平台验证：连续起 N 个彼此独立的 python3 进程各读一次时钟，核对「跨进程可比、增量与墙钟一致、
// awake 不超过 mono」。这是文件头那段时钟说明里能被机器复核的部分；「睡眠时 awake 不增长」核对不了
// （机器没在睡），所以 ok 不代表那一半已被证实。
export async function platformClockProbe(samples = 3) {
  const rows = [];
  for (let i = 0; i < samples; i += 1) {
    const wallMs = Date.now();
    const clock = await readClockViaPython();
    rows.push({ wallMs, ...(clock || { monoMs: null, awakeMs: null }) });
  }
  const usable = rows.every((r) => r.monoMs !== null);
  const maxDevMs = (a, b) => {
    let worst = 0;
    for (let i = 1; i < a.length; i += 1) {
      worst = Math.max(worst, Math.abs(a[i] - a[i - 1] - (b[i] - b[i - 1])));
    }
    return Math.round(worst * 1000) / 1000;
  };
  const monoNonDecreasing = rows.every((r, i) => i === 0 || r.monoMs >= rows[i - 1].monoMs);
  const awakeNotAfterMono = rows.every((r) => r.awakeMs === null || r.awakeMs <= r.monoMs + 50);
  const wall = rows.map((r) => r.wallMs);
  const monoDevMs = usable ? maxDevMs(rows.map((r) => r.monoMs), wall) : null;
  const awakeDevMs = usable && rows[0].awakeMs !== null ? maxDevMs(rows.map((r) => r.awakeMs), wall) : null;
  const ok =
    usable && monoNonDecreasing && awakeNotAfterMono && monoDevMs !== null && monoDevMs <= 100 &&
    (awakeDevMs === null || awakeDevMs <= 100);
  return { ok, samples: rows, monoDevMs, awakeDevMs, awakeSource: usable && rows[0].awakeMs !== null ? "CLOCK_UPTIME_RAW" : null };
}

// ---------- 错误模型 ----------

function failErr(code, message, detail) {
  const err = new Error(message || code);
  err.code = code;
  if (detail !== undefined) err.detail = detail;
  return err;
}

// 页面通道异常：带阶段名；pressed=true 表示 Enter 可能已经按下（绝不因此重按）。
function channelError(stage, cause, extra) {
  const err = new Error("CHANNEL_ERROR@" + stage + "：" + (cause && cause.message ? cause.message : String(cause)));
  err.code = "CHANNEL_ERROR";
  err.stage = stage;
  err.cause = cause;
  if (extra) Object.assign(err, extra);
  return err;
}

// 主错误在前；被压掉的次错误挂在 suppressed 上，一个都不丢。
function attach(primary, secondary) {
  if (secondary) primary.suppressed = [secondary, ...(primary.suppressed || [])];
  return primary;
}

function releaseUnconfirmedError(result) {
  return failErr(
    "RELEASE_UNCONFIRMED",
    "caffeinate（pid " + (result ? result.pid : "?") + "）发了 SIGTERM 后没能确认退出——PID 与状态已保留，先人工核对；不要另起一个",
    { pid: result ? result.pid : null }
  );
}

// composer 已清空：仍是恰好一个可见 composer，且正文为空（空编辑器的占位换行按 composer_verify 的规则算空）。
function composerCleared(dom) {
  if (!dom || dom.visibleCount !== 1) return false;
  if (dom.textContent === "") return true;
  return verifyComposer("", dom, dom.innerText).ok === true;
}

// 证据取够了吗：时间预算用尽，并且至少看了 evidenceMinPolls 轮。
// 2026-11-29 真页面实测：回车后那一瞬页面在忙，第一次读证据时输入框尚未清空，而头一两次读取会明显变慢
// （平时 10ms 量级）——只看时间预算会在第一次读完后立刻判「未确认」，所以还要看够次数。
function evidenceExhausted(d, evStart, polls) {
  return d.monotonicNow() - evStart >= d.evidenceMaxMs && polls >= d.evidenceMinPolls;
}

// ---------- 发送锁（单写者） ----------

// 接管核心（LEAD 五审判词 P2 的原交错场景抽成纯函数，用可注入的同步 io 写确定性交错测试）。
// 前置：调用方已持回收权门，且刚判定 lockDir 里是把过期锁（judgedToken/judgedAt＝判定时读到的 holder
// token 与 at；holder 读不到的残件目录 judgedToken=null、judgedAt=目录 mtime）。
// 依赖的跨进程原子原语（真实 fs 语义，内存 io 照此模拟）：
//   目录 rename＝原子搬走（整个目录连同 holder.json 一起走）；
//   对非空目录的 rename＝ENOTEMPTY 失败（恢复路径的天然屏障）；
//   mkdir＝目录在位必 EEXIST。
// io＝{ renameSync, mkdirSync, writeFileSync, readFileSync, rmSync, existsSync }（全部同步——接管是
// 「核验→动作」的连续序列，异步跳窗会把间隙暴露给别的进程）；
// a＝{ lockDir, trashDir, holderPath, judgedToken, judgedAt, judgedIno, lockStaleMs, wallNow, myContent }，
// holderPath 是 lockDir 下的 holder.json 绝对路径；目录被搬走时它跟着走，trash 下的同名件按
// 「trashDir ＋ holderPath 去掉 lockDir 前缀」推出来。
// 返回 { won, how, theirs }：won=false 时 how ∈
//   creator-interleaved  清场与落位之间被创建者抢了（mkdir EEXIST）——读对方 holder 让位（fail-closed）
//   restore-empty        迟到搬走别人的目录，restore 时原位不存在／是空目录——rename 覆盖成功，物归原主
//   creator-holds        restore 时原位已是创建者的非空目录（ENOTEMPTY）——创建者持有，清掉自己的 trash
// 三个失败分支都收敛到「恰一个有效持有者」，且自己的 trash 必被清掉。
function takeOverStaleDirLock(io, a) {
  const trashHolder = a.trashDir + a.holderPath.slice(a.lockDir.length);
  // ① 原子搬走：此后别人要么自己 mkdir 落位、要么 rename 落 ENOENT——没有第三种。
  //    搬走后立刻 stat trash 里的目录 inode：与初判不一致＝搬走的已是别人的新目录 → restore
  //    （LEAD 六审：无 holder 残件目录的 stale-snapshot 竞态靠 inode 指纹堵住）。
  io.renameSync(a.lockDir, a.trashDir);
  let trashStat = null;
  try {
    trashStat = io.statSync(a.trashDir);
  } catch {
    trashStat = null;
  }
  const inoMatches = a.judgedIno !== null && trashStat !== null && trashStat.ino === a.judgedIno;
  // ② 门内核验：搬来的必须还是我判定时的那把过期锁（迟到者搬走的可能是创建者的新目录）。
  let holder = null;
  if (io.existsSync(trashHolder)) {
    try {
      holder = JSON.parse(io.readFileSync(trashHolder, "utf8"));
    } catch {
      holder = null; // 坏 JSON 等同读不到
    }
  }
  const verified =
    inoMatches &&
    (holder && typeof holder.at === "number"
      ? holder.token === a.judgedToken && a.wallNow() - holder.at >= a.lockStaleMs // token 与过期都要成立
      : a.judgedToken === null && a.wallNow() - a.judgedAt >= a.lockStaleMs); // 两边都读不到：按判定时的 mtime 复核仍过期
  if (!verified) {
    // ③ 迟到者恢复：把目录搬回原位。原位是创建者的非空目录 → ENOTEMPTY（创建者已写 holder，持有成立）；
    //    原位不存在／是空目录（创建者还没写完）→ rename 覆盖成功，目录物归原主，创建者随后的 holder
    //    写入落进恢复后的目录。两个分支都收敛到「恰一个有效持有者」。
    let how = "restore-empty";
    try {
      io.renameSync(a.trashDir, a.lockDir);
    } catch (err) {
      if (!err || err.code !== "ENOTEMPTY") throw err;
      how = "creator-holds";
    }
    io.rmSync(a.trashDir, { recursive: true, force: true });
    return { won: false, how, theirs: null };
  }
  // ④ 接管落位：重建锁目录 → 写自己的 holder → 清 trash。
  try {
    io.mkdirSync(a.lockDir);
  } catch (err) {
    if (err && err.code === "EEXIST") {
      // 清场与落位之间被创建者抢了：读它的 holder——新鲜（或读不到＝创建中窗口）都按「对方持有」让位。
      // 门协议下这里不可能读到仍过期的内容；万一读到（外部干扰）也让位，不改判定。
      let theirs = null;
      if (io.existsSync(a.holderPath)) {
        try {
          const h = JSON.parse(io.readFileSync(a.holderPath, "utf8"));
          if (h && typeof h.at === "number") theirs = { token: h.token, at: h.at };
        } catch {
          theirs = null;
        }
      }
      io.rmSync(a.trashDir, { recursive: true, force: true });
      return { won: false, how: "creator-interleaved", theirs };
    }
    throw err;
  }
  io.writeFileSync(a.holderPath, a.myContent);
  io.rmSync(a.trashDir, { recursive: true, force: true });
  return { won: true, how: "took-over", theirs: null };
}

async function acquireSendLock(d) {
  // 跨进程单写者的锁原语（LEAD 五审判词 P2：锁从「文件」改为「目录」——send.lock/ 目录，内含 holder.json）：
  //   创建＝mkdirSync（目录在位必 EEXIST——创建者进不来）→ 写 holder.json；mkdir 与写 holder 之间的窗口，
  //         读方见目录在而 holder 缺，按目录 mtime 判新鲜（年轻）→ SEND_LOCKED，不当成可回收；
  //   新鲜判定＝holder.json 的 at 为权威；读不到（ENOENT／ENOTDIR／坏 JSON＝创建中窗口或残件）按目录
  //         mtime；目录也没了 → gone（无人持锁，直接创建）；
  //   回收＝先拿「回收权门」（.recycle，O_EXCL 文件，内容 {at, token}）串行化回收者。门带心跳：持门期间
  //         每 lockGateHeartbeatMs 重写门里的 at，其他回收者只在门 at 距今 >lockGateStaleMs（持门进程死亡、
  //         心跳随之死）时收回重占，活着的持门者不会被误伤；空／坏 JSON 门（崩溃残留）先 unlink 再重占
  //         ——只置「门没了」不删文件，下一轮 O_EXCL 仍然 EEXIST（五审判词点名的缺口）；
  //   门内＝重核验过期 → takeOverStaleDirLock（同步 API：rename 搬走 → 门内核验 → 接管／恢复）；
  //   放锁＝token 一致才删 holder.json ＋ rmdir；不一致或读不到 → 不动。
  const lockDir = d.lockFile;
  const holderPath = path.join(lockDir, "holder.json");
  const recycleGate = lockDir + ".recycle";
  const token = process.pid + "." + d.wallNow() + "." + Math.random().toString(36).slice(2, 8);
  const content = JSON.stringify({ token, at: d.wallNow(), pid: process.pid });
  const gateHeartbeatMs =
    typeof d.lockGateHeartbeatMs === "number" && d.lockGateHeartbeatMs > 0 ? d.lockGateHeartbeatMs : 1000;
  const gateStaleMs = typeof d.lockGateStaleMs === "number" && d.lockGateStaleMs > 0 ? d.lockGateStaleMs : 5000;
  // 接管核心的同步 io：真实实现（内存模拟只用于 takeOverStaleDirLock 的专项测试）
  const syncIo = {
    renameSync: fsSync.renameSync,
    mkdirSync: fsSync.mkdirSync,
    writeFileSync: fsSync.writeFileSync,
    readFileSync: fsSync.readFileSync,
    rmSync: fsSync.rmSync,
    existsSync: fsSync.existsSync,
    statSync: fsSync.statSync,
  };
  // 读方判新鲜：holder.json 的 at 为权威；读不到按目录 mtime（年轻＝创建中窗口，不当可回收）；目录没了 →
  // gone。token/at 原样带回，交给接管核心做门内核验（读不到时 token=null、at=目录 mtime）。
  const judgeHolder = async () => {
    let holder = null;
    try {
      holder = JSON.parse(await fs.readFile(holderPath, "utf8"));
    } catch (err) {
      const code = err && err.code;
      // ENOTDIR＝lockDir 是个普通文件（旧版文件锁残件）：同样按「holder 读不到」走 mtime，接管时连文件一起搬走
      if (code && code !== "ENOENT" && code !== "ENOTDIR") throw channelError("sendLock", err, { pressed: false });
      holder = null;
    }
    let st;
    try {
      st = await fs.stat(lockDir); // 目录 inode：接管核验要确认搬走的仍是初判那一代（LEAD 六审）
    } catch (err2) {
      if (err2 && err2.code === "ENOENT") return { state: "gone", token: null, at: null, ino: null };
      throw channelError("sendLock", err2, { pressed: false });
    }
    if (holder && typeof holder.at === "number") {
      return { state: d.wallNow() - holder.at >= d.lockStaleMs ? "stale" : "fresh", token: holder.token, at: holder.at, ino: st.ino };
    }
    return { state: d.wallNow() - st.mtimeMs >= d.lockStaleMs ? "stale" : "fresh", token: null, at: st.mtimeMs, ino: st.ino };
  };
  // 门死活：内容里的 at 距今 >gateStaleMs＝持门进程死亡（心跳随之死）→ unlink 收回；空／坏 JSON（崩溃残留）
  // 同样 unlink——多个回收者同时收也安全：unlink 只有一个成功，其余 ENOENT 照样走重占。
  const judgeGate = async () => {
    let txt;
    try {
      txt = await fs.readFile(recycleGate, "utf8");
    } catch (err) {
      if (err && err.code === "ENOENT") return { alive: null }; // 门刚好没了：直接重占
      throw channelError("sendLock", err, { pressed: false });
    }
    let g = null;
    try {
      g = JSON.parse(txt);
    } catch {
      g = null;
    }
    const dead = !(g && typeof g.at === "number") || d.wallNow() - g.at > gateStaleMs;
    if (!dead) return { alive: true };
    try {
      await fs.unlink(recycleGate);
    } catch (err2) {
      if (!err2 || err2.code !== "ENOENT") throw channelError("sendLock", err2, { pressed: false });
    }
    return { alive: false };
  };
  // 回收权门：O_EXCL 文件；被占时判死活——活门小睡重试，死门／门没了 → 重占。
  const acquireRecycleGate = async () => {
    for (let i = 0; i < 3; i += 1) {
      let fh;
      try {
        fh = await fs.open(recycleGate, "wx", 0o600);
      } catch (err) {
        if (!err || err.code !== "EEXIST") throw channelError("sendLock", err, { pressed: false });
        const v = await judgeGate();
        if (v.alive) await d.sleep(50);
        continue; // 活门 → 小睡后重试；死门已清／门没了 → 直接重占
      }
      try {
        await fh.writeFile(JSON.stringify({ at: d.wallNow(), token }), "utf8");
      } finally {
        await fh.close();
      }
      // 心跳：持门期间定期重写门里的 at。读到门没了／换成别人的（自己被收回重占）→ 自停：自降为无门者，
      // 绝不用写文件去复活别人的门。interval 只在 release 里清，门内所有退出路径都经 release。
      const heartbeat = setInterval(() => {
        try {
          const g = JSON.parse(fsSync.readFileSync(recycleGate, "utf8"));
          if (!g || g.token !== token) {
            clearInterval(heartbeat);
            return;
          }
          fsSync.writeFileSync(recycleGate, JSON.stringify({ at: d.wallNow(), token }), "utf8");
        } catch {
          clearInterval(heartbeat); // 门没了：心跳随之死
        }
      }, gateHeartbeatMs);
      return {
        held: true,
        release: async () => {
          clearInterval(heartbeat); // 先停心跳再放门：release 之后没有任何路径再写这个文件
          try {
            const g = JSON.parse(await fs.readFile(recycleGate, "utf8"));
            if (g && g.token === token) await fs.unlink(recycleGate).catch(() => {});
          } catch {
            // 门没了／被换：不是我们的门了，不删
          }
        },
      };
    }
    return { held: false };
  };
  for (let attempt = 0; attempt < 3; attempt += 1) {
    // ① 创建＝mkdir（目录在位必 EEXIST——创建者进不来）
    let created = false;
    try {
      fsSync.mkdirSync(lockDir);
      created = true;
    } catch (err) {
      if (!err || err.code !== "EEXIST") throw channelError("sendLock", err, { pressed: false });
    }
    if (created) {
      try {
        fsSync.writeFileSync(holderPath, content, { mode: 0o600 });
        return token;
      } catch (err) {
        // holder 没落成：目录是我刚建的，整目录清掉再抛——不留「有目录没 holder」的半成品
        try {
          fsSync.rmSync(lockDir, { recursive: true, force: true });
        } catch {
          // 清不掉也让原始错误先抛出（残留目录之后按过期残件被回收）
        }
        throw channelError("sendLock", err, { pressed: false });
      }
    }
    // ② 目录在位：判新鲜
    const j = await judgeHolder();
    if (j.state === "gone") continue; // 目录没了（别的回收者清了场还没落位）：直接重试落位
    if (j.state === "fresh") {
      throw failErr("SEND_LOCKED", "另一个发送流程正在用这个通道（锁未过期）——不并发写同一个 composer", {
        lockFile: lockDir,
      });
    }
    // ③ 过期：拿回收权门 → 门内重核验 → 接管
    const gate = await acquireRecycleGate();
    if (!gate.held) continue; // 门被活着的回收者占着：下一轮
    try {
      // 门内重核验（其他回收者被门排除、创建者被 EEXIST 排除；这一步是 fail-closed 的最后一道）：
      // 已新鲜 → 按占用退出；没了 → 别的回收者清了场，走落位；仍过期 → 接管。
      const j2 = await judgeHolder();
      if (j2.state === "fresh") {
        throw failErr("SEND_LOCKED", "另一个发送流程正在用这个通道（锁未过期）——不并发写同一个 composer", {
          lockFile: lockDir,
        });
      }
      if (j2.state === "gone") continue;
      const res = takeOverStaleDirLock(syncIo, {
        lockDir,
        trashDir: lockDir + ".trash." + token,
        holderPath,
        judgedToken: j2.token,
        judgedAt: j2.at,
        judgedIno: j2.ino ?? null,
        lockStaleMs: d.lockStaleMs,
        wallNow: d.wallNow,
        myContent: content,
      });
      if (!res.won) {
        // 让位（创建者持有／物归原主）：恰一个有效持有者，不是我——按占用如实退出
        throw failErr("SEND_LOCKED", "另一个发送流程正在用这个通道（锁未过期）——不并发写同一个 composer", {
          lockFile: lockDir,
        });
      }
      return token;
    } catch (err) {
      if (err && err.code === "ENOENT") continue; // 判定与搬走之间目录没了（持有者恰好放完锁）：放门重试落位
      if (err && (err.code === "SEND_LOCKED" || err.code === "CHANNEL_ERROR")) throw err;
      throw channelError("sendLock", err, { pressed: false });
    } finally {
      await gate.release();
    }
  }
  throw failErr("SEND_LOCKED", "抢锁三次都没拿到——不发送", { lockFile: lockDir });
}

// 导出锁原语供并发竞争测试直用（生产路径只经 sendVerified）；接管核心供可注入 io 的确定性交错测试直用。
export { acquireSendLock, releaseSendLock, takeOverStaleDirLock };

async function releaseSendLock(d, token) {
  const holderPath = path.join(d.lockFile, "holder.json");
  try {
    const holder = JSON.parse(await fs.readFile(holderPath, "utf8"));
    if (holder && holder.token === token) {
      await fs.unlink(holderPath);
      await fs.rmdir(d.lockFile); // 只删得动空目录：里面若有别人的东西就留下现场，绝不 rm -rf
    }
  } catch {
    // 锁已不在／holder 读不到（已被过期接管，或目录不在）：不是我们的锁了，不动
  }
}

// ---------- 流程：发送（SKILL §3.5 配方＋C10/C11 门禁；契约 S1—S10） ----------

// 返回 { sent, thinkingWasClicked, removedNewlines, evidence, anchor }。
// anchor＝给 waitForReply／extractReply 用的「最后一个用户轮次」锚点（按 DOM 结构取的正文开头，不是消息原文）。
export async function sendVerified(tab, msg, deps) {
  const d = withDeps(deps);
  // S10 消息必须单行（协议要求）：复用 composer_verify 的判定规则；用空 DOM 描述只为取 WANT_NOT_SINGLE_LINE。
  if (verifyComposer(msg, { segments: [] }, "").reason === "WANT_NOT_SINGLE_LINE") {
    throw failErr("WANT_NOT_SINGLE_LINE", "消息必须单行（协议要求），不做任何归一化");
  }

  const token = await acquireSendLock(d);
  try {
    return await sendLocked(tab, msg, d);
  } finally {
    await releaseSendLock(d, token);
  }
}

async function sendLocked(tab, msg, d) {
  // 阶段①：线程状态——视口门禁（C11：检查必须先于其余页面操作）＋上下文用尽横幅（S7）。
  let st;
  try {
    st = await tab.evaluate(pageFns.readThreadState);
  } catch (err) {
    throw channelError("readThreadState", err, { pressed: false });
  }
  if (!st.viewport || st.viewport[0] === 0 || st.viewport[1] === 0) {
    throw failErr("VIEWPORT_0", "内置浏览器面板未渲染（视口 0×0）——现在不发（C11）", { viewport: st.viewport || null });
  }
  if (st.banner) {
    throw failErr("THREAD_EXHAUSTED", "页面出现「聊天上下文已用完」横幅——先续接（C7），不发送", { url: st.url });
  }

  // 阶段②：读 composer（复用 readComposerDom 的可见选取）——可见输入框不是恰好一个就不动手（S2）。
  let dom;
  try {
    dom = await tab.evaluate(readComposerDom);
  } catch (err) {
    throw channelError("composerRead", err, { pressed: false });
  }
  if (!dom || dom.visibleCount !== 1) {
    throw failErr("COMPOSER_NOT_UNIQUE", "可见 composer 不是恰好一个——不填写不发送", {
      visibleCount: dom ? dom.visibleCount : null,
    });
  }

  // 阶段③：填写。
  const box = tab.playwright.getByRole("textbox", { name: "询问 ChatGPT" });
  try {
    await box.fill(msg);
  } catch (err) {
    throw channelError("fill", err, { pressed: false });
  }

  // 阶段④：等稳定读数（复用 readUntilStable）＋正文全等校验（S3/S4）。
  try {
    dom = await readUntilStable(() => tab.evaluate(readComposerDom), {
      intervalMs: d.stableIntervalMs,
      maxReads: d.stableMaxReads,
    });
  } catch (err) {
    throw channelError("stableRead", err, { pressed: false });
  }
  if (!dom) {
    throw failErr("UNSTABLE_READ", "正文读数不稳定（链接化前后反复变化）——不发送");
  }
  let vr = verifyComposer(msg, dom, dom.innerText);
  if (!vr.ok) {
    throw failErr("CONTENT_MISMATCH", "正文校验未通过（" + vr.reason + "）——不重填不重发", vr);
  }

  // 阶段⑤：思考开关（C10，复用 thinkingOn/turnThinkingOn）——最终核对在按 Enter 之前。
  let toggle = null;
  if (!thinkingOn(dom)) {
    let tr;
    try {
      tr = await tab.evaluate(turnThinkingOn);
    } catch (err) {
      throw channelError("thinkingToggle", err, { pressed: false });
    }
    if (!tr || tr.ok !== true) {
      throw failErr("THINKING_UNCONFIRMED", "思考开关无法确认打开——不发送", tr || null);
    }
    let dom2;
    try {
      dom2 = await tab.evaluate(readComposerDom);
    } catch (err) {
      throw channelError("thinkingReRead", err, { pressed: false });
    }
    if (!thinkingOn(dom2)) {
      throw failErr("THINKING_UNCONFIRMED", "复读后思考开关仍未确认打开——不以「点击成功」为准", tr);
    }
    dom = dom2;
    toggle = tr;
    // 切换开关可能改动编辑器：回车前把正文再校验一次。
    vr = verifyComposer(msg, dom, dom.innerText);
    if (!vr.ok) {
      throw failErr("CONTENT_DRIFT_AFTER_TOGGLE", "切换思考开关后正文变了——不发送", vr);
    }
  }
  const thinkingWasClicked = !!(toggle && toggle.clicked > 0);
  const removedNewlines = vr.removedNewlines || 0;

  // 发送前的轮次结构（送达证据的基准）。读不到、结构不正常 → 不发。
  let before;
  try {
    before = await tab.evaluate(pageFns.readTurns);
  } catch (err) {
    throw channelError("readTurnsBefore", err, { pressed: false });
  }
  if (!before || !before.containersOk) {
    throw failErr("TURN_STRUCTURE_UNEXPECTED", "页面上的轮次结构认不出来（找不到「你说：／ChatGPT 说：」标签，或容器不对）——不发送", {
      labels: before ? before.labels : null,
    });
  }
  const expectedUserTurnsAfterLastReply = before.userTurnsAfterLastReply + 1;

  // 阶段⑥：Enter 恰好一次。失败路径走到不了这里。
  // press 本身抛错时无法确定按没按下——如实记 "unknown"，不记成 false。
  try {
    await box.press("Enter");
  } catch (err) {
    throw channelError("pressEnter", err, { pressed: "unknown" });
  }
  const pressed = true;

  // 阶段⑦：独立送达证据（C4）——composer 已清空，且最后一个回复之后的用户轮次恰好比发送前多 1。
  // 在 evidenceMaxMs 预算内轮询，只读；Enter 仍是那一次。证据不成立 → SEND_UNCONFIRMED，绝不重按、绝不重发。
  const evStart = d.monotonicNow();
  let polls = 0;
  let readErrors = 0;
  for (;;) {
    polls += 1;
    let domAfter;
    let after;
    try {
      domAfter = await tab.evaluate(readComposerDom);
      after = await tab.evaluate(pageFns.readTurns);
    } catch (err) {
      // 读不到 ≠ 没送达：预算内接着读、看够次数；仍读不到才报通道错误（Enter 已按下）。
      readErrors += 1;
      if (evidenceExhausted(d, evStart, polls)) {
        throw channelError("deliveryEvidence", err, {
          pressed,
          polls,
          readErrors,
          elapsedMs: Math.round(d.monotonicNow() - evStart),
        });
      }
      await d.sleep(d.evidenceStepMs);
      continue;
    }
    const cleared = composerCleared(domAfter);
    const structureOk = !!after && after.containersOk;
    const userTurns = structureOk ? after.userTurnsAfterLastReply : null;
    // 成功＝清空＋（回复还没挂出：最后一个回复之后的用户轮次恰好比发送前多 1；
    //               或回复已挂出：计数被它清零，但最后一个用户轮次确实是新的一条）。
    // 结构认不出来时 userTurns 为 null，两种条件都不成立。发了两次的轮次数对不上，同样不成立。
    const lastChanged = typeof after.lastUserText === "string" && after.lastUserText !== before.lastUserText;
    const delivered =
      cleared &&
      (userTurns === expectedUserTurnsAfterLastReply ||
        (userTurns === expectedUserTurnsAfterLastReply - 1 && lastChanged));
    if (delivered && typeof after.lastUserText === "string") {
      return {
        sent: true,
        thinkingWasClicked,
        removedNewlines,
        evidence: {
          polls,
          readErrors,
          how: userTurns === expectedUserTurnsAfterLastReply ? "turn-after-last-reply" : "last-user-changed",
          userTurns,
          elapsedMs: Math.round(d.monotonicNow() - evStart),
        },
        anchor: { userText: after.lastUserText, userTurns: after.userTurns }, // 全文锚点：waitForReply／extractReply 每轮核对
      };
    }
    if (evidenceExhausted(d, evStart, polls)) {
      throw failErr("SEND_UNCONFIRMED", "送达证据不成立——不重发，先只读核对现场", {
        cleared,
        userTurns, // null＝发送后轮次结构认不出来，数不了
        expectedUserTurns: expectedUserTurnsAfterLastReply,
        lastChanged,
        pressed,
        polls,
        readErrors,
        elapsedMs: Math.round(d.monotonicNow() - evStart),
      });
    }
    await d.sleep(d.evidenceStepMs);
  }
}

// ---------- 流程：线程续接（SKILL §3.5 C7；契约 C1—C4＋C11） ----------

export async function continueThread(tab, deps) {
  const d = withDeps(deps);
  let urlBefore;
  try {
    urlBefore = await tab.url();
  } catch (err) {
    throw channelError("continueUrlBefore", err);
  }

  let st;
  try {
    st = await tab.evaluate(pageFns.readThreadState);
  } catch (err) {
    throw channelError("continueReadState", err);
  }
  // C11 视口门禁：面板没渲染时不做任何页面判断。
  if (!st.viewport || st.viewport[0] === 0 || st.viewport[1] === 0) {
    throw failErr("VIEWPORT_0", "内置浏览器面板未渲染（视口 0×0）——现在不续接（C11）", { viewport: st.viewport || null });
  }
  // C1 没有横幅就不动任何东西。
  if (!st.banner) {
    throw failErr("NO_BANNER", "页面没有「聊天上下文已用完」横幅——不需要也不应该续接", { url: st.url });
  }

  // C2 目标＝横幅容器里可见的「新聊天」，必须恰好一个。标题不唯一、容器定位不了、数量不是 1 → 都不点。
  let count;
  try {
    count = await tab.evaluate(pageFns.countBannerNewChat);
  } catch (err) {
    throw channelError("continueCount", err);
  }
  if (!count || count.headings !== 1) {
    throw failErr("BANNER_HEADING_NOT_UNIQUE", "「聊天上下文已用完」标题不是恰好一个——定位不了横幅，不点", count || null);
  }
  if (count.container === null) {
    throw failErr("BANNER_CONTAINER_NOT_FOUND", "从横幅标题往上找不到含「新聊天」按钮的容器——不点", count);
  }
  if (count.count !== 1) {
    throw failErr("CONTINUE_TARGET_NOT_UNIQUE", "横幅容器里可见的「新聊天」不是恰好一个——不点", count);
  }

  // C4 点击必须走页面内 el.click()（locator.click 会超时）；点击函数内部会重新定位、重新清点。
  let clickRes;
  try {
    clickRes = await tab.evaluate(pageFns.clickBannerNewChat);
  } catch (err) {
    throw channelError("continueClick", err);
  }
  if (!clickRes || clickRes.clicked !== 1) {
    throw failErr("CONTINUE_TARGET_NOT_UNIQUE", "点击时横幅里的目标不再是恰好一个——一个都没点", clickRes || null);
  }

  // C3 等 URL 变化且页面出现「接续自」；超时/没出现 → CONTINUE_UNCONFIRMED，不猜。
  // 点击后页面在跳转，读取会瞬时失败（执行上下文被销毁）：单次读失败不断定「没续接上」，预算内接着读；
  // 预算耗尽仍确认不了才报，并如实带上读失败次数与原因（unreadable／timeout）。
  const start = d.monotonicNow();
  let readErrors = 0;
  let okReads = 0;
  for (;;) {
    let url = null;
    let stNow = null;
    try {
      url = await tab.url();
      stNow = await tab.evaluate(pageFns.readThreadState);
    } catch (err) {
      readErrors += 1;
    }
    if (stNow) {
      okReads += 1;
      if (url !== urlBefore && stNow.text.indexOf("接续自") !== -1) {
        return { continued: true, url, urlBefore, readErrors };
      }
    }
    if (d.monotonicNow() - start >= d.continueMaxMs) {
      const unreadable = okReads === 0;
      throw failErr(
        "CONTINUE_UNCONFIRMED",
        unreadable
          ? "续接未确认：点击后页面在预算内一直读不到"
          : "续接未确认：URL 变化＋「接续自」没有在预算内同时出现",
        { reason: unreadable ? "unreadable" : "timeout", readErrors, okReads, urlBefore }
      );
    }
    await d.sleep(d.continueStepMs);
  }
}

// ---------- 读轮次（waitForReply／extractReply 共用） ----------

async function readTurnsChecked(tab, stage, anchor) {
  let turns;
  try {
    turns = await tab.evaluate(pageFns.readTurns);
  } catch (err) {
    throw channelError(stage, err);
  }
  if (!turns || turns.labels === 0) {
    throw failErr("TURN_LABELS_NOT_FOUND", "页面上找不到轮次标签（「你说：／ChatGPT 说：」的 <h4>）——不猜", { labels: turns ? turns.labels : null });
  }
  if (!turns.containersOk) {
    throw failErr("TURN_STRUCTURE_UNEXPECTED", "页面上的轮次容器结构不正常（有标签与别的标签同处一个容器，或找不到自己的容器）——不猜", turns);
  }
  if (anchor && typeof anchor.userText === "string") {
    // 全文全等：80 字前缀会碰撞（连续的格式化敲门消息前缀常相同）——锚点存全文（LEAD 2026-11-29 二审 P1）
    if (turns.lastUserText !== anchor.userText) {
      throw failErr("ANCHOR_MISMATCH", "页面上最后一个用户轮次不是 anchor 指的那一条（别的写入者插了话，或页面换了对话）——不按它等回复", {
        anchorUserTextHead: anchor.userText.slice(0, 80),
        lastUserTextHead: typeof turns.lastUserText === "string" ? turns.lastUserText.slice(0, 80) : null,
      });
    }
  }
  return turns;
}

// ---------- 流程：提取回复 ----------

// 返回 { reply, repliesAfterLastUser, userTurns, lastUserText }：最后一个用户轮次之后最后一条回复。
// anchor 可选（sendVerified 的返回值）：给了就核对「最后一个用户轮次确实是那一条」。
export async function extractReply(tab, opts, deps) {
  const d = withDeps(deps);
  const o = opts && typeof opts === "object" ? opts : {};
  const turns = await readTurnsChecked(tab, "extractReply", o.anchor);
  return {
    reply: turns.lastReply,
    repliesAfterLastUser: turns.repliesAfterLastUser,
    userTurns: turns.userTurns,
    lastUserText: turns.lastUserText,
  };
}

// ---------- 流程：等回复（契约 W1—W6） ----------
// API 语义（LEAD 2026-11-29 裁定）：等的是「基线建立之后到达的新回复」——基线取在调用开始的那一刻，
// 那之前已经到了的回复不算本次命中（由调用方用 extractReply 或超时快照自己读）。

export async function waitForReply(tab, opts, deps) {
  const d = withDeps(deps);
  const o = opts && typeof opts === "object" ? opts : {};
  const maxMs = o.maxMs;
  const stepMs = o.stepMs;
  if (typeof maxMs !== "number" || !(maxMs > 0) || maxMs > MAX_MS_HARD_CAP) {
    throw failErr("INVALID_MAX_MS", "maxMs 必须是 (0, " + MAX_MS_HARD_CAP + "] 内的毫秒数", {
      maxMs: maxMs === undefined ? null : maxMs,
    });
  }
  const step = typeof stepMs === "number" && stepMs > 0 ? stepMs : 5000;

  const start = d.monotonicNow();
  const checkTimesMs = [];

  // W1/W6 基线（先于任何等待）：最后一个用户轮次之后已有几条回复。
  checkTimesMs.push(d.monotonicNow());
  let state0;
  let t0;
  try {
    state0 = await tab.evaluate(pageFns.readThreadState);
    t0 = await readTurnsChecked(tab, "waitForReplyBaseline", o.anchor);
  } catch (err) {
    // 模块自身的判别错误（结构认不出来、锚点对不上）→ 如实带 reason 返回；
    // 其余一律是页面通道异常 → CHANNEL_ERROR，绝不吞成「没有回复」。
    const code = err && err.code;
    if (code === "ANCHOR_MISMATCH" || code === "TURN_LABELS_NOT_FOUND" || code === "TURN_STRUCTURE_UNEXPECTED") {
      return { done: false, reason: code === "ANCHOR_MISMATCH" ? "anchorMismatch" : code, checkTimesMs };
    }
    return { done: false, code: "CHANNEL_ERROR", stage: (err && err.stage) || "waitForReplyBaseline", checkTimesMs };
  }
  if (state0.banner) return { done: false, reason: "banner", checkTimesMs };
  const baseReplies = t0.repliesAfterLastUser;
  let prevReply = t0.lastReply;
  // 超时时把「已经看到什么」如实带回，调用方据此决定，不必再读一遍页面。
  let lastSeen = { reply: t0.lastReply, repliesAfterLastUser: t0.repliesAfterLastUser };
  let lastStructureReason = null; // 流式期结构暂态的最新一次（LEAD 五审判词：超时带回最后的 reason）
  const timedOut = () => ({
    done: false,
    reason: "timeout",
    checkTimesMs,
    lastReplyAfterLastUser: lastSeen.reply,
    repliesAfterLastUser: lastSeen.repliesAfterLastUser,
    ...(lastStructureReason ? { lastStructureReason } : {}),
  });

  for (;;) {
    if (d.monotonicNow() - start >= maxMs) return timedOut();
    checkTimesMs.push(d.monotonicNow());
    let state;
    let turns;
    try {
      state = await tab.evaluate(pageFns.readThreadState);
      // 锚点与结构每轮都核对（LEAD 2026-11-29 二审 P1）：等待期间别写入者插话就立刻如实报，不认领别人的回复
      turns = await readTurnsChecked(tab, "waitForReplyCheck", o.anchor);
    } catch (err) {
      const code = err && err.code;
      if (code === "ANCHOR_MISMATCH") {
        // 锚点对不上＝归属存疑：立即终止，绝不继续等（LEAD 五审判词）
        return { done: false, reason: "anchorMismatch", checkTimesMs };
      }
      if (code === "TURN_LABELS_NOT_FOUND" || code === "TURN_STRUCTURE_UNEXPECTED") {
        // 流式生成期间的 DOM 暂态（LEAD 五审判词裁定）：generating===true 时在预算内继续轮询，
        // 结构恢复后照常核对锚点与稳定性；generating===false 时的结构异常仍然立即如实返回。
        if (state && state.generating === true) {
          lastStructureReason = code;
          await d.sleep(step);
          continue;
        }
        return { done: false, reason: code, checkTimesMs, lastStructureReason };
      }
      // W4 读失败 ≠ 没有回复：显式通道错误，不吞。
      return { done: false, code: "CHANNEL_ERROR", stage: "waitForReplyCheck", checkTimesMs, lastReplyAfterLastUser: lastSeen.reply };
    }
    if (state.banner) return { done: false, reason: "banner", checkTimesMs };
    lastSeen = { reply: turns.lastReply, repliesAfterLastUser: turns.repliesAfterLastUser };
    // 命中＝最后一个用户轮次之后的回复条数超过基线＋生成已结束＋回复内容连续两次读数相同。
    if (
      turns.repliesAfterLastUser > baseReplies &&
      typeof turns.lastReply === "string" &&
      !state.generating &&
      turns.lastReply === prevReply
    ) {
      return { done: true, reply: turns.lastReply, checkTimesMs };
    }
    prevReply = turns.lastReply;
    if (d.monotonicNow() - start >= maxMs) return timedOut();
    await d.sleep(step);
  }
}

// ---------- 看门狗（契约 K1—K8；防休眠铁律见 SKILL §6、§9 T5） ----------

// createWatchdog({ stateFile, pollMs, maxGapMs, waitBudgetSeconds, marginSeconds, ttlSeconds,
//                  skewToleranceMs, releaseAttempts, releasePollMs, deps })
//   stateFile 必填；
//   maxGapMs：相邻两次签到允许的最大间隔，默认 240000，必须 <300000（T5：严格小于 5 分钟）；
//   pollMs：给调用方调度器用的建议轮询间隔，默认 60000，必须 <maxGapMs（看门狗自己不排程）；
//   ttl（K6）＝waitBudgetSeconds＋marginSeconds（余量默认 600 秒）；显式 ttlSeconds 优先。
export function createWatchdog(options = {}) {
  const stateFile = options.stateFile;
  if (!stateFile || typeof stateFile !== "string") {
    throw failErr("INVALID_OPTIONS", "createWatchdog 需要 stateFile（跨内核的状态只能落文件）");
  }
  const d = withDeps(options.deps);
  const maxGapMs = options.maxGapMs === undefined ? 240000 : options.maxGapMs;
  if (typeof maxGapMs !== "number" || !(maxGapMs > 0) || maxGapMs >= GAP_HARD_LIMIT_MS) {
    throw failErr("INVALID_OPTIONS", "maxGapMs 必须在 (0, " + GAP_HARD_LIMIT_MS + ") 内——轮询间隔必须严格小于 5 分钟（T5）", { maxGapMs });
  }
  const pollMs = options.pollMs === undefined ? Math.min(60000, maxGapMs - 1) : options.pollMs;
  if (typeof pollMs !== "number" || !(pollMs > 0) || pollMs >= maxGapMs) {
    throw failErr("INVALID_OPTIONS", "pollMs（建议轮询间隔）必须大于 0 且小于 maxGapMs，否则正常排程就会越过上限", { pollMs, maxGapMs });
  }
  const ttlSeconds =
    typeof options.ttlSeconds === "number" && options.ttlSeconds > 0
      ? options.ttlSeconds
      : (typeof options.waitBudgetSeconds === "number" && options.waitBudgetSeconds > 0 ? options.waitBudgetSeconds : 0) +
        (typeof options.marginSeconds === "number" && options.marginSeconds > 0 ? options.marginSeconds : 600);
  if (!(ttlSeconds > 0)) throw failErr("INVALID_OPTIONS", "ttl 必须大于 0 秒", { ttlSeconds });
  const skewToleranceMs =
    typeof options.skewToleranceMs === "number" && options.skewToleranceMs > 0 ? options.skewToleranceMs : 10000;
  const releaseAttempts =
    typeof options.releaseAttempts === "number" && options.releaseAttempts > 0 ? options.releaseAttempts : 20;
  const releasePollMs =
    typeof options.releasePollMs === "number" && options.releasePollMs > 0 ? options.releasePollMs : 250;

  async function readState() {
    let txt;
    try {
      txt = await fs.readFile(stateFile, "utf8");
    } catch (err) {
      if (err && err.code === "ENOENT") return null; // 只有一种「没有」：文件不存在
      throw failErr("STATE_FILE_UNREADABLE", "状态文件读不了（不是「不存在」）——不当成空状态", {
        stateFile,
        cause: (err && err.code) || String(err),
      });
    }
    let parsed;
    try {
      parsed = JSON.parse(txt);
    } catch (err) {
      throw failErr("STATE_FILE_CORRUPT", "状态文件不是合法 JSON——现场保留，不覆盖", { stateFile });
    }
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      throw failErr("STATE_FILE_CORRUPT", "状态文件不是 JSON 对象——现场保留，不覆盖", { stateFile });
    }
    return parsed;
  }

  function assertCheckShape(prev) {
    if (
      typeof prev.lastCheckWallMs !== "number" ||
      typeof prev.maxGapMs !== "number" ||
      !(prev.maxGapMs > 0) ||
      typeof prev.violations !== "number"
    ) {
      throw failErr("STATE_FILE_CORRUPT", "状态文件缺字段或字段类型不对——未能核实任何间隔", { stateFile });
    }
  }

  // 原子写：临时文件＋rename（K1）。
  async function writeState(state) {
    const tmp = stateFile + ".tmp." + process.pid + "." + Math.random().toString(36).slice(2, 8);
    await fs.writeFile(tmp, JSON.stringify(state, null, 2));
    await fs.rename(tmp, stateFile);
  }

  function isCaffeinate(identity) {
    return typeof identity === "string" && identity.indexOf(CAFFEINATE_SIG) !== -1;
  }

  // 起 caffeinate：等 ChildProcess 的 spawn 事件才算起来；操作系统层面的失败（ENOENT／EACCES）
  // 是经异步 error 事件报上来的，必须接住——否则会成为未处理的 error 事件。
  function spawnCaffeinate() {
    return new Promise((resolve) => {
      let child;
      try {
        child = d.spawn(CAFFEINATE_BIN, ["-dims", "-t", String(ttlSeconds)], { detached: true, stdio: "ignore" });
      } catch (err) {
        resolve({ error: err, pid: null, child: null });
        return;
      }
      if (!child || !Number.isInteger(child.pid) || !(child.pid > 0)) {
        resolve({ error: new Error("spawn 没有返回有效 pid"), pid: null, child: child || null });
        return;
      }
      if (typeof child.once !== "function") {
        // 没有事件接口（测试注入的假进程）：拿到 pid 即视为起来
        if (typeof child.unref === "function") child.unref();
        resolve({ error: null, pid: child.pid, child });
        return;
      }
      let settled = false;
      child.once("spawn", () => {
        if (settled) return;
        settled = true;
        if (typeof child.unref === "function") child.unref();
        resolve({ error: null, pid: child.pid, child });
      });
      // 这个监听器不摘：进程之后若再出 error（比如 kill 失败）也不能变成未处理事件
      child.once("error", (err) => {
        if (settled) return;
        settled = true;
        resolve({ error: err, pid: null, child });
      });
    });
  }

  // 停掉本模块登记的那个进程，三步都不省：探测 → 核身份 → SIGTERM 后轮询确认退出。
  // 返回 { stopped:true, how } / { stopped:false, how }（发了信号没确认退出）/ { uncertain:true, how }（探测不了或身份核不了：没杀）。
  // 绝不按名字批量杀（不用 pkill/pgrep）。expectedIdentity 是登记在本模块状态里的完整命令行：
  // 没有登记身份就绝不杀（LEAD 2026-11-29 二审 P1——通用的 caffeinate 命令行不足以认亲，
  // 没登记＝无法确认是本模块的，保留现场交人工）；对不上＝pid 被复用，也绝不杀。
  async function stopOwned(pid, expectedIdentity, timing = null) {
    const mark = (extra) => {
      if (timing) Object.assign(timing, extra);
    };
    const nowProbe = () => {
      const wall = Date.now();
      const mono = typeof process.hrtime === "function" && typeof process.hrtime.bigint === "function" ? process.hrtime.bigint() : null;
      return { wall, mono_ns: mono === null ? null : mono.toString() };
    };
    const polls = timing ? (timing.polls = []) : null;
    if (typeof expectedIdentity !== "string" || expectedIdentity.length === 0) {
      return { uncertain: true, how: "identity-unregistered" };
    }
    const alive = await d.probe(pid);
    if (alive === "unknown") return { uncertain: true, how: "probe-unknown" };
    if (alive === "gone") return { stopped: true, how: "already-gone" };
    const identity = await d.identityOf(pid);
    if (identity === null) return { uncertain: true, how: "identity-unreadable" };
    if (!isCaffeinate(identity) || identity !== expectedIdentity) {
      // pid 已经被别的进程复用：本模块的 caffeinate 早已退出，这个 pid 不是我们的，不杀
      return { stopped: true, how: "pid-reused" };
    }
    try {
      d.kill(pid, "SIGTERM");
    } catch (err) {
      if (err && err.code === "ESRCH") return { stopped: true, how: "already-gone" };
      return { stopped: false, how: "kill-failed:" + ((err && err.code) || String(err)) };
    }
    // #91 探针：只记录计时到 timing 容器，不改返回值形状（作者裁定 2026-12-04 适配路径后合入 main）。
    const pollT0 = nowProbe();
    let attempts = 0;
    const probeDelayMs = typeof options.probeDelayMs === "number" && options.probeDelayMs > 0 ? options.probeDelayMs : 0; // #91 确定性注入：逐次 poll 延迟
    for (let i = 0; i < releaseAttempts; i += 1) {
      attempts += 1;
      const pStart = nowProbe();
      const now = await d.probe(pid);
      if (probeDelayMs > 0) await d.sleep(probeDelayMs);
      const pEnd = nowProbe();
      if (polls) polls.push({ i: i + 1, start_wall: pStart.wall, start_mono_ns: pStart.mono_ns, end_wall: pEnd.wall, end_mono_ns: pEnd.mono_ns, probe: now });
      if (now === "gone") {
        mark({ attempts, stopMs: pEnd.wall - pollT0.wall });
        return { stopped: true, how: "sigterm-confirmed" };
      }
      if (now === "unknown") {
        mark({ attempts, stopMs: pEnd.wall - pollT0.wall });
        return { uncertain: true, how: "probe-unknown-after-sigterm" };
      }
      await d.sleep(releasePollMs);
    }
    const pollEnd = nowProbe();
    mark({ attempts, stopMs: pollEnd.wall - pollT0.wall });
    return { stopped: false, how: "sigterm-unconfirmed" };
  }

  async function markRelease(prev, outcome) {
    const release = { ...outcome, pid: prev.caffeinatePid, at: d.wallNow() };
    // 只有明确确认退出（或 pid 已被复用、本模块的早已退出）才清 PID；否则 PID 与现场原样保留
    const next = outcome.stopped
      ? { ...prev, caffeinatePid: null, dueAt: null, release }
      : { ...prev, dueAt: null, release };
    await writeState(next);
  }

  // K1/K5/K6：arm＝收尾上一轮留下的 → 起本轮自己的 caffeinate（等到 spawn 确认）→ 核身份 → 原子写状态。
  async function arm() {
    const prev = await readState();
    if (prev && Number.isInteger(prev.caffeinatePid) && prev.caffeinatePid > 0) {
      const r = await stopOwned(prev.caffeinatePid, prev.caffeinateIdentity);
      if (r.uncertain) {
        throw failErr("STALE_STOP_UNCONFIRMED", "上一轮留下的 caffeinate（pid " + prev.caffeinatePid + "）状态确认不了——不起第二个，先人工核对", {
          pid: prev.caffeinatePid,
          how: r.how,
        });
      }
      if (!r.stopped) {
        throw failErr("STALE_KILL_FAILED", "上一轮留下的 caffeinate（pid " + prev.caffeinatePid + "）收尾失败——不覆盖现场，先人工核对", {
          pid: prev.caffeinatePid,
          how: r.how,
        });
      }
    }
    const sp = await spawnCaffeinate();
    if (sp.error || sp.pid === null) {
      // 没起来就不写「已启动」的状态：不得假称已防休眠
      throw failErr("CAFFEINATE_START_FAILED", "caffeinate 启动失败——不得假称已防休眠", {
        spawnError: sp.error ? String(sp.error.message || sp.error) : "spawn 未返回有效 pid",
        spawnErrorCode: sp.error && sp.error.code ? sp.error.code : null,
      });
    }
    const identity = await d.identityOf(sp.pid);
    if (!isCaffeinate(identity)) {
      // 刚亲手起的子进程却核不了身份：直接收掉它（是本函数的子进程，不必靠 pid 认），不登记
      try {
        if (sp.child && typeof sp.child.kill === "function") sp.child.kill("SIGTERM");
      } catch {
        // 收不掉也只剩 TTL 兜底
      }
      throw failErr("CAFFEINATE_IDENTITY_UNCONFIRMED", "caffeinate 起来了但核不了身份（ps 读不到命令行）——不登记、已尝试收掉", {
        pid: sp.pid,
        identity,
      });
    }
    const nowWall = d.wallNow();
    const clock = await d.readClock();
    const state = {
      armedAt: nowWall,
      dueAt: nowWall + maxGapMs,
      pollMs,
      maxGapMs,
      caffeinatePid: sp.pid,
      caffeinateIdentity: identity,
      ttlSeconds,
      violations: prev && typeof prev.violations === "number" ? prev.violations : 0,
      lastCheckWallMs: nowWall,
      lastCheckMonoMs: clock ? clock.monoMs : null,
      lastCheckAwakeMs: clock ? clock.awakeMs : null,
    };
    await writeState(state);
    return {
      pid: sp.pid,
      identity,
      ttlSeconds,
      armedAt: nowWall,
      dueAt: state.dueAt,
      stateFile,
      clock: clock ? "ok" : "unavailable",
    };
  }

  // K2/K3：checkIn＝读状态（严格）→ 核验 caffeinate 仍在且身份一致 → 读时钟 → 算间隔 → 写回。
  // 间隔锚点＝上一次检查的起始（arm 或上次 checkIn）。dueAt 重置为 now + maxGapMs（给调用方排程看）。
  async function checkIn() {
    const prev = await readState();
    if (!prev) {
      throw failErr("STATE_FILE_MISSING", "状态文件不存在——没 arm 过，或文件被删；未能核实任何间隔", { stateFile });
    }
    assertCheckShape(prev);

    // ① 防休眠进程还在吗？活着还要身份一致（pid 没被复用）。任何一种不正常都显式报告并计违规。
    //    没有 PID（没 arm、状态被清）同样不算健康——防休眠没有在跑就是异常（LEAD 2026-11-29 二审 P1）。
    //    身份没登记或核不到 ≠ 被替换——分开报「unverified／unknown」，不冤枉也不放过。
    let caffeinate = "missing";
    if (Number.isInteger(prev.caffeinatePid) && prev.caffeinatePid > 0) {
      const alive = await d.probe(prev.caffeinatePid);
      if (alive !== "alive") caffeinate = alive; // gone / unknown
      else {
        const identity = await d.identityOf(prev.caffeinatePid);
        if (identity === null) caffeinate = "unknown";
        else if (!isCaffeinate(identity)) caffeinate = "replaced"; // 这个 pid 现在是别的进程
        else if (typeof prev.caffeinateIdentity === "string" && identity !== prev.caffeinateIdentity) caffeinate = "replaced"; // 又起过一个别的 caffeinate
        else if (typeof prev.caffeinateIdentity !== "string") caffeinate = "unverified"; // 是 caffeinate，但没有登记的身份可对——确认不了是不是我们的
        else caffeinate = "alive";
      }
    }
    const caffeinateGone = caffeinate !== "alive";

    // ② 相邻检查的实际间隔：以单调钟为主判据，墙钟与「扣除睡眠的时间」做交叉核对。
    const nowWall = d.wallNow();
    const clock = await d.readClock();
    const wallGapMs = nowWall - prev.lastCheckWallMs;
    const comparable = !!clock && typeof prev.lastCheckMonoMs === "number";
    const monoGapMs = comparable ? clock.monoMs - prev.lastCheckMonoMs : null;
    const awakeGapMs =
      comparable && typeof clock.awakeMs === "number" && typeof prev.lastCheckAwakeMs === "number"
        ? clock.awakeMs - prev.lastCheckAwakeMs
        : null;
    let clockSkew = null; // null＝做不了交叉核对＝未能证实按时
    if (comparable) {
      clockSkew =
        Math.abs(monoGapMs - wallGapMs) > skewToleranceMs ||
        awakeGapMs === null ||
        Math.abs(monoGapMs - awakeGapMs) > skewToleranceMs;
    }
    const gapMs = monoGapMs === null ? wallGapMs : monoGapMs;
    const gapLate = gapMs >= prev.maxGapMs; // 严格小于才算按时：恰好等于上限也算迟到
    const late = gapLate || clockSkew !== false || caffeinateGone;
    const violations = prev.violations + (late ? 1 : 0);

    const next = {
      ...prev,
      dueAt: nowWall + prev.maxGapMs,
      violations,
      lastCheckWallMs: nowWall,
      lastCheckMonoMs: clock ? clock.monoMs : null,
      lastCheckAwakeMs: clock ? clock.awakeMs : null,
      lastCheck: {
        gapMs: Math.round(gapMs),
        wallGapMs: Math.round(wallGapMs),
        awakeGapMs: awakeGapMs === null ? null : Math.round(awakeGapMs),
        clockSkew,
        caffeinate,
        late,
        at: nowWall,
      },
    };
    await writeState(next);
    const result = { late, gapMs, wallGapMs, awakeGapMs, clockSkew, caffeinate, caffeinateGone, violations, dueAt: next.dueAt };
    if (gapLate) result.overByMs = Math.max(0, gapMs - prev.maxGapMs);
    return result;
  }

  // K4：release＝只停自己登记的那个 pid（三步：探测、核身份、SIGTERM 后确认退出）→ 清掉状态里的 pid 与 dueAt。
  // 确认不了退出、探测不了、身份核不了：PID 与状态原样保留，返回 stopped:false 或抛错——绝不假装成功。
  async function release() {
    const relT0 = Date.now(); // #91 探针：release 全段耗时（只回调，不改返回值）
    const reportTiming = (extra) => {
      if (typeof options.onReleaseTiming === "function") {
        try {
          const mono = typeof process.hrtime === "function" && typeof process.hrtime.bigint === "function" ? process.hrtime.bigint() : null;
          options.onReleaseTiming({
            at: Date.now(),
            wall_iso: new Date().toISOString(),
            mono_ns: mono === null ? null : mono.toString(),
            releaseMs: Date.now() - relT0,
            release_attempts_configured: releaseAttempts,
            release_poll_ms: releasePollMs,
            ...extra,
          });
        } catch {
          // 探针回调失败不得影响产品路径
        }
      }
    };
    const prev = await readState();
    const pid = prev && Number.isInteger(prev.caffeinatePid) && prev.caffeinatePid > 0 ? prev.caffeinatePid : null;
    if (pid === null) {
      reportTiming({ pid: null, stopped: true, how: "none" });
      return { stopped: true, pid: null, note: "没有本模块认领的进程" };
    }
    const timing = {};
    const r = await stopOwned(pid, prev.caffeinateIdentity, timing);
    if (r.uncertain) {
      await markRelease(prev, { stopped: false, how: r.how });
      reportTiming({ pid, stopped: false, how: r.how, attempts_executed: timing.attempts ?? 0, ...timing });
      throw failErr("RELEASE_UNCONFIRMED", "caffeinate（pid " + pid + "）的状态确认不了（" + r.how + "）——没杀，PID 与状态已保留", { pid, how: r.how });
    }
    await markRelease(prev, { stopped: r.stopped, how: r.how });
    reportTiming({ pid, stopped: r.stopped, how: r.how, attempts_executed: timing.attempts ?? 0, ...timing });
    return { stopped: r.stopped, pid, how: r.how };
  }

  return { stateFile, pollMs, maxGapMs, ttlSeconds, arm, checkIn, release };
}

// 信号路径（LEAD 2026-11-29 复审 P1）：SIGINT／SIGTERM 到达时，精确收尾本轮 caffeinate（等它退出并确认），
// 再把控制权交回宿主——宿主原有的信号处理器原样装回并执行；原来没有，就按默认行为重发同一个信号。
// 收尾确认完成之前，拦截器持续接管重复信号（第二个 SIGTERM 不至于在 caffeinate 确认退出前把进程带走）；
// 宿主原有的 once 监听器在装回时保留一次性语义。
export function installSignalCleanup(watchdog, options = {}) {
  const d = withDeps(options.deps);
  const signals = Array.isArray(options.signals) && options.signals.length ? options.signals : ["SIGINT", "SIGTERM"];
  const saved = {}; // sig → raw listener（含 once 包装器——装回后一次性语义原样保留，LEAD 三审 P1）
  const state = { signal: null, releaseResult: null, error: null, done: null, intercepting: true, releasePromise: null, timings: [] };
  // #91 探针：纯增量时间线（handler 入口 / release 起止 / 交回控制权），默认不打点也不改变控制流。
  const emit = (ev, data = {}) => {
    const mono = typeof process.hrtime === "function" && typeof process.hrtime.bigint === "function" ? process.hrtime.bigint() : null;
    const rec = { ev, at: Date.now(), wall_iso: new Date().toISOString(), mono_ns: mono === null ? null : mono.toString(), ...data };
    state.timings.push(rec);
    if (typeof options.onTiming === "function") {
      try {
        options.onTiming(rec);
      } catch {
        // 探针回调失败不得影响产品路径
      }
    }
  };
  const handlerDelayMs = typeof options.handlerDelayMs === "number" && options.handlerDelayMs > 0 ? options.handlerDelayMs : 0;
  let notify;
  const fired = new Promise((resolve) => {
    notify = resolve;
  });
  let restored = false;
  const restoreHost = () => {
    if (restored) return;
    restored = true;
    state.intercepting = false;
    for (const sig of signals) for (const raw of saved[sig] || []) d.onSignal(sig, raw);
  };
  // release 协调器：正常路径与信号路径共用同一次 release——谁先到谁执行，另一个等同一个结果，
  // 不会出现重复 release；结果与错误都记进 state。
  const releaseOnce = () => {
    if (!state.releasePromise) {
      state.releasePromise = (async () => {
        try {
          const r = await watchdog.release();
          state.releaseResult = r;
          if (r && r.stopped === false) state.error = releaseUnconfirmedError(r);
          return r;
        } catch (err) {
          state.error = err;
          throw err;
        }
      })();
    }
    return state.releasePromise;
  };
  const onSignal = (sig) => {
    emit("handler-entry", { sig, duplicate: !!state.signal });
    if (state.signal) {
      // 收尾确认完成之前持续接管：第二个信号不交给任何人（release 还没确认，宿主处理器此时接管可能直接终止进程）
      if (state.intercepting) return;
      return;
    }
    state.signal = sig;
    notify(sig);
    state.done = (async () => {
      let confirmed = false;
      try {
        if (handlerDelayMs > 0) await d.sleep(handlerDelayMs); // #91 确定性复现：人为拖慢 handler 入口
        emit("release-start", {});
        const r = await releaseOnce();
        emit("release-end", { release: r || null, error: state.error ? String(state.error.code || state.error.message || state.error) : null });
        confirmed = !!(r && r.stopped === true);
      } catch (err) {
        emit("release-end", { release: null, error: String((err && (err.code || err.message)) || err) });
        // state.error 已记录；未确认＝不能交回控制权
      }
      if (!confirmed) {
        emit("handoff", { how: "none-unconfirmed" });
        // LEAD 三审 P1：未确认本模块的进程退出就转发信号＝把清理尝试当清理成功。
        // 保留拦截器、保留 PID 与现场、显式报错；控制权不交回。
        return;
      }
      for (const [sig2, h] of handlers) d.offSignal(sig2, h);
      restoreHost(); // release 确认完成后才交回控制权
      // 本次信号原来没有宿主处理器 → 按默认行为重发同一个信号；有 → 代为调用（raw 包装器，once 语义保留）
      const mine = saved[sig] || [];
      if (mine.length === 0) {
        emit("handoff", { how: "reraise" });
        d.reraise(sig);
      } else {
        emit("handoff", { how: "host", listeners: mine.length });
        for (const raw of mine) d.callListener(raw, sig);
      }
    })();
  };
  const handlers = [];
  for (const sig of signals) {
    saved[sig] = d.rawListenersOf(sig) || [];
    d.removeAllListeners(sig); // 收尾完成前，既有处理器不能先把进程带走
    const h = () => onSignal(sig);
    handlers.push([sig, h]);
    d.onSignal(sig, h);
  }
  const uninstall = () => {
    for (const [sig, h] of handlers) d.offSignal(sig, h);
    handlers.length = 0;
    restoreHost();
  };
  return { uninstall, releaseOnce, signals, fired, state };
}

export async function withWatchdog(watchdog, fn, options = {}) {
  await watchdog.arm();
  const cleanup = installSignalCleanup(watchdog, options);
  const run = Promise.resolve()
    .then(() => fn(watchdog))
    .then(
      (value) => ({ value }),
      (err) => ({ err })
    );
  const outcome = await Promise.race([run, cleanup.fired.then((signal) => ({ signal }))]);
  if (outcome.signal) {
    await cleanup.state.done; // 信号路径收尾（确认退出并交回，或显式保留现场）完成后才返回
    const err = failErr("INTERRUPTED", "被 " + outcome.signal + " 打断；本轮 caffeinate 的收尾结果见 release／suppressed", {
      signal: outcome.signal,
      release: cleanup.state.releaseResult,
    });
    if (cleanup.state.error) err.suppressed = [cleanup.state.error];
    run.then((r) => {
      if (r.err) (err.suppressed = err.suppressed || []).push(r.err); // fn 之后若再失败，也不丢
    });
    throw err;
  }
  // 正常路径：先 release 并确认退出（LEAD 三审 P1——确认之后才恢复宿主处理器），
  // 与信号路径共用同一次 release（releaseOnce 去重）。
  let rel = null;
  let relErr = null;
  try {
    rel = await cleanup.releaseOnce();
  } catch (err) {
    relErr = err;
  }
  const confirmed = !relErr && rel && rel.stopped === true;
  if (!confirmed) {
    // LEAD 四审 P1：release 未确认退出（stopped:false 或抛错）＝caffeinate 可能还活着——
    // 保留拦截器、保留 PID 与现场，错误如实抛给调用方（它自行决定重试或退出方式）；
    // 此刻恢复宿主处理器＝后续信号绕过模块清理。
    const cleanupFailure = relErr || releaseUnconfirmedError(rel);
    if (outcome.err) {
      outcome.err.suppressed = [...(outcome.err.suppressed || []), cleanupFailure];
      throw outcome.err;
    }
    throw cleanupFailure;
  }
  cleanup.uninstall(); // 确认退出之后才卸拦截器、恢复宿主处理器
  if (outcome.err) throw outcome.err;
  return outcome.value;
}
