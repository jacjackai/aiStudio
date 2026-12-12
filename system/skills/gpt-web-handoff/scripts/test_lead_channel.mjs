// lead_channel 的契约测试：假 tab（vm 里真执行 pageFns／composer_verify 的页面函数）、
// 假时钟、假进程、假信号总线；不碰真页面、不等真实时间（sleep 注入为时钟推进）、不起真 caffeinate。
// 假页面只证明流程契约，不等于真页面验收（真页面实测由主会话做并记录在 SKILL.md §3.5）。
// 运行：node --test system/skills/gpt-web-handoff/scripts/test_lead_channel.mjs
import test from "node:test";
import assert from "node:assert/strict";
import vm from "node:vm";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";
import {
  pageFns,
  sendVerified,
  continueThread,
  waitForReply,
  extractReply,
  createWatchdog,
  withWatchdog,
  installSignalCleanup,
  acquireSendLock,
  releaseSendLock,
  takeOverStaleDirLock,
} from "./lead_channel.mjs";
import composerVerify from "../../chatgpt-web-composer-inject/scripts/composer_verify.js";
const { readComposerDom, turnThinkingOn } = composerVerify;

// ---------- 假 DOM（形状照 test_composer_verify.js 的写法；轮次/横幅结构照 2026-11-29 真页面核对） ----------

const tnode = (nodeValue) => ({ nodeType: 3, nodeValue });

function el(tag, attrs, childNodes, extra = {}) {
  const node = Object.assign(
    { nodeType: 1, tagName: tag.toUpperCase(), attrs: Object.assign({}, attrs), childNodes: childNodes || [], parentElement: null },
    extra
  );
  node.hasAttribute = (n) => n in node.attrs;
  node.getAttribute = (n) => (n in node.attrs ? node.attrs[n] : null);
  if (!node.querySelectorAll) node.querySelectorAll = () => [];
  Object.defineProperty(node, "children", { configurable: true, get: () => node.childNodes.filter((c) => c.nodeType === 1) });
  Object.defineProperty(node, "textContent", {
    configurable: true,
    get: () =>
      node.childNodes
        .map((c) => (c.nodeType === 3 ? c.nodeValue : c.nodeType === 1 ? c.textContent : ""))
        .join(""),
  });
  Object.defineProperty(node, "innerText", {
    configurable: true,
    get: () =>
      node.childNodes
        .map((c) => (c.nodeType === 3 ? c.nodeValue : c.nodeType === 1 ? c.innerText : ""))
        .join("\n"),
  });
  node.contains = (o) => {
    for (let c = o; c; c = c.parentElement) if (c === node) return true;
    return false;
  };
  return node;
}

const paraOf = (...children) => el("p", {}, children);
const emptyPara = () => el("p", {}, [el("br", {}, [])]);
const autolinkOf = (href) =>
  el("span", { "data-rich-text-generated-autolink": "", "text-link-href": href }, [
    el("span", { "data-inline-url-icon": "", contenteditable: "false" }, [tnode("")]),
    tnode(href),
  ]);

// 一条轮次：标签元素（真页面在 <h4 class="sr-only"> 与 <span> 之间变——模块按叶子＋恰文判定，不看标签名）
// ＋正文 div，包在同一个容器里。opts.strayHeading＝在正文里塞一个文字恰为另一标签的元素。
// opts.tag＝标签元素用哪个标签名（默认 "h4"）。
function turnBlock(page, role, bodyText, opts = {}) {
  const label = role === "U" ? "你说：" : "ChatGPT 说：";
  const labelEl = el(opts.tag || "h4", {}, [tnode(label)]);
  const body = el("div", {}, [tnode(bodyText)]);
  const inner = el("div", {}, [labelEl, body]);
  labelEl.parentElement = inner;
  body.parentElement = inner;
  page._scanEls.push(labelEl);
  page.headings.push(labelEl);
  if (opts.strayHeading) {
    const stray = el(opts.strayTag || "h4", {}, [tnode(role === "U" ? "ChatGPT 说：" : "你说：")]);
    body.childNodes.push(stray);
    stray.parentElement = body;
    page._scanEls.push(stray);
    page.headings.push(stray);
  }
  return inner;
}

// 假 composer（可见 ProseMirror）＋它所属表单里的思考开关。opts：
//   paras / innerText / innerTextFn / visible / think: { pressed, disabled, hidden, onToggle(btn) }
function makeComposer(page, opts = {}) {
  const comp = el(
    "div",
    { contenteditable: "true", "aria-label": "询问 ChatGPT" },
    opts.paras || [],
    {
      offsetParent: opts.visible === false ? null : {},
      getBoundingClientRect: () => ({ width: opts.visible === false ? 0 : 700, height: 28 }),
    }
  );
  const thinkBtn = el("button", { "aria-pressed": opts.think ? opts.think.pressed : "true" }, [tnode("思考")], {
    innerText: "思考",
    disabled: !!(opts.think && opts.think.disabled),
    offsetParent: opts.think && opts.think.hidden ? null : {},
    getBoundingClientRect: () => ({ width: opts.think && opts.think.hidden ? 0 : 64, height: 24 }),
  });
  page.thinkBtn = thinkBtn; // 单 composer 的用例里供断言用
  thinkBtn.click = () => {
    page.pageClicks.push(thinkBtn);
    if (opts.think && opts.think.onToggle) opts.think.onToggle(thinkBtn);
    else thinkBtn.attrs["aria-pressed"] = "true";
  };
  const form = el("form", {}, [], { querySelectorAll: (sel) => (sel === "button" ? [thinkBtn] : []) });
  comp.closest = (sel) => (sel === "form" ? form : null);
  Object.defineProperty(comp, "innerText", {
    get: () =>
      page.composerCleared
        ? ""
        : opts.innerTextFn
          ? opts.innerTextFn()
          : opts.innerText === undefined
            ? comp.textContent
            : opts.innerText,
  });
  return comp;
}

// 横幅里的「新聊天」按钮。
function newChatBtn(page, opts = {}) {
  const b = el("button", {}, [tnode("新聊天")], {
    innerText: "新聊天",
    offsetParent: opts.hidden ? null : {},
    getBoundingClientRect: () => ({ width: opts.hidden ? 0 : 100, height: 30 }),
    closest: (sel) => (sel === "nav" && opts.inNav ? { tagName: "NAV" } : null),
  });
  b.click = () => {
    page.pageClicks.push(b);
    if (opts.onDo) opts.onDo();
  };
  return b;
}

// 横幅结构（真页面：标题 h3 文字恰为「聊天上下文已用完」，往上第 2 层的容器里是「新聊天」「升级至 Go」）。
// opts：buttons（自定义容器按钮）/ noButtonsInContainer（标题直接挂在 MAIN 下，容器定位不到）
function bannerStructure(page, opts = {}) {
  const head = el("h3", {}, [tnode("聊天上下文已用完")]);
  const textWrap = el("div", {}, [head]);
  const btnWrap = el("div", {}, [textWrap]);
  head.parentElement = textWrap;
  textWrap.parentElement = btnWrap;
  const buttons = opts.buttons || [];
  btnWrap.querySelectorAll = (sel) => (sel === "button" ? buttons : []);
  page.headings.push(head);
  if (opts.noButtonsInContainer) {
    // 标题直接挂在 MAIN 下：从标题往上爬，先撞到 MAIN 就停——容器定位不到
    const main = el("main", {}, [head]);
    head.parentElement = main;
    return { head, main };
  }
  return { head, btnWrap, buttons };
}

// 假页面状态（body 正文与轮次结构分开存；page.text 只供 readThreadState 用）。
function makePage(opts = {}) {
  const page = {
    text: opts.text || "",
    url: opts.url || "https://chatgpt.example.test/c/thread-a",
    viewport: opts.viewport || [1280, 800],
    buttons: opts.buttons || [],
    composers: opts.composers || [],
    headings: [],
    _scanEls: [],
    thread: [],
    evaluateError: opts.evaluateError || null, // 值或 (reads)=>err
    fillError: null,
    pressError: null,
    composerCleared: false,
    evaluateCalls: [],
    getByRoleCalls: 0,
    locatorFill: [],
    locatorPress: [],
    pageClicks: [],
    reads: 0,
    afterEvaluate: null,
  };
  // 默认线程：一条旧回复（发送前 lastUserText 为 null、最后一个回复之后 0 个用户轮次）
  if (opts.thread !== null) {
    for (const t of opts.thread || [{ role: "A", body: "旧回复" }]) {
      page.thread.push(turnBlock(page, t.role, t.body, t.opts));
    }
  }
  page.document = {
    get body() {
      return { get innerText() { return page.text; } };
    },
    querySelectorAll: (sel) => {
      if (sel === "button") return page.buttons;
      if (sel === "body *") return page._scanEls; // 轮次扫描用
      if (sel === "h1,h2,h3,h4,h5,h6") return page.headings;
      if (sel === '[contenteditable="true"][aria-label="询问 ChatGPT"]') return page.composers;
      return [];
    },
  };
  return page;
}

// 发送成功的副作用：composer 清空、新增一个用户轮次（消息按 Markdown 渲染后的样子可任意，与原文无关）。
function wireSend(page, comp, msg, opts = {}) {
  page.onPress = () => {
    page.composerCleared = true;
    comp.childNodes = [];
    page.thread.push(turnBlock(page, "U", opts.rendered || msg));
    if (opts.appendReply !== false) page.text += "\n正在思考";
  };
}

// ---------- 假 tab：把页面函数序列化到 vm 新上下文里真执行（自包含性顺带被每次调用检验） ----------

