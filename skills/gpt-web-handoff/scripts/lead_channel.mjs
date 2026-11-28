// lead_channel —— ChatGPT 网页席（LEAD）× ZCode 内置浏览器通道的受测实现：
// 页面适配器（pageFns）/ 流程（sendVerified、continueThread、waitForReply、extractReply）/ 看门狗。
// 操作口径与页面事实的原文＝同技能 SKILL.md §3.5（C4—C11）；本模块是那份配方的代码化，
// 判定逻辑一律复用 chatgpt-web-composer-inject/scripts/composer_verify.js 的导出
// （正文读取 readComposerDom、全等校验 verifyComposer、思考开关 thinkingOn/turnThinkingOn、
// 稳定读数 readUntilStable），不重造。
//
// 【运行环境】只能跑在 ZCode 的 node 内核里：每个 js 调用都是全新内核——变量不保留、
// 单次调用约 115 秒上限。所以任何「状态」要么一次调用内用完，要么落到文件（看门狗的 stateFile）。
// 每次使用都重新 import 本模块（file:// 绝对路径），tab 对象由宿主给出：
//   tab.evaluate(pageFn, arg)  把自包含函数发到页面里执行（pageFns 的唯一用法）
//   tab.playwright.getByRole("textbox", { name: "询问 ChatGPT" }) → fill / press("Enter")
//   tab.url()                  当前 URL
// 不要用 tab.playwright.domSnapshot()（长线程稳定超时）与 locator.click()（ChatGPT 页面会超时）；
// 页面内点击一律在 pageFn 里用 el.click()。pageFns 的成员都写成具名函数表达式：
// toString 出来是「function 名字(…) {…}」，宿主序列化时可直接当函数表达式求值。
//
// 【时钟（重要限制）】单次内核内的间隔一律用注入的 monotonicNow（默认 performance.now）度量。
// 但每个 js 调用都是全新内核，各有一套单调时钟，跨内核没有可比的单调时钟——所以看门狗这种
// 跨调用状态只能用墙钟（Date.now）记间隔，并用 os.uptime()（秒级，系统休眠时不走）交叉核对：
// 墙钟间隔与 uptime 间隔对不上（差值超过容差）→ clockSkew:true，视为「未能证实按时」，
// 绝不当成按时。看门狗把两套钟的读数都记进 stateFile（lastCheckWallMs / lastCheckUptimeMs）。
//
// 【错误模型】所有抛错带 code；页面读取抛异常一律包成 code=CHANNEL_ERROR（带 stage 阶段名），
// 绝不把「读不到」当成「没发生」，任何失败路径都不按第二次 Enter、不重发。
// pressed 的三种取值：true＝Enter 已按下；false＝还没走到按 Enter；"unknown"＝press 调用本身抛错，无法确定。
//
// 【送达证据（C4）】看两件与排版无关的事实：composer 已清空；发送前最后一条回复（锚点）之后的「你说：」
// 恰好 1 个（消息正文里自带几个「你说：」就加几；线程里还没有回复时数全页的差值）。
// 不拿「消息原文逐字出现在正文里」当判据——页面按 Markdown 渲染，加粗、行内代码都会改写文字；
// 原文出现次数只作信息附带（occurrences）。
//
// 【deps 注入点】defaultDeps() 是真实实现；测试注入假实现（假时钟、假 sleep、假进程）。
//   sleep(ms) / monotonicNow() / wallNow() / uptimeSeconds()
//   spawn(cmd, args, opts) / kill(pid, signal) / isAlive(pid) / cmdlineOf(pid)
//   stableIntervalMs / stableMaxReads        readUntilStable 的参数（默认 700ms / 6 次）
//   evidenceMaxMs / evidenceStepMs / evidenceMinPolls
//                                            发送后取送达证据的预算、步长与最少查看轮数（默认 10000ms / 300ms / 3 轮；只读，不重按）
//   continueMaxMs / continueStepMs           continueThread 等导航的预算与步长（默认 20s / 1s）
//
// 【看门狗 stateFile】arm() 写入的键＝{armedAt, dueAt, pollMs, maxGapMs, caffeinatePid,
// ttlSeconds, violations}，另附两个时钟簿记键 lastCheckWallMs / lastCheckUptimeMs（checkIn
// 做 uptime 交叉核对用）。写盘一律「临时文件＋rename」原子替换。

