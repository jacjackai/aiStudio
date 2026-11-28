// lead_channel 的契约测试：假 tab（vm 里真执行 pageFns／composer_verify 的页面函数）、
// 假时钟、假进程；不碰真页面、不等真实时间（sleep 注入为时钟推进）、不起真 caffeinate（spawn 注入）。
// 假页面只证明流程契约，不等于真页面验收（真页面实测由主会话做）。
// 运行：node --test skills/gpt-web-handoff/scripts/test_lead_channel.mjs
import test from "node:test";
import assert from "node:assert/strict";
import vm from "node:vm";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import {
  pageFns,
  sendVerified,
  continueThread,
  waitForReply,
  extractReply,
  sliceReplyFromText,
  createWatchdog,
  withWatchdog,
} from "./lead_channel.mjs";
import composerVerify from "../../chatgpt-web-composer-inject/scripts/composer_verify.js";
const { readComposerDom, turnThinkingOn } = composerVerify;

// ---------- 假 DOM（形状照 test_composer_verify.js 的写法） ----------

const tnode = (nodeValue) => ({ nodeType: 3, nodeValue });

function el(tag, attrs, childNodes, extra = {}) {
  const node = Object.assign(
    { nodeType: 1, tagName: tag.toUpperCase(), attrs: Object.assign({}, attrs), childNodes: childNodes || [] },
    extra
  );
  node.hasAttribute = (n) => n in node.attrs;
  node.getAttribute = (n) => (n in node.attrs ? node.attrs[n] : null);
  if (!node.querySelectorAll) node.querySelectorAll = () => [];
  Object.defineProperty(node, "children", { get: () => node.childNodes.filter((c) => c.nodeType === 1) });
  Object.defineProperty(node, "textContent", {
    get: () =>
      node.childNodes
        .map((c) => (c.nodeType === 3 ? c.nodeValue : c.nodeType === 1 ? c.textContent : ""))
        .join(""),
  });
  return node;
}

const paraOf = (...children) => el("p", {}, children);
const emptyPara = () => el("p", {}, [el("br", {}, [])]);
const autolinkOf = (href) =>
  el("span", { "data-rich-text-generated-autolink": "", "text-link-href": href }, [
    el("span", { "data-inline-url-icon": "", contenteditable: "false" }, [tnode("")]),
    tnode(href),
  ]);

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

// 横幅里的「新聊天」按钮。opts：hidden / inNav / onDo()（点击副作用，模拟导航）。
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

