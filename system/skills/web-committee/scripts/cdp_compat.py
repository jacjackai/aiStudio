#!/usr/bin/env python3
"""cdp_compat.py — web_committee 传输层：裸 CDP 页面级连接 + Playwright API 兼容薄垫片

为什么存在：2026-09-10 起 Chrome 152 拒绝浏览器级 attach（Playwright connect_over_cdp
握手即被拒，全实例一视同仁），页面级直连不受影响（9223 实例实测）。
策略「流程和铁律照旧，传输层换成裸 CDP」：本模块实现 web_committee.py 用到的
Playwright Page/Locator API 子集，上层业务逻辑零改动。

  CDPBrowser(CDP).contexts[0]      — 顶替 sync_playwright().chromium.connect_over_cdp()
  ctx.new_page()                   — PUT /json/new 开 about:blank 页并直连
  Page.goto/evaluate/locator/url/reload/screenshot/wait_for_*/keyboard/close
  Locator.count/.first/.nth/.inner_text/.get_attribute/.click/.evaluate/.press/.set_input_files

选择器支持 CSS + Playwright 引擎子集：`:has-text("X")`（textContent 归一化子串、
大小写不敏感）与 `text="X"`（精确匹配有直接文本节点的元素）；逗号列表可混用。
点击/按键走 Input.dispatchMouseEvent / Input.dispatchKeyEvent（浏览器信任事件，
isTrusted=true，与 Playwright 同通道）。
"""
import base64
import json
import re
import time
import urllib.request

import websocket

# SO-144 探活 UA 契约（JUSTWORK 403 假卡点教训）：本模块所有裸 HTTP 请求统一带
# User-Agent——CDP 端点虽在本机，但契约是源码级静态闸判据，缺标记即违规不许提交。
_UA = {"User-Agent": "n2-web-committee-cdp/1.0"}


def _http(url: str, timeout: float, method: str = "GET") -> bytes:
    """带 UA 契约的 CDP HTTP 调用（/json* 系列端点）。"""
    req = urllib.request.Request(url, headers=_UA, method=method)
    return urllib.request.urlopen(req, timeout=timeout).read()

_QUERY_FN = """(spec) => {
  const norm = s => (s || '').replace(/\\s+/g, ' ').trim().toLowerCase();
  const out = new Set();
  for (const p of spec) {
    if (p.exact !== undefined) {
      const xp = '//*[normalize-space(text())="' + p.exact.replace(/"/g, '\\\\"') + '"]';
      const r = document.evaluate(xp, document, null, XPathResult.ORDERED_NODE_SNAPSHOT_TYPE, null);
      for (let i = 0; i < r.snapshotLength; i++) out.add(r.snapshotItem(i));
    } else {
      let els;
      try { els = [...document.querySelectorAll(p.css || '*')]; } catch (e) { continue; }
      if (p.sub !== undefined) {
        const t = norm(p.sub);
        els = els.filter(e => norm(e.textContent).includes(t));
      }
      for (const e of els) out.add(e);
    }
  }
  return [...out];
}"""

_KEYMAP = {
    "Enter": {"key": "Enter", "code": "Enter", "vk": 13, "text": "\r"},
    "Escape": {"key": "Escape", "code": "Escape", "vk": 27, "text": None},
}


def _split_top(s):
    """按不在引号内的逗号切分选择器列表。"""
    out, buf, q = [], [], None
    for ch in s:
        if q:
            buf.append(ch)
            if ch == q:
                q = None
        elif ch in "\"'":
            q = ch
            buf.append(ch)
        elif ch == ",":
            out.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    out.append("".join(buf))
    return out


def parse_selector(sel):
    """选择器字符串 → spec 列表（JSON 安全，供 _QUERY_FN 消费）。"""
    parts = []
    for chunk in _split_top(sel):
        chunk = chunk.strip()
        if not chunk:
            continue
        m = re.match(r"^(.*):has-text\((['\"])(.*)\2\)\s*$", chunk, re.S)
        if m:
            parts.append({"css": m.group(1).strip(), "sub": m.group(3)})
            continue
        m = re.match(r"^text=(['\"])(.*)\1\s*$", chunk, re.S)
        if m:
            parts.append({"exact": m.group(2)})
            continue
        parts.append({"css": chunk})
    return parts


class CDPSession:
    """单页面级 WebSocket 会话：cmd() 发指令（跳过事件帧），ev() 页面求值。"""

    def __init__(self, ws_url, timeout=120):
        self.ws = websocket.create_connection(ws_url, timeout=timeout, suppress_origin=True)
        self.mid = 0

    def cmd(self, method, params=None):
        self.mid += 1
        self.ws.send(json.dumps({"id": self.mid, "method": method, "params": params or {}}))
        while True:
            m = json.loads(self.ws.recv())
            if m.get("id") == self.mid:
                if "error" in m:
                    raise RuntimeError(f"{method}: {m['error']}")
                return m.get("result", {})

    def ev(self, expr, await_promise=False):
        r = self.cmd("Runtime.evaluate", {"expression": expr, "awaitPromise": await_promise,
                                          "returnByValue": True})
        res = r.get("result", {})
        if r.get("exceptionDetails") or res.get("subtype") == "error":
            desc = (r.get("exceptionDetails", {}).get("exception", {}).get("description")
                    or res.get("description") or "evaluate 失败")
            raise RuntimeError(f"evaluate: {desc[:300]}")
        return res.get("value")

    def close(self):
        try:
            self.ws.close()
        except Exception:
            pass