import composerVerify from "../../chatgpt-web-composer-inject/scripts/composer_verify.js";
import os from "node:os";
import fs from "node:fs/promises";
import { spawn as nodeSpawn, execFile } from "node:child_process";

const { readComposerDom, verifyComposer, thinkingOn, readUntilStable, turnThinkingOn } = composerVerify;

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

  // 数「不在 nav 内、文字恰为『新聊天』、可见」的按钮（C7：横幅里那一个；侧栏 nav 里的同名按钮不算）。
  // 不是恰好一个就不点——这里只如实报数，点不点由流程层裁决。
  countBannerNewChat: function countBannerNewChat() {
    const shown = (el) => el.offsetParent !== null && el.getBoundingClientRect().width > 0;
    const btns = Array.from(document.querySelectorAll("button")).filter(
      (b) =>
        (b.innerText || "").trim() === "新聊天" &&
        !(b.closest && b.closest("nav")) &&
        shown(b)
    );
    return { count: btns.length };
  },

  // 点击横幅里的「新聊天」（C7）。点击前重新清点：不是恰好一个就一个都不点（fail-closed）。
  // 必须走 el.click()——locator.click 在 ChatGPT 页面会超时。
  clickBannerNewChat: function clickBannerNewChat() {
    const shown = (el) => el.offsetParent !== null && el.getBoundingClientRect().width > 0;
    const btns = Array.from(document.querySelectorAll("button")).filter(
      (b) =>
        (b.innerText || "").trim() === "新聊天" &&
        !(b.closest && b.closest("nav")) &&
        shown(b)
    );
    if (btns.length !== 1) return { clicked: 0, count: btns.length };
    btns[0].click();
    return { clicked: 1 };
  },
};

// ---------- 依赖注入 ----------

