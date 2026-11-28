"use strict";
// composer_verify：发送前的正文校验——以 DOM 结构为真值，不靠正则猜。
//
// 用在 ChatGPT 网页输入框（ProseMirror composer）上：消息里的裸 URL 会在填入后的一两秒内被换成
// 「自动链接」节点（带 data-rich-text-generated-autolink 的 span，里面有一个不可编辑的图标组件）。
// innerText 因此会在链接文字前多出一个换行，而 textContent 不多。只看 innerText 会误报不一致，
// 只凭「换行后面是 https://」就删换行又可能掩盖真实差异。
//
// 用法（页面内执行 reader，结果交给纯函数判定）：
//   const dom = await tab.evaluate(readComposerDom);            // 读「可见 composer」的结构
//   const r = verifyComposer(want, dom, dom && dom.innerText);  // want＝要发送的单行原文
//   if (!r.ok) 停下：不重发、不重填，按 r.reason 处理
// 读数要等稳定：const stable = await readUntilStable(() => tab.evaluate(readComposerDom));
//
// 判定规则（任何一条不满足都 fail-closed）：
//   R1 want 必须单行（协议要求）；含换行直接判不合格，不做任何归一化。
//   R2 读不到 DOM（可见 composer 不是恰好一个）→ UNCERTAIN，不放行。
//   R3 composer 里必须只有一个块（一段）。
//   R4 按 DOM 顺序把文本节点与自动链接节点的文字原样拼接（不删任何空白），必须与 want 逐字符全等。
//   R5 每个自动链接节点的文字必须等于它登记的 href，且是 http(s) URL；出现别的不可编辑装饰节点 → UNCERTAIN。
//   R6 innerText 只允许在「自动链接节点的文字」之前多出恰好一个换行；其余任何差异都必须失败。
//   只有 R1–R6 全过才 ok；归一化后的正文恒等于 want。

function fail(reason, detail) {
  return { ok: false, reason, detail: detail === undefined ? null : detail };
}

function firstDiff(a, b) {
  let i = 0;
  while (i < a.length && i < b.length && a[i] === b[i]) i += 1;
  return { at: i, want: a.slice(Math.max(0, i - 10), i + 20), got: b.slice(Math.max(0, i - 10), i + 20) };
}

// 页面内执行的自包含函数：只读，不改动页面。
// 可见 composer 的选取与 chatgpt-web-composer-inject §3 一致——过滤掉不可见的（隐藏表单那一份），取末位。
function readComposerDom() {
  const all = Array.from(document.querySelectorAll('[contenteditable="true"][aria-label="询问 ChatGPT"]'));
  const visible = all.filter((el) => el.offsetParent !== null && el.getBoundingClientRect().width > 0);
  if (visible.length !== 1) return null;
  const el = visible[0];
  const form = el.closest("form");
  const thinkBtn = form
    ? Array.from(form.querySelectorAll("button")).find((b) => (b.innerText || "").trim() === "思考")
    : null;
  const blocks = Array.from(el.children);
  const segments = [];
  const walk = (node) => {
    if (node.nodeType === 3) {
      if (node.nodeValue) segments.push({ kind: "text", text: node.nodeValue });
      return;
    }
    if (node.nodeType !== 1) return;
    if (node.hasAttribute("data-rich-text-generated-autolink")) {
      // 不下钻：里面的图标组件是 contenteditable=false 的装饰，不属于正文
      segments.push({ kind: "autolink", text: node.textContent || "", href: node.getAttribute("text-link-href") || "" });
      return;
    }
    if (node.tagName === "BR") {
      segments.push({ kind: "br" });
      return;
    }
    if (node.hasAttribute("contenteditable") && node.getAttribute("contenteditable") === "false") {
      segments.push({ kind: "widget", text: node.textContent || "" });
      return;
    }
    for (const child of node.childNodes) walk(child);
  };
  for (const b of blocks) {
    walk(b);
    segments.push({ kind: "block-end" });
  }
  return {
    visibleCount: visible.length,
    blockCount: blocks.length,
    textContent: el.textContent || "",
    innerText: el.innerText || "",
    segments,
    thinking: thinkBtn
      ? { pressed: thinkBtn.getAttribute("aria-pressed"), disabled: thinkBtn.disabled === true }
      : null,
  };
}

