"use strict";
// composer_verify 的契约测试。运行：node --test system/skills/chatgpt-web-composer-inject/scripts/test_composer_verify.js
// 隔离：只用手工搭的 DOM 结构描述（readComposerDom 的返回形状），不碰浏览器。
const test = require("node:test");
const assert = require("node:assert/strict");
const { verifyComposer, thinkingOn, readUntilStable } = require("./composer_verify.js");

// 搭一份 readComposerDom 形状的描述：T＝文本，L＝自动链接（文字必须等于 href），B＝块结束
function dom(segments, extra) {
  return Object.assign({ visibleCount: 1, blockCount: 1, segments: segments.concat([{ kind: "block-end" }]),
                         textContent: segments.map((s) => s.text).join(""), innerText: "" }, extra || {});
}
const T = (text) => ({ kind: "text", text });
const L = (href) => ({ kind: "autolink", text: href, href });

const URL_A = "https://example.test/alpha";
const URL_B = "https://example.test/beta";
const ONE = "许可：" + URL_A + "（head";
const TWO = "甲 " + URL_A + " 乙 " + URL_B + " 丙";

test("1 真正的链接渲染换行：允许精确归一化，归一化后等于原文", () => {
  const r = verifyComposer(ONE, dom([T("许可："), L(URL_A), T("（head")]), "许可：\n" + URL_A + "（head");
  assert.equal(r.ok, true);
  assert.equal(r.normalized, ONE);
  assert.deepEqual(r.removedAt, [3]);
  // 换行还没出现的那一瞬（链接化前后都可能读到）同样通过
  const r2 = verifyComposer(ONE, dom([T("许可："), L(URL_A), T("（head")]), ONE);
  assert.equal(r2.ok, true);
  assert.equal(r2.removedNewlines, 0);
});

test("2 普通正文换行：保留，不被归一化吞掉", () => {
  // want 本身含换行 → 直接判不合格，不做归一化
  const a = verifyComposer("第一行\n第二行", dom([T("第一行"), T("第二行")]), "第一行\n第二行");
  assert.equal(a.ok, false);
  assert.equal(a.reason, "WANT_NOT_SINGLE_LINE");
  // want 单行，但 innerText 在非链接位置多了一个换行 → 必须失败，换行不得被删
  const b = verifyComposer("第一行 第二行", dom([T("第一行 "), T("第二行")]), "第一行 \n第二行");
  assert.equal(b.ok, false);
  assert.equal(b.reason, "INNERTEXT_MISMATCH");
});

test("3 URL 前真实插入了换行但没有对应的链接节点：必须失败", () => {
  // DOM 里 URL 只是普通文本的一部分，innerText 却在它前面多了一个换行
  const d = dom([T("甲 "), T(URL_A + " 乙")]);
  const r = verifyComposer("甲 " + URL_A + " 乙", d, "甲 \n" + URL_A + " 乙");
  assert.equal(r.ok, false);
  assert.equal(r.reason, "INNERTEXT_MISMATCH");
  // DOM 本身多出一段（真实换段）→ 块数不对
  const two = verifyComposer("甲", Object.assign(dom([T("甲")]), { blockCount: 2 }), "甲");
  assert.equal(two.ok, false);
  assert.equal(two.reason, "CONTENT_BLOCK_COUNT");
});