export function defaultDeps() {
  return {
    sleep: (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
    monotonicNow: () => performance.now(),
    wallNow: () => Date.now(),
    uptimeSeconds: () => os.uptime(),
    spawn: (cmd, args, opts) => nodeSpawn(cmd, args, opts),
    kill: (pid, signal) => process.kill(pid, signal),
    isAlive: (pid) => {
      try {
        process.kill(pid, 0);
        return true;
      } catch {
        return false;
      }
    },
    // macOS：ps 取进程命令行；读不到（进程已退/权限）返回 null，不猜。
    cmdlineOf: (pid) =>
      new Promise((resolve) => {
        execFile("ps", ["-p", String(pid), "-o", "command="], (err, stdout) =>
          resolve(err ? null : String(stdout).trim())
        );
      }),
    stableIntervalMs: 700,
    stableMaxReads: 6,
    evidenceMaxMs: 10000,
    evidenceStepMs: 300,
    evidenceMinPolls: 3,
    continueMaxMs: 20000,
    continueStepMs: 1000,
  };
}

function withDeps(deps) {
  return { ...defaultDeps(), ...(deps || {}) };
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
  const err = new Error(
    "CHANNEL_ERROR@" + stage + "：" + (cause && cause.message ? cause.message : String(cause))
  );
  err.code = "CHANNEL_ERROR";
  err.stage = stage;
  err.cause = cause;
  if (extra) Object.assign(err, extra);
  return err;
}

function countOccurrences(haystack, needle) {
  if (!haystack || !needle) return 0;
  let n = 0;
  let i = 0;
  for (;;) {
    const j = haystack.indexOf(needle, i);
    if (j === -1) return n;
    n += 1;
    i = j + needle.length;
  }
}

// ---------- 页面正文里的三种标记（2026-11-29 真页面核对：三者都逐字出现在行首／页脚） ----------

const USER_TURN_MARK = "你说："; // 用户（EXEC）一轮的开头
const FOOTER_MARK = "ChatGPT 可能会出错";
const REPLY_MARK = "ChatGPT 说："; // LEAD 一轮回复的开头

const CAFFEINATE_BIN = "/usr/bin/caffeinate"; // 绝对路径：内核的 PATH 不可控，不靠查找（macOS 固定在此）

// composer 已清空：仍是恰好一个可见 composer，且正文为空（空编辑器的占位换行按 composer_verify 的规则算空）。
function composerCleared(dom) {
  if (!dom || dom.visibleCount !== 1) return false;
  if (dom.textContent === "") return true;
  return verifyComposer("", dom, dom.innerText).ok === true;
}

// 发送前的锚点：最后一条已有回复的开头（120 字）。线程里还没有回复 → null。
function replyAnchor(text) {
  const i = text.lastIndexOf(REPLY_MARK);
  return i === -1 ? null : text.slice(i, i + 120);
}

// 发送后归属到这次发送的用户轮次数：锚点之后的「你说：」个数。
// 没有锚点（线程里还没有回复）→ 数全页的差值。锚点在发送后的页面上找不到 → null（数不了，不当成 0）。
function userTurnsSinceAnchor(textAfter, anchor, turnsBefore) {
  if (anchor === null) return countOccurrences(textAfter, USER_TURN_MARK) - turnsBefore;
  const i = textAfter.indexOf(anchor);
  return i === -1 ? null : countOccurrences(textAfter.slice(i + anchor.length), USER_TURN_MARK);
}

// ---------- 流程：发送（SKILL §3.5 配方＋C10/C11 门禁；契约 S1—S10） ----------

export async function sendVerified(tab, msg, deps) {
  const d = withDeps(deps);
  // S10 消息必须单行（协议要求）：复用 composer_verify 的判定规则，不重写；
  // 用空 DOM 描述调 verifyComposer，只为取它的 WANT_NOT_SINGLE_LINE 判定。
  const wantCheck = verifyComposer(msg, { segments: [] }, "");
  if (wantCheck.reason === "WANT_NOT_SINGLE_LINE") {
    throw failErr("WANT_NOT_SINGLE_LINE", "消息必须单行（协议要求），不做任何归一化");
  }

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

  // 阶段⑤：思考开关（C10，复用 thinkingOn/turnThinkingOn）——最终核对在按 Enter 之前（T5）。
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
    // S6 切换开关可能改动编辑器：回车前把正文再校验一次（T4）。
    vr = verifyComposer(msg, dom, dom.innerText);
    if (!vr.ok) {
      throw failErr("CONTENT_DRIFT_AFTER_TOGGLE", "切换思考开关后正文变了——不发送", vr);
    }
  }
  const thinkingWasClicked = !!(toggle && toggle.clicked > 0);
  const removedNewlines = vr.removedNewlines || 0;

  // 阶段⑥：Enter 恰好一次（S8）。失败路径走到不了这里。
  // press 本身抛错时无法确定按没按下——如实记 "unknown"，不记成 false。
  try {
    await box.press("Enter");
  } catch (err) {
    throw channelError("pressEnter", err, { pressed: "unknown" });
  }
  const pressed = true;

  // 阶段⑦：独立送达证据（C4）——composer 已清空，且锚点之后的「你说：」恰好 1 个（消息正文自带的个数另加）。
  // 锚点＝发送前最后一条已有回复的开头：只数锚点之后的，长线程里更早的轮次被页面卸载也不影响。
  // 在 evidenceMaxMs 预算内轮询，只读；Enter 仍是那一次。证据不成立 → SEND_UNCONFIRMED，绝不重按、绝不重发。
  const anchor = replyAnchor(st.text);
  const turnsBefore = countOccurrences(st.text, USER_TURN_MARK);
  const expectedTurns = 1 + countOccurrences(msg, USER_TURN_MARK);
  const evStart = d.monotonicNow();
  let polls = 0;
  let readErrors = 0;
  for (;;) {
    polls += 1;
    let domAfter;
    let stAfter;
    try {
      domAfter = await tab.evaluate(readComposerDom);
      stAfter = await tab.evaluate(pageFns.readThreadState);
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
    const userTurns = userTurnsSinceAnchor(stAfter.text, anchor, turnsBefore);
    const occurrences = countOccurrences(stAfter.text, msg); // 仅信息：排版会改写原文，0 不代表没发出去
    if (cleared && userTurns === expectedTurns) {
      return {
        sent: true,
        thinkingWasClicked,
        removedNewlines,
        evidence: { polls, readErrors, userTurns, occurrences, elapsedMs: Math.round(d.monotonicNow() - evStart) },
      };
    }
    if (evidenceExhausted(d, evStart, polls)) {
      throw failErr("SEND_UNCONFIRMED", "送达证据不成立——不重发，先只读核对现场", {
        cleared,
        userTurns, // null＝发送前的锚点在页面上找不到了，无法计数
        expectedTurns,
        occurrences,
        pressed,
        polls,
        readErrors,
        elapsedMs: Math.round(d.monotonicNow() - evStart),
      });
    }
    await d.sleep(d.evidenceStepMs);
  }
}

// 证据取够了吗：时间预算用尽，并且至少看了 evidenceMinPolls 轮。
// 2026-11-29 真页面实测：回车后那一瞬页面在忙，头一两次读取会明显变慢（平时 10ms 量级），
// 只看时间预算会在第一次读完后立刻判「未确认」——所以还要看够次数。
function evidenceExhausted(d, evStart, polls) {
  return d.monotonicNow() - evStart >= d.evidenceMaxMs && polls >= d.evidenceMinPolls;
}

// ---------- 流程：线程续接（SKILL §3.5 C7；契约 C1—C4） ----------

export async function continueThread(tab, deps) {
  const d = withDeps(deps);
  let urlBefore;
  try {
    urlBefore = await tab.url();
  } catch (err) {
    throw channelError("continueUrlBefore", err);
  }

  // C1 没有横幅就不动任何东西。
  let st;
  try {
    st = await tab.evaluate(pageFns.readThreadState);
  } catch (err) {
    throw channelError("continueReadState", err);
  }
  // C11 视口门禁：面板没渲染时所有元素宽度都是 0，「可见按钮」会数成 0 个——先量视口，否则会误报成目标不唯一。
  if (!st.viewport || st.viewport[0] === 0 || st.viewport[1] === 0) {
    throw failErr("VIEWPORT_0", "内置浏览器面板未渲染（视口 0×0）——现在不续接（C11）", { viewport: st.viewport || null });
  }
  if (!st.banner) {
    throw failErr("NO_BANNER", "页面没有「聊天上下文已用完」横幅——不需要也不应该续接", { url: st.url });
  }

  // C2 只认「不在 nav 内、文字恰为『新聊天』、可见」且恰好一个的目标；不是恰好一个就不点。
  let count;
  try {
    count = await tab.evaluate(pageFns.countBannerNewChat);
  } catch (err) {
    throw channelError("continueCount", err);
  }
  if (!count || count.count !== 1) {
    throw failErr("CONTINUE_TARGET_NOT_UNIQUE", "横幅「新聊天」目标不是恰好一个——不点", count || null);
  }

  // C4 点击必须走页面内 el.click()（locator.click 会超时）；点击函数内部会再次清点。
  let clickRes;
  try {
    clickRes = await tab.evaluate(pageFns.clickBannerNewChat);
  } catch (err) {
    throw channelError("continueClick", err);
  }
  if (!clickRes || clickRes.clicked !== 1) {
    throw failErr("CONTINUE_TARGET_NOT_UNIQUE", "点击时目标不再是恰好一个——一个都没点", clickRes || null);
  }

  // C3 等 URL 变化且页面出现「接续自」；超时/没出现 → CONTINUE_UNCONFIRMED，不猜。
  // 点击后页面在跳转，读取会瞬时失败（执行上下文被销毁）：单次读失败不断定「没续接上」，预算内接着读；
  // 预算耗尽仍确认不了才报 CONTINUE_UNCONFIRMED，并如实带上读失败次数与原因（unreadable／timeout）。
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

// ---------- 纯函数：从整页正文里切「mark 之后的回复区」 ----------

// mark 之后、页脚之前的区域里有几条「ChatGPT 说：」，以及最后一条的全文。
// waitForReply 用 count 判「是否出现了新回复」（W1/W2），extractReply 用 lastReply。
function scanAfterMark(text, mark) {
  if (typeof text !== "string" || typeof mark !== "string" || mark.length === 0) return null;
  const mi = text.indexOf(mark);
  if (mi === -1) return null;
  let after = text.slice(mi + mark.length);
  const fi = after.indexOf(FOOTER_MARK);
  if (fi !== -1) after = after.slice(0, fi);
  const count = countOccurrences(after, REPLY_MARK);
  const li = after.lastIndexOf(REPLY_MARK);
  if (li === -1) return { count: 0, lastReply: null };
  return { count, lastReply: after.slice(li + REPLY_MARK.length).trim() };
}

// 返回 mark 之后最后一条「ChatGPT 说：」的全文（页脚之前截断，去首尾空白）；没有 → null。
export function sliceReplyFromText(text, mark) {
  const s = scanAfterMark(text, mark);
  return s ? s.lastReply : null;
}

// ---------- 流程：提取回复 ----------

export async function extractReply(tab, mark) {
  let st;
  try {
    st = await tab.evaluate(pageFns.readThreadState);
  } catch (err) {
    throw channelError("extractReply", err);
  }
  return sliceReplyFromText(st.text, mark);
}

// ---------- 流程：等回复（契约 W1—W6） ----------

const MAX_MS_HARD_CAP = 100000; // 单次 node 内核调用约 115s 上限，预算硬上限留了余量

export async function waitForReply(tab, opts, deps) {
  const d = withDeps(deps);
  const mark = opts && opts.mark;
  const maxMs = opts && opts.maxMs;
  const stepMs = opts && opts.stepMs;
  if (typeof mark !== "string" || mark.length === 0) {
    throw failErr("INVALID_MARK", "mark（我方消息原文）必填，用于切基线");
  }
  if (typeof maxMs !== "number" || !(maxMs > 0) || maxMs > MAX_MS_HARD_CAP) {
    throw failErr("INVALID_MAX_MS", "maxMs 必须是 (0, " + MAX_MS_HARD_CAP + "] 内的毫秒数", {
      maxMs: maxMs === undefined ? null : maxMs,
    });
  }
  const step = typeof stepMs === "number" && stepMs > 0 ? stepMs : 5000;

  const start = d.monotonicNow();
  const checkTimesMs = [];

  // W1/W6 基线：mark 之后的内容快照（先于任何等待）。基线里已有的旧回复之后不得判为命中（W2）。
  checkTimesMs.push(d.monotonicNow());
  let st0;
  try {
    st0 = await tab.evaluate(pageFns.readThreadState);
  } catch (err) {
    return { done: false, code: "CHANNEL_ERROR", stage: "waitForReplyBaseline", checkTimesMs };
  }
  if (st0.banner) return { done: false, reason: "banner", checkTimesMs };
  const base = scanAfterMark(st0.text, mark);
  const baselineCount = base ? base.count : 0;
  let prevReply = base ? base.lastReply : null;
  // 超时时把「已经看到什么」如实带回：mark 之后有几条回复、最后一条是什么。调用方据此决定，
  // 不必再读一遍页面（例如回复在开始等之前就已经到了——基线把它算成旧的，只会等到超时）。
  let lastSeen = prevReply;
  let lastCount = baselineCount;

  const timedOut = () => ({ done: false, reason: "timeout", checkTimesMs, lastReplyAfterMark: lastSeen, replyCount: lastCount });

  for (;;) {
    if (d.monotonicNow() - start >= maxMs) {
      return timedOut();
    }
    checkTimesMs.push(d.monotonicNow());
    let st;
    try {
      st = await tab.evaluate(pageFns.readThreadState);
    } catch (err) {
      // W4 读失败 ≠ 没有回复：显式通道错误，不吞。
      return { done: false, code: "CHANNEL_ERROR", stage: "waitForReplyCheck", checkTimesMs };
    }
    if (st.banner) return { done: false, reason: "banner", checkTimesMs };
    const scan = scanAfterMark(st.text, mark);
    const cur = scan ? scan.lastReply : null;
    // 命中＝mark 之后出现了新的「ChatGPT 说：」（条数超过基线）＋生成已结束＋回复内容连续两次读数相同。
    if (scan && scan.count > baselineCount && cur !== null && !st.generating && cur === prevReply) {
      return { done: true, reply: cur, checkTimesMs };
    }
    prevReply = cur;
    if (scan) {
      lastSeen = cur;
      lastCount = scan.count;
    }
    if (d.monotonicNow() - start >= maxMs) {
      return timedOut();
    }
    await d.sleep(step);
  }
}

// ---------- 看门狗（契约 K1—K8；防休眠铁律见 SKILL §6） ----------

// createWatchdog({ stateFile, pollMs, maxGapMs, waitBudgetSeconds, marginSeconds, ttlSeconds,
//                  skewToleranceMs, releaseAttempts, releasePollMs, deps })
//   stateFile 必填；pollMs 默认 60000、maxGapMs 默认 300000（轮询间隔显式小于 300s 的纪律见 SKILL §9 T5）；
//   ttl（K6）＝waitBudgetSeconds＋marginSeconds（余量默认 600 秒）；显式 ttlSeconds 优先。
export function createWatchdog(options = {}) {
  const stateFile = options.stateFile;
  if (!stateFile || typeof stateFile !== "string") {
    throw failErr("INVALID_OPTIONS", "createWatchdog 需要 stateFile（跨内核的状态只能落文件）");
  }
  const d = withDeps(options.deps);
  const pollMs = typeof options.pollMs === "number" && options.pollMs > 0 ? options.pollMs : 60000;
  const maxGapMs =
    typeof options.maxGapMs === "number" && options.maxGapMs > 0 ? options.maxGapMs : 300000;
  const ttlSeconds =
    typeof options.ttlSeconds === "number" && options.ttlSeconds > 0
      ? options.ttlSeconds
      : (typeof options.waitBudgetSeconds === "number" && options.waitBudgetSeconds > 0
          ? options.waitBudgetSeconds
          : 0) +
        (typeof options.marginSeconds === "number" && options.marginSeconds > 0
          ? options.marginSeconds
          : 600);
  const skewToleranceMs =
    typeof options.skewToleranceMs === "number" && options.skewToleranceMs > 0
      ? options.skewToleranceMs
      : 10000; // uptime 是秒级读数，容差必须盖过取整误差＋轮询抖动
  const releaseAttempts =
    typeof options.releaseAttempts === "number" && options.releaseAttempts > 0
      ? options.releaseAttempts
      : 20;
  const releasePollMs =
    typeof options.releasePollMs === "number" && options.releasePollMs > 0 ? options.releasePollMs : 250;

  async function readState() {
    try {
      return JSON.parse(await fs.readFile(stateFile, "utf8"));
    } catch {
      return null;
    }
  }

  // 原子写：临时文件＋rename（K1）。
  async function writeState(state) {
    const tmp = stateFile + ".tmp." + process.pid + "." + Math.random().toString(36).slice(2, 8);
    await fs.writeFile(tmp, JSON.stringify(state, null, 2));
    await fs.rename(tmp, stateFile);
  }

  async function uptimeMsOrNull() {
    try {
      const s = d.uptimeSeconds();
      return typeof s === "number" && s >= 0 ? s * 1000 : null;
    } catch {
      return null; // 取不到 uptime＝无法交叉核对＝按 clockSkew 处理
    }
  }

  // K5：上一次内核异常退出留下的 caffeinate pid——先精确收尾。仅当「还活着＋命令行确为
  // caffeinate -dims -t …」才 kill；否则一律忽略并覆盖。绝不按名字批量杀（不用 pkill/pgrep）。
  async function reapStale(prev) {
    const pid = prev && prev.caffeinatePid;
    if (typeof pid !== "number" || !(pid > 0)) return null;
    let alive = false;
    try {
      alive = d.isAlive(pid) === true;
    } catch {
      alive = false;
    }
    if (!alive) return null;
    let cmd = null;
    try {
      cmd = await d.cmdlineOf(pid);
    } catch {
      cmd = null;
    }
    if (typeof cmd !== "string" || cmd.indexOf("caffeinate -dims -t") === -1) return null;
    try {
      d.kill(pid, "SIGTERM");
      return pid;
    } catch (err) {
      throw failErr("STALE_KILL_FAILED", "残留 caffeinate 收尾失败——不覆盖现场，先人工核对", {
        pid,
        cause: String(err),
      });
    }
  }

  // K1/K5/K6：arm＝收尾残留 → 启动本轮自己的 caffeinate → 原子写状态。
  async function arm() {
    const prev = await readState();
    await reapStale(prev);

    let pid = null;
    let spawnError = null;
    try {
      const child = d.spawn(CAFFEINATE_BIN, ["-dims", "-t", String(ttlSeconds)], {
        detached: true,
        stdio: "ignore",
      });
      if (child && typeof child.pid === "number" && child.pid > 0) {
        pid = child.pid;
        if (typeof child.unref === "function") child.unref();
      }
    } catch (err) {
      spawnError = err;
    }

    const nowWall = d.wallNow();
    const upMs = await uptimeMsOrNull();
    const state = {
      armedAt: nowWall,
      dueAt: nowWall + maxGapMs,
      pollMs,
      maxGapMs,
      caffeinatePid: pid,
      ttlSeconds,
      violations: 0,
      lastCheckWallMs: nowWall,
      lastCheckUptimeMs: upMs,
    };
    await writeState(state);
    if (pid === null) {
      throw failErr("CAFFEINATE_START_FAILED", "caffeinate 启动失败——不得假称已防休眠", {
        spawnError: spawnError ? String(spawnError) : "spawn 未返回有效 pid",
      });
    }
    return { pid, ttlSeconds, armedAt: nowWall, dueAt: state.dueAt, stateFile };
  }

  // K2/K3：checkIn＝读状态 → 算距上次检查点（arm 或上次 checkIn）的墙钟间隔 → uptime 交叉核对 → 写回。
  // 间隔锚点＝lastCheckWallMs（arm 与每次 checkIn 都更新）；dueAt 仍按 K2 重置为 now + maxGapMs。
  async function checkIn() {
    const prev = await readState();
    if (
      !prev ||
      typeof prev.lastCheckWallMs !== "number" ||
      typeof prev.maxGapMs !== "number" ||
      typeof prev.dueAt !== "number"
    ) {
      throw failErr("STATE_FILE_MISSING", "stateFile 读不到或形状不对——未能核实任何间隔", { stateFile });
    }
    const nowWall = d.wallNow();
    const upMs = await uptimeMsOrNull();
    const gapMs = nowWall - prev.lastCheckWallMs;
    let clockSkew = false;
    let uptimeGapMs = null;
    if (upMs !== null && typeof prev.lastCheckUptimeMs === "number") {
      uptimeGapMs = upMs - prev.lastCheckUptimeMs;
      clockSkew = Math.abs(gapMs - uptimeGapMs) > skewToleranceMs;
    } else {
      clockSkew = true; // 交叉核对做不了＝未能证实按时
    }
    const late = gapMs > prev.maxGapMs || clockSkew; // clockSkew 也不能当成按时
    const violations = (prev.violations || 0) + (late ? 1 : 0);
    const next = {
      ...prev,
      dueAt: nowWall + prev.maxGapMs,
      violations,
      lastCheckWallMs: nowWall,
      lastCheckUptimeMs: upMs === null ? prev.lastCheckUptimeMs : upMs,
    };
    await writeState(next);
    const result = { late, gapMs, clockSkew, violations, dueAt: next.dueAt };
    if (late) result.overByMs = Math.max(0, gapMs - prev.maxGapMs);
    if (uptimeGapMs !== null) result.uptimeGapMs = uptimeGapMs;
    return result;
  }

  // K4：release＝只停自己记录的那个 pid（绝不按名字批量杀）→ 轮询确认退出 →
  // 清掉 stateFile 里的 pid 与 dueAt。确认不了退出就如实返回 stopped:false，不假装成功。
  async function release() {
    const prev = await readState();
    const pid =
      prev && typeof prev.caffeinatePid === "number" && prev.caffeinatePid > 0
        ? prev.caffeinatePid
        : null;
    let result;
    if (pid === null) {
      result = { stopped: true, pid: null }; // 没有自己认领的进程，无东西可停
    } else {
      try {
        d.kill(pid, "SIGTERM");
      } catch {
        // ESRCH 等以 isAlive 轮询复核为准，不在此处下结论
      }
      let stopped = false;
      for (let i = 0; i < releaseAttempts; i += 1) {
        let alive = true;
        try {
          alive = d.isAlive(pid) === true;
        } catch {
          alive = false;
        }
        if (!alive) {
          stopped = true;
          break;
        }
        await d.sleep(releasePollMs);
      }
      result = stopped ? { stopped: true, pid } : { stopped: false, pid };
    }
    if (prev) {
      await writeState({ ...prev, caffeinatePid: null, dueAt: null });
    }
    return result;
  }

  return { stateFile, pollMs, maxGapMs, ttlSeconds, arm, checkIn, release };
}

// K7：withWatchdog(watchdog, fn)＝arm → 跑 fn → 无论正常返回还是抛错都 release；
// release 自己抛的错不能盖掉 fn 的错（挂在 suppressed 上随 fn 的错一起抛）。
export async function withWatchdog(watchdog, fn) {
  await watchdog.arm();
  let fnError = null;
  let fnResult;
  try {
    fnResult = await fn(watchdog);
  } catch (err) {
    fnError = err;
  }
  let releaseError = null;
  try {
    await watchdog.release();
  } catch (err) {
    releaseError = err;
  }
  if (fnError) {
    if (releaseError) {
      if (!Array.isArray(fnError.suppressed)) fnError.suppressed = [];
      fnError.suppressed.push(releaseError);
    }
    throw fnError;
  }
  if (releaseError) throw releaseError;
  return fnResult;
}