// want：要发送的单行原文；dom：readComposerDom() 的返回；innerText：同一时刻读到的 innerText（缺省用 dom.innerText）
function verifyComposer(want, dom, innerText) {
  if (typeof want !== "string" || /[\r\n]/.test(want)) return fail("WANT_NOT_SINGLE_LINE");
  if (!dom || typeof dom !== "object" || !Array.isArray(dom.segments)) return fail("UNCERTAIN_NO_DOM");
  if (dom.visibleCount !== 1) return fail("UNCERTAIN_NO_DOM");
  if (dom.blockCount !== 1) return fail("CONTENT_BLOCK_COUNT", dom.blockCount);

  const content = dom.segments.filter((s) => s.kind !== "block-end");
  if (content.some((s) => s.kind === "br")) {
    // 空编辑器（只有一个占位换行）只有在 want 也为空时才算一致
    const onlyBr = content.every((s) => s.kind === "br");
    if (want === "" && onlyBr && dom.textContent === "") return { ok: true, normalized: "", removedNewlines: 0, removedAt: [] };
    return fail("CONTENT_BREAK");
  }
  if (content.some((s) => s.kind === "widget")) return fail("UNCERTAIN_WIDGET", content.filter((s) => s.kind === "widget").map((s) => s.text));

  // R4 结构真值：原样拼接，不删任何空白
  const rebuilt = content.map((s) => s.text).join("");
  if (rebuilt !== want) return fail("CONTENT_DIFF", firstDiff(want, rebuilt));

  // R5 每个自动链接都必须自证：文字＝登记的 href，且是 http(s) URL
  const autolinks = content.filter((s) => s.kind === "autolink");
  for (const s of autolinks) {
    if (s.text !== s.href || !/^https?:\/\/\S+$/.test(s.text)) return fail("UNCERTAIN_AUTOLINK", s);
  }

  // R6 innerText 逐段解释：只有自动链接文字之前允许恰好一个换行
  const text = typeof innerText === "string" ? innerText : String(dom.innerText || "");
  let i = 0;
  const removedAt = [];
  for (const s of content) {
    if (s.kind === "autolink" && text.startsWith("\n", i) && text.startsWith(s.text, i + 1)) {
      removedAt.push(i);
      i += 1;
    }
    if (!text.startsWith(s.text, i)) return fail("INNERTEXT_MISMATCH", { at: i, segment: s, around: text.slice(Math.max(0, i - 10), i + 30) });
    i += s.text.length;
  }
  if (i !== text.length) return fail("INNERTEXT_TRAILING", { at: i, rest: text.slice(i, i + 30) });

  return { ok: true, normalized: rebuilt, removedNewlines: removedAt.length, removedAt };
}

// 思考模式（作者令：发消息前必须开着）。读的是「可见 composer 所在表单」里的开关——隐藏表单那一份不作数。
function thinkingOn(dom) {
  return !!(dom && dom.thinking && dom.thinking.pressed === "true" && dom.thinking.disabled === false);
}

// 等读数稳定：连续两次（序列化后）相同才返回；maxReads 次内没稳定 → null（按不确定处理，不放行）
async function readUntilStable(read, options) {
  const intervalMs = (options && options.intervalMs) || 700;
  const maxReads = (options && options.maxReads) || 6;
  let prev;
  for (let n = 0; n < maxReads; n += 1) {
    const cur = await read();
    if (n > 0 && JSON.stringify(cur) === JSON.stringify(prev)) return cur;
    prev = cur;
    if (n < maxReads - 1) await new Promise((resolve) => setTimeout(resolve, intervalMs));
  }
  return null;
}

module.exports = { readComposerDom, verifyComposer, thinkingOn, readUntilStable };