test("4 正文缺失、错字、字符变化：必须失败", () => {
  const good = dom([T("许可："), L(URL_A), T("（head")]);
  const miss = verifyComposer(ONE, dom([T("许可："), L(URL_A)]), "许可：\n" + URL_A);
  assert.equal(miss.ok, false);
  assert.equal(miss.reason, "CONTENT_DIFF");
  assert.equal(miss.detail.at, ONE.length - 5);
  const typo = verifyComposer(ONE, dom([T("许可："), L(URL_A), T("（haed")]), "许可：\n" + URL_A + "（haed");
  assert.equal(typo.ok, false);
  assert.equal(typo.reason, "CONTENT_DIFF");
  // 只差一个空格也算差异——不做任何去空白
  const space = verifyComposer("a b", dom([T("a  b")]), "a  b");
  assert.equal(space.ok, false);
  assert.equal(space.reason, "CONTENT_DIFF");
  // 首尾多出空白同样失败
  assert.equal(verifyComposer("a b", dom([T(" a b")]), " a b").ok, false);
  assert.equal(verifyComposer("a b", dom([T("a b ")]), "a b ").ok, false);
  // 链接文字与登记的 href 不一致 → 不能证明是渲染产物 → 不确定
  const forged = dom([T("许可："), { kind: "autolink", text: URL_A, href: "https://evil.test/x" }, T("（head")]);
  const fr = verifyComposer(ONE, forged, "许可：\n" + URL_A + "（head");
  assert.equal(fr.ok, false);
  assert.equal(fr.reason, "UNCERTAIN_AUTOLINK");
});

test("5 多个 URL：逐个验证对应节点，不误删其他换行", () => {
  const d = dom([T("甲 "), L(URL_A), T(" 乙 "), L(URL_B), T(" 丙")]);
  const ok = verifyComposer(TWO, d, "甲 \n" + URL_A + " 乙 \n" + URL_B + " 丙");
  assert.equal(ok.ok, true);
  assert.equal(ok.normalized, TWO);
  assert.equal(ok.removedNewlines, 2);
  // 只有一个链接前有换行：允许
  assert.equal(verifyComposer(TWO, d, "甲 \n" + URL_A + " 乙 " + URL_B + " 丙").ok, true);
  // 第二个 URL 前有换行，但 DOM 里它不是链接节点（只是文本）→ 失败
  const half = dom([T("甲 "), L(URL_A), T(" 乙 " + URL_B + " 丙")]);
  const bad = verifyComposer(TWO, half, "甲 \n" + URL_A + " 乙 \n" + URL_B + " 丙");
  assert.equal(bad.ok, false);
  assert.equal(bad.reason, "INNERTEXT_MISMATCH");
  // 链接前有连续两个换行 → 只允许一个 → 失败
  const dbl = verifyComposer(TWO, d, "甲 \n\n" + URL_A + " 乙 \n" + URL_B + " 丙");
  assert.equal(dbl.ok, false);
  assert.equal(dbl.reason, "INNERTEXT_MISMATCH");
});

test("6 读不到 DOM、或出现无法解释的节点：判不确定，不放行", () => {
  assert.equal(verifyComposer("x", null, "x").reason, "UNCERTAIN_NO_DOM");
  assert.equal(verifyComposer("x", undefined, "x").reason, "UNCERTAIN_NO_DOM");
  assert.equal(verifyComposer("x", { segments: [] }, "x").reason, "UNCERTAIN_NO_DOM");
  assert.equal(verifyComposer("x", Object.assign(dom([T("x")]), { visibleCount: 2 }), "x").reason, "UNCERTAIN_NO_DOM");
  // 别的不可编辑装饰节点（如 @ 提及组件）→ 结构无法解释
  const w = verifyComposer("x", dom([T("x"), { kind: "widget", text: "@某人" }]), "x");
  assert.equal(w.ok, false);
  assert.equal(w.reason, "UNCERTAIN_WIDGET");
  // 编辑器里真实的换行符
  assert.equal(verifyComposer("x", dom([T("x"), { kind: "br" }]), "x").reason, "CONTENT_BREAK");
});

test("7 空编辑器：只有 want 也为空时才算一致", () => {
  const empty = dom([{ kind: "br" }], { textContent: "", innerText: "\n" });
  assert.equal(verifyComposer("", empty, "\n").ok, true);
  assert.equal(verifyComposer("x", empty, "\n").reason, "CONTENT_BREAK");
});