def _wait_ready(sess, deadline_s, want_complete=False):
    """轮询 readyState 顶替 Playwright 的 wait_until 语义：domcontentloaded≈interactive。"""
    end = time.time() + deadline_s
    target = "complete" if want_complete else "interactive"
    while time.time() < end:
        try:
            if (sess.ev("document.readyState") or "") in (target, "complete"):
                return
        except Exception:
            pass  # 导航中执行上下文会短暂销毁，重试即可
        time.sleep(0.3)


class Locator:
    """Playwright Locator 子集：选择器惰性求值，操作落在第 nth 个匹配（缺省 first 语义见 .first）。"""

    def __init__(self, page, sel, nth=0):
        self.page = page
        self.sel = sel
        # 2026-09-11 修复（收卷 timeout 真凶）：原写作 self.nth = nth —— 实例属性把同名方法
        # nth() 遮蔽成 int，收卷循环里的 loc.nth(n-1) 直接 TypeError，又被 collect 的
        # except 吞掉 → 席位应答明明在位也永远收不到票（chatgpt/deepseek/glm 全 timeout，
        # 与 payload 体积无关）。索引改存 _nth，方法名归还给 nth()。
        self._nth = nth

    @property
    def first(self):
        return Locator(self.page, self.sel, 0)

    def nth(self, i):
        return Locator(self.page, self.sel, i)

    def _els(self):
        return f"({_QUERY_FN})({json.dumps(parse_selector(self.sel))})"

    def count(self):
        try:
            return int(self.page.sess.ev(f"{self._els()}.length") or 0)
        except Exception:
            return 0

    def inner_text(self):
        i = self._nth
        try:
            return self.page.sess.ev(
                f"(a => a.length > {i} ? a[{i}].innerText : '')({self._els()})") or ""
        except Exception:
            return ""

    def get_attribute(self, name):
        i = self._nth
        try:
            return self.page.sess.ev(
                f"(a => a.length > {i} ? a[{i}].getAttribute({json.dumps(name)}) : null)({self._els()})")
        except Exception:
            return None

    def click(self, timeout=2500):
        """真实输入事件点击：滚动入视口 → 盒中心坐标 → Input.dispatchMouseEvent。"""
        end = time.time() + timeout / 1000
        while True:
            i = self._nth
            box = self.page.sess.ev(
                f"(a => {{ if (a.length <= {i}) return null; const e = a[{i}];"
                f" e.scrollIntoView({{block: 'center', behavior: 'instant'}});"
                f" const r = e.getBoundingClientRect();"
                f" return {{x: r.x + r.width / 2, y: r.y + r.height / 2}}; }})({self._els()})")
            if box:
                x, y = round(box["x"], 1), round(box["y"], 1)
                for t, extra in (("mouseMoved", {}),
                                 ("mousePressed", {"button": "left", "clickCount": 1}),
                                 ("mouseReleased", {"button": "left", "clickCount": 1})):
                    self.page.sess.cmd("Input.dispatchMouseEvent",
                                       {"type": t, "x": x, "y": y, **extra})
                return
            if time.time() >= end:
                raise RuntimeError(f"click 超时：选择器未命中 {self.sel[:80]}")
            time.sleep(0.25)

    def evaluate(self, fn, arg=None):
        """el.evaluate 语义：第一匹配作 el，fn 形如 '(el, txt) => ...'，arg 经 JSON 注入。"""
        expr = (f"(a => a.length ? (({fn})(a[0], {json.dumps(arg)}))"
                f" : (() => {{ throw new Error('locator 未命中: {self.sel[:60]}'); }})())({self._els()})")
        return self.page.sess.ev(expr)

    def press(self, key):
        self.page.sess.ev(f"(a => a.length && a[{self._nth}].focus())({self._els()})")
        self.page.keyboard.press(key)

    def set_input_files(self, files, timeout=3000):
        """Playwright set_input_files 等价：DOM.describeNode 取后端节点 → DOM.setFileInputFiles。

        PB-031（web-committee 附件通道）：CDP 原生支持 <input type="file"> 直灌文件路径，
        不依赖系统级文件对话框（自动化友好）。files=绝对路径列表（str 或 list）。
        超时内轮询到目标 input 在位才灌文件；命中不到即 RuntimeError（不静默）。
        """
        if isinstance(files, str):
            files = [files]
        end = time.time() + timeout / 1000
        while True:
            try:
                cnt = self.count()
                if cnt > self._nth:
                    doc = self.page.sess.cmd("DOM.getDocument", {})
                    root = doc["root"]["nodeId"]
                    # CDP DOM.querySelector 参数字段名为 selector（非 querySelector）
                    q = self.page.sess.cmd(
                        "DOM.querySelector",
                        {"nodeId": root, "selector": self.sel})
                    node_id = q.get("nodeId")
                    if not node_id:
                        raise RuntimeError(f"DOM.querySelector 未命中 {self.sel[:80]}")
                    self.page.sess.cmd(
                        "DOM.setFileInputFiles",
                        {"files": list(files), "nodeId": node_id})
                    return
                if time.time() >= end:
                    raise RuntimeError(f"set_input_files 超时：{self.sel[:80]} 未在位")
            except RuntimeError:
                if time.time() >= end:
                    raise
            except Exception:
                pass
            time.sleep(0.25)