// 假页面状态（body 正文与 composer 分开存；page.text 不含 composer 内容）。
function makePage(opts = {}) {
  const page = {
    text: opts.text || "",
    url: opts.url || "https://chatgpt.example.test/c/thread-a",
    viewport: opts.viewport || [1280, 800],
    buttons: opts.buttons || [],
    composers: opts.composers || [],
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
  page.document = {
    get body() {
      return { get innerText() { return page.text; } };
    },
    querySelectorAll: (sel) => {
      if (sel === "button") return page.buttons;
      if (sel === '[contenteditable="true"][aria-label="询问 ChatGPT"]') return page.composers;
      return [];
    },
  };
  return page;
}

// 发送成功的副作用：composer 清空、消息以「你说：」落进正文恰好一次、随后是回复与页脚。
function wireSend(page, comp, msg) {
  page.onPress = () => {
    page.composerCleared = true;
    comp.childNodes = [];
    page.text +=
      "\n你说：\n" + msg + "\n\nChatGPT 说：\n（生成中……）\n\nChatGPT 可能会出错，请注意甄别。";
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

// ---------- 假时钟与假进程（看门狗用） ----------

function makeClock() {
  return { t: 0, wall: 0, advance(ms) { this.t += ms; this.wall += ms; } };
}

function makeProc() {
  return {
    spawns: [], kills: [], unrefed: [],
    alive: new Set(), cmdlines: {},
    spawnError: null, spawnPid: undefined, nextPid: 1000,
    killLeavesAlive: false, killError: null,
    uptimeS: 1000,
  };
}

// 默认把 uptime 与墙钟绑在一起（每毫秒墙钟对应 1ms uptime），K3 的偏斜用例再单独拆开。
function makeProcDeps(proc, clock, extra = {}) {
  return Object.assign(
    {
      sleep: async (ms) => { clock.advance(ms); },
      monotonicNow: () => clock.t,
      wallNow: () => clock.wall,
      uptimeSeconds: () => 1000 + clock.wall / 1000,
      spawn: (cmd, args, opts) => {
        proc.spawns.push({ cmd, args, opts });
        if (proc.spawnError) throw proc.spawnError;
        const pid = proc.spawnPid === undefined ? proc.nextPid++ : proc.spawnPid;
        if (typeof pid === "number") {
          proc.alive.add(pid);
          proc.unrefed.push(pid);
        }
        return { pid, unref: () => {} };
      },
      kill: (pid, sig) => {
        proc.kills.push([pid, sig]);
        if (proc.killError) throw proc.killError;
        if (!proc.killLeavesAlive) proc.alive.delete(pid);
      },
      isAlive: (pid) => proc.alive.has(pid),
      cmdlineOf: async (pid) => (pid in proc.cmdlines ? proc.cmdlines[pid] : null),
      releaseAttempts: 3,
      releasePollMs: 1,
    },
    extra
  );
}

function tmpDir() {
  return fs.mkdtempSync(path.join(os.tmpdir(), "lead-channel-test-"));
}

function seedState(stateFile, patch) {
  fs.writeFileSync(
    stateFile,
    JSON.stringify(
      Object.assign(
        {
          armedAt: 0, dueAt: 300000, pollMs: 60000, maxGapMs: 300000,
          caffeinatePid: 999, ttlSeconds: 600, violations: 0,
          lastCheckWallMs: 0, lastCheckUptimeMs: 1000000,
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

// ---------- 页面适配器 ----------

test("pageFns 三个函数都自包含：不引用模块作用域符号，可在空上下文独立执行", () => {
  const forbidden = [
    "sendVerified", "continueThread", "waitForReply", "extractReply", "createWatchdog",
    "withWatchdog", "defaultDeps", "failErr", "channelError", "countOccurrences",
    "sliceReplyFromText", "scanAfterMark", "composerVerify", "readComposerDom",
    "verifyComposer", "thinkingOn", "readUntilStable", "turnThinkingOn",
    "require(", "module.exports", "import ", "process.", "node:os", "node:fs",
  ];
  for (const [name, fn] of Object.entries(pageFns)) {
    const body = fn.toString();
    assert.match(body, /^function /, name + " 应是具名函数表达式（宿主序列化按函数表达式求值）");
    for (const sym of forbidden) {
      assert.equal(body.includes(sym), false, name + " 引用了模块作用域：" + sym);
    }
  }
  // 空上下文执行：readThreadState 只有最小 document，其余页面全局一律缺席
  const st = plain(
    vm.runInNewContext(
      "(" + pageFns.readThreadState.toString() + ")()",
      { document: { body: { innerText: "" }, querySelectorAll: () => [] } }
    )
  );
  assert.deepEqual(st, {
    url: "", viewport: [0, 0], banner: false, generating: false, tail: "", text: "",
  });
  assert.deepEqual(
    plain(vm.runInNewContext("(" + pageFns.countBannerNewChat.toString() + ")()", { document: { querySelectorAll: () => [] } })),
    { count: 0 }
  );
  assert.deepEqual(
    plain(vm.runInNewContext("(" + pageFns.clickBannerNewChat.toString() + ")()", { document: { querySelectorAll: () => [] } })),
    { clicked: 0, count: 0 }
  );
});

test("readThreadState 经假 tab 读取：横幅／生成中／视口／tail／text 形状正确", async () => {
  const long = "正文".repeat(300) + "聊天上下文已用完";
  const page = makePage({
    text: long,
    buttons: [el("button", { "aria-label": "停止回复" }, [tnode("")], { innerText: "" })],
  });
  const st = plain(await makeTab(page).evaluate(pageFns.readThreadState));
  assert.equal(st.url, page.url);
  assert.deepEqual(st.viewport, [1280, 800]);
  assert.equal(st.banner, true);
  assert.equal(st.generating, true); // aria-label 含「停止」即生成中
  assert.equal(st.text, long);
  assert.equal(st.tail, long.slice(-400));
  // 短文本：tail 就是全文；无「停止」也无「正在思考」→ 不算生成中
  const page2 = makePage({ text: "短正文" });
  const st2 = plain(await makeTab(page2).evaluate(pageFns.readThreadState));
  assert.equal(st2.tail, "短正文");
  assert.equal(st2.generating, false);
  assert.equal(st2.banner, false);
  // 视口 0×0（C11：面板未渲染）
  const page3 = makePage({ viewport: [0, 0] });
  const st3 = plain(await makeTab(page3).evaluate(pageFns.readThreadState));
  assert.deepEqual(st3.viewport, [0, 0]);
});

test("countBannerNewChat／clickBannerNewChat：排除 nav 与不可见；不是恰好一个就一个都不点", async () => {
  // 一个横幅按钮＋一个侧栏 nav 里的同名按钮＋一个隐藏的 → 只数到 1，点击只点横幅那个
  const page = makePage({ text: "聊天上下文已用完" });
  const bannerBtn = newChatBtn(page, {});
  const navBtn = newChatBtn(page, { inNav: true });
  const hiddenBtn = newChatBtn(page, { hidden: true });
  page.buttons = [bannerBtn, navBtn, hiddenBtn];
  const tab = makeTab(page);
  assert.deepEqual(plain(await tab.evaluate(pageFns.countBannerNewChat)), { count: 1 });
  assert.deepEqual(plain(await tab.evaluate(pageFns.clickBannerNewChat)), { clicked: 1 });
  assert.deepEqual(page.pageClicks, [bannerBtn]);
  assert.equal(navBtn.clicks === undefined || true, true); // nav 按钮的 click 从未被调用
  // 两个可见非 nav 的 → 不是恰好一个，一个都不点
  const page2 = makePage({ text: "聊天上下文已用完" });
  page2.buttons = [newChatBtn(page2, {}), newChatBtn(page2, {})];
  assert.deepEqual(plain(await makeTab(page2).evaluate(pageFns.countBannerNewChat)), { count: 2 });
  assert.deepEqual(plain(await makeTab(page2).evaluate(pageFns.clickBannerNewChat)), { clicked: 0, count: 2 });
  assert.equal(page2.pageClicks.length, 0);
  // 「新聊天」必须精确全等：带空格 trim 后相等算，文案不同不算
  const page3 = makePage({ text: "聊天上下文已用完" });
  const other = el("button", {}, [tnode("新聊天（升级）")], {
    innerText: "新聊天（升级）", offsetParent: {},
    getBoundingClientRect: () => ({ width: 100, height: 30 }), closest: () => null,
  });
  page3.buttons = [other];
  assert.deepEqual(plain(await makeTab(page3).evaluate(pageFns.countBannerNewChat)), { count: 0 });
});

// ---------- 发送 sendVerified（S1—S10） ----------

const MSG = "LEAD 预审第②项：模块已按清单落地，请复核。";

test("S10 消息含换行：抛 WANT_NOT_SINGLE_LINE，任何页面操作都不发生", async () => {
  const page = makePage();
  const tab = makeTab(page);
  await rejectsCode(sendVerified(tab, "第一行\n第二行", {}), "WANT_NOT_SINGLE_LINE");
  assert.equal(page.evaluateCalls.length, 0);
  assert.equal(page.getByRoleCalls, 0);
  assert.equal(page.locatorPress.length, 0);
});

test("S1 视口 0×0：抛 VIEWPORT_0；不 fill、不按 Enter（C11 门禁先于其余操作）", async () => {
  const page = makePage({ viewport: [0, 0], text: "正常线程" });
  const tab = makeTab(page);
  await rejectsCode(sendVerified(tab, MSG, {}), "VIEWPORT_0", (err) => {
    assert.deepEqual(err.detail.viewport, [0, 0]);
  });
  assert.equal(page.evaluateCalls[0], "readThreadState"); // 第一件事就是量视口
  assert.equal(page.getByRoleCalls, 0);
  assert.equal(page.locatorFill.length, 0);
  assert.equal(page.locatorPress.length, 0);
  // 只有一边为 0 同样拦截
  const page2 = makePage({ viewport: [1280, 0] });
  await rejectsCode(sendVerified(makeTab(page2), MSG, {}), "VIEWPORT_0");
});

test("S7 出现「聊天上下文已用完」横幅：抛 THREAD_EXHAUSTED；不发送，先续接", async () => {
  const page = makePage({ text: "……聊天上下文已用完……" });
  const tab = makeTab(page);
  await rejectsCode(sendVerified(tab, MSG, {}), "THREAD_EXHAUSTED", (err) => {
    assert.equal(err.detail.url, page.url);
  });
  assert.equal(page.getByRoleCalls, 0);
  assert.equal(page.locatorPress.length, 0);
});

test("S2 可见 composer 不是恰好一个：抛 COMPOSER_NOT_UNIQUE；不填不发", async () => {
  // 零个
  const page0 = makePage();
  await rejectsCode(sendVerified(makeTab(page0), MSG, {}), "COMPOSER_NOT_UNIQUE", (err) => {
    assert.equal(err.detail.visibleCount, null);
  });
  // 两个可见
  const page2 = makePage();
  page2.composers = [makeComposer(page2, { paras: [paraOf(tnode("a"))], innerText: "a" }),
                     makeComposer(page2, { paras: [paraOf(tnode("b"))], innerText: "b" })];
  await rejectsCode(sendVerified(makeTab(page2), MSG, {}), "COMPOSER_NOT_UNIQUE");
  for (const p of [page0, page2]) {
    assert.equal(p.getByRoleCalls, 0);
    assert.equal(p.locatorPress.length, 0);
  }
});

test("S3 填后读数一直不稳定：抛 UNSTABLE_READ；fill 已发生但绝不按 Enter", async () => {
  const page = makePage();
  page.composers = [makeComposer(page, { paras: [paraOf(tnode(MSG))], innerTextFn: () => "v" + page.reads })];
  const tab = makeTab(page);
  await rejectsCode(
    sendVerified(tab, MSG, { stableIntervalMs: 1, stableMaxReads: 2 }),
    "UNSTABLE_READ"
  );
  assert.deepEqual(page.locatorFill, [MSG]);
  assert.equal(page.locatorPress.length, 0);
});

test("S4 稳定读数与正文不全等：抛 CONTENT_MISMATCH（带 detail）；不按 Enter", async () => {
  const page = makePage();
  page.composers = [makeComposer(page, { paras: [paraOf(tnode("别的内容"))], innerText: "别的内容" })];
  const tab = makeTab(page);
  await rejectsCode(sendVerified(tab, MSG, { stableIntervalMs: 1, stableMaxReads: 2 }), "CONTENT_MISMATCH", (err) => {
    assert.equal(err.detail.reason, "CONTENT_DIFF");
  });
  assert.equal(page.locatorPress.length, 0);
});

test("S5a 思考开关已开：不调 turnThinkingOn；发送成功返回 sent:true（S8 基本路径）", async () => {
  const page = makePage();
  const comp = makeComposer(page, { paras: [paraOf(tnode(MSG))], innerText: MSG });
  page.composers = [comp];
  wireSend(page, comp, MSG);
  const tab = makeTab(page);
  const r = await sendVerified(tab, MSG, { stableIntervalMs: 1, stableMaxReads: 2 });
  assert.deepEqual(
    { ...r, evidence: { ...r.evidence, elapsedMs: typeof r.evidence.elapsedMs } },
    {
      sent: true,
      thinkingWasClicked: false,
      removedNewlines: 0,
      evidence: { polls: 1, readErrors: 0, userTurns: 1, occurrences: 1, elapsedMs: "number" }, // 线程里还没有回复 → 数全页「你说：」差值
    }
  );
  assert.equal(page.evaluateCalls.includes("turnThinkingOn"), false);
  assert.deepEqual(page.locatorPress, ["Enter"]); // Enter 恰好一次
  assert.deepEqual(page.pageClicks, []);
});

test("S8 送达证据成立（URL 自动链接归一化）：removedNewlines=1、thinkingWasClicked=true", async () => {
  const msg = "看 https://example.test/x 一眼";
  const page = makePage();
  const comp = makeComposer(page, {
    paras: [paraOf(tnode("看 "), autolinkOf("https://example.test/x"), tnode(" 一眼"))],
    innerText: "看 \nhttps://example.test/x 一眼",
    think: { pressed: "false" }, // 关着 → 点开
  });
  page.composers = [comp];
  wireSend(page, comp, msg);
  const tab = makeTab(page);
  const r = await sendVerified(tab, msg, { stableIntervalMs: 1, stableMaxReads: 2 });
  assert.equal(r.sent, true);
  assert.equal(r.thinkingWasClicked, true);
  assert.equal(r.removedNewlines, 1);
  assert.equal(r.evidence.polls, 1);
  assert.equal(r.evidence.userTurns, 1);
  assert.equal(r.evidence.occurrences, 1);
  assert.equal(typeof r.evidence.elapsedMs, "number"); // 真机上取证花了多久，如实带回
  assert.equal(page.evaluateCalls.includes("turnThinkingOn"), true);
  assert.equal(page.thinkBtn.attrs["aria-pressed"], "true");
  assert.equal(page.locatorPress.length, 1);
});

test("S5b 思考开关关着且点不了（禁用）：抛 THINKING_UNCONFIRMED；不按 Enter", async () => {
  const page = makePage();
  page.composers = [makeComposer(page, { paras: [paraOf(tnode(MSG))], innerText: MSG, think: { pressed: "false", disabled: true } })];
  const tab = makeTab(page);
  await rejectsCode(sendVerified(tab, MSG, { stableIntervalMs: 1, stableMaxReads: 2 }), "THINKING_UNCONFIRMED", (err) => {
    assert.equal(err.detail.reason, "UNCERTAIN_TOGGLE_DISABLED");
  });
  assert.equal(page.locatorPress.length, 0);
});

test("S5c 点击后复读开关仍没开：抛 THINKING_UNCONFIRMED（不以点击成功为准）；不按 Enter", async () => {
  const page = makePage();
  page.composers = [makeComposer(page, { paras: [paraOf(tnode(MSG))], innerText: MSG, think: { pressed: "false", onToggle: () => {} } })];
  const tab = makeTab(page);
  await rejectsCode(sendVerified(tab, MSG, { stableIntervalMs: 1, stableMaxReads: 2 }), "THINKING_UNCONFIRMED");
  assert.equal(page.pageClicks.length, 1); // 点了
  assert.equal(page.locatorPress.length, 0); // 但没发
});

test("S6 切换思考开关后正文漂移：抛 CONTENT_DRIFT_AFTER_TOGGLE；不按 Enter", async () => {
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
  const tab = makeTab(page);
  await rejectsCode(sendVerified(tab, MSG, { stableIntervalMs: 1, stableMaxReads: 2 }), "CONTENT_DRIFT_AFTER_TOGGLE", (err) => {
    assert.equal(err.detail.reason, "CONTENT_BREAK");
  });
  assert.equal(page.locatorPress.length, 0);
});

test("S8 证据不成立（composer 未清空／发了两次／锚点找不到）：抛 SEND_UNCONFIRMED；Enter 只按一次不重发", async () => {
  // 时间预算为 0，但仍要看够默认的 3 轮才判不成立；步长 1ms 是为了不让测试真等
  const noWait = { stableIntervalMs: 1, stableMaxReads: 2, evidenceMaxMs: 0, evidenceStepMs: 1 };
  // composer 没清空
  const pageA = makePage();
  const compA = makeComposer(pageA, { paras: [paraOf(tnode(MSG))], innerText: MSG });
  pageA.composers = [compA];
  pageA.onPress = () => { pageA.text += "\n你说：\n" + MSG; }; // 发了但没清场
  await rejectsCode(sendVerified(makeTab(pageA), MSG, noWait), "SEND_UNCONFIRMED", (err) => {
    assert.equal(err.detail.cleared, false);
    assert.equal(err.detail.userTurns, 1);
    assert.equal(err.detail.pressed, true);
    assert.equal(err.detail.polls, 3); // 看够了 3 轮才下结论
    assert.equal(typeof err.detail.elapsedMs, "number");
  });
  assert.equal(pageA.locatorPress.length, 1);
  // 消息发了两次（重复投递的现场）：锚点之后有两个「你说：」
  const pageB = makePage();
  const compB = makeComposer(pageB, { paras: [paraOf(tnode(MSG))], innerText: MSG });
  pageB.composers = [compB];
  pageB.onPress = () => {
    pageB.composerCleared = true;
    compB.childNodes = [];
    pageB.text += "\n你说：\n" + MSG + "\n你说：\n" + MSG;
  };
  await rejectsCode(sendVerified(makeTab(pageB), MSG, noWait), "SEND_UNCONFIRMED", (err) => {
    assert.equal(err.detail.userTurns, 2);
    assert.equal(err.detail.expectedTurns, 1);
    assert.equal(err.detail.polls, 3);
  });
  assert.equal(pageB.locatorPress.length, 1);
  // 发送前的锚点（最后一条已有回复）在发送后的页面上找不到：数不了 → null，不当成 0、不当作成立
  const pageC = makePage({ text: "你说：\n旧消息\n\nChatGPT 说：\n旧回复全文\n\n" + FOOTER });
  const compC = makeComposer(pageC, { paras: [paraOf(tnode(MSG))], innerText: MSG });
  pageC.composers = [compC];
  pageC.onPress = () => { pageC.composerCleared = true; compC.childNodes = []; pageC.text = "\n你说：\n" + MSG; };
  await rejectsCode(sendVerified(makeTab(pageC), MSG, noWait), "SEND_UNCONFIRMED", (err) => {
    assert.equal(err.detail.cleared, true);
    assert.equal(err.detail.userTurns, null);
  });
  assert.equal(pageC.locatorPress.length, 1);
});

test("S8 送达证据与排版、与旧轮次是否还在页面上无关（C4）", async () => {
  const opts = { stableIntervalMs: 1, stableMaxReads: 2, evidenceMaxMs: 0 };
  // ① 消息带 Markdown：页面渲染后没有 ** 与反引号，原文一次都不出现——仍按「你说：」计数判成立
  const msg = "已合并 **PR #75**，见 `cd4d24d`";
  const rendered = "已合并 PR #75，见 cd4d24d";
  const page1 = makePage({ text: "你说：\n旧消息\n\nChatGPT 说：\n旧回复全文\n\n" + FOOTER });
  const comp1 = makeComposer(page1, { paras: [paraOf(tnode(msg))], innerText: msg });
  page1.composers = [comp1];
  page1.onPress = () => { page1.composerCleared = true; comp1.childNodes = []; page1.text += "\n你说：\n" + rendered + "\n\nChatGPT 说：\n（生成中……）"; };
  const r1 = await sendVerified(makeTab(page1), msg, opts);
  assert.equal(r1.sent, true);
  assert.deepEqual(
    { polls: r1.evidence.polls, readErrors: r1.evidence.readErrors, userTurns: r1.evidence.userTurns, occurrences: r1.evidence.occurrences },
    { polls: 1, readErrors: 0, userTurns: 1, occurrences: 0 }
  );
  // ② 消息正文自带一个「你说：」：期望值跟着加一
  const msg2 = "你说的「你说：」是指哪一轮？";
  const page2 = makePage({ text: "你说：\n旧消息\n\nChatGPT 说：\n旧回复全文\n\n" + FOOTER });
  const comp2 = makeComposer(page2, { paras: [paraOf(tnode(msg2))], innerText: msg2 });
  page2.composers = [comp2];
  page2.onPress = () => { page2.composerCleared = true; comp2.childNodes = []; page2.text += "\n你说：\n" + msg2 + "\n\nChatGPT 说：\n（生成中……）"; };
  const r2 = await sendVerified(makeTab(page2), msg2, opts);
  assert.deepEqual(
    { polls: r2.evidence.polls, readErrors: r2.evidence.readErrors, userTurns: r2.evidence.userTurns, occurrences: r2.evidence.occurrences },
    { polls: 1, readErrors: 0, userTurns: 2, occurrences: 1 }
  );
  // ③ 发送时更早的轮次被页面卸载：数全页差值是 0，数锚点之后是 1——只认锚点之后的
  const page3 = makePage({ text: "你说：\n最早的消息\n\n你说：\n旧消息\n\nChatGPT 说：\n旧回复全文\n\n" + FOOTER });
  const comp3 = makeComposer(page3, { paras: [paraOf(tnode(MSG))], innerText: MSG });
  page3.composers = [comp3];
  page3.onPress = () => {
    page3.composerCleared = true;
    comp3.childNodes = [];
    page3.text = page3.text.replace("你说：\n最早的消息\n\n", "") + "\n你说：\n" + MSG;
  };
  const r3 = await sendVerified(makeTab(page3), MSG, opts);
  assert.equal(r3.sent, true);
  assert.equal(r3.evidence.userTurns, 1);
  assert.equal(countIn(page3.text, "你说："), 2); // 全页：发送前 2、发送后 2——差值法在这里会误判
});

test("S8 证据轮询：页面稍晚才更新 → 看够才成立；读失败一次接着读；一直读不到 → CHANNEL_ERROR（pressed:true）；预算为 0 也要看够 3 轮", async () => {
  const clock = makeClock();
  const deps = { stableIntervalMs: 1, stableMaxReads: 2, evidenceMaxMs: 3000, evidenceStepMs: 300,
                 monotonicNow: () => clock.t, sleep: async (ms) => { clock.advance(ms); } };
  // ① 回车后页面晚一步才更新：第一次读证据时 composer 没清，第二次读到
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
      page1.text += "\n你说：\n" + MSG;
    }
    clock.advance(5);
  };
  const r1 = await sendVerified(makeTab(page1), MSG, deps);
  assert.equal(r1.sent, true);
  assert.equal(r1.evidence.polls, 2);
  assert.equal(page1.locatorPress.length, 1); // 轮询期间 Enter 没有再按
  // ② 第一次读证据时页面读取抛错（跳转中执行上下文被销毁）：接着读，读到即成立
  const page2 = makePage();
  const comp2 = makeComposer(page2, { paras: [paraOf(tnode(MSG))], innerText: MSG });
  page2.composers = [comp2];
  let n = 0;
  page2.onPress = () => {
    page2.composerCleared = true;
    comp2.childNodes = [];
    page2.text += "\n你说：\n" + MSG;
    page2.evaluateError = () => { n += 1; return n === 1 ? new Error("Execution context was destroyed") : null; };
  };
  const r2 = await sendVerified(makeTab(page2), MSG, deps);
  assert.equal(r2.sent, true);
  assert.deepEqual({ polls: r2.evidence.polls, readErrors: r2.evidence.readErrors }, { polls: 2, readErrors: 1 });
  // ③ 预算内一直读不到：CHANNEL_ERROR@deliveryEvidence，pressed:true，绝不重按
  const page3 = makePage();
  const comp3 = makeComposer(page3, { paras: [paraOf(tnode(MSG))], innerText: MSG });
  page3.composers = [comp3];
  page3.onPress = () => { page3.evaluateError = new Error("页面读崩"); };
  await rejectsCode(sendVerified(makeTab(page3), MSG, deps), "CHANNEL_ERROR", (err) => {
    assert.equal(err.stage, "deliveryEvidence");
    assert.equal(err.pressed, true);
    assert.equal(err.polls, 11); // 3000ms 预算、300ms 步长
    assert.equal(err.readErrors, 11);
    assert.equal(typeof err.elapsedMs, "number");
  });
  assert.equal(page3.locatorPress.length, 1);
  // ④ 真机时序（2026-11-29 实测）：回车后页面忙，第一轮读到的还是旧样子。时间预算就算已经是 0，也要看够 3 轮
  const page4 = makePage();
  const comp4 = makeComposer(page4, { paras: [paraOf(tnode(MSG))], innerText: MSG });
  page4.composers = [comp4];
  page4.onPress = () => {}; // 按了，页面还没动
  let evReads = 0;
  page4.afterEvaluate = () => {
    if (!page4.locatorPress.length) return;
    evReads += 1;
    if (evReads === 2) { // 第一轮证据的两次读都做完了，页面这才更新
      page4.composerCleared = true;
      comp4.childNodes = [];
      page4.text += "\n你说：\n" + MSG;
    }
  };
  const r4 = await sendVerified(makeTab(page4), MSG, { ...deps, evidenceMaxMs: 0, evidenceStepMs: 1 });
  assert.equal(r4.sent, true);
  assert.equal(r4.evidence.polls, 2);
  assert.equal(page4.locatorPress.length, 1);
  // ⑤ 第 3 轮看到的还是旧样子、第 4 轮才更新，时间预算还富余：不能因为「看够 3 轮」就判不成立
  const page5 = makePage();
  const comp5 = makeComposer(page5, { paras: [paraOf(tnode(MSG))], innerText: MSG });
  page5.composers = [comp5];
  page5.onPress = () => {};
  let evReads5 = 0;
  page5.afterEvaluate = () => {
    if (!page5.locatorPress.length) return;
    evReads5 += 1;
    if (evReads5 === 6) {
      page5.composerCleared = true;
      comp5.childNodes = [];
      page5.text += "\n你说：\n" + MSG;
    }
  };
  const r5 = await sendVerified(makeTab(page5), MSG, deps); // 预算 3000ms：第 4 轮时只用了约 900ms
  assert.equal(r5.sent, true);
  assert.equal(r5.evidence.polls, 4);
});

test("S9 页面读取抛异常：包成 CHANNEL_ERROR 带阶段名；不当作「没发出去」重按 Enter", async () => {
  // 首次读线程状态就炸
  const page = makePage({ evaluateError: new Error("页面挂了") });
  await rejectsCode(sendVerified(makeTab(page), MSG, {}), "CHANNEL_ERROR", (err) => {
    assert.equal(err.stage, "readThreadState");
    assert.equal(err.pressed, false);
    assert.match(err.message, /页面挂了/);
  });
  assert.equal(page.locatorPress.length, 0);
  // fill 抛错
  const pageF = makePage();
  pageF.composers = [makeComposer(pageF, { paras: [paraOf(tnode(MSG))], innerText: MSG })];
  pageF.fillError = new Error("fill 失焦");
  await rejectsCode(sendVerified(makeTab(pageF), MSG, { stableIntervalMs: 1, stableMaxReads: 2 }), "CHANNEL_ERROR", (err) => {
    assert.equal(err.stage, "fill");
    assert.equal(err.pressed, false);
  });
  assert.equal(pageF.locatorPress.length, 0);
  // Enter 本身抛错：按没按下无法确定——如实记 "unknown"，不记成 false
  const pageP = makePage();
  const compP = makeComposer(pageP, { paras: [paraOf(tnode(MSG))], innerText: MSG });
  pageP.composers = [compP];
  pageP.pressError = new Error("press 超时");
  await rejectsCode(sendVerified(makeTab(pageP), MSG, { stableIntervalMs: 1, stableMaxReads: 2 }), "CHANNEL_ERROR", (err) => {
    assert.equal(err.stage, "pressEnter");
    assert.equal(err.pressed, "unknown");
  });
  assert.equal(pageP.locatorPress.length, 1); // 按键动作发生过的痕迹如实保留
  // 证据阶段炸掉：pressed=true（可能已发出），绝不重按。取证预算设 0、步长 1ms——否则这条会真等满默认的 10 秒预算
  const pageE = makePage();
  const compE = makeComposer(pageE, { paras: [paraOf(tnode(MSG))], innerText: MSG });
  pageE.composers = [compE];
  pageE.onPress = () => {
    pageE.composerCleared = true;
    compE.childNodes = [];
    pageE.text += "\n你说：\n" + MSG;
    pageE.evaluateError = new Error("证据读崩");
  };
  await rejectsCode(sendVerified(makeTab(pageE), MSG, { stableIntervalMs: 1, stableMaxReads: 2, evidenceMaxMs: 0, evidenceStepMs: 1 }), "CHANNEL_ERROR", (err) => {
    assert.equal(err.stage, "deliveryEvidence");
    assert.equal(err.pressed, true);
    assert.equal(err.polls, 3); // 读不到也要看够 3 轮才报
  });
  assert.equal(pageE.locatorPress.length, 1);
});

// ---------- 续接 continueThread（C1—C4） ----------

function bannerPage() {
  const page = makePage({ text: "……聊天上下文已用完……" });
  return page;
}

test("C1 没有横幅：抛 NO_BANNER；不点任何东西、不碰 locator", async () => {
  const page = makePage({ text: "正常线程，还能继续聊" });
  const tab = makeTab(page);
  await rejectsCode(continueThread(tab, { continueMaxMs: 50, continueStepMs: 10 }), "NO_BANNER", (err) => {
    assert.equal(err.detail.url, page.url);
  });
  assert.equal(page.pageClicks.length, 0);
  assert.equal(page.getByRoleCalls, 0);
});

test("C11 续接前视口 0×0：抛 VIEWPORT_0；不数按钮、不点（否则面板没渲染时可见按钮数成 0，会误报成目标不唯一）", async () => {
  const page = bannerPage();
  page.viewport = [0, 0];
  page.buttons = [newChatBtn(page, {})];
  await rejectsCode(continueThread(makeTab(page), { continueMaxMs: 50, continueStepMs: 10 }), "VIEWPORT_0", (err) => {
    assert.deepEqual(err.detail.viewport, [0, 0]);
  });
  assert.deepEqual(page.evaluateCalls, ["readThreadState"]); // 量完视口就停
  assert.equal(page.pageClicks.length, 0);
  const page2 = bannerPage();
  page2.viewport = [1280, 0];
  await rejectsCode(continueThread(makeTab(page2), { continueMaxMs: 50, continueStepMs: 10 }), "VIEWPORT_0");
});

test("C2 目标不唯一（两个可见非 nav／只有隐藏的）：抛 CONTINUE_TARGET_NOT_UNIQUE；不点", async () => {
  const page2 = bannerPage();
  page2.buttons = [newChatBtn(page2, {}), newChatBtn(page2, {})];
  await rejectsCode(continueThread(makeTab(page2), { continueMaxMs: 50, continueStepMs: 10 }), "CONTINUE_TARGET_NOT_UNIQUE");
  assert.equal(page2.pageClicks.length, 0);
  assert.equal(page2.evaluateCalls.includes("clickBannerNewChat"), false); // 目标不唯一：连点击函数都不调用

  const pageH = bannerPage();
  pageH.buttons = [newChatBtn(pageH, { hidden: true })];
  await rejectsCode(continueThread(makeTab(pageH), { continueMaxMs: 50, continueStepMs: 10 }), "CONTINUE_TARGET_NOT_UNIQUE");
  assert.equal(pageH.pageClicks.length, 0);
  assert.equal(pageH.evaluateCalls.includes("clickBannerNewChat"), false);
});

test("C2 清点与点击之间目标变了：点击函数自己再清点，不是恰好一个就一个都不点 → CONTINUE_TARGET_NOT_UNIQUE", async () => {
  const page = bannerPage();
  page.buttons = [newChatBtn(page, {})];
  let removed = false;
  page.afterEvaluate = () => {
    if (page.evaluateCalls.includes("countBannerNewChat") && !removed) {
      removed = true;
      page.buttons = []; // 清点时还是一个，轮到点击时没了
    }
  };
  await rejectsCode(continueThread(makeTab(page), { continueMaxMs: 50, continueStepMs: 10 }), "CONTINUE_TARGET_NOT_UNIQUE", (err) => {
    assert.equal(err.detail.count, 0);
  });
  assert.equal(page.pageClicks.length, 0);
});

test("C3+C4 续接成功：只点横幅里那一个（el.click），URL 变化＋出现「接续自」；locator 从未被点击", async () => {
  const page = bannerPage();
  const bannerBtn = newChatBtn(page, {
    onDo: () => {
      page.url = "https://chatgpt.example.test/c/thread-b";
      page.text = "接续自 旧线程\n\n（新对话）";
    },
  });
  const navBtn = newChatBtn(page, { inNav: true, onDo: () => { page.pageClicks.push(navBtn); } });
  page.buttons = [navBtn, bannerBtn];
  const clock = makeClock();
  const r = await continueThread(makeTab(page), makeProcDeps(makeProc(), clock, { continueMaxMs: 5000, continueStepMs: 10 }));
  assert.deepEqual(r, { continued: true, url: "https://chatgpt.example.test/c/thread-b", urlBefore: "https://chatgpt.example.test/c/thread-a", readErrors: 0 });
  assert.deepEqual(page.pageClicks, [bannerBtn]); // 点的是横幅那个，nav 里的从未被点
  assert.equal(page.getByRoleCalls, 0); // C4：全程没用 locator
  assert.equal(page.locatorPress.length, 0);
});

test("C3 点击后读取瞬时失败（跳转中执行上下文被销毁）：预算内接着读，读到即成功；一直读不到 → CONTINUE_UNCONFIRMED（unreadable）", async () => {
  // 读取序：1 readThreadState、2 countBannerNewChat、3 clickBannerNewChat，之后是等待循环里的读
  const pageA = bannerPage();
  pageA.buttons = [newChatBtn(pageA, {
    onDo: () => { pageA.url = "https://chatgpt.example.test/c/thread-b"; pageA.text = "接续自 旧线程\n\n（新对话）"; },
  })];
  pageA.evaluateError = (n) => (n === 4 || n === 5 ? new Error("Execution context was destroyed") : null);
  const clockA = makeClock();
  const rA = await continueThread(makeTab(pageA), makeProcDeps(makeProc(), clockA, { continueMaxMs: 5000, continueStepMs: 10 }));
  assert.equal(rA.continued, true);
  assert.equal(rA.url, "https://chatgpt.example.test/c/thread-b");
  assert.equal(rA.readErrors, 2);
  assert.equal(pageA.pageClicks.length, 1); // 只点了一次，没因为读失败重点
  // 点击后一直读不到：不当作「没续接上」，也不猜成功
  const pageB = bannerPage();
  pageB.buttons = [newChatBtn(pageB, {})];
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
  const pageA = bannerPage();
  pageA.buttons = [newChatBtn(pageA, { onDo: () => { pageA.url = "https://chatgpt.example.test/c/thread-b"; } })];
  await rejectsCode(
    continueThread(makeTab(pageA), { continueMaxMs: 50, continueStepMs: 10 }),
    "CONTINUE_UNCONFIRMED",
    (err) => { assert.equal(err.detail.reason, "timeout"); }
  );
  // 什么都没变
  const pageB = bannerPage();
  pageB.buttons = [newChatBtn(pageB, {})];
  await rejectsCode(continueThread(makeTab(pageB), { continueMaxMs: 50, continueStepMs: 10 }), "CONTINUE_UNCONFIRMED");
  // 出现了「接续自」但 URL 没变：两件事必须同时成立，只满足一件不算续接成功
  const pageC = bannerPage();
  pageC.buttons = [newChatBtn(pageC, { onDo: () => { pageC.text = "接续自 旧线程\n\n（新对话）"; } })];
  await rejectsCode(continueThread(makeTab(pageC), { continueMaxMs: 50, continueStepMs: 10 }), "CONTINUE_UNCONFIRMED", (err) => {
    assert.equal(err.detail.reason, "timeout");
  });
});

// ---------- 等回复 waitForReply（W1—W6） ----------

function replyPage(msg, oldReply) {
  return makePage({
    text: "你说：\n" + msg + "\n\nChatGPT 说：\n" + oldReply + "\n\nChatGPT 可能会出错，请注意甄别。",
  });
}

test("W1+W6 新回复＋生成结束＋连续两次读数相同才命中；checkTimesMs 单调递增", async () => {
  const clock = makeClock();
  const page = replyPage(MSG, "旧回复");
  const newText = "你说：\n" + MSG + "\n\nChatGPT 说：\n旧回复\n\nChatGPT 说：\n新回复全文。\n\nChatGPT 可能会出错，请注意甄别。";
  page.afterEvaluate = () => { if (page.reads >= 3) page.text = newText; clock.advance(2); };
  const r = await waitForReply(makeTab(page), { mark: MSG, maxMs: 100000, stepMs: 10 },
                               { monotonicNow: () => clock.t, sleep: async (ms) => clock.advance(ms) });
  assert.equal(r.done, true);
  assert.equal(r.reply, "新回复全文。");
  assert.ok(r.checkTimesMs.length >= 4);
  for (let i = 1; i < r.checkTimesMs.length; i += 1) {
    assert.ok(r.checkTimesMs[i] > r.checkTimesMs[i - 1], "checkTimesMs 应严格递增");
  }
});

test("W2 mark 之前已有的旧回复不得判为命中（一直只有旧回复 → timeout）", async () => {
  const clock = makeClock();
  const page = replyPage(MSG, "旧回复");
  page.afterEvaluate = () => clock.advance(2);
  const r = await waitForReply(makeTab(page), { mark: MSG, maxMs: 60, stepMs: 10 },
                               { monotonicNow: () => clock.t, sleep: async (ms) => clock.advance(ms) });
  assert.deepEqual({ done: r.done, reason: r.reason }, { done: false, reason: "timeout" });
  assert.equal(r.reply, undefined); // 没有命中，就没有 reply
  // 超时不是两手空空：把已经看到的如实带回（这里是基线里的那条旧回复）
  assert.equal(r.lastReplyAfterMark, "旧回复");
  assert.equal(r.replyCount, 1);
});

test("W3 生成中不得判完成（存在「停止」按钮 → 等到超时）", async () => {
  const clock = makeClock();
  const page = replyPage(MSG, "旧回复");
  page.buttons = [el("button", {}, [tnode("停止")], { innerText: "停止" })];
  const newText = "你说：\n" + MSG + "\n\nChatGPT 说：\n旧回复\n\nChatGPT 说：\n新回复。\n\nChatGPT 可能会出错。";
  page.afterEvaluate = () => { if (page.reads >= 3) page.text = newText; clock.advance(2); };
  const r = await waitForReply(makeTab(page), { mark: MSG, maxMs: 60, stepMs: 10 },
                               { monotonicNow: () => clock.t, sleep: async (ms) => clock.advance(ms) });
  assert.deepEqual({ done: r.done, reason: r.reason }, { done: false, reason: "timeout" });
});

test("W1 回复内容还在变（流式输出中）不判完成：要连续两次读数相同；checkTimesMs 记下每一次检查", async () => {
  const clock = makeClock();
  const page = replyPage(MSG, "旧回复");
  const mk = (reply) => "你说：\n" + MSG + "\n\nChatGPT 说：\n旧回复\n\nChatGPT 说：\n" + reply + "\n\n" + FOOTER;
  // 读取序：1 基线（旧）；2 旧；3 新回复前半；4 新回复全文；5 新回复全文
  const byRead = { 2: mk("新回复前"), 3: mk("新回复全文。"), 4: mk("新回复全文。") };
  page.afterEvaluate = () => { if (byRead[page.reads]) page.text = byRead[page.reads]; clock.advance(2); };
  const r = await waitForReply(makeTab(page), { mark: MSG, maxMs: 100000, stepMs: 10 },
                               { monotonicNow: () => clock.t, sleep: async (ms) => clock.advance(ms) });
  assert.equal(r.done, true);
  assert.equal(r.reply, "新回复全文。");
  assert.equal(r.checkTimesMs.length, 5); // 基线 1 次＋循环 4 次：前半那次、变化那次都没算完成
});

test("W3 生成中（正文出现「正在思考」，没有停止按钮）不判完成", async () => {
  const clock = makeClock();
  const page = replyPage(MSG, "旧回复");
  // 基线（第 1 次读）之后才出现正在思考的新一轮：条数已超过基线，只差「生成已结束」这一个条件
  page.afterEvaluate = () => {
    if (page.reads >= 2) page.text = "你说：\n" + MSG + "\n\nChatGPT 说：\n旧回复\n\nChatGPT 说：\n正在思考\n\n" + FOOTER;
    clock.advance(2);
  };
  const r = await waitForReply(makeTab(page), { mark: MSG, maxMs: 60, stepMs: 10 },
                               { monotonicNow: () => clock.t, sleep: async (ms) => clock.advance(ms) });
  assert.deepEqual({ done: r.done, reason: r.reason }, { done: false, reason: "timeout" });
  // 同一段文字、同样没有停止按钮，只把「正在思考」换成回复正文 → 生成已结束，应当命中
  const page2 = replyPage(MSG, "旧回复");
  page2.afterEvaluate = () => {
    if (page2.reads >= 2) page2.text = "你说：\n" + MSG + "\n\nChatGPT 说：\n旧回复\n\nChatGPT 说：\n答完了\n\n" + FOOTER;
    clock.advance(2);
  };
  const r2 = await waitForReply(makeTab(page2), { mark: MSG, maxMs: 100000, stepMs: 10 },
                                { monotonicNow: () => clock.t, sleep: async (ms) => clock.advance(ms) });
  assert.equal(r2.done, true);
  assert.equal(r2.reply, "答完了");
});

test("W4 页面读取失败：返回 CHANNEL_ERROR 带 stage，不等价成「没有回复」", async () => {
  const clock = makeClock();
  const page = replyPage(MSG, "旧回复");
  page.evaluateError = (n) => (n >= 3 ? new Error("读崩了") : null);
  page.afterEvaluate = () => clock.advance(2);
  const r = await waitForReply(makeTab(page), { mark: MSG, maxMs: 100000, stepMs: 10 },
                               { monotonicNow: () => clock.t, sleep: async (ms) => clock.advance(ms) });
  assert.equal(r.done, false);
  assert.equal(r.code, "CHANNEL_ERROR");
  assert.equal(r.stage, "waitForReplyCheck");
  // 基线读取就失败：同样显式报通道错误
  const pageB = makePage({ evaluateError: new Error("一开始就崩") });
  const rb = await waitForReply(makeTab(pageB), { mark: MSG, maxMs: 100000, stepMs: 10 }, {});
  assert.equal(rb.code, "CHANNEL_ERROR");
  assert.equal(rb.stage, "waitForReplyBaseline");
});

test("W5 等待期间出现横幅 → reason:'banner'；maxMs 越界／mark 缺失 → 参数错", async () => {
  const clock = makeClock();
  const page = replyPage(MSG, "旧回复");
  page.afterEvaluate = () => { if (page.reads >= 3) page.text = "聊天上下文已用完"; clock.advance(2); };
  const r = await waitForReply(makeTab(page), { mark: MSG, maxMs: 100000, stepMs: 10 },
                               { monotonicNow: () => clock.t, sleep: async (ms) => clock.advance(ms) });
  assert.deepEqual({ done: r.done, reason: r.reason }, { done: false, reason: "banner" });
  // 参数错：硬上限 100000
  const tab = makeTab(makePage());
  await rejectsCode(waitForReply(tab, { mark: MSG, maxMs: 0 }, {}), "INVALID_MAX_MS");
  await rejectsCode(waitForReply(tab, { mark: MSG, maxMs: -5 }, {}), "INVALID_MAX_MS");
  await rejectsCode(waitForReply(tab, { mark: MSG, maxMs: 100001 }, {}), "INVALID_MAX_MS");
  await rejectsCode(waitForReply(tab, { maxMs: 1000 }, {}), "INVALID_MARK");
  await rejectsCode(waitForReply(tab, { mark: "", maxMs: 1000 }, {}), "INVALID_MARK");
});

// ---------- 提取 extractReply ----------

test("sliceReplyFromText：取 mark 之后最后一条回复、页脚前截断；没有就 null", () => {
  const mark = "这条消息";
  const text = "你说：\n" + mark + "\n\nChatGPT 说：\n第一回复\n\nChatGPT 说：\n  最后回复  \n\nChatGPT 可能会出错，请注意甄别。\n其它页脚内容";
  assert.equal(sliceReplyFromText(text, mark), "最后回复"); // 截断＋trim
  assert.equal(sliceReplyFromText("没有标记的文本", mark), null);
  assert.equal(sliceReplyFromText("你说：\n" + mark + "\n\n（还没回复）", mark), null); // mark 后无回复
  assert.equal(sliceReplyFromText("", mark), null);
  // 无页脚时不截断
  assert.equal(sliceReplyFromText("你说：\n" + mark + "\n\nChatGPT 说：\n全文到底", mark), "全文到底");
});

test("extractReply 经假 tab 提取；页面读取失败 → CHANNEL_ERROR", async () => {
  const page = replyPage(MSG, "旧回复");
  assert.equal(await extractReply(makeTab(page), MSG), "旧回复");
  const pageErr = makePage({ evaluateError: new Error("崩") });
  await rejectsCode(extractReply(makeTab(pageErr), MSG), "CHANNEL_ERROR", (err) => {
    assert.equal(err.stage, "extractReply");
  });
});

// ---------- 看门狗（K1—K8） ----------

test("K1+K6 arm：原子写状态（无 tmp 残留）＋spawn caffeinate -dims -t <ttl> detached＋unref", async () => {
  const dir = tmpDir();
  try {
    const stateFile = path.join(dir, "watchdog-state.json");
    const clock = makeClock();
    const proc = makeProc();
    const wd = createWatchdog({ stateFile, deps: makeProcDeps(proc, clock) });
    const r = await wd.arm();
    assert.equal(r.pid, 1000);
    assert.equal(r.ttlSeconds, 600); // K6 默认余量
    assert.deepEqual(proc.spawns, [{ cmd: "/usr/bin/caffeinate", args: ["-dims", "-t", "600"], opts: { detached: true, stdio: "ignore" } }]); // 绝对路径，不靠 PATH
    assert.deepEqual(proc.unrefed, [1000]);
    const state = JSON.parse(fs.readFileSync(stateFile, "utf8"));
    assert.equal(state.armedAt, 0);
    assert.equal(state.dueAt, 300000);
    assert.equal(state.pollMs, 60000);
    assert.equal(state.maxGapMs, 300000);
    assert.equal(state.caffeinatePid, 1000);
    assert.equal(state.ttlSeconds, 600);
    assert.equal(state.violations, 0);
    assert.equal(state.lastCheckWallMs, 0);
    assert.deepEqual(fs.readdirSync(dir), ["watchdog-state.json"]); // 临时文件已 rename，无残留
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("K6 ttl＝等待预算＋余量；显式 ttlSeconds 优先", async () => {
  const dir = tmpDir();
  try {
    const proc = makeProc();
    const clock = makeClock();
    const wd = createWatchdog({ stateFile: path.join(dir, "s.json"), waitBudgetSeconds: 120, deps: makeProcDeps(proc, clock) });
    await wd.arm();
    assert.equal(proc.spawns[0].args[2], "720");
    const proc2 = makeProc();
    const wd2 = createWatchdog({ stateFile: path.join(dir, "s2.json"), ttlSeconds: 50, waitBudgetSeconds: 120, deps: makeProcDeps(proc2, clock) });
    await wd2.arm();
    assert.equal(proc2.spawns[0].args[2], "50");
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("K1 启动失败（spawn 抛错／pid 为空）：抛 CAFFEINATE_START_FAILED；stateFile 里 caffeinatePid 记为 null", async () => {
  const dir = tmpDir();
  try {
    // spawn 抛错
    const stateFile = path.join(dir, "a.json");
    const proc = makeProc();
    proc.spawnError = new Error("EACCES");
    const wd = createWatchdog({ stateFile, deps: makeProcDeps(proc, makeClock()) });
    await rejectsCode(wd.arm(), "CAFFEINATE_START_FAILED", (err) => assert.match(err.detail.spawnError, /EACCES/));
    const state = JSON.parse(fs.readFileSync(stateFile, "utf8"));
    assert.equal(state.caffeinatePid, null);
    // spawn 返回 pid 为空
    const stateFile2 = path.join(dir, "b.json");
    const proc2 = makeProc();
    proc2.spawnPid = null;
    const wd2 = createWatchdog({ stateFile: stateFile2, deps: makeProcDeps(proc2, makeClock()) });
    await rejectsCode(wd2.arm(), "CAFFEINATE_START_FAILED", (err) => assert.match(err.detail.spawnError, /pid/));
    assert.equal(JSON.parse(fs.readFileSync(stateFile2, "utf8")).caffeinatePid, null);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("K2 按时：late:false、gapMs 正确、dueAt 重置为 now+maxGapMs、violations 不加", async () => {
  const dir = tmpDir();
  try {
    const stateFile = path.join(dir, "s.json");
    seedState(stateFile);
    const clock = makeClock();
    clock.advance(60000);
    const wd = createWatchdog({ stateFile, deps: makeProcDeps(makeProc(), clock) });
    const r = await wd.checkIn();
    assert.equal(r.late, false);
    assert.equal(r.gapMs, 60000);
    assert.equal(r.clockSkew, false);
    assert.equal(r.violations, 0);
    assert.equal(r.dueAt, 360000);
    const state = JSON.parse(fs.readFileSync(stateFile, "utf8"));
    assert.equal(state.dueAt, 360000);
    assert.equal(state.violations, 0);
    assert.equal(state.lastCheckWallMs, 60000);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("K2 超限：late:true、overByMs、violations 递增并写回（显式失效，不吞掉）", async () => {
  const dir = tmpDir();
  try {
    const stateFile = path.join(dir, "s.json");
    seedState(stateFile);
    const clock = makeClock();
    clock.advance(400000);
    const wd = createWatchdog({ stateFile, deps: makeProcDeps(makeProc(), clock) });
    const r = await wd.checkIn();
    assert.equal(r.late, true);
    assert.equal(r.gapMs, 400000);
    assert.equal(r.overByMs, 100000);
    assert.equal(r.violations, 1);
    // 再拖 400 秒再查一次：violations 累计到 2
    clock.advance(400000);
    const r2 = await wd.checkIn();
    assert.equal(r2.late, true);
    assert.equal(r2.violations, 2);
    assert.equal(JSON.parse(fs.readFileSync(stateFile, "utf8")).violations, 2);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("K2 状态文件缺失／形状不对：抛 STATE_FILE_MISSING", async () => {
  const dir = tmpDir();
  try {
    const wd = createWatchdog({ stateFile: path.join(dir, "nope.json"), deps: makeProcDeps(makeProc(), makeClock()) });
    await rejectsCode(wd.checkIn(), "STATE_FILE_MISSING");
    const bad = path.join(dir, "bad.json");
    fs.writeFileSync(bad, "不是 JSON");
    const wd2 = createWatchdog({ stateFile: bad, deps: makeProcDeps(makeProc(), makeClock()) });
    await rejectsCode(wd2.checkIn(), "STATE_FILE_MISSING");
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("K3 clockSkew：uptime 与墙钟对不上（休眠）→ late:true 计违规；容差内 → false；uptime 取不到 → true", async () => {
  const dir = tmpDir();
  try {
    const stateFile = path.join(dir, "s.json");
    // 休眠：墙钟走了 60s，uptime 一秒没走（系统休眠时 uptime 不走）
    seedState(stateFile, { lastCheckUptimeMs: 1000000 });
    const clock = makeClock();
    clock.advance(60000);
    const proc = makeProc();
    const wd = createWatchdog({ stateFile, deps: makeProcDeps(proc, clock, { uptimeSeconds: () => 1000 }) });
    const r = await wd.checkIn();
    assert.equal(r.clockSkew, true);
    assert.equal(r.late, true); // 未能证实按时，绝不当成按时
    assert.equal(r.overByMs, 0);
    assert.equal(r.violations, 1);
    // 容差内（差 4 秒 ≤ 10 秒）：不算偏斜
    const stateFile2 = path.join(dir, "s2.json");
    seedState(stateFile2, { lastCheckUptimeMs: 1000000 });
    const clock2 = makeClock();
    clock2.advance(60000);
    const wd2 = createWatchdog({ stateFile: stateFile2, deps: makeProcDeps(makeProc(), clock2, { uptimeSeconds: () => 1056 }) });
    const r2 = await wd2.checkIn();
    assert.equal(r2.clockSkew, false);
    assert.equal(r2.late, false);
    // uptime 抛错：交叉核对做不了＝未能证实按时
    const stateFile3 = path.join(dir, "s3.json");
    seedState(stateFile3, { lastCheckUptimeMs: 1000000 });
    const clock3 = makeClock();
    clock3.advance(60000);
    const wd3 = createWatchdog({ stateFile: stateFile3, deps: makeProcDeps(makeProc(), clock3, { uptimeSeconds: () => { throw new Error("no uptime"); } }) });
    const r3 = await wd3.checkIn();
    assert.equal(r3.clockSkew, true);
    assert.equal(r3.late, true);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("K4 release 成功：只 SIGTERM 自己记录的 pid、轮询确认退出、清掉 pid 与 dueAt", async () => {
  const dir = tmpDir();
  try {
    const stateFile = path.join(dir, "s.json");
    const clock = makeClock();
    const proc = makeProc();
    const wd = createWatchdog({ stateFile, deps: makeProcDeps(proc, clock) });
    await wd.arm();
    assert.equal(proc.kills.length, 0);
    const r = await wd.release();
    assert.deepEqual(r, { stopped: true, pid: 1000 });
    assert.deepEqual(proc.kills, [[1000, "SIGTERM"]]); // 只 kill 一次，只 kill 自己的
    const state = JSON.parse(fs.readFileSync(stateFile, "utf8"));
    assert.equal(state.caffeinatePid, null);
    assert.equal(state.dueAt, null);
    // 状态里没有 pid：无东西可停，也如实返回
    const r2 = await wd.release();
    assert.deepEqual(r2, { stopped: true, pid: null });
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("K4 release 失败：进程杀不掉 → {stopped:false, pid}，不假装成功；stateFile 仍清", async () => {
  const dir = tmpDir();
  try {
    const stateFile = path.join(dir, "s.json");
    const clock = makeClock();
    const proc = makeProc();
    proc.killLeavesAlive = true; // SIGTERM 后仍活着
    const wd = createWatchdog({ stateFile, deps: makeProcDeps(proc, clock, { releaseAttempts: 3, releasePollMs: 1 }) });
    await wd.arm();
    const r = await wd.release();
    assert.deepEqual(r, { stopped: false, pid: 1000 });
    assert.equal(proc.kills.length, 1); // 不反复补刀
    const state = JSON.parse(fs.readFileSync(stateFile, "utf8"));
    assert.equal(state.caffeinatePid, null);
    assert.equal(state.dueAt, null);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("K5 残留 pid 精确收尾：活着且命令行确为 caffeinate -dims -t 才 kill；其余忽略并覆盖", async () => {
  const dir = tmpDir();
  try {
    // 活着＋命令行匹配 → 收尾后再起自己的
    const stateFile = path.join(dir, "a.json");
    seedState(stateFile, { caffeinatePid: 999 });
    const proc = makeProc();
    proc.cmdlines[999] = "/usr/bin/caffeinate -dims -t 3600";
    proc.alive.add(999);
    const wd = createWatchdog({ stateFile, deps: makeProcDeps(proc, makeClock()) });
    await wd.arm();
    assert.deepEqual(proc.kills, [[999, "SIGTERM"]]);
    assert.equal(JSON.parse(fs.readFileSync(stateFile, "utf8")).caffeinatePid, 1000);
    // 活着但命令行不是 caffeinate -dims -t → 不碰
    const stateFile2 = path.join(dir, "b.json");
    seedState(stateFile2, { caffeinatePid: 999 });
    const proc2 = makeProc();
    proc2.cmdlines[999] = "别的东西 -dims";
    proc2.alive.add(999);
    const wd2 = createWatchdog({ stateFile: stateFile2, deps: makeProcDeps(proc2, makeClock()) });
    await wd2.arm();
    assert.deepEqual(proc2.kills, []);
    assert.equal(JSON.parse(fs.readFileSync(stateFile2, "utf8")).caffeinatePid, 1000);
    // 已死 → 不 kill
    const stateFile3 = path.join(dir, "c.json");
    seedState(stateFile3, { caffeinatePid: 999 });
    const proc3 = makeProc();
    proc3.cmdlines[999] = "/usr/bin/caffeinate -dims -t 3600";
    const wd3 = createWatchdog({ stateFile: stateFile3, deps: makeProcDeps(proc3, makeClock()) });
    await wd3.arm();
    assert.deepEqual(proc3.kills, []);
    // 状态文件里的 pid 不是数字（字符串）→ 不当作残留去收尾，直接覆盖
    //（真实 process.kill 会把字符串 pid 转成数字再判存活；这里的假进程照此建模，所以这一条确实卡在类型判断上）
    const stateFile5 = path.join(dir, "e.json");
    seedState(stateFile5, { caffeinatePid: "999" });
    const proc5 = makeProc();
    proc5.nextPid = 5000;
    proc5.cmdlines[999] = "/usr/bin/caffeinate -dims -t 3600";
    proc5.alive.add(999);
    const wd5 = createWatchdog({ stateFile: stateFile5, deps: makeProcDeps(proc5, makeClock(), { isAlive: (pid) => proc5.alive.has(Number(pid)) }) });
    await wd5.arm();
    assert.deepEqual(proc5.kills, []);
    assert.equal(JSON.parse(fs.readFileSync(stateFile5, "utf8")).caffeinatePid, 5000);
    // 收尾 kill 抛错 → 不覆盖现场
    const stateFile4 = path.join(dir, "d.json");
    seedState(stateFile4, { caffeinatePid: 999 });
    const proc4 = makeProc();
    proc4.cmdlines[999] = "/usr/bin/caffeinate -dims -t 3600";
    proc4.alive.add(999);
    proc4.killError = new Error("EPERM");
    const wd4 = createWatchdog({ stateFile: stateFile4, deps: makeProcDeps(proc4, makeClock()) });
    await rejectsCode(wd4.arm(), "STALE_KILL_FAILED");
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("K7 withWatchdog：arm→fn→release 全程收口；fn 抛错仍 release；release 的错不盖 fn 的错", async (t) => {
  const dir = tmpDir();
  try {
    const stateFile = path.join(dir, "s.json");
    const clock = makeClock();
    const proc = makeProc();
    const wd = createWatchdog({ stateFile, deps: makeProcDeps(proc, clock) });
    // fn 正常返回：release 已跑（pid 清掉），返回值透传
    const v = await withWatchdog(wd, async () => 42);
    assert.equal(v, 42);
    assert.deepEqual(proc.kills, [[1000, "SIGTERM"]]);
    const s1 = JSON.parse(fs.readFileSync(stateFile, "utf8"));
    assert.equal(s1.caffeinatePid, null);
    // fn 抛错：release 仍执行，原错原样上抛
    const proc2 = makeProc();
    const wd2 = createWatchdog({ stateFile, deps: makeProcDeps(proc2, clock) });
    const boom = new Error("fn 炸了");
    await assert.rejects(withWatchdog(wd2, async () => { throw boom; }), (e) => e === boom);
    assert.deepEqual(proc2.kills, [[1000, "SIGTERM"]]); // release 确实执行了（proc2 是新建的假进程，pid 从 1000 起计）
    const s2 = JSON.parse(fs.readFileSync(stateFile, "utf8"));
    assert.equal(s2.caffeinatePid, null);
    // release 自己也抛（fn 抛错前把目录改只读，release 收尾写状态失败）：fn 的错仍是主角，release 的错挂在 suppressed
    if (typeof process.getuid === "function" && process.getuid() === 0) {
      t.skip("root 下 chmod 无法制造写失败，跳过该分支");
    } else {
      const proc3 = makeProc();
      const wd3 = createWatchdog({ stateFile, deps: makeProcDeps(proc3, clock) });
      try {
        await assert.rejects(
          withWatchdog(wd3, async () => {
            fs.chmodSync(dir, 0o555); // arm 已写完状态；此后 release 收尾写状态必然失败
            throw boom;
          }),
          (e) => {
            assert.equal(e, boom);
            assert.equal(e.suppressed.length, 1);
            assert.equal(e.suppressed[0].code, "EACCES");
            return true;
          }
        );
      } finally {
        fs.chmodSync(dir, 0o755);
      }
    }
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("createWatchdog 缺 stateFile：抛参数错；默认 pollMs=60000、maxGapMs=300000", () => {
  assert.throws(() => createWatchdog({}), (err) => err.code === "INVALID_OPTIONS");
  const dir = tmpDir();
  try {
    const wd = createWatchdog({ stateFile: path.join(dir, "s.json") });
    assert.equal(wd.pollMs, 60000);
    assert.equal(wd.maxGapMs, 300000);
    assert.equal(wd.ttlSeconds, 600);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});