test("8 思考模式：只认可见 composer 所在表单里唯一、可见、未禁用且已按下的开关", () => {
  const on = { thinking: { count: 1, visible: true, pressed: "true", disabled: false } };
  assert.equal(thinkingOn(on), true);
  const off = (patch) => thinkingOn({ thinking: Object.assign({}, on.thinking, patch) });
  assert.equal(off({ pressed: "false" }), false);      // 关着
  assert.equal(off({ disabled: true }), false);        // 禁用（隐藏表单那一份常是「按下但禁用」）
  assert.equal(off({ visible: false }), false);        // 开关自己不可见
  assert.equal(off({ count: 2, ambiguous: true }), false);   // 不唯一
  assert.equal(off({ count: 0 }), false);
  delete ({}).x;
  const noCount = { thinking: { visible: true, pressed: "true", disabled: false } };
  assert.equal(thinkingOn(noCount), false);            // 旧形状（没有 count）不再被接受
  assert.equal(thinkingOn({ thinking: null }), false);
  assert.equal(thinkingOn(null), false);
});

test("9 等读数稳定：连续两次相同才返回；一直变则返回 null", async () => {
  const seq = [["a"], ["a"], ["a"]];
  const stable = await readUntilStable(async () => seq.shift(), { intervalMs: 1, maxReads: 4 });
  assert.deepEqual(stable, ["a"]);
  let n = 0;
  const never = await readUntilStable(async () => ({ n: n++ }), { intervalMs: 1, maxReads: 4 });
  assert.equal(never, null);
  assert.equal(n, 4);
  // 第二次起才稳定（链接化在两次读取之间完成）
  const late = [dom([T("x")]).segments, dom([T("x"), L(URL_A)]).segments, dom([T("x"), L(URL_A)]).segments];
  const s2 = await readUntilStable(async () => late.shift(), { intervalMs: 1, maxReads: 5 });
  assert.equal(s2.length, 3);
});

// ---- 页面内读取函数 readComposerDom：用最小假 DOM 测它的选取与分段逻辑 ----
// 今天实际踩到的坑：页面有两个同名输入框（一个在隐藏表单里），选错就会读到另一份内容和另一个思考开关。
function fakeElement(tag, attrs, childNodes, extra) {
  const node = Object.assign({ nodeType: 1, tagName: tag.toUpperCase(), attrs: Object.assign({}, attrs), childNodes: childNodes || [] }, extra || {});
  node.hasAttribute = (n) => n in node.attrs;
  node.getAttribute = (n) => (n in node.attrs ? node.attrs[n] : null);
  if (!node.querySelectorAll) node.querySelectorAll = () => [];
  if (!node.querySelector) node.querySelector = () => null;
  Object.defineProperty(node, "children", { get: () => node.childNodes.filter((c) => c.nodeType === 1) });
  Object.defineProperty(node, "textContent", {
    get: () => node.childNodes.map((c) => (c.nodeType === 3 ? c.nodeValue : c.nodeType === 1 ? c.textContent : "")).join(""),
  });
  return node;
}
const fakeText = (nodeValue) => ({ nodeType: 3, nodeValue });
const CLICKS = [];   // 每个用例自行清空；记录被点击的按钮对象
function fakeThinking(pressed, disabled, opts) {
  const o = opts || {};
  const btn = fakeElement("button", { "aria-pressed": pressed }, [fakeText("思考")], {
    innerText: "思考", disabled: !!disabled,
    offsetParent: o.hidden ? null : {},
    getBoundingClientRect: () => ({ width: o.zeroWidth ? 0 : 84, height: 36 }),
  });
  btn.click = () => { CLICKS.push(btn); if (o.onClick) o.onClick(btn); };
  return btn;
}
function fakeComposer(paragraphs, opts) {
  const o = opts || {};
  const btns = o.buttons || [fakeThinking(o.pressed === undefined ? "true" : o.pressed, o.disabled)];
  const form = fakeElement("form", {}, [], { querySelectorAll: (sel) => (sel === "button" ? btns : []) });
  const composer = fakeElement("div", { contenteditable: "true", "aria-label": "询问 ChatGPT", class: "ProseMirror" }, paragraphs, {
    innerText: o.innerText === undefined ? "PLACEHOLDER" : o.innerText,
    offsetParent: o.hidden ? null : {},
    getBoundingClientRect: () => ({ width: o.zeroWidth ? 0 : 732, height: o.zeroWidth ? 0 : 26 }),
    closest: (sel) => (sel === "form" ? form : null),
  });
  return composer;
}
const autolink = (href) => fakeElement("span", { "data-rich-text-generated-autolink": "", "text-link-href": href, class: "Mention-x" }, [
  fakeElement("span", { "data-inline-url-icon": "", class: "ProseMirror-widget", contenteditable: "false", "aria-hidden": "true" }, [fakeText("")]),
  fakeText(href),
]);
const para = (...children) => fakeElement("p", {}, children);
function withDocument(composers, fn) {
  const prev = global.document;
  global.document = { querySelectorAll: (sel) => (sel === '[contenteditable="true"][aria-label="询问 ChatGPT"]' ? composers : []) };
  try { return fn(); } finally { if (prev === undefined) delete global.document; else global.document = prev; }
}
const readerSrc = require("node:fs").readFileSync(require.resolve("./composer_verify.js"), "utf8");
const readerBody = readerSrc.slice(readerSrc.indexOf("function readComposerDom()"), readerSrc.indexOf("function turnThinkingOn()"));
const readComposerDom = new Function(readerBody + "\nreturn readComposerDom;")();
const toggleBody = readerSrc.slice(readerSrc.indexOf("function turnThinkingOn()"), readerSrc.indexOf("// want：要发送的单行原文"));
const turnThinkingOn = new Function(toggleBody + "\nreturn turnThinkingOn;")();

