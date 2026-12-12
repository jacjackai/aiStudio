// 信号路径的真实子进程测试被测体（由 test_lead_channel.mjs 以独立 node 进程拉起）：
// 父进程给它发 SIGINT／SIGTERM，它 arm 一个真实子进程（平台中立的 sleep 替身——CI 没有 /usr/bin/caffeinate），
// 收到信号后走 installSignalCleanup → release 三步（探测／核身份／SIGTERM 后确认退出）→ 交回控制权。
// --expect-signal：没有宿主处理器 → 收尾确认完成后按默认行为重发信号（父进程据此断言它死于该信号）。
// --expect-host：先注册一个宿主处理器 → 收尾确认完成后被代为调用，把 release 结果写进结果文件。
// 用法：node test_lead_channel_signal_child.mjs <SIGINT|SIGTERM> <stateFile> [--expect-host]
import fs from "node:fs";
import { spawn } from "node:child_process";
import path from "node:path";
import moduleUrl from "node:url";
const MOD = path.join(path.dirname(moduleUrl.fileURLToPath(import.meta.url)), "lead_channel.mjs");
const { createWatchdog, withWatchdog, defaultDeps } = await import("file://" + MOD);

const signal = process.argv[2];
const stateFile = process.argv[3];
const readyFile = stateFile + ".ready";
const timelineFile = stateFile + ".timeline.jsonl";
const expectHost = process.argv.includes("--expect-host");
const variant = process.argv.includes("--expect-host-once") ? "Bprime" : expectHost ? "B" : "A";
const meta = {
  run_id: process.env.K8_RUN_ID || null,
  round: process.env.K8_ROUND || null,
  load_group: process.env.K8_LOAD_GROUP || null,
  case_id: process.env.K8_CASE_ID || null,
  variant,
  signal,
};

// #91 探针：子进程侧时间线（父进程 t_send → handler 入口 → release 起止 → 交回/退出）。
const timeline = (ev, data = {}) => {
  try {
    const mono = typeof process.hrtime === "function" && typeof process.hrtime.bigint === "function" ? process.hrtime.bigint() : null;
    fs.appendFileSync(timelineFile, JSON.stringify({
      ev,
      at: Date.now(),
      wall_iso: new Date().toISOString(),
      mono_ns: mono === null ? null : mono.toString(),
      pid: process.pid,
      ...meta,
      ...data,
    }) + "\n");
  } catch {
    // 探针写失败不得影响被测语义
  }
};
timeline("process-start", {});

// 平台中立的替身：spawn 调用把 caffeinate 换成 sleep 60（真实独立进程）；身份用合成串（含签名，
// stopOwned 的「对得上」才成立）。probe／kill 走真实实现。
const deps = {
  ...defaultDeps(),
  spawn: (cmd, args, opts) => spawn("sleep", ["60"], opts),
  identityOf: async (pid) => "Thu Jan 1 00:00:00 2026 /usr/bin/caffeinate -dims -t 600", // 合成身份：须含绝对路径签名
};

const expectHostOnce = process.argv.includes("--expect-host-once");
if (expectHostOnce) {
  // 宿主 once 处理器：真实 process.once——installSignalCleanup 必须保留它的一次性语义（LEAD 三审 P1）
  process.once(signal, () => {
    try {
      const state = JSON.parse(fs.readFileSync(stateFile, "utf8"));
      fs.writeFileSync(stateFile + ".result", JSON.stringify({ hostOnceCalled: true, caffeinatePid: state.caffeinatePid, release: state.release, listenerCountAfterFire: process.listenerCount(signal) }));
    } catch (e) {
      fs.writeFileSync(stateFile + ".result", JSON.stringify({ hostOnceCalled: true, error: String(e) }));
    }
    timeline("exit-intent", { host: "once" });
    process.exit(0);
  });
}
if (expectHost) {
  process.on(signal, () => {
    // 宿主处理器：installSignalCleanup 在收尾确认完成后会代为调用这里
    try {
      const state = JSON.parse(fs.readFileSync(stateFile, "utf8"));
      fs.writeFileSync(stateFile + ".result", JSON.stringify({ hostCalled: true, caffeinatePid: state.caffeinatePid, release: state.release }));
    } catch (e) {
      fs.writeFileSync(stateFile + ".result", JSON.stringify({ hostCalled: true, error: String(e) }));
    }
    timeline("exit-intent", { host: "on" });
    process.exit(0);
  });
}

const wdOptions = { stateFile, deps, ttlSeconds: 600, onReleaseTiming: (t) => timeline("release-detail", t) };
const envReleasePollMs = Number(process.env.K8_RELEASE_POLL_MS || 0);
if (envReleasePollMs > 0) wdOptions.releasePollMs = envReleasePollMs; // #91 确定性复现：拉长确认轮询
const envProbeDelayMs = Number(process.env.K8_PROBE_DELAY_MS || 0);
if (envProbeDelayMs > 0) wdOptions.probeDelayMs = envProbeDelayMs; // #91 确定性复现：拖慢每次 probe
const wd = createWatchdog(wdOptions);
const envHandlerDelayMs = Number(process.env.K8_DELAY_HANDLER_MS || 0);
// 关键：arm 会 unref 它的 caffeinate 子进程句柄，fn 又是 pending promise——没有别的活句柄时本进程的
// 事件循环会排空（Node 打印 unsettled top-level await 后进入空转），此后外部信号不再被处理。
// 真实宿主（ZCode 内核等）本来就有活句柄；这个测试子进程用间隔自己撑住循环。
const keepAlive = setInterval(() => {}, 1000);
try {
  const p = withWatchdog(
    wd,
    async () => {
      fs.writeFileSync(readyFile, ""); // 就绪标记：此刻 arm 已完成、拦截器已装上（父进程据此才发信号）
      await new Promise(() => {}); // 永不结束：等信号
    },
    { signals: [signal], handlerDelayMs: envHandlerDelayMs, onTiming: (rec) => timeline(rec.ev, { ...rec, at: rec.at }) }
  );
  await p;
  // 没被打断就到这里＝信号路径没生效
  clearInterval(keepAlive);
  fs.writeFileSync(stateFile + ".result", JSON.stringify({ interrupted: false }));
  process.exit(1);
} catch (err) {
  clearInterval(keepAlive);
  // 没有宿主处理器：按默认行为重发同一信号——进程死于该信号（父进程据此断言）
  fs.writeFileSync(stateFile + ".result", JSON.stringify({ interrupted: true, code: err.code, signal: err.detail ? err.detail.signal : null, release: err.detail ? err.detail.release : null }));
  process.exit(0);
}