class Keyboard:
    """page.keyboard 子集：目前只用到 Escape。事件派发给页面当前焦点元素。"""

    def __init__(self, sess):
        self.sess = sess

    def press(self, key):
        k = _KEYMAP.get(key)
        if k is None:
            raise RuntimeError(f"cdp_compat Keyboard 暂未适配按键 {key}（用到再补 _KEYMAP）")
        down = {"type": "keyDown", "key": k["key"], "code": k["code"],
                "windowsVirtualKeyCode": k["vk"], "nativeVirtualKeyCode": k["vk"]}
        if k["text"]:
            down["text"] = k["text"]
        self.sess.cmd("Input.dispatchKeyEvent", down)
        self.sess.cmd("Input.dispatchKeyEvent",
                      {"type": "keyUp", "key": k["key"], "code": k["code"],
                       "windowsVirtualKeyCode": k["vk"], "nativeVirtualKeyCode": k["vk"]})


class Page:
    """Playwright Page 子集（web_committee.py 实际用到的面）。"""

    def __init__(self, target, cdp):
        self.target = target
        self.tid = target["id"]
        self.cdp = cdp
        self.sess = CDPSession(target["webSocketDebuggerUrl"])
        self.keyboard = Keyboard(self.sess)
        self._last_url = target.get("url", "")

    @property
    def url(self):
        try:
            self._last_url = self.sess.ev("location.href") or self._last_url
        except Exception:
            pass  # 导航竞态：返回最近已知 URL，fresh_guard 会自行重 navigate
        return self._last_url

    def goto(self, url, timeout=30000, wait_until="domcontentloaded"):
        r = self.sess.cmd("Page.navigate", {"url": url})
        if r.get("errorText"):
            raise RuntimeError(f"goto {url}: {r['errorText']}")
        self._last_url = url
        _wait_ready(self.sess, timeout / 1000, want_complete=(wait_until == "load"))

    def reload(self, timeout=30000, wait_until="domcontentloaded"):
        self.sess.cmd("Page.reload")
        _wait_ready(self.sess, timeout / 1000, want_complete=(wait_until == "load"))

    def wait_for_timeout(self, ms):
        time.sleep(ms / 1000)

    def wait_for_selector(self, sel, timeout=5000):
        end = time.time() + timeout / 1000
        spec = json.dumps(parse_selector(sel))
        while True:
            try:
                if int(self.sess.ev(f"({_QUERY_FN})({spec}).length") or 0) > 0:
                    return sel
            except Exception:
                pass
            if time.time() >= end:
                raise RuntimeError(f"wait_for_selector 超时: {sel[:80]}")
            time.sleep(0.25)

    def evaluate(self, expr):
        try:
            return self.sess.ev(expr)
        except RuntimeError:
            time.sleep(0.5)  # 导航竞态重试一次（登录墙扫描等落点）
            return self.sess.ev(expr)

    def locator(self, sel):
        return Locator(self, sel)

    def screenshot(self, path=None):
        shot = self.sess.cmd("Page.captureScreenshot", {"format": "png"})
        data = base64.b64decode(shot["data"])
        if path:
            with open(path, "wb") as f:
                f.write(data)
        return data

    def close(self):
        try:
            _http(f"{self.cdp}/json/close/{self.tid}", timeout=10)
        except Exception:
            pass
        self.sess.close()


class _Context:
    """browser.contexts[0] 顶替：只需要 new_page()。"""

    def __init__(self, cdp):
        self.cdp = cdp

    def new_page(self):
        target = json.loads(_http(f"{self.cdp}/json/new?about:blank", timeout=15, method="PUT"))
        return Page(target, self.cdp)


class CDPBrowser:
    """pw.chromium.connect_over_cdp(CDP) 顶替：连不上时抛错由 main() 友好报错。"""

    def __init__(self, cdp):
        self.cdp = cdp
        _http(f"{cdp}/json/version", timeout=10)  # 探活失败即抛
        self.contexts = [_Context(cdp)]