test("10 两个页面内函数都是自包含的（不引用模块作用域，可被序列化到页面执行）", () => {
  assert.ok(readerBody.length > 0);
  assert.ok(toggleBody.length > 0);
  for (const [name, body] of [["readComposerDom", readerBody], ["turnThinkingOn", toggleBody]]) {
    for (const sym of ["verifyComposer", "thinkingOn", "readUntilStable", "turnThinkingOn", "module", "require", "fail("]) {
      if (sym === name) continue;
      assert.equal(body.includes(sym), false, name + " 引用了模块作用域：" + sym);
    }
  }
  assert.equal(typeof readComposerDom, "function");
  assert.equal(typeof turnThinkingOn, "function");
});

test("11 读取函数选的是可见的那一个输入框，不是隐藏表单那一份", () => {
  const hidden = fakeComposer([para(fakeText("隐藏表单里的草稿"))], { hidden: true, pressed: "true", disabled: true, innerText: "隐藏表单里的草稿" });
  const visible = fakeComposer([para(fakeText("许可："), autolink(URL_A), fakeText("（head"))],
                               { innerText: "许可：\n" + URL_A + "（head", pressed: "false", disabled: false });
  const domRead = withDocument([hidden, visible], () => readComposerDom());
  assert.deepEqual(domRead.segments, [
    { kind: "text", text: "许可：" }, { kind: "autolink", text: URL_A, href: URL_A }, { kind: "text", text: "（head" }, { kind: "block-end" },
  ]);
  assert.equal(domRead.visibleCount, 1);
  assert.equal(domRead.blockCount, 1);
  assert.equal(domRead.textContent, ONE);
  // 思考开关取自可见输入框所在的表单（关着），而不是隐藏表单那一份（开着但禁用）
  assert.deepEqual(domRead.thinking, { count: 1, visible: true, pressed: "false", disabled: false });
  assert.equal(thinkingOn(domRead), false);
  // 自动链接里的图标组件不下钻、不算正文
  assert.equal(domRead.segments.some((s) => s.kind === "widget"), false);
  // 读到的结构交给判定函数：真实渲染换行被精确归一化
  const r = verifyComposer(ONE, domRead, domRead.innerText);
  assert.equal(r.ok, true);
  assert.equal(r.normalized, ONE);
});

