// 锁跨进程竞争测试的被测体（由 test_lead_channel.mjs 以独立 node 进程拉起）：
// argv[2]=lockDir argv[3]=resultFile argv[4]=stopFile。
// 抢锁：得手 → 写结果（token）→ 持锁到 stop 文件出现 → 按 token 放锁；
//       失败 → 写结果（错误码）→ 立即退出。
import fs from "node:fs";
import path from "node:path";
import moduleUrl from "node:url";
const MOD = path.join(path.dirname(moduleUrl.fileURLToPath(import.meta.url)), "lead_channel.mjs");
const { acquireSendLock } = await import("file://" + MOD);

const lockDir = process.argv[2];
const resultFile = process.argv[3];
const stopFile = process.argv[4];
// 锁＝目录（send.lock/），持有信息在目录内的 holder.json（LEAD 五审判词 P2 改）
const holderPath = path.join(lockDir, "holder.json");
const d = { lockFile: lockDir, lockStaleMs: 600000, wallNow: () => Date.now(), sleep: (ms) => new Promise((r) => setTimeout(r, ms)) };
try {
  const token = await acquireSendLock(d);
  const content = JSON.parse(fs.readFileSync(holderPath, "utf8"));
  fs.writeFileSync(resultFile, JSON.stringify({ ok: true, token, contentToken: content.token }));
  // 持锁到 stop 文件出现（父进程读完所有结果后才放行），按 token 放锁
  for (let i = 0; i < 160 && !fs.existsSync(stopFile); i += 1) await new Promise((r) => setTimeout(r, 50));
  const c2 = JSON.parse(fs.readFileSync(holderPath, "utf8"));
  if (c2.token === token) {
    fs.unlinkSync(holderPath);
    fs.rmdirSync(lockDir); // 锁目录只在删掉 holder 后清得掉空目录
  }
  process.exit(0);
} catch (err) {
  fs.writeFileSync(resultFile, JSON.stringify({ ok: false, code: err.code || String(err).slice(0, 60), message: String(err.message || "").slice(0, 200), cause: err.cause ? String(err.cause.message || err.cause).slice(0, 200) : null, stage: err.stage || null }));
  process.exit(0);
}