function serializeForPage(fn) {
  const src = fn.toString();
  return /^(async\b|function\b|\()/.test(src) ? "(" + src + ")" : "(function " + src + ")";
}

function makeTab(page) {
  return {
    evaluate: async (pageFn, arg) => {
      page.evaluateCalls.push(pageFn.name || "(anonymous)");
      page.reads += 1;
      const err = typeof page.evaluateError === "function" ? page.evaluateError(page.reads) : page.evaluateError;
      if (err) throw err;
      const sandbox = {
        document: page.document,
        location: { href: page.url },
        innerWidth: page.viewport[0],
        innerHeight: page.viewport[1],
      };
      const src = serializeForPage(pageFn) + "(" + (arg === undefined ? "" : JSON.stringify(arg)) + ")";
      const result = vm.runInNewContext(src, sandbox, { timeout: 2000 });
      if (page.afterEvaluate) page.afterEvaluate();
      // 宿主的 tab.evaluate 把结果序列化后再交回 node 侧；这里照做（否则 vm 上下文造出的对象原型不同，深比较会失败）
      return result === undefined ? undefined : JSON.parse(JSON.stringify(result));
    },
    url: async () => page.url,
    playwright: {
      // 故意不给 click 方法：C4 断言 continueThread 全程只走 tab.evaluate 里的 el.click()
      getByRole: (role, o) => {
        page.getByRoleCalls += 1;
        return {
          fill: async (v) => {
            page.locatorFill.push(v);
            if (page.fillError) throw page.fillError;
          },
          press: async (k) => {
            page.locatorPress.push(k);
            if (page.pressError) throw page.pressError;
            if (page.onPress) page.onPress();
          },
        };
      },
    },
  };
}

// vm 新上下文里造出来的对象与 Node 侧原型不同，深比较前先过一遍 JSON。
const plain = (x) => JSON.parse(JSON.stringify(x));

function countIn(haystack, needle) {
  let n = 0;
  for (let i = 0; ; ) {
    const j = haystack.indexOf(needle, i);
    if (j === -1) return n;
    n += 1;
    i = j + needle.length;
  }
}
const FOOTER = "ChatGPT 可能会出错，请注意甄别。"; // 假页面的页脚

// ---------- 假时钟、假进程、假信号总线（看门狗用） ----------

function makeClock() {
  return { t: 0, wall: 0, advance(ms) { this.t += ms; this.wall += ms; } };
}

function makeProc() {
  return {
    spawns: [], kills: [], unrefed: [],
    alive: new Set(), cmdlines: {}, states: {},
    spawnError: null, spawnPid: undefined, nextPid: 1000,
    spawnEventDelay: 0, spawnErrorEvent: null, // 有值时假 child 带 once('spawn'/'error') 接口
    killLeavesAlive: false, killError: null,
    signals: {}, // sig → [handler]
  };
}

// 默认把 awake 时钟与墙钟绑在一起（每毫秒墙钟对应 1ms awake），K3 的偏斜用例再单独拆开。
function makeProcDeps(proc, clock, extra = {}) {
  const child = () => {
    const pid = proc.spawnPid === undefined ? proc.nextPid++ : proc.spawnPid;
    if (typeof pid === "number") proc.alive.add(pid);
    const killOf = () => proc.kills.push([pid, "SIGTERM(child)"]);
    if (proc.spawnErrorEvent || proc.spawnEventDelay) {
      const c = {
        pid,
        unref: () => proc.unrefed.push(pid),
        kill: killOf,
        handlers: {},
        once(sig, h) { (this.handlers[sig] = this.handlers[sig] || []).push(h); },
      };
      if (proc.spawnErrorEvent) queueMicrotask(() => c.handlers.error[0](proc.spawnErrorEvent));
      else if (proc.spawnEventDelay) setTimeout(() => { proc.alive.add(pid); c.handlers.spawn[0](); }, proc.spawnEventDelay);
      return c;
    }
    return { pid, unref: () => proc.unrefed.push(pid), kill: killOf };
  };
  return Object.assign(
    {
      sleep: async (ms) => { clock.advance(ms); },
      monotonicNow: () => clock.t,
      wallNow: () => clock.wall,
      readClock: async () => ({ monoMs: clock.t, awakeMs: clock.t }),
      spawn: (cmd, args, opts) => {
        proc.spawns.push({ cmd, args, opts });
        if (proc.spawnError) throw proc.spawnError;
        return child();
      },
      kill: (pid, sig) => {
        proc.kills.push([pid, sig]);
        if (proc.killError) throw proc.killError;
        if (!proc.killLeavesAlive) proc.alive.delete(pid);
      },
      probe: async (pid) => {
        if (proc.probeMode) return proc.probeMode;
        return proc.alive.has(pid) ? "alive" : "gone";
      },
      identityOf: async (pid) => (pid in proc.cmdlines ? proc.cmdlines[pid] : null),
      onSignal: (sig, h) => { (proc.signals[sig] = proc.signals[sig] || []).push(h); },
      offSignal: (sig, h) => { proc.signals[sig] = (proc.signals[sig] || []).filter((x) => x !== h); },
      listenersOf: (sig) => proc.signals[sig] || [],
      rawListenersOf: (sig) => proc.signals[sig] || [],
      removeAllListeners: (sig) => { proc.signals[sig] = []; },
      callListener: (h, sig) => h(sig),
      reraise: (sig) => { proc.reraised = (proc.reraised || []).concat(sig); },
      releaseAttempts: 3,
      releasePollMs: 1,
    },
    extra
  );
}

function tmpDir() {
  return fs.mkdtempSync(path.join(os.tmpdir(), "lead-channel-test-"));
}

// ---------- 受管真子进程（#86）----------
// node --test 把每个测试文件跑成独立进程：文件里只要还挂着一个活着的子进程，事件循环就排不空，
// 文件进程便不能退出。原先信号路径用裸 `await once(child,"exit")` 等子进程自己收尾——子进程卡在
// 信号路径时，测试级的 60s 超时只够把这一条标成失败，文件进程仍赖在活句柄上不走，CI 看到的就是
// 「整 job 超时」，与人工取消分不开，并且留下 caffeinate 替身孤儿。三件套把这条链钉死：
//   spawnTracked —— spawn 的同一句里挂 exit 监听（exit 可能比 await 先到，后挂的 once 永远等不到）；
//   exitWithin   —— 等退出有上限，到点返回 null，不无限吊着；
//   reapAll      —— 没退的一律 SIGTERM→SIGKILL 升级杀掉，替身进程同样收，最后逐个核进程表。
const EXIT_WAIT_MS = 15000; // 等子进程自己退完的上限（产品侧 release 自带 20×250ms≈5s 预算，留 3 倍余量）
const REAP_WAIT_MS = 3000; // 兜底杀之后确认收尸的上限
// #91 探针：人为压住父进程事件循环，模拟候选 3（exit 已到但回调排不上——测试侧调度）。
const PARENT_BLOCK_MS = Number(process.env.K8_PARENT_BLOCK_MS || 0);
function blockParent() {
  if (!(PARENT_BLOCK_MS > 0)) return;
  const end = Date.now() + PARENT_BLOCK_MS;
  while (Date.now() < end) {
    // busy wait：不释放事件循环
  }
}

function spawnTracked(argv) {
  const child = spawn(process.execPath, argv, { stdio: "ignore" });
  const rec = { child, pid: child.pid, exit: null, error: null, subs: [] };
  child.once("exit", (code, signal) => {
    rec.exit = { code, signal };
    rec.exitEventAt = Date.now(); // #91：父进程真正处理 exit 事件的时刻（事件循环可用性）
  });
  child.once("error", (err) => {
    rec.error = err;
  });
  return rec;
}

async function exitWithin(rec, ms = EXIT_WAIT_MS) {
  const deadline = Date.now() + ms;
  while (!rec.exit && !rec.error && Date.now() < deadline) {
    await new Promise((r) => setTimeout(r, 20));
  }
  return rec.exit || null;
}

// 从状态文件里等替身 PID 出现，并登记进 rec.subs：登记了才保证「不管测试怎么离场，它都会被收」。
async function waitArmedPid(rec, stateFile, ms = 8000) {
  const deadline = Date.now() + ms;
  while (Date.now() < deadline) {
    try {
      const pid = JSON.parse(fs.readFileSync(stateFile, "utf8")).caffeinatePid;
      if (Number.isInteger(pid) && pid > 0) {
        rec.subs.push(pid);
        return pid;
      }
    } catch {
      /* 还没 arm */
    }
    await new Promise((r) => setTimeout(r, 25));
  }
  return null;
}

// 等子进程自己报「拦截器已装上」：readyFile 由被测体在 withWatchdog 的 fn 里写，而 fn 跑在
// arm＋installSignalCleanup 之后——只等状态文件里的 caffeinatePid 就发信号，可能落在 arm 写盘
// 与装拦截器之间那个窗里，命中的是默认信号行为而不是被测的信号收尾路径。
async function waitReady(readyFile, ms = 8000) {
  const deadline = Date.now() + ms;
  while (Date.now() < deadline && !fs.existsSync(readyFile)) {
    await new Promise((r) => setTimeout(r, 25));
  }
  return fs.existsSync(readyFile);
}

// 有界等待到点时，进程表那一查把「谁卡住」分开放进日志：
// 子进程还活着＝没交回控制权；子进程已没但没收到 exit 事件＝父进程事件循环被负载压垮（测试侧调度）。
// 再看状态文件里的 release：产品侧在「确认不了 caffeinate 退出」时刻意保留现场不交回（fail-closed），
// 于是 stopped:false／没写 release 这两种形态分别指向「收尾没确认」与「信号根本没进拦截器」。
// #91 探针：读取子进程时间线，把「发信号 → handler 入口 → release 起止 → 交回 → 父进程观测」分段打出来。
function readTimeline(stateFile) {
  try {
    return fs.readFileSync(stateFile + ".timeline.jsonl", "utf8").trim().split("\n").filter(Boolean)
      .map((l) => { try { return JSON.parse(l); } catch { return null; } }).filter(Boolean);
  } catch {
    return [];
  }
}
function timelineSummary(label, tSend, tObserved, stateFile, extra = {}) {
  const tl = readTimeline(stateFile);
  const first = (ev) => tl.find((e) => e.ev === ev) || null;
  const he = first("handler-entry");
  const rs = first("release-start");
  const re = first("release-end");
  const ho = first("handoff");
  const ei = first("exit-intent");
  const rd = first("release-detail");
  return {
    label,
    run_id: process.env.K8_RUN_ID || null,
    round: process.env.K8_ROUND || null,
    load_group: process.env.K8_LOAD_GROUP || null,
    case_id: (process.env.K8_CASE_ID || "") + label,
    sendAt: tSend ?? null,
    handlerAt: he ? he.at : null,
    releaseStartAt: rs ? rs.at : null,
    releaseEndAt: re ? re.at : null,
    handoffAt: ho ? ho.at : null,
    exitIntentAt: ei ? ei.at : null,
    observedAt: tObserved ?? null,
    dispatchMs: he && tSend ? he.at - tSend : null,
    handlerToReleaseStartMs: rs && he ? rs.at - he.at : null,
    releaseMs: re && rs ? re.at - rs.at : null,
    releaseToHandoffMs: ho && re ? ho.at - re.at : null,
    handoffToObservedMs: tObserved && ho ? tObserved - ho.at : null,
    release: re ? re.release : null,
    releaseDetail: rd ? { ...rd, at: undefined } : null,
    handoffHow: ho ? ho.how : null,
    ...extra,
  };
}

async function explainMiss(rec, probe, stateFile) {
  const spawnErr = rec.error ? `，spawn 错误 ${rec.error.code || rec.error.message}` : "";
  let releaseNote = "";
  if (stateFile) {
    try {
      const st = JSON.parse(fs.readFileSync(stateFile, "utf8"));
      releaseNote = `；状态文件 release=${JSON.stringify(st.release ?? null)} caffeinatePid=${st.caffeinatePid}`;
    } catch (e) {
      releaseNote = `；状态文件读不出（${e.code || e.message}）`;
    }
    releaseNote += `；时间线=${JSON.stringify(timelineSummary("miss", null, null, stateFile))}`;
  }
  if (!probe) return `子进程 ${rec.pid} 未上报退出${spawnErr}${releaseNote}`;
  const st = await probe(rec.pid);
  return st === "alive"
    ? `子进程 ${rec.pid} 仍在进程表里（信号收尾没交回控制权）${spawnErr}${releaseNote}`
    : `子进程 ${rec.pid} 已不在进程表里但没收到 exit 事件（父进程事件循环被负载压垮＝测试侧调度）${spawnErr}${releaseNote}`;
}

// 返回仍然活着的 pid（空数组＝没留活口）。probe 缺省时只认子进程本身，不查替身。
// 并发收：锁竞争一轮 5 个进程，串行收会把「每只 ≤6s」乘成 30s，最坏情况直接把外层预算吃光。
async function reapOne(rec, probe) {
  const alive = [];
  if (!rec.exit && !rec.error) {
    try {
      rec.child.kill("SIGTERM");
    } catch {
      /* 已经没了 */
    }
    if (!(await exitWithin(rec, REAP_WAIT_MS))) {
      try {
        rec.child.kill("SIGKILL");
      } catch {
        /* 已经没了 */
      }
      if (!(await exitWithin(rec, REAP_WAIT_MS))) alive.push(rec.pid);
    }
  }
  for (const pid of rec.subs) {
    if (!probe || (await probe(pid)) === "gone") continue;
    try {
      process.kill(pid, "SIGKILL");
    } catch {
      /* 已经没了 */
    }
    if ((await probe(pid)) !== "gone") alive.push(pid);
  }
  return alive;
}

async function reapAll(recs, probe) {
  const per = await Promise.all(recs.map((rec) => reapOne(rec, probe)));
  return per.flat();
}

// 每个用真子进程的用例都套在这个壳里跑：body 无论正常返回、断言失败还是等待超时，离开前都必须
// 把子进程收干。有孤儿时拼进 body 原本的失败原因，而不是另抛一个错盖掉真实断言差。
// spawnFn 参数是给 K9 用的注入口——「收不住」这条分支在真进程上无法确定复现（SIGKILL 总能成），
// 只能塞一个杀不掉的假 rec 进来验收；默认路径仍是真子进程。
async function withTrackedChildren(argvs, label, body, probe, spawnFn = spawnTracked) {
  const recs = argvs.map((argv) => spawnFn(argv));
  let failure = null;
  let value;
  try {
    value = await body(recs);
  } catch (e) {
    failure = e;
  }
  const orphans = await reapAll(recs, probe);
  if (orphans.length) {
    const why = `${label}：用例结束后进程表里仍有活口（pid ${orphans.join("、")}）——#86 的孤儿泄漏`;
    if (failure) failure.message += `\n${why}`;
    else failure = new Error(why);
  }
  if (failure) throw failure;
  return value;
}

function seedState(stateFile, patch) {
  fs.writeFileSync(
    stateFile,
    JSON.stringify(
      Object.assign(
        {
          armedAt: 0, dueAt: 240000, pollMs: 60000, maxGapMs: 240000,
          caffeinatePid: 999, caffeinateIdentity: "Thu Nov 27 00:00:00 2026 /usr/bin/caffeinate -dims -t 600",
          ttlSeconds: 600, violations: 0,
          lastCheckWallMs: 0, lastCheckMonoMs: 0, lastCheckAwakeMs: 0,
        },
        patch
      )
    )
  );
}

const rejectsCode = (promise, code, extra) =>
  assert.rejects(promise, (err) => {
    assert.equal(err.code, code, "错误码应为 " + code + "，实得 " + err.code + "：" + err.message);
    if (extra) extra(err);
    return true;
  });

const MSG = "LEAD 预审第②项：模块已按清单落地，请复核。";

// ---------- 页面适配器 ----------

test("pageFns 全部自包含：不引用模块作用域符号，可在只给最小 document 的空上下文里独立执行", (t) => {
  for (const [name, fn] of Object.entries(pageFns)) {
    assert.equal(typeof fn, "function", name + " 应是具名函数");
    assert.match(fn.toString(), new RegExp("^function " + name + "\\("), name + " 必须写成具名函数表达式（宿主要靠 toString 序列化）");
  }
  // 逐个在最小假 document 的 vm 上下文里真执行（引用了模块作用域符号就跑不了）
  for (const [name, fn] of Object.entries(pageFns)) {
    const page = makePage({ thread: [{ role: "U", body: "消息" }, { role: "A", body: "回复" }] });
    const sandbox = {
      document: page.document,
      location: { href: page.url },
      innerWidth: page.viewport[0],
      innerHeight: page.viewport[1],
    };
    const src = serializeForPage(fn) + "(" + (name === "readThreadState" ? "200" : "") + ")";
    const result = vm.runInNewContext(src, sandbox, { timeout: 2000 });
    assert.notEqual(result, undefined, name + " 应有返回值");
  }
});

test("readTurns 经假 tab 读取：轮次序列、最后一个回复之后的用户轮次、正文、容器异常如实报", async () => {
  const page = makePage({ thread: [{ role: "U", body: "第一条消息" }, { role: "A", body: "第一条回复" }, { role: "U", body: "第二条消息" }] });
  const r = await makeTab(page).evaluate(pageFns.readTurns);
  assert.deepEqual(plain(r), {
    labels: 3,
    turns: "UAU",
    userTurns: 2,
    userTurnsAfterLastReply: 1, // 最后一个 A（第一条回复）之后有第二条消息
    repliesAfterLastUser: 0,
    lastUserText: "第二条消息",
    lastReply: null, // 最后一条回复在最后一个用户轮次之前——它不是「要等的那条」
    containersOk: true,
  });
  // 回复之后又有回复：lastReply 给出
  const page2 = makePage({ thread: [{ role: "U", body: "消息" }, { role: "A", body: "回复1" }, { role: "A", body: "回复2" }] });
  const r2 = await makeTab(page2).evaluate(pageFns.readTurns);
  assert.equal(r2.repliesAfterLastUser, 2);
  assert.equal(r2.lastReply, "回复2");
  // 页面上一个轮次都没有
  const page3 = makePage({ thread: null });
  const r3 = await makeTab(page3).evaluate(pageFns.readTurns);
  assert.equal(r3.labels, 0);
  // 消息里出现「#### 你说：」这种 Markdown 标题：它混进别的轮次容器 → containersOk=false，不让它冒充一轮
  const page4 = makePage({ thread: [{ role: "A", body: "回复正文", opts: { strayHeading: true } }] });
  const r4 = await makeTab(page4).evaluate(pageFns.readTurns);
  assert.equal(r4.containersOk, false);
});

test("readTurns 不依赖标签名：同一页面 h4 与 span 混排（真页面 2026-11-29 实测标签元素会换标签名）也认得出", async () => {
  const page = makePage({ thread: [
    { role: "U", body: "第一条消息", opts: { tag: "h4" } },
    { role: "A", body: "第一条回复", opts: { tag: "span" } },
    { role: "U", body: "第二条消息", opts: { tag: "span" } },
  ] });
  const r = await makeTab(page).evaluate(pageFns.readTurns);
  assert.deepEqual(plain(r), {
    labels: 3,
    turns: "UAU",
    userTurns: 2,
    userTurnsAfterLastReply: 1,
    repliesAfterLastUser: 0,
    lastUserText: "第二条消息",
    lastReply: null,
    containersOk: true,
  });
  // 全 span 的页面（当前真页面形态）也认得出
  const page2 = makePage({ thread: [
    { role: "U", body: "消息", opts: { tag: "span" } },
    { role: "A", body: "回复", opts: { tag: "span" } },
  ] });
  const r2 = await makeTab(page2).evaluate(pageFns.readTurns);
  assert.equal(r2.labels, 2);
  assert.equal(r2.lastReply, "回复");
  assert.equal(r2.containersOk, true);
});

test("countBannerNewChat／clickBannerNewChat：只认横幅容器里的目标；容器定位不了就一个都不认", async () => {
  // 横幅内 1 个 → count 1
  const page = makePage({ thread: null, text: "……聊天上下文已用完……" });
  const bn = bannerStructure(page, { buttons: [newChatBtn(page, {})] });
  const c1 = await makeTab(page).evaluate(pageFns.countBannerNewChat);
  assert.deepEqual(plain(c1), { count: 1, headings: 1, container: "DIV" });
  // 横幅外同名的可见非 nav 按钮（页首那种）不算——decoy 放在全页按钮列表里
  page.buttons = [newChatBtn(page, { onDo: () => { throw new Error("不该点到横幅外的按钮"); } })];
  const c2 = await makeTab(page).evaluate(pageFns.countBannerNewChat);
  assert.equal(c2.count, 1);
  // 容器里两个
  const page2 = makePage({ thread: null, text: "聊天上下文已用完" });
  bannerStructure(page2, { buttons: [newChatBtn(page2, {}), newChatBtn(page2, {})] });
  assert.equal((await makeTab(page2).evaluate(pageFns.countBannerNewChat)).count, 2);
  // 标题两个 → headings 2，一个都不认
  const page3 = makePage({ thread: null, text: "聊天上下文已用完" });
  bannerStructure(page3, { buttons: [newChatBtn(page3, {})] });
  bannerStructure(page3, { buttons: [newChatBtn(page3, {})] });
  const c3 = await makeTab(page3).evaluate(pageFns.countBannerNewChat);
  assert.deepEqual(plain(c3), { count: 0, headings: 2, container: null });
  // 标题挂在 MAIN 下、容器里没有按钮 → container null
  const page4 = makePage({ thread: null, text: "聊天上下文已用完" });
  bannerStructure(page4, { noButtonsInContainer: true });
  const c4 = await makeTab(page4).evaluate(pageFns.countBannerNewChat);
  assert.equal(c4.container, null);
  // 点击：容器里恰好一个才点
  const page5 = makePage({ thread: null, text: "聊天上下文已用完" });
  const b = newChatBtn(page5, { onDo: () => { page5.url = "…b"; page5.text = "接续自 x"; } });
  bannerStructure(page5, { buttons: [b] });
  page5.pageClicks = [];
  const r5 = await makeTab(page5).evaluate(pageFns.clickBannerNewChat);
  assert.deepEqual(plain(r5), { clicked: 1, count: 1, container: "DIV" });
  assert.deepEqual(page5.pageClicks, [b]);
  // 容器里两个 → 一个都不点
  const page6 = makePage({ thread: null, text: "聊天上下文已用完" });
  const decoyClicks = [];
  const b1 = newChatBtn(page6, {}); b1.click = () => decoyClicks.push(b1);
  const b2 = newChatBtn(page6, {}); b2.click = () => decoyClicks.push(b2);
  bannerStructure(page6, { buttons: [b1, b2] });
  const r6 = await makeTab(page6).evaluate(pageFns.clickBannerNewChat);
  assert.equal(r6.clicked, 0);
  assert.deepEqual(decoyClicks, []);
});

// ---------- 发送 sendVerified（S1—S10＋发送锁＋轮次锚点） ----------

test("S10 消息含换行：抛 WANT_NOT_SINGLE_LINE，任何页面操作都不发生", async () => {
  const dir = tmpDir();
  try {
    const page = makePage();
    const tab = makeTab(page);
    await rejectsCode(sendVerified(tab, "第一行\n第二行", { lockFile: path.join(dir, "l.lock") }), "WANT_NOT_SINGLE_LINE");
    assert.equal(page.evaluateCalls.length, 0);
    assert.equal(page.getByRoleCalls, 0);
    assert.equal(page.locatorPress.length, 0);
    assert.equal(fs.readdirSync(dir).length, 0); // 没有留下锁文件
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("S1 视口 0×0：抛 VIEWPORT_0；不 fill、不按 Enter（C11 门禁先于其余操作）", async () => {
  const dir = tmpDir();
  try {
    const lf = path.join(dir, "l.lock");
    const page = makePage({ viewport: [0, 0], text: "正常线程" });
    const tab = makeTab(page);
    await rejectsCode(sendVerified(tab, MSG, { lockFile: lf }), "VIEWPORT_0", (err) => {
      assert.deepEqual(err.detail.viewport, [0, 0]);
    });
    assert.equal(page.evaluateCalls[0], "readThreadState"); // 第一件事就是量视口
    assert.equal(page.getByRoleCalls, 0);
    assert.equal(page.locatorFill.length, 0);
    assert.equal(page.locatorPress.length, 0);
    const page2 = makePage({ viewport: [1280, 0] });
    await rejectsCode(sendVerified(makeTab(page2), MSG, { lockFile: lf }), "VIEWPORT_0");
    assert.equal(fs.readdirSync(dir).length, 0); // 失败路径也放锁
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("S7 出现「聊天上下文已用完」横幅：抛 THREAD_EXHAUSTED；不发送，先续接", async () => {
  const dir = tmpDir();
  try {
    const page = makePage({ text: "……聊天上下文已用完……" });
    await rejectsCode(sendVerified(makeTab(page), MSG, { lockFile: path.join(dir, "l.lock") }), "THREAD_EXHAUSTED", (err) => {
      assert.equal(err.detail.url, page.url);
    });
    assert.equal(page.locatorPress.length, 0);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("S2 可见 composer 不是恰好一个：抛 COMPOSER_NOT_UNIQUE；不填不发", async () => {
  const dir = tmpDir();
  try {
    const lf = path.join(dir, "l.lock");
    const page0 = makePage({ thread: null });
    await rejectsCode(sendVerified(makeTab(page0), MSG, { lockFile: lf }), "COMPOSER_NOT_UNIQUE", (err) => {
      assert.equal(err.detail.visibleCount, null);
    });
    const page2 = makePage({ thread: null });
    page2.composers = [makeComposer(page2, { paras: [paraOf(tnode("a"))], innerText: "a" }),
                       makeComposer(page2, { paras: [paraOf(tnode("b"))], innerText: "b" })];
    await rejectsCode(sendVerified(makeTab(page2), MSG, { lockFile: lf }), "COMPOSER_NOT_UNIQUE");
    for (const p of [page0, page2]) {
      assert.equal(p.getByRoleCalls, 0);
      assert.equal(p.locatorPress.length, 0);
    }
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("S3 填后读数一直不稳定：抛 UNSTABLE_READ；fill 已发生但绝不按 Enter", async () => {
  const dir = tmpDir();
  try {
    const page = makePage();
    page.composers = [makeComposer(page, { paras: [paraOf(tnode(MSG))], innerTextFn: () => "v" + page.reads })];
    await rejectsCode(sendVerified(makeTab(page), MSG, { lockFile: path.join(dir, "l.lock"), stableIntervalMs: 1, stableMaxReads: 2 }), "UNSTABLE_READ");
    assert.deepEqual(page.locatorFill, [MSG]);
    assert.equal(page.locatorPress.length, 0);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("S4 稳定读数与正文不全等：抛 CONTENT_MISMATCH（带 detail）；不按 Enter", async () => {
  const dir = tmpDir();
  try {
    const page = makePage();
    page.composers = [makeComposer(page, { paras: [paraOf(tnode("别的内容"))], innerText: "别的内容" })];
    await rejectsCode(sendVerified(makeTab(page), MSG, { lockFile: path.join(dir, "l.lock"), stableIntervalMs: 1, stableMaxReads: 2 }), "CONTENT_MISMATCH", (err) => {
      assert.equal(err.detail.reason, "CONTENT_DIFF");
    });
    assert.equal(page.locatorPress.length, 0);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("S5a 思考开关已开：不调 turnThinkingOn；发送成功返回 sent:true＋送达证据＋轮次锚点（S8 基本路径）", async () => {
  const dir = tmpDir();
  try {
    const page = makePage();
    const comp = makeComposer(page, { paras: [paraOf(tnode(MSG))], innerText: MSG });
    page.composers = [comp];
    wireSend(page, comp, MSG);
    const r = await sendVerified(makeTab(page), MSG, { lockFile: path.join(dir, "l.lock"), stableIntervalMs: 1, stableMaxReads: 2 });
    assert.equal(r.sent, true);
    assert.equal(r.thinkingWasClicked, false);
    assert.equal(r.removedNewlines, 0);
    assert.equal(r.evidence.how, "turn-after-last-reply");
    assert.equal(r.evidence.polls, 1);
    assert.equal(r.evidence.readErrors, 0);
    assert.equal(r.evidence.userTurns, 1);
    assert.equal(typeof r.evidence.elapsedMs, "number");
    assert.equal(r.anchor.userTurns, 1); // 总数：旧回复轮 0 个 U ＋ 新 1 个
    assert.equal(r.anchor.userText, MSG);
    assert.equal(page.evaluateCalls.includes("turnThinkingOn"), false);
    assert.deepEqual(page.locatorPress, ["Enter"]); // Enter 恰好一次
    assert.deepEqual(page.pageClicks, []);
    assert.equal(fs.readdirSync(dir).length, 0); // 锁已释放
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("S8 送达证据成立（URL 自动链接归一化＋渲染后与原文不同）：removedNewlines、thinkingWasClicked、锚点按渲染文本", async () => {
  const dir = tmpDir();
  try {
    const msg = "看 https://example.test/x 一眼，重点在 **PR #76**";
    const rendered = "看 https://example.test/x 一眼，重点在 PR #76";
    const page = makePage();
    const comp = makeComposer(page, {
      // 输入框里是原始文本（Markdown 星号还在，只有 URL 被链接化）——渲染改写发生在发送后的轮次里
      paras: [paraOf(tnode("看 "), autolinkOf("https://example.test/x"), tnode(" 一眼，重点在 **PR #76**"))],
      innerText: "看 \nhttps://example.test/x 一眼，重点在 **PR #76**",
      think: { pressed: "false" }, // 关着 → 点开
    });
    page.composers = [comp];
    wireSend(page, comp, msg, { rendered });
    const r = await sendVerified(makeTab(page), msg, { lockFile: path.join(dir, "l.lock"), stableIntervalMs: 1, stableMaxReads: 2 });
    assert.equal(r.sent, true);
    assert.equal(r.thinkingWasClicked, true);
    assert.equal(r.removedNewlines, 1);
    assert.equal(r.anchor.userText, rendered); // 锚点＝渲染后的全文，不是原文
    assert.equal(page.evaluateCalls.includes("turnThinkingOn"), true);
    assert.equal(page.thinkBtn.attrs["aria-pressed"], "true");
    assert.equal(page.locatorPress.length, 1);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("S5b 思考开关关着且点不了（禁用）：抛 THINKING_UNCONFIRMED；不按 Enter", async () => {
  const dir = tmpDir();
  try {
    const page = makePage();
    page.composers = [makeComposer(page, { paras: [paraOf(tnode(MSG))], innerText: MSG, think: { pressed: "false", disabled: true } })];
    await rejectsCode(sendVerified(makeTab(page), MSG, { lockFile: path.join(dir, "l.lock"), stableIntervalMs: 1, stableMaxReads: 2 }), "THINKING_UNCONFIRMED", (err) => {
      assert.equal(err.detail.reason, "UNCERTAIN_TOGGLE_DISABLED");
    });
    assert.equal(page.locatorPress.length, 0);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("S5c 点击后复读开关仍没开：抛 THINKING_UNCONFIRMED（不以点击成功为准）；不按 Enter", async () => {
  const dir = tmpDir();
  try {
    const page = makePage();
    page.composers = [makeComposer(page, { paras: [paraOf(tnode(MSG))], innerText: MSG, think: { pressed: "false", onToggle: () => {} } })];
    await rejectsCode(sendVerified(makeTab(page), MSG, { lockFile: path.join(dir, "l.lock"), stableIntervalMs: 1, stableMaxReads: 2 }), "THINKING_UNCONFIRMED");
    assert.equal(page.pageClicks.length, 1); // 点了
    assert.equal(page.locatorPress.length, 0); // 但没发
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("S6 切换思考开关后正文漂移：抛 CONTENT_DRIFT_AFTER_TOGGLE；不按 Enter", async () => {
  const dir = tmpDir();
  try {
    const page = makePage();
    const comp = makeComposer(page, {
      paras: [paraOf(tnode(MSG))],
      innerText: MSG,
      think: {
        pressed: "false",
        onToggle: (btn) => { btn.attrs["aria-pressed"] = "true"; comp.childNodes = [emptyPara()]; },
      },
    });
    page.composers = [comp];
    await rejectsCode(sendVerified(makeTab(page), MSG, { lockFile: path.join(dir, "l.lock"), stableIntervalMs: 1, stableMaxReads: 2 }), "CONTENT_DRIFT_AFTER_TOGGLE", (err) => {
      assert.equal(err.detail.reason, "CONTENT_BREAK");
    });
    assert.equal(page.locatorPress.length, 0);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("S8 证据不成立（composer 未清空／发了两次／轮次结构坏掉）：抛 SEND_UNCONFIRMED；Enter 只按一次不重发", async () => {
  const dir = tmpDir();
  try {
    const noWait = { stableIntervalMs: 1, stableMaxReads: 2, evidenceMaxMs: 0, evidenceStepMs: 1 };
    // composer 没清空
    const pageA = makePage();
    const compA = makeComposer(pageA, { paras: [paraOf(tnode(MSG))], innerText: MSG });
    pageA.composers = [compA];
    pageA.onPress = () => { pageA.text += "\n你说：\n" + MSG; }; // 发了但没清场，也没加轮次
    await rejectsCode(sendVerified(makeTab(pageA), MSG, { ...noWait, lockFile: path.join(dir, "a.lock") }), "SEND_UNCONFIRMED", (err) => {
      assert.equal(err.detail.cleared, false);
      assert.equal(err.detail.userTurns, 0);
      assert.equal(err.detail.pressed, true);
      assert.equal(err.detail.polls, 3); // 看够了 3 轮才下结论
      assert.equal(typeof err.detail.elapsedMs, "number");
    });
    assert.equal(pageA.locatorPress.length, 1);
    // 发了两次：锚点后两个用户轮次，两种成功条件都不成立
    const pageB = makePage();
    const compB = makeComposer(pageB, { paras: [paraOf(tnode(MSG))], innerText: MSG });
    pageB.composers = [compB];
    pageB.onPress = () => {
      pageB.composerCleared = true;
      compB.childNodes = [];
      pageB.thread.push(turnBlock(pageB, "U", MSG));
      pageB.thread.push(turnBlock(pageB, "U", MSG));
      pageB.text += "\n正在思考";
    };
    await rejectsCode(sendVerified(makeTab(pageB), MSG, { ...noWait, lockFile: path.join(dir, "b.lock") }), "SEND_UNCONFIRMED", (err) => {
      assert.equal(err.detail.userTurns, 2);
      assert.equal(err.detail.expectedUserTurns, 1);
    });
    assert.equal(pageB.locatorPress.length, 1);
    // 发送后轮次结构坏掉（回复正文里出现「你说：」标题）→ userTurns null，不当成 0、不当作成立
    const pageC = makePage();
    const compC = makeComposer(pageC, { paras: [paraOf(tnode(MSG))], innerText: MSG });
    pageC.composers = [compC];
    pageC.onPress = () => {
      pageC.composerCleared = true;
      compC.childNodes = [];
      pageC.thread.push(turnBlock(pageC, "A", "回复", { strayHeading: true }));
      pageC.thread.push(turnBlock(pageC, "U", MSG));
    };
    await rejectsCode(sendVerified(makeTab(pageC), MSG, { ...noWait, lockFile: path.join(dir, "c.lock") }), "SEND_UNCONFIRMED", (err) => {
      assert.equal(err.detail.cleared, true);
      assert.equal(err.detail.userTurns, null);
    });
    assert.equal(pageC.locatorPress.length, 1);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("S8 回复先挂出（证据窗口里回复就到了）：how=last-user-changed；连续两条相同消息分不出来 → 不成立（如实报）", async () => {
  const dir = tmpDir();
  try {
    const noWait = { stableIntervalMs: 1, stableMaxReads: 2, evidenceMaxMs: 0, evidenceStepMs: 1 };
    // 回复已挂出：最后一个 A 之后 0 个 U，但最后一个 U 是新的一条
    const page = makePage({ thread: [{ role: "U", body: "旧消息" }, { role: "A", body: "旧回复" }] });
    const comp = makeComposer(page, { paras: [paraOf(tnode(MSG))], innerText: MSG });
    page.composers = [comp];
    page.onPress = () => {
      page.composerCleared = true;
      comp.childNodes = [];
      page.thread.push(turnBlock(page, "U", MSG));
      page.thread.push(turnBlock(page, "A", "新回复"));
    };
    const r = await sendVerified(makeTab(page), MSG, { ...noWait, lockFile: path.join(dir, "a.lock") });
    assert.equal(r.sent, true);
    assert.equal(r.evidence.how, "last-user-changed");
    assert.equal(r.evidence.userTurns, 0);
    assert.equal(r.anchor.userText, MSG);
    // 连续两条相同的消息：最后一条用户轮次文本没变、总数没变（旧轮被卸载）→ 证据分不出来
    const page2 = makePage({ thread: [{ role: "U", body: MSG }, { role: "A", body: "旧回复" }] });
    const comp2 = makeComposer(page2, { paras: [paraOf(tnode(MSG))], innerText: MSG });
    page2.composers = [comp2];
    page2.onPress = () => {
      page2.composerCleared = true;
      comp2.childNodes = [];
      page2.thread.splice(0, 1); // 旧的同文轮次被页面卸载
      page2.thread.push(turnBlock(page2, "U", MSG));
      page2.thread.push(turnBlock(page2, "A", "新回复"));
    };
    await rejectsCode(sendVerified(makeTab(page2), MSG, { ...noWait, lockFile: path.join(dir, "b.lock") }), "SEND_UNCONFIRMED", (err) => {
      assert.equal(err.detail.userTurns, 0);
      assert.equal(err.detail.lastChanged, false);
    });
    assert.equal(page2.locatorPress.length, 1);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("S8 发送前的轮次结构认不出来：抛 TURN_STRUCTURE_UNEXPECTED；fill 已发生但不按 Enter", async () => {
  const dir = tmpDir();
  try {
    const page = makePage({ thread: [{ role: "A", body: "回复正文", opts: { strayHeading: true } }] });
    const comp = makeComposer(page, { paras: [paraOf(tnode(MSG))], innerText: MSG });
    page.composers = [comp];
    await rejectsCode(sendVerified(makeTab(page), MSG, { lockFile: path.join(dir, "l.lock"), stableIntervalMs: 1, stableMaxReads: 2 }), "TURN_STRUCTURE_UNEXPECTED");
    assert.equal(page.locatorFill.length, 1);
    assert.equal(page.locatorPress.length, 0);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("S8 证据轮询：页面稍晚才更新 → 看够才成立；读失败一次接着读；一直读不到 → CHANNEL_ERROR（pressed:true）；预算为 0 也要看够 3 轮", async () => {
  const dir = tmpDir();
  try {
    const clock = makeClock();
    const deps = { stableIntervalMs: 1, stableMaxReads: 2, evidenceMaxMs: 3000, evidenceStepMs: 300,
                   monotonicNow: () => clock.t, sleep: async (ms) => { clock.advance(ms); } };
    // ① 回车后页面晚一步才更新：第一轮证据没读到，第二轮读到
    const lf1 = path.join(dir, "a.lock");
    const page1 = makePage();
    const comp1 = makeComposer(page1, { paras: [paraOf(tnode(MSG))], innerText: MSG });
    page1.composers = [comp1];
    page1.onPress = () => {}; // 按了，但页面还没动
    let applied = false;
    page1.afterEvaluate = () => {
      if (page1.locatorPress.length && !applied) {
        applied = true;
        page1.composerCleared = true;
        comp1.childNodes = [];
        page1.thread.push(turnBlock(page1, "U", MSG));
        page1.text += "\n正在思考";
      }
      clock.advance(5);
    };
    const r1 = await sendVerified(makeTab(page1), MSG, { ...deps, lockFile: lf1 });
    assert.equal(r1.sent, true);
    assert.equal(r1.evidence.polls, 2);
    assert.equal(page1.locatorPress.length, 1); // 轮询期间 Enter 没有再按
    // ② 第一轮证据读取抛错（跳转中执行上下文被销毁）：接着读，读到即成立
    const lf2 = path.join(dir, "b.lock");
    const page2 = makePage();
    const comp2 = makeComposer(page2, { paras: [paraOf(tnode(MSG))], innerText: MSG });
    page2.composers = [comp2];
    let n = 0;
    page2.onPress = () => {
      page2.composerCleared = true;
      comp2.childNodes = [];
      page2.thread.push(turnBlock(page2, "U", MSG));
      page2.text += "\n正在思考";
      page2.evaluateError = () => { n += 1; return n === 1 ? new Error("Execution context was destroyed") : null; };
    };
    const r2 = await sendVerified(makeTab(page2), MSG, { ...deps, lockFile: lf2 });
    assert.equal(r2.sent, true);
    assert.deepEqual({ polls: r2.evidence.polls, readErrors: r2.evidence.readErrors }, { polls: 2, readErrors: 1 });
    // ③ 预算内一直读不到：CHANNEL_ERROR@deliveryEvidence，pressed:true，绝不重按
    const lf3 = path.join(dir, "c.lock");
    const page3 = makePage();
    const comp3 = makeComposer(page3, { paras: [paraOf(tnode(MSG))], innerText: MSG });
    page3.composers = [comp3];
    page3.onPress = () => { page3.evaluateError = new Error("页面读崩"); };
    await rejectsCode(sendVerified(makeTab(page3), MSG, { ...deps, lockFile: lf3 }), "CHANNEL_ERROR", (err) => {
      assert.equal(err.stage, "deliveryEvidence");
      assert.equal(err.pressed, true);
      assert.equal(err.polls, 11); // 3000ms 预算、300ms 步长
      assert.equal(err.readErrors, 11);
      assert.equal(typeof err.elapsedMs, "number");
    });
    assert.equal(page3.locatorPress.length, 1);
    // ④ 第 4 轮才更新、时间预算还富余：不能因为「看够 3 轮」就判不成立
    const lf4 = path.join(dir, "d.lock");
    const page4 = makePage();
    const comp4 = makeComposer(page4, { paras: [paraOf(tnode(MSG))], innerText: MSG });
    page4.composers = [comp4];
    page4.onPress = () => {};
    let evReads4 = 0;
    page4.afterEvaluate = () => {
      if (!page4.locatorPress.length) return;
      evReads4 += 1;
      if (evReads4 === 6) {
        page4.composerCleared = true;
        comp4.childNodes = [];
        page4.thread.push(turnBlock(page4, "U", MSG));
        page4.text += "\n正在思考";
      }
      clock.advance(100);
    };
    const r4 = await sendVerified(makeTab(page4), MSG, { ...deps, lockFile: lf4 });
    assert.equal(r4.sent, true);
    assert.equal(r4.evidence.polls, 4);
    // ⑤ 预算为 0 也要看够 3 轮（真机时序：回车后页面忙，第一轮读到的还是旧样子）
    const lf5 = path.join(dir, "e.lock");
    const page5 = makePage();
    const comp5 = makeComposer(page5, { paras: [paraOf(tnode(MSG))], innerText: MSG });
    page5.composers = [comp5];
    page5.onPress = () => {};
    let evReads5 = 0;
    page5.afterEvaluate = () => {
      if (!page5.locatorPress.length) return;
      evReads5 += 1;
      if (evReads5 === 2) {
        page5.composerCleared = true;
        comp5.childNodes = [];
        page5.thread.push(turnBlock(page5, "U", MSG));
        page5.text += "\n正在思考";
      }
    };
    const r5 = await sendVerified(makeTab(page5), MSG, { ...deps, evidenceMaxMs: 0, evidenceStepMs: 1, lockFile: lf5 });
    assert.equal(r5.sent, true);
    assert.equal(r5.evidence.polls, 2);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("S9 页面读取抛异常：包成 CHANNEL_ERROR 带阶段名；press 抛错记 pressed:\"unknown\"，不当成没按", async () => {
  const dir = tmpDir();
  try {
    // 首次读线程状态就炸
    const page = makePage({ evaluateError: new Error("页面挂了") });
    await rejectsCode(sendVerified(makeTab(page), MSG, { lockFile: path.join(dir, "a.lock") }), "CHANNEL_ERROR", (err) => {
      assert.equal(err.stage, "readThreadState");
      assert.equal(err.pressed, false);
      assert.match(err.message, /页面挂了/);
    });
    assert.equal(page.locatorPress.length, 0);
    // fill 抛错
    const pageF = makePage();
    pageF.composers = [makeComposer(pageF, { paras: [paraOf(tnode(MSG))], innerText: MSG })];
    pageF.fillError = new Error("fill 失焦");
    await rejectsCode(sendVerified(makeTab(pageF), MSG, { lockFile: path.join(dir, "b.lock"), stableIntervalMs: 1, stableMaxReads: 2 }), "CHANNEL_ERROR", (err) => {
      assert.equal(err.stage, "fill");
      assert.equal(err.pressed, false);
    });
    assert.equal(pageF.locatorPress.length, 0);
    // Enter 本身抛错：按没按下无法确定——如实记 "unknown"
    const pageP = makePage();
    const compP = makeComposer(pageP, { paras: [paraOf(tnode(MSG))], innerText: MSG });
    pageP.composers = [compP];
    pageP.pressError = new Error("press 超时");
    await rejectsCode(sendVerified(makeTab(pageP), MSG, { lockFile: path.join(dir, "c.lock"), stableIntervalMs: 1, stableMaxReads: 2 }), "CHANNEL_ERROR", (err) => {
      assert.equal(err.stage, "pressEnter");
      assert.equal(err.pressed, "unknown");
    });
    // 证据阶段炸掉：pressed=true（可能已发出），绝不重按。取证预算设 0、步长 1ms——否则会真等满默认的 10 秒预算
    const pageE = makePage();
    const compE = makeComposer(pageE, { paras: [paraOf(tnode(MSG))], innerText: MSG });
    pageE.composers = [compE];
    pageE.onPress = () => {
      pageE.composerCleared = true;
      compE.childNodes = [];
      pageE.thread.push(turnBlock(pageE, "U", MSG));
      pageE.evaluateError = new Error("证据读崩");
    };
    await rejectsCode(sendVerified(makeTab(pageE), MSG, { stableIntervalMs: 1, stableMaxReads: 2, evidenceMaxMs: 0, evidenceStepMs: 1, lockFile: path.join(dir, "d.lock") }), "CHANNEL_ERROR", (err) => {
      assert.equal(err.stage, "deliveryEvidence");
      assert.equal(err.pressed, true);
      assert.equal(err.polls, 3); // 读不到也要看够 3 轮才报
    });
    assert.equal(pageE.locatorPress.length, 1);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("发送锁（单写者）：拿到才发、成功与失败都放锁、新鲜锁拒绝、过期锁接管", async () => {
  const dir = tmpDir();
  try {
    const lf = path.join(dir, "send.lock");
    const holderPath = path.join(lf, "holder.json"); // 锁＝目录，持有信息在目录内的 holder.json
    // 成功路径放锁
    const page = makePage();
    const comp = makeComposer(page, { paras: [paraOf(tnode(MSG))], innerText: MSG });
    page.composers = [comp];
    wireSend(page, comp, MSG);
    await sendVerified(makeTab(page), MSG, { lockFile: lf, stableIntervalMs: 1, stableMaxReads: 2 });
    assert.equal(fs.existsSync(lf), false, "发送成功后锁目录应已释放");
    // 新鲜锁：拒绝发送
    fs.mkdirSync(lf);
    fs.writeFileSync(holderPath, JSON.stringify({ token: "someone-else", at: Date.now(), pid: 1 })); // 新鲜：内容里的 at 是现在
    const page2 = makePage();
    const comp2 = makeComposer(page2, { paras: [paraOf(tnode(MSG))], innerText: MSG });
    page2.composers = [comp2];
    await rejectsCode(sendVerified(makeTab(page2), MSG, { lockFile: lf, stableIntervalMs: 1, stableMaxReads: 2, evidenceMaxMs: 0, evidenceStepMs: 1 }), "SEND_LOCKED");
    assert.equal(page2.getByRoleCalls, 0, "拿不到锁就不碰页面");
    // 过期锁：接管并发送
    fs.writeFileSync(holderPath, JSON.stringify({ token: "someone-else", at: Date.now() - 660000, pid: 1 })); // 过期：内容里的 at 是 11 分钟前
    wireSend(page2, comp2, MSG);
    await sendVerified(makeTab(page2), MSG, { lockFile: lf, lockStaleMs: 600000, stableIntervalMs: 1, stableMaxReads: 2, evidenceMaxMs: 0, evidenceStepMs: 1 });
    assert.equal(fs.existsSync(lf), false);
    // 失败路径也放锁
    const page3 = makePage({ viewport: [0, 0] });
    await rejectsCode(sendVerified(makeTab(page3), MSG, { lockFile: lf }), "VIEWPORT_0");
    assert.equal(fs.existsSync(lf), false);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

// ---------- 续接 continueThread（C1—C4＋C11＋横幅容器） ----------

test("C1 没有横幅：抛 NO_BANNER；不点任何东西、不碰 locator", async () => {
  const page = makePage({ text: "正常线程，还能继续聊" });
  await rejectsCode(continueThread(makeTab(page), { continueMaxMs: 50, continueStepMs: 10 }), "NO_BANNER", (err) => {
    assert.equal(err.detail.url, page.url);
  });
  assert.equal(page.pageClicks.length, 0);
  assert.equal(page.getByRoleCalls, 0);
});

test("C11 续接前视口 0×0：抛 VIEWPORT_0；不数按钮、不点", async () => {
  const page = makePage({ text: "……聊天上下文已用完……", viewport: [0, 0] });
  page.buttons = [newChatBtn(page, {})];
  await rejectsCode(continueThread(makeTab(page), { continueMaxMs: 50, continueStepMs: 10 }), "VIEWPORT_0", (err) => {
    assert.deepEqual(err.detail.viewport, [0, 0]);
  });
  assert.deepEqual(page.evaluateCalls, ["readThreadState"]); // 量完视口就停
  assert.equal(page.pageClicks.length, 0);
  const page2 = makePage({ text: "……聊天上下文已用完……", viewport: [1280, 0] });
  await rejectsCode(continueThread(makeTab(page2), { continueMaxMs: 50, continueStepMs: 10 }), "VIEWPORT_0");
});

test("C2 横幅定位失败的三种情况：标题不唯一／容器定位不到 → 不点（各自错误码）", async () => {
  // 标题两个
  const page2 = makePage({ text: "……聊天上下文已用完……" });
  bannerStructure(page2, { buttons: [newChatBtn(page2, {})] });
  bannerStructure(page2, { buttons: [newChatBtn(page2, {})] });
  await rejectsCode(continueThread(makeTab(page2), { continueMaxMs: 50, continueStepMs: 10 }), "BANNER_HEADING_NOT_UNIQUE");
  assert.equal(page2.pageClicks.length, 0);
  assert.equal(page2.evaluateCalls.includes("clickBannerNewChat"), false);
  // 容器定位不到（标题挂在 MAIN 下，容器里没有按钮）
  const pageH = makePage({ text: "……聊天上下文已用完……" });
  bannerStructure(pageH, { noButtonsInContainer: true });
  await rejectsCode(continueThread(makeTab(pageH), { continueMaxMs: 50, continueStepMs: 10 }), "BANNER_CONTAINER_NOT_FOUND");
  assert.equal(pageH.pageClicks.length, 0);
});

test("C2 横幅容器里目标不唯一：抛 CONTINUE_TARGET_NOT_UNIQUE；连点击函数都不调用", async () => {
  const page = makePage({ text: "……聊天上下文已用完……" });
  bannerStructure(page, { buttons: [newChatBtn(page, {}), newChatBtn(page, {})] });
  await rejectsCode(continueThread(makeTab(page), { continueMaxMs: 50, continueStepMs: 10 }), "CONTINUE_TARGET_NOT_UNIQUE");
  assert.equal(page.pageClicks.length, 0);
  assert.equal(page.evaluateCalls.includes("clickBannerNewChat"), false);
});

test("C2 横幅外的同名可见按钮是干扰项：只在容器里数、只点容器里的", async () => {
  const page = makePage({ text: "……聊天上下文已用完……" });
  const bannerBtn = newChatBtn(page, {
    onDo: () => { page.url = "https://chatgpt.example.test/c/thread-b"; page.text = "接续自 旧线程\n\n（新对话）"; },
  });
  bannerStructure(page, { buttons: [bannerBtn] });
  const decoy = newChatBtn(page, { onDo: () => { page.decoyClicked = true; } });
  page.buttons = [decoy]; // 页首那种位置：可见、非 nav、同名
  const clock = makeClock();
  const r = await continueThread(makeTab(page), makeProcDeps(makeProc(), clock, { continueMaxMs: 5000, continueStepMs: 10 }));
  assert.equal(r.continued, true);
  assert.deepEqual(page.pageClicks, [bannerBtn]); // 只点了横幅里的
  assert.equal(page.decoyClicked, undefined);
  assert.equal(page.getByRoleCalls, 0); // C4：全程没用 locator
});

test("C2 清点与点击之间目标变了：点击函数自己再清点，不是恰好一个就一个都不点 → CONTINUE_TARGET_NOT_UNIQUE", async () => {
  const page = makePage({ text: "……聊天上下文已用完……" });
  const bn = newChatBtn(page, {});
  bannerStructure(page, { buttons: [bn] });
  let removed = false;
  page.afterEvaluate = () => {
    if (page.evaluateCalls.includes("countBannerNewChat") && !removed) {
      removed = true;
      bn.offsetParent = null; // 清点时还在，轮到点击时藏了
    }
  };
  await rejectsCode(continueThread(makeTab(page), { continueMaxMs: 50, continueStepMs: 10 }), "CONTINUE_TARGET_NOT_UNIQUE", (err) => {
    assert.equal(err.detail.count, 0);
  });
  assert.equal(page.pageClicks.length, 0);
});

test("C3+C4 续接成功：只点横幅里那一个（el.click），URL 变化＋出现「接续自」；locator 从未被点击", async () => {
  const page = makePage({ text: "……聊天上下文已用完……" });
  const bannerBtn = newChatBtn(page, {
    onDo: () => {
      page.url = "https://chatgpt.example.test/c/thread-b";
      page.text = "接续自 旧线程\n\n（新对话）";
    },
  });
  bannerStructure(page, { buttons: [bannerBtn] });
  const navBtn = newChatBtn(page, { inNav: true, onDo: () => { page.pageClicks.push(navBtn); } });
  page.buttons = [navBtn];
  const clock = makeClock();
  const r = await continueThread(makeTab(page), makeProcDeps(makeProc(), clock, { continueMaxMs: 5000, continueStepMs: 10 }));
  assert.deepEqual(r, { continued: true, url: "https://chatgpt.example.test/c/thread-b", urlBefore: "https://chatgpt.example.test/c/thread-a", readErrors: 0 });
  assert.deepEqual(page.pageClicks, [bannerBtn]);
  assert.equal(page.getByRoleCalls, 0);
  assert.equal(page.locatorPress.length, 0);
});

test("C3 点击后读取瞬时失败（跳转中执行上下文被销毁）：预算内接着读，读到即成功；一直读不到 → CONTINUE_UNCONFIRMED（unreadable）", async () => {
  // 读取序：1 readThreadState、2 countBannerNewChat、3 clickBannerNewChat，之后是等待循环里的读
  const pageA = makePage({ text: "……聊天上下文已用完……" });
  const bnA = newChatBtn(pageA, {
    onDo: () => { pageA.url = "https://chatgpt.example.test/c/thread-b"; pageA.text = "接续自 旧线程\n\n（新对话）"; },
  });
  bannerStructure(pageA, { buttons: [bnA] });
  pageA.evaluateError = (n) => (n === 4 || n === 5 ? new Error("Execution context was destroyed") : null);
  const clockA = makeClock();
  const rA = await continueThread(makeTab(pageA), makeProcDeps(makeProc(), clockA, { continueMaxMs: 5000, continueStepMs: 10 }));
  assert.equal(rA.continued, true);
  assert.equal(rA.url, "https://chatgpt.example.test/c/thread-b");
  assert.equal(rA.readErrors, 2);
  assert.equal(pageA.pageClicks.length, 1); // 只点了一次，没因为读失败重点
  // 点击后一直读不到：不当作「没续接上」，也不猜成功
  const pageB = makePage({ text: "……聊天上下文已用完……" });
  bannerStructure(pageB, { buttons: [newChatBtn(pageB, {})] });
  pageB.evaluateError = (n) => (n >= 4 ? new Error("读崩") : null);
  const clockB = makeClock();
  await rejectsCode(
    continueThread(makeTab(pageB), makeProcDeps(makeProc(), clockB, { continueMaxMs: 200, continueStepMs: 10 })),
    "CONTINUE_UNCONFIRMED",
    (err) => {
      assert.equal(err.detail.reason, "unreadable");
      assert.equal(err.detail.okReads, 0);
      assert.equal(err.detail.readErrors, 21); // 200ms 预算、10ms 步长：每轮读失败一次
    }
  );
  assert.equal(pageB.pageClicks.length, 1);
});

test("C3 点击后 URL／「接续自」没在预算内同时出现：抛 CONTINUE_UNCONFIRMED，不猜", async () => {
  // URL 变了但没有「接续自」
  const pageA = makePage({ text: "……聊天上下文已用完……" });
  bannerStructure(pageA, { buttons: [newChatBtn(pageA, { onDo: () => { pageA.url = "https://chatgpt.example.test/c/thread-b"; } })] });
  await rejectsCode(continueThread(makeTab(pageA), { continueMaxMs: 50, continueStepMs: 10 }), "CONTINUE_UNCONFIRMED", (err) => {
    assert.equal(err.detail.reason, "timeout");
  });
  // 什么都没变
  const pageB = makePage({ text: "……聊天上下文已用完……" });
  bannerStructure(pageB, { buttons: [newChatBtn(pageB, {})] });
  await rejectsCode(continueThread(makeTab(pageB), { continueMaxMs: 50, continueStepMs: 10 }), "CONTINUE_UNCONFIRMED");
  // 出现了「接续自」但 URL 没变：两件事必须同时成立，只满足一件不算续接成功
  const pageC = makePage({ text: "……聊天上下文已用完……" });
  bannerStructure(pageC, { buttons: [newChatBtn(pageC, { onDo: () => { pageC.text = "接续自 旧线程\n\n（新对话）"; } })] });
  await rejectsCode(continueThread(makeTab(pageC), { continueMaxMs: 50, continueStepMs: 10 }), "CONTINUE_UNCONFIRMED", (err) => {
    assert.equal(err.detail.reason, "timeout");
  });
});

// ---------- 等回复 waitForReply（W1—W6＋轮次锚点） ----------

function replyPage(threadOpts) {
  const page = makePage({ thread: threadOpts || [{ role: "U", body: MSG }, { role: "A", body: "旧回复" }] });
  return page;
}

test("W1+W6 新回复＋生成结束＋连续两次读数相同才命中；checkTimesMs 单调递增", async () => {
  const clock = makeClock();
  const page = replyPage();
  let pushed = false;
  page.afterEvaluate = () => {
    if (page.reads >= 3 && !pushed) {
      pushed = true; // 只加一次（afterEvaluate 对每次 evaluate 都触发）
      page.thread.push(turnBlock(page, "A", "新回复全文。"));
      page.text = page.text.replace("正在思考", "");
    }
    clock.advance(2);
  };
  const r = await waitForReply(makeTab(page), { maxMs: 100000, stepMs: 10 },
                               { monotonicNow: () => clock.t, sleep: async (ms) => clock.advance(ms) });
  assert.equal(r.done, true);
  assert.equal(r.reply, "新回复全文。");
  assert.equal(r.checkTimesMs.length, 3); // 基线＋第 1 检（新回复刚到、与上一读不同）＋第 2 检（相同 → 命中）
  for (let i = 1; i < r.checkTimesMs.length; i += 1) {
    assert.ok(r.checkTimesMs[i] > r.checkTimesMs[i - 1], "checkTimesMs 应严格递增");
  }
});

test("W2 基线之后没有新回复 → timeout，并把已看到的如实带回", async () => {
  const clock = makeClock();
  const page = replyPage();
  page.afterEvaluate = () => clock.advance(2);
  const r = await waitForReply(makeTab(page), { maxMs: 60, stepMs: 10 },
                               { monotonicNow: () => clock.t, sleep: async (ms) => clock.advance(ms) });
  assert.deepEqual({ done: r.done, reason: r.reason }, { done: false, reason: "timeout" });
  assert.equal(r.reply, undefined); // 没有命中，就没有 reply
  assert.equal(r.lastReplyAfterLastUser, "旧回复");
  assert.equal(r.repliesAfterLastUser, 1);
});

test("W2b 消息按 Markdown 渲染改写后照样能等：等待按轮次结构，不按消息原文（对抗测试）", async () => {
  const clock = makeClock();
  const page = makePage({ thread: [{ role: "U", body: "已合并 PR #76，见 cd4d24d" }, { role: "A", body: "旧回复" }] });
  // 原文「已合并 **PR #76**，见 `cd4d24d`」在页面上根本找不到——基线与命中都靠轮次结构
  page.afterEvaluate = () => {
    if (page.reads >= 3) page.thread.push(turnBlock(page, "A", "新回复。"));
    clock.advance(2);
  };
  const r = await waitForReply(makeTab(page), { maxMs: 100000, stepMs: 10 },
                               { monotonicNow: () => clock.t, sleep: async (ms) => clock.advance(ms) });
  assert.equal(r.done, true);
  assert.equal(r.reply, "新回复。");
});

test("W2c 带锚点：最后一个用户轮次不是锚指的那一条 → anchorMismatch，不按它等", async () => {
  const clock = makeClock();
  const page = replyPage([{ role: "U", body: "别人的消息" }, { role: "A", body: "旧回复" }]);
  page.afterEvaluate = () => clock.advance(2);
  const anchor = { userText: MSG, userTurns: 1 };
  const r = await waitForReply(makeTab(page), { maxMs: 1000, stepMs: 10, anchor },
                               { monotonicNow: () => clock.t, sleep: async (ms) => clock.advance(ms) });
  assert.equal(r.done, false);
  assert.equal(r.reason, "anchorMismatch");
});

test("W3 生成中（停止按钮／正文出现「正在思考」）不判完成；生成结束的对照场景要命中", async () => {
  const clock = makeClock();
  const page = replyPage();
  page.buttons = [el("button", {}, [tnode("停止")], { innerText: "停止" })];
  page.afterEvaluate = () => {
    if (page.reads >= 2) {
      page.thread.push(turnBlock(page, "A", "新回复。"));
    }
    clock.advance(2);
  };
  const r = await waitForReply(makeTab(page), { maxMs: 60, stepMs: 10 },
                               { monotonicNow: () => clock.t, sleep: async (ms) => clock.advance(ms) });
  assert.deepEqual({ done: r.done, reason: r.reason }, { done: false, reason: "timeout" });
  // 对照：同样的轮次变化，没有停止按钮、正文没有「正在思考」→ 命中
  const clock2 = makeClock();
  const page2 = replyPage();
  page2.afterEvaluate = () => {
    if (page2.reads >= 2) page2.thread.push(turnBlock(page2, "A", "新回复。"));
    clock2.advance(2);
  };
  const r2 = await waitForReply(makeTab(page2), { maxMs: 100000, stepMs: 10 },
                                { monotonicNow: () => clock2.t, sleep: async (ms) => clock2.advance(ms) });
  assert.equal(r2.done, true);
});

test("W1 流式输出中不判完成：要连续两次读数相同；checkTimesMs 记下每一次检查", async () => {
  const clock = makeClock();
  const page = replyPage();
  let added = false;
  page.afterEvaluate = () => {
    if (page.reads >= 2 && !added) { page.thread.push(turnBlock(page, "A", "新回复前半")); added = true; }
    else if (page.reads >= 3) page.thread[page.thread.length - 1].childNodes[1].childNodes[0].nodeValue = "新回复全文。";
    clock.advance(2);
  };
  const r = await waitForReply(makeTab(page), { maxMs: 100000, stepMs: 10 },
                               { monotonicNow: () => clock.t, sleep: async (ms) => clock.advance(ms) });
  assert.equal(r.done, true);
  assert.equal(r.reply, "新回复全文。");
  assert.equal(r.checkTimesMs.length, 3); // 基线＋前半那次（变化中不判完成）＋全文稳定那次
});

test("W4 页面读取失败：返回 CHANNEL_ERROR 带 stage，不等价成「没有回复」", async () => {
  const clock = makeClock();
  const page = replyPage();
  page.evaluateError = (n) => (n >= 3 ? new Error("读崩了") : null);
  page.afterEvaluate = () => clock.advance(2);
  const r = await waitForReply(makeTab(page), { maxMs: 100000, stepMs: 10 },
                               { monotonicNow: () => clock.t, sleep: async (ms) => clock.advance(ms) });
  assert.equal(r.done, false);
  assert.equal(r.code, "CHANNEL_ERROR");
  assert.equal(r.stage, "waitForReplyCheck");
  // 基线读取就失败：同样显式报通道错误
  const pageB = makePage({ evaluateError: new Error("一开始就崩") });
  const rb = await waitForReply(makeTab(pageB), { maxMs: 100000, stepMs: 10 }, {});
  assert.equal(rb.code, "CHANNEL_ERROR");
  assert.equal(rb.stage, "waitForReplyBaseline");
});

test("W5 等待期间出现横幅 → reason:'banner'；轮次结构认不出来如实报；maxMs 越界 → 参数错", async () => {
  const clock = makeClock();
  const page = replyPage();
  page.afterEvaluate = () => { if (page.reads >= 3) page.text = "聊天上下文已用完"; clock.advance(2); };
  const r = await waitForReply(makeTab(page), { maxMs: 100000, stepMs: 10 },
                               { monotonicNow: () => clock.t, sleep: async (ms) => clock.advance(ms) });
  assert.deepEqual({ done: r.done, reason: r.reason }, { done: false, reason: "banner" });
  // 页面上一个轮次都没有（基线时）
  const page2 = makePage({ thread: null });
  const r2 = await waitForReply(makeTab(page2), { maxMs: 1000, stepMs: 10 }, {});
  assert.equal(r2.reason, "TURN_LABELS_NOT_FOUND");
  // 等待中途轮次被清空（页面换了对话／内容被卸光）
  const clock5 = makeClock();
  const page5 = replyPage();
  let emptied = false;
  page5.afterEvaluate = () => {
    if (page5.reads >= 3 && !emptied) {
      emptied = true;
      page5.thread.length = 0;
      page5.headings.length = 0;
      page5._scanEls.length = 0; // 页面把轮次元素全卸了
    }
    clock5.advance(2);
  };
  const r5 = await waitForReply(makeTab(page5), { maxMs: 1000, stepMs: 10 },
                                { monotonicNow: () => clock5.t, sleep: async (ms) => clock5.advance(ms) });
  assert.equal(r5.done, false);
  assert.equal(r5.reason, "TURN_LABELS_NOT_FOUND");
  // 结构坏掉（基线时）
  const page3 = makePage({ thread: [{ role: "A", body: "x", opts: { strayHeading: true } }] });
  const r3 = await waitForReply(makeTab(page3), { maxMs: 1000, stepMs: 10 }, {});
  assert.equal(r3.reason, "TURN_STRUCTURE_UNEXPECTED");
  // 等待中途结构坏掉（基线正常、之后回复正文里混进「你说：」标题）
  const clock4 = makeClock();
  const page4 = replyPage();
  let broke = false;
  page4.afterEvaluate = () => {
    if (page4.reads >= 3 && !broke) {
      broke = true;
      const body = page4.thread[0].childNodes[1]; // 第一个用户轮次的正文容器
      const stray = el("h4", {}, [tnode("你说：")]);
      body.childNodes.push(stray);
      stray.parentElement = body;
      page4._scanEls.push(stray); // 页面扫描能看到它
      page4.headings.push(stray);
    }
    clock4.advance(2);
  };
  const r4 = await waitForReply(makeTab(page4), { maxMs: 1000, stepMs: 10 },
                                { monotonicNow: () => clock4.t, sleep: async (ms) => clock4.advance(ms) });
  assert.equal(r4.done, false);
  assert.equal(r4.reason, "TURN_STRUCTURE_UNEXPECTED");
  // 参数错：硬上限 100000
  const tab = makeTab(makePage());
  await rejectsCode(waitForReply(tab, { maxMs: 0 }, {}), "INVALID_MAX_MS");
  await rejectsCode(waitForReply(tab, { maxMs: -5 }, {}), "INVALID_MAX_MS");
  await rejectsCode(waitForReply(tab, { maxMs: 100001 }, {}), "INVALID_MAX_MS");
});

// ---------- 提取 extractReply ----------

test("extractReply：取最后一个用户轮次之后的最后一条回复；带锚点会核对；结构异常显式报错", async () => {
  const page = replyPage([{ role: "U", body: MSG }, { role: "A", body: "回复1" }, { role: "A", body: "回复2" }]);
  const r = await extractReply(makeTab(page), {});
  assert.deepEqual(plain(r), { reply: "回复2", repliesAfterLastUser: 2, userTurns: 1, lastUserText: MSG });
  // 锚点匹配
  const anchor = { userText: MSG, userTurns: 1 };
  const r2 = await extractReply(makeTab(page), { anchor });
  assert.equal(r2.reply, "回复2");
  // 锚点不匹配（插了话）
  const page2 = replyPage([{ role: "U", body: "别人的消息" }, { role: "A", body: "旧回复" }]);
  await rejectsCode(extractReply(makeTab(page2), { anchor }), "ANCHOR_MISMATCH");
  // 一个轮次都没有
  const page3 = makePage({ thread: null });
  await rejectsCode(extractReply(makeTab(page3), {}), "TURN_LABELS_NOT_FOUND");
  // 结构坏掉（正文里混进另一个标签）
  const page4 = makePage({ thread: [{ role: "A", body: "回复正文", opts: { strayHeading: true } }] });
  await rejectsCode(extractReply(makeTab(page4), {}), "TURN_STRUCTURE_UNEXPECTED");
  // 读取失败
  const pageErr = makePage({ evaluateError: new Error("崩") });
  await rejectsCode(extractReply(makeTab(pageErr), {}), "CHANNEL_ERROR", (err) => {
    assert.equal(err.stage, "extractReply");
  });
});

// ---------- 看门狗（K1—K8） ----------

test("createWatchdog 参数校验：maxGap 必须 <300000（严格小于 5 分钟）、pollMs < maxGap、缺 stateFile 报错；默认值合理", () => {
  const dir = tmpDir();
  try {
    const sf = path.join(dir, "a.json");
    assert.throws(() => createWatchdog({}), (e) => e.code === "INVALID_OPTIONS");
    assert.throws(() => createWatchdog({ stateFile: sf, maxGapMs: 300000 }), (e) => e.code === "INVALID_OPTIONS" && /严格小于/.test(e.message));
    assert.throws(() => createWatchdog({ stateFile: sf, maxGapMs: 300001 }), (e) => e.code === "INVALID_OPTIONS");
    assert.throws(() => createWatchdog({ stateFile: sf, maxGapMs: 0 }), (e) => e.code === "INVALID_OPTIONS");
    assert.throws(() => createWatchdog({ stateFile: sf, maxGapMs: -1 }), (e) => e.code === "INVALID_OPTIONS");
    assert.throws(() => createWatchdog({ stateFile: sf, maxGapMs: 100000, pollMs: 100000 }), (e) => e.code === "INVALID_OPTIONS" && /pollMs/.test(e.message));
    const wd = createWatchdog({ stateFile: sf });
    assert.equal(wd.maxGapMs, 240000); // 默认间隔 <300000
    assert.equal(wd.pollMs, 60000);
    const wd2 = createWatchdog({ stateFile: sf, maxGapMs: 299999 });
    assert.equal(wd2.pollMs, 60000);
    const wd3 = createWatchdog({ stateFile: sf, maxGapMs: 50000 });
    assert.equal(wd3.pollMs, 49999); // 默认 pollMs = min(60000, maxGap-1)
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("K1+K6 arm：等 spawn 确认＋核身份＋原子写状态（无 tmp 残留）＋spawn caffeinate -dims -t <ttl> detached＋unref", async () => {
  const dir = tmpDir();
  try {
    const stateFile = path.join(dir, "watchdog-state.json");
    const clock = makeClock();
    const proc = makeProc();
    proc.cmdlines[1000] = "Fri Nov 28 02:50:01 2026 /usr/bin/caffeinate -dims -t 600";
    proc.spawnEventDelay = 1; // 走 once('spawn') 事件路径
    const wd = createWatchdog({ stateFile, deps: makeProcDeps(proc, clock), ttlSeconds: 600 });
    const r = await wd.arm();
    assert.equal(r.pid, 1000);
    assert.equal(r.clock, "ok");
    assert.match(r.identity, /^Fri Nov 28/);
    assert.deepEqual(proc.spawns, [{ cmd: "/usr/bin/caffeinate", args: ["-dims", "-t", "600"], opts: { detached: true, stdio: "ignore" } }]); // 绝对路径，不靠 PATH
    assert.deepEqual(proc.unrefed, [1000]);
    const state = JSON.parse(fs.readFileSync(stateFile, "utf8"));
    assert.equal(state.armedAt, 0);
    assert.equal(state.dueAt, 240000);
    assert.equal(state.pollMs, 60000);
    assert.equal(state.maxGapMs, 240000);
    assert.equal(state.caffeinatePid, 1000);
    assert.match(state.caffeinateIdentity, /\/usr\/bin\/caffeinate -dims -t 600$/);
    assert.equal(state.ttlSeconds, 600);
    assert.equal(state.violations, 0);
    assert.equal(state.lastCheckWallMs, 0);
    assert.equal(state.lastCheckMonoMs, 0);
    assert.equal(state.lastCheckAwakeMs, 0);
    assert.deepEqual(fs.readdirSync(dir), ["watchdog-state.json"]); // 临时文件已 rename，无残留
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("K6 ttl＝等待预算＋余量；显式 ttlSeconds 优先", async () => {
  const dir = tmpDir();
  try {
    const proc = makeProc();
    const wd = createWatchdog({ stateFile: path.join(dir, "a.json"), deps: makeProcDeps(proc, makeClock()), waitBudgetSeconds: 300 });
    assert.equal(wd.ttlSeconds, 900); // 300＋默认余量 600
    const wd2 = createWatchdog({ stateFile: path.join(dir, "b.json"), deps: makeProcDeps(proc, makeClock()), waitBudgetSeconds: 300, marginSeconds: 60 });
    assert.equal(wd2.ttlSeconds, 360);
    const wd3 = createWatchdog({ stateFile: path.join(dir, "c.json"), deps: makeProcDeps(proc, makeClock()), ttlSeconds: 42, waitBudgetSeconds: 300 });
    assert.equal(wd3.ttlSeconds, 42);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("K1 启动失败的三种形态（同步抛错／异步 error 事件／无 pid）：抛 CAFFEINATE_START_FAILED；不写「已启动」的状态", async () => {
  const dir = tmpDir();
  try {
    // 同步抛错
    const p1 = makeProc(); p1.spawnError = new Error("boom");
    const wd1 = createWatchdog({ stateFile: path.join(dir, "a.json"), deps: makeProcDeps(p1, makeClock()) });
    await rejectsCode(wd1.arm(), "CAFFEINATE_START_FAILED", (err) => {
      assert.match(err.detail.spawnError, /boom/);
    });
    assert.equal(fs.readdirSync(dir).length, 0, "没起来就不写状态");
    // 异步 error 事件（操作系统层面的 ENOENT 走这条路）
    const p2 = makeProc(); p2.spawnErrorEvent = Object.assign(new Error("spawn caffeinate ENOENT"), { code: "ENOENT" });
    const wd2 = createWatchdog({ stateFile: path.join(dir, "b.json"), deps: makeProcDeps(p2, makeClock()) });
    await rejectsCode(wd2.arm(), "CAFFEINATE_START_FAILED", (err) => {
      assert.equal(err.detail.spawnErrorCode, "ENOENT");
    });
    assert.equal(fs.readdirSync(dir).length, 0);
    // spawn 没返回 pid
    const p3 = makeProc(); p3.spawnPid = null;
    const wd3 = createWatchdog({ stateFile: path.join(dir, "c.json"), deps: makeProcDeps(p3, makeClock()) });
    await rejectsCode(wd3.arm(), "CAFFEINATE_START_FAILED");
    assert.equal(fs.readdirSync(dir).length, 0);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("K1 起来了但核不了身份：抛 CAFFEINATE_IDENTITY_UNCONFIRMED；对刚起的子进程尝试收尾；不登记", async () => {
  const dir = tmpDir();
  try {
    const proc = makeProc(); // cmdlines 空 → identityOf null
    const wd = createWatchdog({ stateFile: path.join(dir, "a.json"), deps: makeProcDeps(proc, makeClock()) });
    await rejectsCode(wd.arm(), "CAFFEINATE_IDENTITY_UNCONFIRMED", (err) => {
      assert.equal(err.detail.pid, 1000);
      assert.equal(err.detail.identity, null);
    });
    assert.equal(fs.readdirSync(dir).length, 0, "不登记");
    assert.deepEqual(proc.kills, [[1000, "SIGTERM(child)"]], "尝试收掉刚起的子进程");
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("K5 arm 收尾上一轮残留：活着且身份一致才 kill；身份对不上＝pid 被复用不杀；探测不了／收不掉 → 停下来不覆盖", async () => {
  const dir = tmpDir();
  try {
    const mk = (patch) => {
      const sf = path.join(dir, Math.random().toString(36).slice(2) + ".json");
      seedState(sf, patch);
      return sf;
    };
    // 活着＋身份一致 → 先收尾再起自己的
    const sf1 = mk({ caffeinatePid: 999, caffeinateIdentity: "Thu Nov 27 00:00:00 2026 /usr/bin/caffeinate -dims -t 600" });
    const p1 = makeProc(); p1.alive.add(999); p1.cmdlines[999] = "Thu Nov 27 00:00:00 2026 /usr/bin/caffeinate -dims -t 600"; p1.cmdlines[1000] = "Thu Nov 27 00:00:01 2026 /usr/bin/caffeinate -dims -t 600";
    const wd1 = createWatchdog({ stateFile: sf1, deps: makeProcDeps(p1, makeClock()) });
    const r1 = await wd1.arm();
    assert.deepEqual(p1.kills, [[999, "SIGTERM"]]);
    assert.equal(r1.pid, 1000);
    // 活着但身份对不上（pid 被复用）→ 不 kill，直接覆盖
    const sf2 = mk({ caffeinatePid: 999, caffeinateIdentity: "Thu Nov 27 00:00:00 2026 /usr/bin/caffeinate -dims -t 600" });
    const p2 = makeProc(); p2.alive.add(999); p2.cmdlines[999] = "别的进程"; p2.cmdlines[1000] = "Thu Nov 27 00:00:01 2026 /usr/bin/caffeinate -dims -t 600";
    const wd2 = createWatchdog({ stateFile: sf2, deps: makeProcDeps(p2, makeClock()) });
    await wd2.arm();
    assert.deepEqual(p2.kills, []);
    // 已退出 → 不 kill
    const sf3 = mk({ caffeinatePid: 999 });
    const p3 = makeProc(); p3.cmdlines[1000] = "Thu Nov 27 00:00:01 2026 /usr/bin/caffeinate -dims -t 600";
    const wd3 = createWatchdog({ stateFile: sf3, deps: makeProcDeps(p3, makeClock()) });
    await wd3.arm();
    assert.deepEqual(p3.kills, []);
    // 探测不了（probe unknown）→ STALE_STOP_UNCONFIRMED，不起第二个
    const sf4 = mk({ caffeinatePid: 999 });
    const p4 = makeProc(); p4.probeMode = "unknown";
    const wd4 = createWatchdog({ stateFile: sf4, deps: makeProcDeps(p4, makeClock()) });
    await rejectsCode(wd4.arm(), "STALE_STOP_UNCONFIRMED", (err) => { assert.equal(err.detail.how, "probe-unknown"); });
    // 身份读不到 → uncertain
    const sf5 = mk({ caffeinatePid: 999 });
    const p5 = makeProc(); p5.alive.add(999); p5.cmdlines[999] = null;
    const wd5 = createWatchdog({ stateFile: sf5, deps: makeProcDeps(p5, makeClock()) });
    await rejectsCode(wd5.arm(), "STALE_STOP_UNCONFIRMED", (err) => { assert.equal(err.detail.how, "identity-unreadable"); });
    // SIGTERM 发了但没确认退出 → STALE_KILL_FAILED
    const sf6 = mk({ caffeinatePid: 999 });
    const p6 = makeProc(); p6.alive.add(999); p6.cmdlines[999] = "Thu Nov 27 00:00:00 2026 /usr/bin/caffeinate -dims -t 600"; p6.killLeavesAlive = true;
    const wd6 = createWatchdog({ stateFile: sf6, deps: makeProcDeps(p6, makeClock(), { releaseAttempts: 2, releasePollMs: 1 }) });
    await rejectsCode(wd6.arm(), "STALE_KILL_FAILED", (err) => { assert.equal(err.detail.how, "sigterm-unconfirmed"); });
    // 状态文件损坏 → 现场保留，不覆盖
    const sf7 = mk({});
    fs.writeFileSync(sf7, "not-json{");
    const p7 = makeProc(); p7.cmdlines[1000] = "Thu Nov 27 00:00:01 2026 /usr/bin/caffeinate -dims -t 600";
    const wd7 = createWatchdog({ stateFile: sf7, deps: makeProcDeps(p7, makeClock()) });
    await rejectsCode(wd7.arm(), "STATE_FILE_CORRUPT");
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("K2 按时（严格小于上限）：late:false、gapMs 正确、dueAt 重置、lastCheck 记录三套间隔", async () => {
  const dir = tmpDir();
  try {
    const stateFile = path.join(dir, "a.json");
    seedState(stateFile, { lastCheckWallMs: 0, lastCheckMonoMs: 0, lastCheckAwakeMs: 0 });
    const clock = makeClock();
    clock.advance(239999); // 恰好差 1ms 到上限
    const proc = makeProc(); proc.alive.add(999); proc.cmdlines[999] = "Thu Nov 27 00:00:00 2026 /usr/bin/caffeinate -dims -t 600";
    const wd = createWatchdog({ stateFile, deps: makeProcDeps(proc, clock) });
    const r = await wd.checkIn();
    assert.equal(r.late, false);
    assert.equal(r.clockSkew, false);
    assert.equal(r.caffeinate, "alive");
    assert.equal(r.gapMs, 239999);
    assert.equal(r.violations, 0);
    const state = JSON.parse(fs.readFileSync(stateFile, "utf8"));
    assert.equal(state.dueAt, clock.wall + 240000);
    assert.equal(state.lastCheck.gapMs, 239999);
    assert.equal(state.lastCheck.caffeinate, "alive");
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("K2 恰好等于上限也算迟到（T5 严格小于）；超限记 overByMs；违规累计并写回", async () => {
  const dir = tmpDir();
  try {
    const stateFile = path.join(dir, "a.json");
    seedState(stateFile, { lastCheckWallMs: 0, lastCheckMonoMs: 0, lastCheckAwakeMs: 0, violations: 2 });
    const clock = makeClock();
    clock.advance(240000); // 恰好等于上限
    const proc = makeProc(); proc.alive.add(999); proc.cmdlines[999] = "Thu Nov 27 00:00:00 2026 /usr/bin/caffeinate -dims -t 600";
    const wd = createWatchdog({ stateFile, deps: makeProcDeps(proc, clock) });
    const r = await wd.checkIn();
    assert.equal(r.late, true);
    assert.equal(r.overByMs, 0);
    assert.equal(r.violations, 3);
    // 超限
    const stateFile2 = path.join(dir, "b.json");
    seedState(stateFile2, { lastCheckWallMs: 0, lastCheckMonoMs: 0, lastCheckAwakeMs: 0 });
    const clock2 = makeClock(); clock2.advance(240001);
    const wd2 = createWatchdog({ stateFile: stateFile2, deps: makeProcDeps(makeProc(), clock2) });
    const r2 = await wd2.checkIn();
    assert.equal(r2.late, true);
    assert.equal(r2.overByMs, 1);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("K3 时钟三态：mono 与墙钟对不上 → 迟到；awake 与 mono 对不上（睡过）→ 迟到；读不到时钟 → 未能证实按时也算迟到", async () => {
  const dir = tmpDir();
  try {
    const mk = (patch, extraDeps) => {
      const sf = path.join(dir, Math.random().toString(36).slice(2) + ".json");
      seedState(sf, { lastCheckWallMs: 0, lastCheckMonoMs: 0, lastCheckAwakeMs: 0, ...patch });
      const clock = makeClock();
      clock.advance(60000);
      const proc = makeProc(); proc.alive.add(999); proc.cmdlines[999] = "Thu Nov 27 00:00:00 2026 /usr/bin/caffeinate -dims -t 600";
      return createWatchdog({ stateFile: sf, deps: makeProcDeps(proc, clock, extraDeps) });
    };
    // mono 走得比墙钟慢（墙钟被拨动）→ skew
    const wd1 = mk({}, { readClock: async () => ({ monoMs: 60000, awakeMs: 60000 }) });
    // 上面 clock.advance(60000) 让墙钟也走了 60000：mono 与墙钟一致 → 这里先跑一个正常对照
    const r1 = await wd1.checkIn();
    assert.equal(r1.late, false);
    // mono 与墙钟差 20 秒
    const wd2 = mk({}, { readClock: async () => ({ monoMs: 40000, awakeMs: 40000 }) });
    const r2 = await wd2.checkIn();
    assert.equal(r2.clockSkew, true);
    assert.equal(r2.late, true);
    // awake 与 mono 差 20 秒（睡过）
    const wd3 = mk({}, { readClock: async () => ({ monoMs: 60000, awakeMs: 40000 }) });
    const r3 = await wd3.checkIn();
    assert.equal(r3.clockSkew, true);
    assert.equal(r3.late, true);
    assert.equal(r3.awakeGapMs, 40000);
    // 读不到时钟 → clockSkew null＝未能证实按时
    const wd4 = mk({}, { readClock: async () => null });
    const r4 = await wd4.checkIn();
    assert.equal(r4.clockSkew, null);
    assert.equal(r4.late, true);
    // 有 mono 基线但没有 awake 基线（旧版状态文件写过 mono、没写过 awake）：交叉核对做不了 → 迟到。
    // 时间取小值（mono 5 秒）——大值会撞上 null 强转 0 后的第三条判定，分不出守卫是否在。
    const sf5 = path.join(dir, "mono-only.json");
    seedState(sf5, { lastCheckWallMs: 0, lastCheckMonoMs: 0, lastCheckAwakeMs: null });
    const clock5 = makeClock(); clock5.advance(5000);
    const proc5 = makeProc(); proc5.alive.add(999); proc5.cmdlines[999] = "Thu Nov 27 00:00:00 2026 /usr/bin/caffeinate -dims -t 600";
    const r5 = await createWatchdog({ stateFile: sf5, deps: makeProcDeps(proc5, clock5, { readClock: async () => ({ monoMs: 5000, awakeMs: 5000 }) }) }).checkIn();
    assert.equal(r5.clockSkew, true);
    assert.equal(r5.late, true);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("K2b 签到核验防休眠进程：gone／unknown／replaced／unverified 都显式报告并计违规；身份一致才报 alive", async () => {
  const dir = tmpDir();
  try {
    const mk = (patch, procPatch) => {
      const sf = path.join(dir, Math.random().toString(36).slice(2) + ".json");
      seedState(sf, { lastCheckWallMs: 0, lastCheckMonoMs: 0, lastCheckAwakeMs: 0, ...patch });
      const clock = makeClock();
      clock.advance(1000);
      const proc = makeProc();
      proc.alive.add(999);
      proc.cmdlines[999] = "Thu Nov 27 00:00:00 2026 /usr/bin/caffeinate -dims -t 600";
      Object.assign(proc, procPatch);
      return createWatchdog({ stateFile: sf, deps: makeProcDeps(proc, clock) });
    };
    const r1 = await mk({}).checkIn();
    assert.equal(r1.caffeinate, "alive");
    const r2 = await mk({}, { alive: new Set() }).checkIn(); // 进程没了
    assert.equal(r2.caffeinate, "gone");
    assert.equal(r2.late, true);
    assert.equal(r2.caffeinateGone, true);
    const r3 = await mk({}, { probeMode: "unknown" }).checkIn();
    assert.equal(r3.caffeinate, "unknown");
    assert.equal(r3.late, true);
    const r4 = await mk({}, { cmdlines: { 999: "别的进程" } }).checkIn();
    assert.equal(r4.caffeinate, "replaced");
    assert.equal(r4.late, true);
    // 状态里没有身份记录（旧版状态文件）→ unverified，不当成「被替换」也不当成「活着」
    const sf5 = path.join(dir, "no-ident.json");
    seedState(sf5, { caffeinateIdentity: undefined, lastCheckWallMs: 0, lastCheckMonoMs: null, lastCheckAwakeMs: null });
    const clock5 = makeClock(); clock5.advance(1000);
    const proc5 = makeProc(); proc5.alive.add(999); proc5.cmdlines[999] = "Thu Nov 27 00:00:00 2026 /usr/bin/caffeinate -dims -t 600";
    const r5 = await createWatchdog({ stateFile: sf5, deps: makeProcDeps(proc5, clock5) }).checkIn();
    assert.equal(r5.caffeinate, "unverified");
    assert.equal(r5.late, true);
    assert.equal(r5.clockSkew, null); // 旧状态没有单调钟基线 → 未能证实按时
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("K2 状态文件三态：缺失／不是 JSON／不是对象或缺字段 → 各自显式报错，不当成空状态", async () => {
  const dir = tmpDir();
  try {
    const missing = path.join(dir, "none.json");
    const wd1 = createWatchdog({ stateFile: missing, deps: makeProcDeps(makeProc(), makeClock()) });
    await rejectsCode(wd1.checkIn(), "STATE_FILE_MISSING");
    // 不是 JSON
    const corrupt = path.join(dir, "corrupt.json");
    fs.writeFileSync(corrupt, "{not json");
    const wd2 = createWatchdog({ stateFile: corrupt, deps: makeProcDeps(makeProc(), makeClock()) });
    await rejectsCode(wd2.checkIn(), "STATE_FILE_CORRUPT");
    // 是 JSON 但不是对象
    const arr = path.join(dir, "arr.json");
    fs.writeFileSync(arr, "[1,2]");
    const wd3 = createWatchdog({ stateFile: arr, deps: makeProcDeps(makeProc(), makeClock()) });
    await rejectsCode(wd3.checkIn(), "STATE_FILE_CORRUPT");
    // 对象但缺字段
    const bad = path.join(dir, "bad.json");
    fs.writeFileSync(bad, JSON.stringify({ foo: 1 }));
    const wd4 = createWatchdog({ stateFile: bad, deps: makeProcDeps(makeProc(), makeClock()) });
    await rejectsCode(wd4.checkIn(), "STATE_FILE_CORRUPT");
    // 读不了（路径是个目录）≠ 不存在
    const dirAsFile = path.join(dir, "adir.json");
    fs.mkdirSync(dirAsFile);
    const wd5 = createWatchdog({ stateFile: dirAsFile, deps: makeProcDeps(makeProc(), makeClock()) });
    await rejectsCode(wd5.checkIn(), "STATE_FILE_UNREADABLE");
    await rejectsCode(wd5.release(), "STATE_FILE_UNREADABLE"); // 读不了现场就下不了结论，原样抛出
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("K4 release 确认路径：SIGTERM → 轮询到退出 → 清 pid；already-gone／pid 被复用都不杀", async () => {
  const dir = tmpDir();
  try {
    // SIGTERM 后确认退出
    const sf1 = path.join(dir, "a.json");
    seedState(sf1, {});
    const p1 = makeProc(); p1.alive.add(999); p1.cmdlines[999] = "Thu Nov 27 00:00:00 2026 /usr/bin/caffeinate -dims -t 600";
    const wd1 = createWatchdog({ stateFile: sf1, deps: makeProcDeps(p1, makeClock()) });
    const r1 = await wd1.release();
    assert.deepEqual(r1, { stopped: true, pid: 999, how: "sigterm-confirmed" });
    assert.deepEqual(p1.kills, [[999, "SIGTERM"]]);
    const s1 = JSON.parse(fs.readFileSync(sf1, "utf8"));
    assert.equal(s1.caffeinatePid, null);
    assert.equal(s1.release.how, "sigterm-confirmed");
    // already-gone
    const sf2 = path.join(dir, "b.json");
    seedState(sf2, {});
    const wd2 = createWatchdog({ stateFile: sf2, deps: makeProcDeps(makeProc(), makeClock()) });
    const r2 = await wd2.release();
    assert.equal(r2.stopped, true);
    assert.equal(r2.how, "already-gone");
    // pid 被复用（身份对不上）→ 不杀
    const sf3 = path.join(dir, "c.json");
    seedState(sf3, {});
    const p3 = makeProc(); p3.alive.add(999); p3.cmdlines[999] = "别的进程";
    const wd3 = createWatchdog({ stateFile: sf3, deps: makeProcDeps(p3, makeClock()) });
    const r3 = await wd3.release();
    assert.equal(r3.stopped, true);
    assert.equal(r3.how, "pid-reused");
    assert.deepEqual(p3.kills, [], "身份对不上绝不杀");
    // 状态里没有 pid
    const sf4 = path.join(dir, "d.json");
    seedState(sf4, { caffeinatePid: null });
    const wd4 = createWatchdog({ stateFile: sf4, deps: makeProcDeps(makeProc(), makeClock()) });
    const r4 = await wd4.release();
    assert.deepEqual(r4, { stopped: true, pid: null, note: r4.note });
    // 状态文件不存在
    const wd5 = createWatchdog({ stateFile: path.join(dir, "none.json"), deps: makeProcDeps(makeProc(), makeClock()) });
    const r5 = await wd5.release();
    assert.equal(r5.stopped, true);
    assert.equal(r5.pid, null);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("K4 release 失败路径：杀不掉／没确认退出 → stopped:false 且 PID 与状态保留；探测不了／身份核不了 → 抛 RELEASE_UNCONFIRMED 且 PID 保留", async () => {
  const dir = tmpDir();
  try {
    // SIGTERM 发了但进程没退
    const sf1 = path.join(dir, "a.json");
    seedState(sf1, {});
    const p1 = makeProc(); p1.alive.add(999); p1.cmdlines[999] = "Thu Nov 27 00:00:00 2026 /usr/bin/caffeinate -dims -t 600"; p1.killLeavesAlive = true;
    const wd1 = createWatchdog({ stateFile: sf1, deps: makeProcDeps(p1, makeClock(), { releaseAttempts: 3, releasePollMs: 1 }) });
    const r1 = await wd1.release();
    assert.deepEqual(r1, { stopped: false, pid: 999, how: "sigterm-unconfirmed" });
    const s1 = JSON.parse(fs.readFileSync(sf1, "utf8"));
    assert.equal(s1.caffeinatePid, 999, "PID 必须保留——这是唯一能重试/人工收尾的凭据");
    assert.equal(s1.release.stopped, false);
    // kill 系统调用失败
    const sf2 = path.join(dir, "b.json");
    seedState(sf2, {});
    const p2 = makeProc(); p2.alive.add(999); p2.cmdlines[999] = "Thu Nov 27 00:00:00 2026 /usr/bin/caffeinate -dims -t 600"; p2.killError = Object.assign(new Error("EPERM"), { code: "EPERM" });
    const wd2 = createWatchdog({ stateFile: sf2, deps: makeProcDeps(p2, makeClock()) });
    const r2 = await wd2.release();
    assert.equal(r2.stopped, false);
    assert.equal(r2.how, "kill-failed:EPERM");
    assert.equal(JSON.parse(fs.readFileSync(sf2, "utf8")).caffeinatePid, 999);
    // 探测不了（unknown）→ 抛错，PID 保留
    const sf3 = path.join(dir, "c.json");
    seedState(sf3, {});
    const p3 = makeProc(); p3.probeMode = "unknown";
    const wd3 = createWatchdog({ stateFile: sf3, deps: makeProcDeps(p3, makeClock()) });
    await rejectsCode(wd3.release(), "RELEASE_UNCONFIRMED", (err) => { assert.equal(err.detail.how, "probe-unknown"); });
    assert.equal(JSON.parse(fs.readFileSync(sf3, "utf8")).caffeinatePid, 999);
    // 身份读不到 → 抛错，PID 保留
    const sf4 = path.join(dir, "d.json");
    seedState(sf4, {});
    const p4 = makeProc(); p4.alive.add(999); p4.cmdlines[999] = null;
    const wd4 = createWatchdog({ stateFile: sf4, deps: makeProcDeps(p4, makeClock()) });
    await rejectsCode(wd4.release(), "RELEASE_UNCONFIRMED", (err) => { assert.equal(err.detail.how, "identity-unreadable"); });
    assert.equal(JSON.parse(fs.readFileSync(sf4, "utf8")).caffeinatePid, 999);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("K7 withWatchdog：全程收口；fn 抛错仍 release；release 假成功（stopped:false）当失败；release 抛错不吞", async () => {
  const dir = tmpDir();
  try {
    // 正常路径
    const sf1 = path.join(dir, "a.json");
    const p1 = makeProc(); p1.alive.add(1000); p1.cmdlines[1000] = "Thu Nov 27 00:00:00 2026 /usr/bin/caffeinate -dims -t 600";
    const deps1 = makeProcDeps(p1, makeClock());
    const out1 = await withWatchdog(
      createWatchdog({ stateFile: sf1, deps: deps1 }),
      async () => 42,
      { deps: deps1 } // 信号收尾也走同一套假总线（不传就装到真进程上）
    );
    assert.equal(out1, 42);
    assert.deepEqual(p1.kills, [[1000, "SIGTERM"]]);
    assert.equal(JSON.parse(fs.readFileSync(sf1, "utf8")).caffeinatePid, null);
    assert.deepEqual(p1.signals.SIGINT, [], "withWatchdog 返回后拦截器已卸下（宿主处理器已装回）");
    // 正常路径 release 失败（stopped:false）：拦截器保留、宿主不恢复、PID 保留（LEAD 四审 P1）
    const sf6 = path.join(dir, "f.json");
    const p6 = makeProc(); p6.alive.add(1000); p6.cmdlines[1000] = "Thu Nov 27 00:00:00 2026 /usr/bin/caffeinate -dims -t 600"; p6.killLeavesAlive = true;
    const deps6 = makeProcDeps(p6, makeClock(), { releaseAttempts: 2, releasePollMs: 1 });
    await rejectsCode(
      withWatchdog(createWatchdog({ stateFile: sf6, deps: deps6 }), async () => "不该拿到这个", { deps: deps6 }),
      "RELEASE_UNCONFIRMED"
    );
    assert.equal(JSON.parse(fs.readFileSync(sf6, "utf8")).caffeinatePid, 1000, "PID 保留");
    assert.equal(p6.signals.SIGINT.length, 1, "拦截器保留（后续信号不绕过模块清理）");
    assert.deepEqual(p6.reraised || [], [], "不转发默认信号");
    // fn 抛错仍 release，fn 的错为主
    const sf2 = path.join(dir, "b.json");
    const p2 = makeProc(); p2.cmdlines[1000] = "Thu Nov 27 00:00:00 2026 /usr/bin/caffeinate -dims -t 600";
    await assert.rejects(
      withWatchdog(createWatchdog({ stateFile: sf2, deps: makeProcDeps(p2, makeClock()) }), async () => { throw new Error("fn 炸了"); }, { deps: makeProcDeps(p2, makeClock()) }),
      /fn 炸了/
    );
    assert.deepEqual(p2.kills, [[1000, "SIGTERM"]]);
    // release 假成功（stopped:false）→ RELEASE_UNCONFIRMED，不返回 fn 的正常结果
    const sf3 = path.join(dir, "c.json");
    const p3 = makeProc(); p3.alive.add(1000); p3.cmdlines[1000] = "Thu Nov 27 00:00:00 2026 /usr/bin/caffeinate -dims -t 600"; p3.killLeavesAlive = true;
    await rejectsCode(
      withWatchdog(createWatchdog({ stateFile: sf3, deps: makeProcDeps(p3, makeClock(), { releaseAttempts: 2, releasePollMs: 1 }) }), async () => "不该拿到这个", { deps: makeProcDeps(p3, makeClock(), { releaseAttempts: 2, releasePollMs: 1 }) }),
      "RELEASE_UNCONFIRMED"
    );
    // release 抛错（探测不了）且 fn 也抛错：fn 的错为主，release 的错挂 suppressed
    const sf4 = path.join(dir, "d.json");
    const p4 = makeProc(); p4.alive.add(1000); p4.cmdlines[1000] = "Thu Nov 27 00:00:00 2026 /usr/bin/caffeinate -dims -t 600"; p4.probeMode = "unknown";
    await assert.rejects(
      withWatchdog(createWatchdog({ stateFile: sf4, deps: makeProcDeps(p4, makeClock()) }), async () => { throw new Error("fn 的错"); }, { deps: makeProcDeps(p4, makeClock()) }),
      (err) => {
        assert.ok(/fn 的错/.test(err.message), "fn 的错应为主：" + err.message);
        assert.equal(err.suppressed.length, 1);
        assert.equal(err.suppressed[0].code, "RELEASE_UNCONFIRMED");
        return true;
      }
    );
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("信号路径：SIGINT／SIGTERM 到达 → 先精确收尾自己的 caffeinate → 交回控制权（有宿主处理器就调用，没有就重发默认行为）", async () => {
  const dir = tmpDir();
  try {
    // 没有宿主处理器：release 后重发同一信号（reraise）
    const sf1 = path.join(dir, "a.json");
    seedState(sf1, { caffeinatePid: 999 });
    const p1 = makeProc(); p1.alive.add(999); p1.cmdlines[999] = "Thu Nov 27 00:00:00 2026 /usr/bin/caffeinate -dims -t 600";
    const wd1 = createWatchdog({ stateFile: sf1, deps: makeProcDeps(p1, makeClock()) });
    const deps1 = makeProcDeps(p1, makeClock());
    const cleanup1 = installSignalCleanup(wd1, { deps: deps1 });
    assert.deepEqual(cleanup1.signals, ["SIGINT", "SIGTERM"]);
    assert.deepEqual(p1.signals.SIGINT.length, 1); // 我的处理器装上了，宿主的（0 个）被移走
    cleanup1.fired.then(() => {}); // 触发
    deps1.callListener(p1.signals.SIGINT[0], "SIGINT");
    await cleanup1.state.done;
    assert.equal(cleanup1.state.signal, "SIGINT");
    assert.equal(cleanup1.state.releaseResult.stopped, true);
    assert.deepEqual(p1.kills, [[999, "SIGTERM"]]);
    assert.deepEqual(p1.reraised, ["SIGINT"]);
    assert.deepEqual(p1.signals.SIGINT, [], "收尾完成后我的处理器已卸下");
    // 有宿主处理器：装回并代为调用，不重发默认行为。顺序也要对：release 确认完成后宿主才被调用。
    const sf2 = path.join(dir, "b.json");
    seedState(sf2, { caffeinatePid: 999 });
    const p2 = makeProc();
    p2.cmdlines[999] = "Thu Nov 27 00:00:00 2026 /usr/bin/caffeinate -dims -t 600";
    p2.cmdlines[1000] = "Thu Nov 27 00:00:01 2026 /usr/bin/caffeinate -dims -t 600";
    p2.order = [];
    const wd2 = createWatchdog({ stateFile: sf2, deps: makeProcDeps(p2, makeClock()) });
    const origRelease2 = wd2.release.bind(wd2);
    wd2.release = async () => { const r = await origRelease2(); p2.order.push("release-done"); return r; };
    p2.signals.SIGTERM = [() => p2.order.push("host")]; // 宿主自己的
    const deps2 = makeProcDeps(p2, makeClock());
    const cleanup2 = installSignalCleanup(wd2, { deps: deps2 });
    deps2.callListener(p2.signals.SIGTERM[0], "SIGTERM"); // 触发我装的处理器
    await cleanup2.state.done;
    assert.equal(p2.hostCalled !== undefined || p2.order.includes("host"), true, "宿主处理器被原样调用");
    assert.deepEqual(p2.order, ["release-done", "host"], "release 确认完成后宿主处理器才被调用");
    assert.deepEqual(p2.reraised || [], [], "没重发默认行为");
    assert.equal(p2.signals.SIGTERM.length, 1, "宿主处理器已装回");
    // 重复触发忽略：收尾期间第二个信号被拦截器吞掉，release 只跑一次
    const sf3 = path.join(dir, "c.json");
    seedState(sf3, { caffeinatePid: 999, caffeinateIdentity: "Thu Nov 27 00:00:00 2026 /usr/bin/caffeinate -dims -t 600" });
    const p3 = makeProc(); p3.alive.add(999); p3.cmdlines[999] = "Thu Nov 27 00:00:00 2026 /usr/bin/caffeinate -dims -t 600";
    const wd3 = createWatchdog({ stateFile: sf3, deps: makeProcDeps(p3, makeClock()) });
    const deps3 = makeProcDeps(p3, makeClock());
    const cleanup5 = installSignalCleanup(wd3, { deps: deps3 });
    cleanup5.fired.then(() => {});
    const h5 = p3.signals.SIGINT[0];
    deps3.callListener(h5, "SIGINT");
    deps3.callListener(h5, "SIGINT"); // 第二次：拦截器必须吞掉
    await cleanup5.state.done;
    assert.deepEqual(p3.kills, [[999, "SIGTERM"]], "release 只做一次");
    // release 未确认退出：拦截器保留、宿主不被调用、信号不转发（LEAD 三审 P1——不能把清理尝试当清理成功）
    const sf4 = path.join(dir, "d.json");
    seedState(sf4, { caffeinatePid: 999 });
    const p4 = makeProc(); p4.alive.add(999); p4.cmdlines[999] = "Thu Nov 27 00:00:00 2026 /usr/bin/caffeinate -dims -t 600"; p4.killLeavesAlive = true;
    const wd4 = createWatchdog({ stateFile: sf4, deps: makeProcDeps(p4, makeClock(), { releaseAttempts: 2, releasePollMs: 1 }) });
    const deps4 = makeProcDeps(p4, makeClock());
    const cleanup6 = installSignalCleanup(wd4, { deps: deps4 });
    cleanup6.fired.then(() => {});
    deps4.callListener(p4.signals.SIGINT[0], "SIGINT");
    await cleanup6.state.done;
    assert.equal(cleanup6.state.error && cleanup6.state.error.code, "RELEASE_UNCONFIRMED");
    assert.deepEqual(p4.reraised || [], [], "未确认退出就不转发信号");
    assert.equal(p4.signals.SIGINT.length, 1, "拦截器保留（现场保留）");
    // once 语义：宿主用「自摘包装器」模拟 process.once——保存与装回保留一次性语义（LEAD 三审 P1）
    const sf5 = path.join(dir, "e.json");
    seedState(sf5, { caffeinatePid: 999 });
    const p5 = makeProc();
    p5.cmdlines[999] = "Thu Nov 27 00:00:00 2026 /usr/bin/caffeinate -dims -t 600";
    p5.cmdlines[1000] = "Thu Nov 27 00:00:01 2026 /usr/bin/caffeinate -dims -t 600";
    const inner5 = () => { p5.hostOnceFired = (p5.hostOnceFired || 0) + 1; };
    const onceWrapper5 = (sig) => {
      p5.signals[sig] = p5.signals[sig].filter((x) => x !== onceWrapper5); // once：触发即自摘
      inner5();
    };
    onceWrapper5.listener = inner5; // Node raw wrapper 的形状
    p5.signals.SIGTERM = [onceWrapper5];
    const wd5 = createWatchdog({ stateFile: sf5, deps: makeProcDeps(p5, makeClock()) });
    const deps5 = makeProcDeps(p5, makeClock());
    const cleanup7 = installSignalCleanup(wd5, { deps: deps5 });
    deps5.callListener(p5.signals.SIGTERM[0], "SIGTERM");
    await cleanup7.state.done;
    assert.equal(p5.hostOnceFired, 1, "宿主 once 处理器被调用一次");
    assert.equal(p5.signals.SIGTERM.length, 0, "once 包装器触发后自摘（一次性语义保留）");
    // uninstall：我的处理器卸下、宿主的装回（安装时宿主的被收起，不是并存）
    const hostRef = p2.signals.SIGTERM[0];
    const cleanup4 = installSignalCleanup(wd2, { deps: deps2 });
    assert.equal(p2.signals.SIGTERM.length, 1);
    assert.notEqual(p2.signals.SIGTERM[0], hostRef, "安装时宿主处理器被收起");
    cleanup4.uninstall();
    assert.equal(p2.signals.SIGTERM.length, 1);
    assert.equal(p2.signals.SIGTERM[0], hostRef, "卸载后宿主处理器装回");
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("K7b withWatchdog 被信号打断：走信号路径收尾后抛 INTERRUPTED（带 release 结果）；宿主处理器装回", async () => {
  const dir = tmpDir();
  try {
    const sf = path.join(dir, "a.json");
    const clock = makeClock();
    const p = makeProc();
    p.alive.add(1000);
    p.cmdlines[1000] = "Thu Nov 27 00:00:00 2026 /usr/bin/caffeinate -dims -t 600";
    const deps = makeProcDeps(p, clock);
    const pending = rejectsCode(
      withWatchdog(
        createWatchdog({ stateFile: sf, deps }),
        async () => {
          await new Promise(() => {}); // 永不结束：等信号
        },
        { deps } // 信号收尾也走同一套假总线（不传就装到真进程上）
      ),
      "INTERRUPTED",
      (err) => {
        assert.equal(err.detail.signal, "SIGINT");
        assert.equal(err.detail.release.stopped, true);
        assert.equal(err.detail.release.pid, 1000);
      }
    );
    await new Promise((r) => setTimeout(r, 5));
    for (let i = 0; i < 100 && !(p.signals.SIGINT && p.signals.SIGINT.length); i += 1) {
      await new Promise((r) => setTimeout(r, 10)); // 等 arm＋信号处理器装好
    }
    assert.ok(p.signals.SIGINT && p.signals.SIGINT.length, "信号处理器应已装上");
    deps.callListener(p.signals.SIGINT[0], "SIGINT"); // 发信号
    await pending;
    assert.deepEqual(p.kills, [[1000, "SIGTERM"]]);
    assert.equal(JSON.parse(fs.readFileSync(sf, "utf8")).caffeinatePid, null);
    // 宿主处理器装回（本测试的假总线上没有宿主处理器 → 收尾后按默认行为重发）
    assert.deepEqual(p.reraised, ["SIGINT"]);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

// ---------- 二审判词（2026-11-29 PR 评论）要求的补充用例 ----------

test("K2c 状态里没有 caffeinate PID：签到显式报 missing 并计违规，不报健康", async () => {
  const dir = tmpDir();
  try {
    const sf = path.join(dir, "no-pid.json");
    seedState(sf, { caffeinatePid: null, lastCheckWallMs: 0, lastCheckMonoMs: 0, lastCheckAwakeMs: 0 });
    const clock = makeClock();
    clock.advance(1000);
    const r = await createWatchdog({ stateFile: sf, deps: makeProcDeps(makeProc(), clock) }).checkIn();
    assert.equal(r.caffeinate, "missing");
    assert.equal(r.caffeinateGone, true);
    assert.equal(r.late, true); // 防休眠没有在跑就是异常
    assert.equal(r.violations, 1);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("K5b 状态里没有登记身份：绝不杀——release 与 arm 都停下来交人工，PID 保留", async () => {
  const dir = tmpDir();
  try {
    // release：pid 活着、命令行含 caffeinate 签名，但状态里没登记身份 → 不杀
    const sf1 = path.join(dir, "a.json");
    seedState(sf1, { caffeinateIdentity: undefined });
    const p1 = makeProc(); p1.alive.add(999); p1.cmdlines[999] = "Thu Nov 27 00:00:00 2026 /usr/bin/caffeinate -dims -t 600";
    const wd1 = createWatchdog({ stateFile: sf1, deps: makeProcDeps(p1, makeClock()) });
    await rejectsCode(wd1.release(), "RELEASE_UNCONFIRMED", (err) => {
      assert.equal(err.detail.how, "identity-unregistered");
      assert.equal(err.detail.pid, 999);
    });
    assert.deepEqual(p1.kills, [], "没登记身份绝不杀");
    assert.equal(JSON.parse(fs.readFileSync(sf1, "utf8")).caffeinatePid, 999, "PID 保留");
    // arm 收尾残留：同样停下来，不起第二个
    const sf2 = path.join(dir, "b.json");
    seedState(sf2, { caffeinateIdentity: undefined });
    const p2 = makeProc(); p2.alive.add(999); p2.cmdlines[999] = "Thu Nov 27 00:00:00 2026 /usr/bin/caffeinate -dims -t 600"; p2.cmdlines[1000] = "Thu Nov 27 00:00:01 2026 /usr/bin/caffeinate -dims -t 600";
    const wd2 = createWatchdog({ stateFile: sf2, deps: makeProcDeps(p2, makeClock()) });
    await rejectsCode(wd2.arm(), "STALE_STOP_UNCONFIRMED", (err) => {
      assert.equal(err.detail.how, "identity-unregistered");
    });
    assert.deepEqual(p2.kills, []);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("W2d 锚点对抗：基线后插入前 80 字相同、后缀不同的用户消息 → anchorMismatch，不认领它的回复", async () => {
  const clock = makeClock();
  const page = replyPage([{ role: "U", body: MSG }, { role: "A", body: "旧回复" }]);
  const anchor = { userText: MSG, userTurns: 1 };
  page.afterEvaluate = () => {
    if (page.reads >= 3) {
      // 插话者发了一条前 80 字相同、后缀不同的消息＋一条回复
      page.thread.push(turnBlock(page, "U", MSG.slice(0, 80) + "（插话者的后缀完全不同）"));
      page.thread.push(turnBlock(page, "A", "插话者的回复"));
    }
    clock.advance(2);
  };
  const r = await waitForReply(makeTab(page), { maxMs: 1000, stepMs: 10, anchor },
                               { monotonicNow: () => clock.t, sleep: async (ms) => clock.advance(ms) });
  assert.equal(r.done, false);
  assert.equal(r.reason, "anchorMismatch"); // 80 字前缀碰撞被全文锚点识破
});

test("发送锁并发竞争：过期锁被多个发送者同时接管时，最多一个得手（持有者不撒手）", async () => {
  const dir = tmpDir();
  try {
    const lf = path.join(dir, "send.lock");
    fs.mkdirSync(lf);
    fs.writeFileSync(path.join(lf, "holder.json"), JSON.stringify({ token: "someone-else", at: Date.now() - 660000, pid: 1 })); // 过期锁
    const deps = { lockFile: lf, lockStaleMs: 600000, wallNow: () => Date.now(), sleep: (ms) => new Promise((r) => setTimeout(r, ms)) };
    // 8 个竞争者同时接管过期锁，赢家持锁不放：恰好一个得手
    const results = await Promise.allSettled(
      Array.from({ length: 8 }, () => acquireSendLock(deps))
    );
    const winners = results.filter((r) => r.status === "fulfilled");
    const locked = results.filter((r) => r.status === "rejected" && r.reason.code === "SEND_LOCKED");
    assert.equal(winners.length, 1, `恰好一个得手（实得 ${winners.length}）`);
    assert.equal(locked.length, 7, `其余 7 个 SEND_LOCKED（实得 ${locked.length}）`);
    assert.equal(results.filter((r) => r.status === "rejected" && r.reason.code !== "SEND_LOCKED").length, 0, "不应有别的失败形态");
    const st = JSON.parse(fs.readFileSync(path.join(lf, "holder.json"), "utf8"));
    assert.equal(st.token, winners[0].value, "锁里登记的是赢家的 token");
    // 赢家放锁后，下一个竞争者能正常拿到
    await releaseSendLock(deps, winners[0].value);
    const next = await acquireSendLock(deps);
    assert.notEqual(next, winners[0].value);
    await releaseSendLock(deps, next);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("回收权门：死门收回重占、坏 JSON 门先 unlink 再重占、新鲜门不收回（LEAD 五审判词 P2）", async () => {
  const dir = tmpDir();
  try {
    const lf = path.join(dir, "send.lock");
    const holderPath = path.join(lf, "holder.json");
    const gate = lf + ".recycle";
    const seedStale = () => {
      fs.mkdirSync(lf);
      fs.writeFileSync(holderPath, JSON.stringify({ token: "someone-else", at: Date.now() - 660000, pid: 1 }));
    };
    const acquire = () =>
      acquireSendLock({ lockFile: lf, lockStaleMs: 600000, wallNow: () => Date.now(), sleep: (ms) => new Promise((r) => setTimeout(r, 5)) });
    // 门被一个崩溃的回收者留下：内容里的 at 已死（持门进程死亡，心跳随之死）→ 收回重占成功
    seedStale();
    fs.writeFileSync(gate, JSON.stringify({ at: Date.now() - 20000, token: "dead-recycler" }));
    const token = await acquire();
    assert.equal(JSON.parse(fs.readFileSync(holderPath, "utf8")).token, token, "过期锁被接管");
    assert.equal(fs.existsSync(gate), false, "死门已被收回（放锁路径清理）");
    // 坏 JSON 门（崩溃残留）：先 unlink 再重占——只置「门没了」不删文件的话，下一轮 O_EXCL 仍然 EEXIST
    fs.rmSync(lf, { recursive: true, force: true });
    seedStale();
    fs.writeFileSync(gate, "garbage{");
    const token2 = await acquire();
    assert.equal(JSON.parse(fs.readFileSync(holderPath, "utf8")).token, token2, "坏门被清掉后接管成功");
    assert.equal(fs.existsSync(gate), false, "坏门已清、我自己的门已放");
    // 对照：新鲜门（占用者活着）→ 不收回 → 抢锁被拒
    fs.rmSync(lf, { recursive: true, force: true });
    seedStale();
    fs.writeFileSync(gate, JSON.stringify({ at: Date.now(), token: "alive-recycler" }));
    await rejectsCode(acquire(), "SEND_LOCKED");
    assert.equal(fs.existsSync(gate), true, "新鲜门不被收回");
    assert.equal(JSON.parse(fs.readFileSync(gate, "utf8")).token, "alive-recycler", "新鲜门原样保留");
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("门心跳与自身所有权：放门后 interval 全部清掉，门文件不再被复活（LEAD 五审判词 P2）", async () => {
  const dir = tmpDir();
  try {
    const lf = path.join(dir, "send.lock");
    const holderPath = path.join(lf, "holder.json");
    const gate = lf + ".recycle";
    fs.mkdirSync(lf);
    fs.writeFileSync(holderPath, JSON.stringify({ token: "someone-else", at: Date.now() - 660000, pid: 1 }));
    const token = await acquireSendLock({
      lockFile: lf,
      lockStaleMs: 600000,
      wallNow: () => Date.now(),
      sleep: (ms) => new Promise((r) => setTimeout(r, 5)),
      lockGateHeartbeatMs: 5, // 心跳调快：若有 interval 泄漏，几十毫秒内就会把门文件写回来
    });
    assert.equal(JSON.parse(fs.readFileSync(holderPath, "utf8")).token, token, "接管得手");
    await new Promise((r) => setTimeout(r, 60));
    assert.equal(fs.existsSync(gate), false, "放门后心跳已停：泄漏的 interval 会把门文件写回来");
    // 放锁之后通道仍然可用（门没有被残留心跳占住）
    await releaseSendLock({ lockFile: lf }, token);
    const next = await acquireSendLock({ lockFile: lf, lockStaleMs: 600000, wallNow: () => Date.now(), sleep: (ms) => new Promise((r) => setTimeout(r, 5)) });
    await releaseSendLock({ lockFile: lf }, next);
    assert.equal(fs.existsSync(lf), false);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

// ---------- 接管核心的确定性交错测试（可注入内存 io；真实 fs 的原语语义照 POSIX 模拟） ----------

// 极简文件世界：Map<路径, {type:"dir"} | {type:"file", content}>。rename／rm 按「前缀子树」搬／删；
// rename 的目标语义照 POSIX：目标是空目录 → 覆盖成功，目标是非空目录 → ENOTEMPTY，源不在 → ENOENT。
// hooks＝{ mkdir/read/rename/rm/write: 在对应操作前先执行（用例在里面编排别人的交错动作） }。
function makeMemIo(world, hooks = {}) {
  const errOf = (code) => Object.assign(new Error(code), { code });
  let nextIno = 1000; // 每个 in-world 目录／文件分配不同 inode：rename 保留原 ino（LEAD 七审：statSync 必须能区分旧目录与新目录）
  const isDir = (p) => world.get(p) && world.get(p).type === "dir";
  const subtree = (p) => [...world.keys()].filter((k) => k === p || k.startsWith(p + "/"));
  const nonEmpty = (p) => subtree(p).some((k) => k !== p);
  return {
    existsSync: (p) => world.has(p),
    statSync: (p) => {
      const e = world.get(p);
      if (!e) throw errOf("ENOENT");
      return { ino: e.ino ?? null, mtimeMs: 0 };
    },
    mkdirSync: (p) => {
      if (hooks.mkdir) hooks.mkdir(p);
      if (world.has(p)) throw errOf("EEXIST");
      world.set(p, { type: "dir", ino: nextIno++ });
    },
    writeFileSync: (p, content) => {
      if (hooks.write) hooks.write(p, content);
      world.set(p, { type: "file", content: String(content), ino: nextIno++ });
    },
    readFileSync: (p) => {
      if (hooks.read) hooks.read(p);
      const e = world.get(p);
      if (!e || e.type !== "file") throw errOf("ENOENT");
      return e.content;
    },
    renameSync: (from, to) => {
      if (hooks.rename) hooks.rename(from, to);
      if (!world.has(from)) throw errOf("ENOENT");
      if (world.has(to)) {
        if (!isDir(from) || !isDir(to)) throw errOf(isDir(to) ? "EISDIR" : "ENOTDIR");
        if (nonEmpty(to)) throw errOf("ENOTEMPTY"); // 对非空目录 rename 必失败：恢复路径的天然屏障
        world.delete(to); // 目标是空目录：覆盖成功
      }
      for (const k of subtree(from)) {
        world.set(to + k.slice(from.length), world.get(k));
        world.delete(k);
      }
    },
    rmSync: (p) => {
      if (hooks.rm) hooks.rm(p);
      for (const k of subtree(p)) world.delete(k);
    },
  };
}

// 世界里放一把锁：锁目录＋holder.json
function seedLock(world, lockDir, holder) {
  world.set(lockDir, { type: "dir", ino: 1 }); // seed 的旧锁目录固定 ino=1（＝LOCK_A.judgedIno）
  world.set(lockDir + "/holder.json", { type: "file", content: JSON.stringify(holder), ino: 2 });
}

// 交错用例的公共参数：A＝接管者（myContent 的 token 是 "A"），judged＝它判定时的那把过期锁
const LOCK_A = {
  lockDir: "/w/send.lock",
  trashDir: "/w/send.lock.trash.A",
  holderPath: "/w/send.lock/holder.json",
  judgedToken: "old",
  judgedAt: 340000, // 1000000 - 660000：按权威 at 判过期
  judgedIno: 1, // makeMemIo 里目录的 inode 约定（rename 不改 inode）
  lockStaleMs: 600000,
  wallNow: () => 1000000,
  myContent: JSON.stringify({ token: "A", at: 1000000, pid: 1 }),
};
const trashLeft = (world) => [...world.keys()].some((k) => k.includes(".trash."));

test("接管核心交错 a（LEAD 五审判词原交错）：A 搬走后在 mkdir 前被创建者抢位 → A 让位，恰一个持有者", () => {
  const world = new Map();
  seedLock(world, LOCK_A.lockDir, { token: "old", at: 340000, pid: 9 });
  // A 的 mkdir 钩子（暂停点）：先模拟 B 的完整恢复——世界里出现 B 的新 holder——A 恢复后 mkdir 必 EEXIST
  const io = makeMemIo(world, {
    mkdir: (p) => {
      if (p === LOCK_A.lockDir) {
        world.set(LOCK_A.lockDir, { type: "dir", ino: 200 });
        world.set(LOCK_A.holderPath, { type: "file", content: JSON.stringify({ token: "B", at: 1000000, pid: 2 }) });
      }
    },
  });
  const r = takeOverStaleDirLock(io, LOCK_A);
  assert.equal(r.won, false);
  assert.equal(r.how, "creator-interleaved");
  assert.equal(r.theirs.token, "B", "读到的是创建者 B 的新鲜 holder");
  // 恰一个持有者（B），A 的 trash 被清
  assert.equal(JSON.parse(world.get(LOCK_A.holderPath).content).token, "B");
  assert.equal(trashLeft(world), false);
});

test("接管核心交错 b：A 迟到搬走 B 的新目录 → restore 遇非空目录 ENOTEMPTY → trash 清掉、B 的锁完好", () => {
  const world = new Map();
  seedLock(world, LOCK_A.lockDir, { token: "B", at: 1000000, pid: 2 }); // A 判定的是 old，世界已被 B 换新
  // A 的读钩子（门内核验读 trash holder 时＝暂停点）：模拟 B 重建了非空目录（mkdir＋holder 已写）
  const io = makeMemIo(world, {
    read: (p) => {
      if (p === LOCK_A.trashDir + "/holder.json") {
        world.set(LOCK_A.lockDir, { type: "dir", ino: 201 });
        world.set(LOCK_A.holderPath, { type: "file", content: JSON.stringify({ token: "B2", at: 1000000, pid: 2 }) });
      }
    },
  });
  const r = takeOverStaleDirLock(io, LOCK_A);
  assert.equal(r.won, false);
  assert.equal(r.how, "creator-holds");
  // B 的锁完好（恢复没有覆盖它），A 的 trash 被清
  assert.equal(JSON.parse(world.get(LOCK_A.holderPath).content).token, "B2");
  assert.equal(trashLeft(world), false);
});

test("接管核心交错 c：restore 遇空目录（创建者还没写完）→ rename 覆盖成功，创建者的 holder 写进恢复的目录", () => {
  const world = new Map();
  seedLock(world, LOCK_A.lockDir, { token: "B", at: 1000000, pid: 2 });
  // A 的读钩子（暂停点）：模拟 B 重建了空目录（mkdir 了、holder 还没写）
  const io = makeMemIo(world, {
    read: (p) => {
      if (p === LOCK_A.trashDir + "/holder.json") world.set(LOCK_A.lockDir, { type: "dir", ino: 202 }); // 空：没有 holder
    },
  });
  const r = takeOverStaleDirLock(io, LOCK_A);
  assert.equal(r.won, false);
  assert.equal(r.how, "restore-empty");
  // restore 把 A 搬走的目录（B 的新 holder）放回原位；创建者随后的 holder 写入落在恢复后的目录 → 创建者持有
  assert.equal(JSON.parse(world.get(LOCK_A.holderPath).content).token, "B");
  world.set(LOCK_A.holderPath, { type: "file", content: JSON.stringify({ token: "B-final", at: 1000000, pid: 2 }) });
  assert.equal(JSON.parse(world.get(LOCK_A.holderPath).content).token, "B-final");
  assert.equal(trashLeft(world), false);
});

test("接管核心交错 d：正常接管——token 与过期都对 → A 得手、trash 清掉", () => {
  const world = new Map();
  seedLock(world, LOCK_A.lockDir, { token: "old", at: 340000, pid: 9 });
  const r = takeOverStaleDirLock(makeMemIo(world), LOCK_A);
  assert.equal(r.won, true);
  assert.equal(r.how, "took-over");
  assert.equal(JSON.parse(world.get(LOCK_A.holderPath).content).token, "A", "我的 holder 落位");
  assert.equal(trashLeft(world), false);
});

test("接管核心交错 e：残件目录（holder 读不到、按目录 mtime 判过期）→ 接管成立，恰一个持有者", () => {
  const world = new Map();
  world.set(LOCK_A.lockDir, { type: "dir", ino: 1 }); // 崩溃残件：有目录（ino 与快照一致）、没 holder
  const a = { ...LOCK_A, judgedToken: null, judgedAt: 340000, judgedIno: 1 }; // judgedIno＝seed 旧目录的 inode
  const r = takeOverStaleDirLock(makeMemIo(world), a);
  assert.equal(r.won, true);
  assert.equal(JSON.parse(world.get(LOCK_A.holderPath).content).token, "A");
  assert.equal(trashLeft(world), false);
});

test("W5b 流式期结构异常持续到超时：done:false 带回 lastStructureReason（LEAD 五审判词：超时带回最后的 reason）", async () => {
  const clock = makeClock();
  const page = replyPage();
  page.afterEvaluate = () => {
    if (page.reads >= 2) {
      page.thread.length = 0; // 生成中结构暂态且不恢复
      page.headings.length = 0;
      page._scanEls.length = 0;
      page.text += "正在思考";
    }
    clock.advance(2);
  };
  const r = await waitForReply(makeTab(page), { maxMs: 60000, stepMs: 10 },
                               { monotonicNow: () => clock.t, sleep: async (ms) => clock.advance(ms) });
  assert.equal(r.done, false);
  assert.equal(r.reason, "timeout");
  assert.equal(r.lastStructureReason, "TURN_LABELS_NOT_FOUND", "超时必须带回最后的结构异常 reason");
});

test("接管核心：restore 抛非 ENOTEMPTY 错误 → 原样抛出，不吞成 creator-holds（g04 屏障）", () => {
  const calls = [];
  const io = {
    renameSync: (from, to) => {
      calls.push(["rename", from, to]);
      if (to === LOCK_A.lockDir) { const e = new Error("EPERM"); e.code = "EPERM"; throw e; } // restore 被系统拒绝
    },
    mkdirSync: () => { const e = new Error("EEXIST"); e.code = "EEXIST"; throw e; },
    writeFileSync: () => { calls.push(["write"]); },
    readFileSync: (p) => {
      if (p === LOCK_A.trashDir + "/holder.json") {
        world.set(LOCK_A.trashDir, { type: "dir" });
        return JSON.stringify({ token: "someone-else", at: 1000000, pid: 1 }); // 判定时的过期锁
      }
      throw new Error("ENOENT");
    },
    rmSync: (p) => { calls.push(["rm", p]); world.delete(p); },
    existsSync: (p) => p === LOCK_A.trashDir + "/holder.json",
  };
  assert.throws(
    () => takeOverStaleDirLock(io, LOCK_A),
    (err) => err.code === "EPERM",
    "非 ENOTEMPTY 的 restore 错误必须原样抛出"
  );
});

test("接管核心交错 f（LEAD 七审点名的交错）：A 判定 holderless 旧目录过期后，B 换上新空目录、A 带旧快照接管 → inode 不符让位，恰一个持有者", () => {
  const world = new Map();
  // 交错的起点：A 已判定一把「无 holder 的旧目录」（ino=100）过期，快照 {judgedToken:null, judgedAt, judgedIno:100}；
  // 随后 B 搬走旧目录、在原位创建了**新空目录**（ino=200，holder 还没写）——这就是 A 接管时面对的世界。
  world.set(LOCK_A.lockDir, { type: "dir", ino: 200 }); // B 的新空目录：没有 holder
  const a = { ...LOCK_A, judgedToken: null, judgedAt: 340000, judgedIno: 100 }; // A 的旧快照指向已不存在的 ino=100
  const io = makeMemIo(world);
  const r = takeOverStaleDirLock(io, a);
  // A stat trash：ino=200 ≠ 快照的 100 → 拒绝接管、restore（lockDir 已被 A 搬空 → rename 物归原主）
  assert.equal(r.won, false);
  assert.equal(r.how, "restore-empty");
  // B 的新目录完好回到原位，随后 B 写入自己的 holder → 恰一个持有者（B）
  assert.equal(world.get(LOCK_A.lockDir).ino, 200);
  world.set(LOCK_A.holderPath, { type: "file", content: JSON.stringify({ token: "B-final", at: 1000000, pid: 2 }), ino: 300 });
  assert.equal(JSON.parse(world.get(LOCK_A.holderPath).content).token, "B-final");
  assert.equal(trashLeft(world), false, "A 的 trash 被清");
});

test("锁跨进程竞争（LEAD 四审 P2）：5 个独立进程同时接管同一把过期锁——恰好 1 个得手，无残件", { timeout: 200000 }, async () => {
  const childScript = path.join(path.dirname(fileURLToPath(import.meta.url)), "test_lead_channel_lock_child.mjs");
  for (let round = 0; round < 6; round += 1) {
    const dir = tmpDir();
    try {
      const lf = path.join(dir, "send.lock");
      if (round % 2 === 0) {
        // 偶数轮：带有效 holder 的过期锁
        fs.mkdirSync(lf);
        fs.writeFileSync(path.join(lf, "holder.json"), JSON.stringify({ token: "someone-else.r" + round, at: Date.now() - 660000, pid: 1 }));
      } else {
        // 奇数轮（LEAD 七审要求的真实文件系统 holderless 竞争）：崩溃残件——有目录、没 holder、mtime 过期
        fs.mkdirSync(lf);
        const oldM = new Date(Date.now() - 660000);
        fs.utimesSync(lf, oldM, oldM);
      }
      const stopFile = path.join(dir, "stop");
      await withTrackedChildren(
        Array.from({ length: 5 }, (_, i) => [childScript, lf, path.join(dir, `r${i}.json`), stopFile]),
        `锁竞争第 ${round} 轮`,
        async (recs) => {
          // 等 5 份结果都出来
          const results = [];
          for (let i = 0; i < 200 && results.length < 5; i += 1) {
            await new Promise((r) => setTimeout(r, 50));
            for (let j = 0; j < 5; j += 1) {
              const f = path.join(dir, `r${j}.json`);
              if (fs.existsSync(f) && !results.some((r) => r.file === f)) {
                results.push({ file: f, data: JSON.parse(fs.readFileSync(f, "utf8")) });
              }
            }
          }
          assert.equal(results.length, 5, `第 ${round} 轮：5 份结果应齐（实得 ${results.length}）`);
          const winners = results.filter((r) => r.data.ok === true);
          const losers = results.filter((r) => r.data.ok === false);
          assert.equal(winners.length, 1, `第 ${round} 轮：恰好 1 个得手（实得 ${winners.length}）`);
          assert.equal(losers.length, 4, `第 ${round} 轮：其余 4 个 SEND_LOCKED（实得 ${losers.filter((r) => r.data.code === "SEND_LOCKED").length}）`);
          assert.ok(losers.every((r) => r.data.ok === false), `第 ${round} 轮：失败形态（诊断信息，赢家唯一性由上面两条硬断言保证）：${JSON.stringify(losers.map((r) => r.data.code))}`);
          const winnerToken = winners[0].data.token;
          assert.equal(winners[0].data.contentToken, winnerToken, `第 ${round} 轮：锁内容就是赢家的 token`);
          // 放行赢家放锁，等全部退出（有界且并发：旧写法 Promise.all(exits) 里的 once 无上限，
          // 一个赖着的子进程就能吊住整个测试文件；串行等又会把 5×15s 乘成 rounds×75s）
          fs.writeFileSync(stopFile, "");
          const exits = await Promise.all(recs.map((rec) => exitWithin(rec, EXIT_WAIT_MS)));
          exits.forEach((ex, i) => {
            assert.ok(ex, `第 ${round} 轮：子进程 ${recs[i].pid} 应在放行后 ${EXIT_WAIT_MS}ms 内退出（测试内超时，不是运行慢）`);
          });
          assert.equal(fs.existsSync(lf), false, `第 ${round} 轮：赢家放锁后锁目录已删`);
          const leftovers = fs.readdirSync(dir).filter((f) => f.includes(".claim.") || f.includes(".recycle") || f.includes(".trash."));
          assert.deepEqual(leftovers, [], `第 ${round} 轮：无 claim／recycle／trash 残件`);
        },
        null
      );
    } finally {
      fs.rmSync(dir, { recursive: true, force: true });
    }
  }
});

test("release 协调器：正常 release 进行中到达信号只 release 一次（LEAD 三审 P1 的延迟窗口）", async () => {
  const dir = tmpDir();
  try {
    const sf = path.join(dir, "a.json");
    const clock = makeClock();
    const p = makeProc();
    p.alive.add(1000);
    p.cmdlines[1000] = "Thu Nov 27 00:00:00 2026 /usr/bin/caffeinate -dims -t 600";
    const deps = makeProcDeps(p, clock);
    const wd = createWatchdog({ stateFile: sf, deps });
    const origRelease = wd.release.bind(wd);
    const gates = [];
    let releaseCalls = 0;
    wd.release = async () => {
      releaseCalls += 1; // 进入即计数：第二个 release 哪怕没跑完也能被发现
      const r = await origRelease();
      await new Promise((resolve) => { gates.push(resolve); }); // 每次 release 都停在门口
      return r;
    };
    const pending = withWatchdog(wd, async () => 1, { deps }); // fn 立即完成 → 进入 release（被门挡住）
    for (let i = 0; i < 100 && !(p.signals.SIGINT && p.signals.SIGINT.length); i += 1) {
      await new Promise((r) => setTimeout(r, 10)); // 等 arm＋信号处理器装好（arm 的写盘是真实异步）
    }
    assert.ok(p.signals.SIGINT && p.signals.SIGINT.length, "信号处理器应已装上");
    // release 进行中来信号：信号路径必须等同一个 release（不得再跑一次）
    deps.callListener(p.signals.SIGINT[0], "SIGINT");
    await new Promise((r) => setTimeout(r, 50)); // 沉淀：变异体此刻会启动第二次 release
    assert.equal(releaseCalls, 1, `release 只进入一次（实得 ${releaseCalls}）`);
    for (const g of gates) g(); // 放行所有到门口的 release
    const settled = await Promise.race([
      pending.then(() => "resolved", (e) => "rejected:" + e.code),
      new Promise((r) => setTimeout(() => r("TIMEOUT"), 2000)),
    ]);
    assert.notEqual(settled, "TIMEOUT", "流程应已收口");
    assert.equal(releaseCalls, 1, `release 恰好一次（实得 ${releaseCalls}）`);
    assert.equal(JSON.parse(fs.readFileSync(sf, "utf8")).caffeinatePid, null);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("K8 信号路径（真实独立子进程）：先收尾确认自己的 caffeinate 退出，再交回控制权", { timeout: 200000 }, async () => {
  const childScript = path.join(path.dirname(fileURLToPath(import.meta.url)), "test_lead_channel_signal_child.mjs");
  const realProbe = (await import("./lead_channel.mjs")).defaultDeps().probe;
  for (const sig of ["SIGINT", "SIGTERM"]) {
    // 变体A：没有宿主处理器 → 收尾确认完成后按默认行为死于该信号；caffeinate 在进程死掉前已确认退出
    const dirA = tmpDir();
    try {
      const sfA = path.join(dirA, "a.json");
      await withTrackedChildren(
        [[childScript, sig, sfA]],
        `${sig} 变体A`,
        async ([rec]) => {
          const pid = await waitArmedPid(rec, sfA);
          assert.ok(Number.isInteger(pid) && pid > 0, `${sig} 变体A：子进程应在 8s 内 arm 出替身进程`);
          assert.equal(await realProbe(pid), "alive");
          assert.ok(await waitReady(sfA + ".ready"), `${sig} 变体A：8s 内没等到 ready——信号会落在装拦截器之前的默认行为窗里`);
          const tSendA = Date.now();
          let killErrA = null;
          try { rec.child.kill(sig); } catch (e) { killErrA = e.code || String(e); }
          const tKillA = Date.now();
          blockParent();
          const exA = await exitWithin(rec);
          const tObsA = Date.now();
          console.log("K8TIMELINE " + JSON.stringify(timelineSummary(`${sig}-A`, tSendA, tObsA, sfA, { killReturnAt: tKillA, killError: killErrA, exitEventAt: rec.exitEventAt ?? null, waitReturnAt: tObsA, parentWaitMs: tObsA - tKillA, blockMs: PARENT_BLOCK_MS })));
          if (process.env.K8_PRINT_RAW === "1") console.log("K8RAW " + JSON.stringify(readTimeline(sfA)));
          assert.ok(exA, `${sig} 变体A：子进程应在 ${EXIT_WAIT_MS}ms 内自己退完（不是运行慢）——${await explainMiss(rec, realProbe, sfA)}`);
          assert.equal(exA.signal, sig, `${sig} 变体A：应死于被重发的默认信号（而不是被宿主处理器带走）`);
          assert.equal(await realProbe(pid), "gone", `${sig} 变体A：caffeinate 替身应在子进程死掉前就被确认退出`);
          const stA = JSON.parse(fs.readFileSync(sfA, "utf8"));
          assert.equal(stA.caffeinatePid, null);
          assert.equal(stA.release.how, "sigterm-confirmed");
        },
        realProbe
      );
    } finally {
      fs.rmSync(dirA, { recursive: true, force: true });
    }
    // 变体B'：宿主用 process.once——一次性语义必须保留（LEAD 三审 P1 的真实子进程验收）
    const dirC = tmpDir();
    try {
      const sfC = path.join(dirC, "c.json");
      await withTrackedChildren(
        [[childScript, sig, sfC, "--expect-host-once"]],
        `${sig} 变体B'`,
        async ([rec]) => {
          const pid = await waitArmedPid(rec, sfC);
          assert.ok(Number.isInteger(pid) && pid > 0, `${sig} 变体B'：子进程应在 8s 内 arm 出替身进程`);
          assert.ok(await waitReady(sfC + ".ready"), `${sig} 变体B'：8s 内没等到 ready——信号会落在装拦截器之前的默认行为窗里`);
          const tSendC = Date.now();
          let killErrC = null;
          try { rec.child.kill(sig); } catch (e) { killErrC = e.code || String(e); }
          const tKillC = Date.now();
          blockParent();
          const exC = await exitWithin(rec);
          const tObsC = Date.now();
          console.log("K8TIMELINE " + JSON.stringify(timelineSummary(`${sig}-Bprime`, tSendC, tObsC, sfC, { killReturnAt: tKillC, killError: killErrC, exitEventAt: rec.exitEventAt ?? null, waitReturnAt: tObsC, parentWaitMs: tObsC - tKillC, blockMs: PARENT_BLOCK_MS })));
          if (process.env.K8_PRINT_RAW === "1") console.log("K8RAW " + JSON.stringify(readTimeline(sfC)));
          assert.ok(exC, `${sig} 变体B'：子进程应在 ${EXIT_WAIT_MS}ms 内自己退完（宿主 once 没被交回）——${await explainMiss(rec, realProbe, sfC)}`);
          assert.equal(exC.code, 0, `${sig} 变体B'：宿主 once 处理器接管后正常退出（实为 signal=${exC.signal}）`);
          const result = JSON.parse(fs.readFileSync(sfC + ".result", "utf8"));
          assert.equal(result.hostOnceCalled, true, `${sig} 变体B'：宿主 once 处理器被调用且一次性语义保留`);
          assert.equal(result.listenerCountAfterFire, 0, `${sig} 变体B'：raw 包装器触发后自摘（once 语义真实保留；若被剥壳重装则为 1）`);
        },
        realProbe
      );
    } finally {
      fs.rmSync(dirC, { recursive: true, force: true });
    }
    // 变体B：有宿主处理器 → 收尾确认完成后被代为调用，release 结果经结果文件带回
    const dirB = tmpDir();
    try {
      const sfB = path.join(dirB, "b.json");
      const readyB = sfB + ".ready";
      await withTrackedChildren(
        [[childScript, sig, sfB, "--expect-host"]],
        `${sig} 变体B`,
        async ([rec]) => {
          for (let i = 0; i < 160 && !fs.existsSync(readyB); i += 1) {
            await new Promise((r) => setTimeout(r, 50)); // 等 ready：arm 完成＋拦截器已装（此刻发信号才安全）
          }
          assert.ok(fs.existsSync(readyB), `${sig} 变体B：ready 标记应已写`);
          const pidB = await waitArmedPid(rec, sfB);
          assert.ok(Number.isInteger(pidB) && pidB > 0, `${sig} 变体B：子进程应已 arm 出替身进程`);
          const tSendB = Date.now();
          let killErrB = null;
          try { rec.child.kill(sig); } catch (e) { killErrB = e.code || String(e); }
          const tKillB = Date.now();
          blockParent();
          const exB = await exitWithin(rec, 8000);
          const tObsB = Date.now();
          console.log("K8TIMELINE " + JSON.stringify(timelineSummary(`${sig}-B`, tSendB, tObsB, sfB, { killReturnAt: tKillB, killError: killErrB, exitEventAt: rec.exitEventAt ?? null, waitReturnAt: tObsB, parentWaitMs: tObsB - tKillB, blockMs: PARENT_BLOCK_MS })));
          if (process.env.K8_PRINT_RAW === "1") console.log("K8RAW " + JSON.stringify(readTimeline(sfB)));
          assert.ok(exB, `${sig} 变体B：子进程应在 8000ms 内自己退完（旧写法在这里只超时不杀子进程，留下活口）——${await explainMiss(rec, realProbe, sfB)}`);
          assert.equal(exB.code, 0, `${sig} 变体B：宿主处理器接管后正常退出（实为 signal=${exB.signal}）`);
          const result = JSON.parse(fs.readFileSync(sfB + ".result", "utf8"));
          assert.equal(result.hostCalled, true);
          assert.equal(result.release.stopped, true);
          assert.equal(result.release.pid, pidB);
        },
        realProbe
      );
    } finally {
      fs.rmSync(dirB, { recursive: true, force: true });
    }
  }
});

// ---------- #86 的回归地基 ----------
// K8 的悬挂是时序相关的（本机满负载时连挂两次、空载 20/20 全绿），所以「重跑一遍绿了」不能当修复证明。
// K9 不等运气：直接造一个「吞掉 SIGTERM、只认 SIGKILL」的真子进程——就是 K8 卡住时的那个形态——
// 验收四件硬事实：等待有上限、壳一定收干、body 先炸也不跳过收尾、真收不住时孤儿要写进失败原因。
test("K9 子进程收尾地基：有界等待、必然收干、失败路径不泄漏（#86 确定性回归）", { timeout: 90000 }, async () => {
  const realProbe = (await import("./lead_channel.mjs")).defaultDeps().probe;
  const immortalSrc = 'process.on("SIGTERM", () => {}); process.on("SIGINT", () => {}); setInterval(() => {}, 1000);';

  // (1) 赖着不走的真子进程：等不到退出（有上限），但离开壳之后必须已从进程表里消失
  const t0 = Date.now();
  let watched = null;
  await withTrackedChildren(
    [["-e", immortalSrc]],
    "赖着不走",
    async ([rec]) => {
      watched = rec;
      assert.equal(await exitWithin(rec, 800), null, "等待必须有上限：赖着的子进程不该被无限等下去");
    },
    realProbe
  );
  const elapsed = Date.now() - t0;
  assert.ok(elapsed < 20000, `收尾必须在有限时间内落定（实得 ${elapsed}ms）`);
  assert.equal(await realProbe(watched.pid), "gone", "壳离开后子进程不能还挂在进程表里（孤儿）");

  // (2) 替身进程（caffeinate 的等价物）单独泄漏也要被收——它不是 rec.child，只能靠 rec.subs 记账
  const sub = spawn("sleep", ["30"], { stdio: "ignore" });
  sub.once("exit", () => {}); // 我当父进程就得收尸，不然只剩僵尸
  assert.equal(await realProbe(sub.pid), "alive", "先确认替身真的活着，否则这条断言是空的");
  const orphans2 = await reapAll([{ child: { kill: () => true }, pid: -1, exit: { code: 0, signal: null }, error: null, subs: [sub.pid] }], realProbe);
  assert.deepEqual(orphans2, [], "子进程已退、替身还活着：reap 应把它收干并报告零孤儿");
  assert.equal(await realProbe(sub.pid), "gone", "reap 之后替身必须已不在进程表里");

  // (3) 断言炸在半路，收尾不能被跳过——这正是旧写法留下 immortal 孤儿的那条路径
  let watched3 = null;
  let err3 = null;
  try {
    await withTrackedChildren(
      [["-e", immortalSrc]],
      "断言先炸",
      async ([rec]) => {
        watched3 = rec;
        assert.fail("故意的断言差");
      },
      realProbe
    );
  } catch (e) {
    err3 = e;
  }
  assert.ok(err3, "body 失败必须抛出");
  assert.match(err3.message, /故意的断言差/, "body 的失败原因要原样抛出，不能被收尾逻辑盖掉");
  assert.equal(await realProbe(watched3.pid), "gone", "断言炸在半路也不能留活口");

  // (4) 真收不住（注入一个杀不动的 rec）：活口要拼进原本那条错误，日志里一眼看出是泄漏而不是慢
  const fake = { child: { kill: () => false }, pid: 424242, exit: null, error: null, subs: [] };
  let err4 = null;
  try {
    await withTrackedChildren([["-e", "process.exit(0)"]], "收不住", () => assert.fail("原本的断言差"), realProbe, () => fake);
  } catch (e) {
    err4 = e;
  }
  assert.ok(err4, "有活口时必须报错");
  assert.match(err4.message, /原本的断言差/, "原本的断言差不能被盖掉");
  assert.match(err4.message, /孤儿/, "活口要写进失败原因（#86 的孤儿泄漏）");
});