test("12 可见输入框不是恰好一个、或宽度为 0：读取函数返回 null（不确定）", () => {
  const a = fakeComposer([para(fakeText("a"))], { innerText: "a" });
  const b = fakeComposer([para(fakeText("b"))], { innerText: "b" });
  assert.equal(withDocument([a, b], () => readComposerDom()), null);                       // 两个都可见
  assert.equal(withDocument([], () => readComposerDom()), null);                              // 一个都没有
  assert.equal(withDocument([fakeComposer([para(fakeText("c"))], { hidden: true, innerText: "c" })], () => readComposerDom()), null);   // 只有隐藏的
  assert.equal(withDocument([fakeComposer([para(fakeText("d"))], { zeroWidth: true, innerText: "d" })], () => readComposerDom()), null); // 可见但宽度 0
});

test("13 读取函数如实报告多段、占位换行、别的装饰节点", () => {
  const two = withDocument([fakeComposer([para(fakeText("甲")), para(fakeText("乙"))], { innerText: "甲\n乙" })], () => readComposerDom());
  assert.equal(two.blockCount, 2);
  assert.equal(two.segments.filter((s) => s.kind === "block-end").length, 2);
  const empty = withDocument([fakeComposer([fakeElement("p", {}, [fakeElement("br", { class: "ProseMirror-trailingBreak" }, [])])], { innerText: "\n" })], () => readComposerDom());
  assert.deepEqual(empty.segments, [{ kind: "br" }, { kind: "block-end" }]);
  const widget = fakeElement("span", { contenteditable: "false", "data-mention": "" }, [fakeText("@某人")]);
  const w = withDocument([fakeComposer([para(fakeText("x"), widget)], { innerText: "x@某人" })], () => readComposerDom());
  assert.deepEqual(w.segments, [{ kind: "text", text: "x" }, { kind: "widget", text: "@某人" }, { kind: "block-end" }]);
  // 表单里找不到思考按钮：如实返回 null，不猜
  const noBtn = withDocument([fakeComposer([para(fakeText("x"))], { innerText: "x", buttons: [] })], () => readComposerDom());
  assert.equal(noBtn.thinking, null);
});

test("14 开关不唯一／不可见／禁用：读取函数如实报告，thinkingOn 为 false；可见表单没有开关时不拿隐藏表单那一份顶替", () => {
  const hiddenBtn = fakeThinking("true", true, { hidden: true });
  const mk = (buttons, innerText) => [fakeComposer([para(fakeText("甲"))], { innerText: innerText || "甲", buttons }),
                                      fakeComposer([para(fakeText("隐藏"))], { hidden: true, innerText: "隐藏", buttons: [hiddenBtn] })];
  // 可见表单里有两个「思考」按钮 → ambiguous
  const two = withDocument(mk([fakeThinking("true"), fakeThinking("false")]), () => readComposerDom());
  assert.deepEqual(two.thinking, { count: 2, ambiguous: true });
  assert.equal(thinkingOn(two), false);
  // 可见表单里的那个按钮自己不可见（按下也不算）
  const invisible = withDocument(mk([fakeThinking("true", false, { hidden: true })]), () => readComposerDom());
  assert.deepEqual(invisible.thinking, { count: 1, visible: false, pressed: "true", disabled: false });
  assert.equal(thinkingOn(invisible), false);
  // 按下但禁用 → 不算开
  const dis = withDocument(mk([fakeThinking("true", true)]), () => readComposerDom());
  assert.equal(thinkingOn(dis), false);
  // 可见表单没有开关：返回 null，而不是隐藏表单里那个「按下但禁用」的
  const none = withDocument(mk([]), () => readComposerDom());
  assert.equal(none.thinking, null);
  assert.equal(thinkingOn(none), false);
});

test("15 turnThinkingOn：隐藏表单「按下但禁用」、可见表单关闭时——只点可见那一个，且只点一次", () => {
  CLICKS.length = 0;
  const hiddenBtn = fakeThinking("true", true, { hidden: true });
  let visiblePressed = "false";
  const visibleBtn = fakeThinking("false", false, { onClick: () => { visiblePressed = "true"; visibleBtn.attrs["aria-pressed"] = "true"; } });
  // 隐藏表单那一份排在 DOM 前面（与真实页面一致：querySelector 先取到它）
  const composers = [fakeComposer([para(fakeText("隐藏"))], { hidden: true, innerText: "隐藏", buttons: [hiddenBtn] }),
                     fakeComposer([para(fakeText("甲"))], { innerText: "甲", buttons: [visibleBtn] })];
  const before = withDocument(composers, () => readComposerDom());
  assert.equal(thinkingOn(before), false);                       // 没有误读隐藏开关
  const r = withDocument(composers, () => turnThinkingOn());
  assert.deepEqual(r, { ok: true, clicked: 1 });
  assert.deepEqual(CLICKS, [visibleBtn]);                        // 点的是可见那一个，隐藏的那个从未被点
  const after = withDocument(composers, () => readComposerDom());
  assert.equal(thinkingOn(after), true);                         // 重新读取确认确实开了
  assert.deepEqual(after.segments, before.segments);             // 正文没变
});

test("16 turnThinkingOn：已开着不动；不唯一／禁用／不可见／找不到可见 composer——不点，如实返回原因", () => {
  CLICKS.length = 0;
  const run = (buttons, composers) => withDocument(composers || [fakeComposer([para(fakeText("x"))], { innerText: "x", buttons })], () => turnThinkingOn());
  assert.deepEqual(run([fakeThinking("true", false)]), { ok: true, clicked: 0, alreadyOn: true });
  assert.deepEqual(run([fakeThinking("true"), fakeThinking("false")]), { ok: false, reason: "UNCERTAIN_TOGGLE_NOT_UNIQUE", clicked: 0, count: 2 });
  assert.deepEqual(run([fakeThinking("false", true)]), { ok: false, reason: "UNCERTAIN_TOGGLE_DISABLED", clicked: 0 });
  assert.deepEqual(run([fakeThinking("false", false, { hidden: true })]), { ok: false, reason: "UNCERTAIN_TOGGLE_HIDDEN", clicked: 0 });
  assert.deepEqual(run([]), { ok: false, reason: "UNCERTAIN_TOGGLE_NOT_UNIQUE", clicked: 0, count: 0 });
  assert.deepEqual(run([fakeThinking("false")], [fakeComposer([para(fakeText("a"))], { innerText: "a" }), fakeComposer([para(fakeText("b"))], { innerText: "b" })]),
                   { ok: false, reason: "UNCERTAIN_NO_COMPOSER", clicked: 0 });
  assert.deepEqual(run([fakeThinking("false")], [fakeComposer([para(fakeText("c"))], { innerText: "c", hidden: true })]),
                   { ok: false, reason: "UNCERTAIN_NO_COMPOSER", clicked: 0 });
  assert.equal(CLICKS.length, 0);                                 // 以上情形一个都没点
});

test("17 切换开关改动了正文时：调用方按 T4 复核会失败（模拟开关把编辑器内容复位）", () => {
  CLICKS.length = 0;
  const btn = fakeThinking("false", false);
  // 模拟：点击开关后可见 composer 的内容被清空
  btn.click = () => { CLICKS.push(btn); btn.attrs["aria-pressed"] = "true"; composer.childNodes[0].childNodes = [fakeElement("br", { class: "ProseMirror-trailingBreak" }, [])]; };
  const composer = fakeComposer([para(fakeText("正文"))], { innerText: "正文", buttons: [btn] });
  const want = "正文";
  const before = withDocument([composer], () => readComposerDom());
  assert.equal(verifyComposer(want, before, before.innerText).ok, true);
  assert.equal(thinkingOn(before), false);
  withDocument([composer], () => turnThinkingOn());
  const after = withDocument([composer], () => readComposerDom());
  assert.equal(thinkingOn(after), true);
  assert.equal(verifyComposer(want, after, after.innerText).reason, "CONTENT_BREAK");   // T4：正文变了就不能发
});
