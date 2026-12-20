// 项目层·本地席接线取证（issue #11）：对着两份副本工作区核对三件事——
//   A. 001 的接口读数：改动前后只差「说好的那几处」（对照＝改动前代码；说好的＝下面 DECLARED 里逐条断言的）
//   B. 项目发现与切换：切过去各接口读新项目，切回来读数复原
//   C. 拒绝路径：批次在跑时切换→拒绝且本机设置一字不变；目标不存在／缺参→拒绝；
//      批次刚启动、预检还没做完的那段窗口里切项目／新建后自动切换→同样拒绝、批次不换书；预检被拦下后闸放开
//   E. 认不出当前项目（盘上不止一本书，本机设置缺失／损坏／指向的书被手删）：不猜，各接口拒绝并说原因，盘上一个字不写；重选后恢复
// 只在副本上跑，不碰真实项目；模型调用一个不发（批次停在网页写手交稿处，密钥全是占位值）。
// 前置：先跑 workspace-copy.sh 建好副本。001 迁移（配置里补类型、年代两个键）在这里先在两份副本上预演。
// 用法：PL_WS=<副本根目录> npx tsx system/development/engineering/evidence/2026-12-18_project-layer/api-check.ts
//       PL_WS=<副本根目录> npx tsx …/api-check.ts start-window [--revert-fix]
//         只测启动窗口那几条；带 --revert-fix＝先把修法撤掉再跑一遍，那几条必须报出来——
//         撤掉修法还全过的检查，等于测不到那段窗口（检测器自证，写手席 #14 的「验伪命令自身静默失败」）
//       PL_WS=<副本根目录> npx tsx …/api-check.ts project-unresolved [--revert-fix | --revert-mapping]
//         只测「认不出当前项目时不猜」那几条（作者 2026-12-19 裁定：报错，让作者自己重新选）；
//         --revert-fix＝撤掉「不猜」（恢复成猜编号最小的那本）、--revert-mapping＝撤掉四个路由里的统一映射，各自的那几条必须都报出来
import fs from 'node:fs';
import crypto from 'node:crypto';
import { execFileSync, spawn } from 'node:child_process';
import net from 'node:net';
import npath from 'node:path';
import { fileURLToPath } from 'node:url';

const SELF_DIR = npath.dirname(fileURLToPath(import.meta.url));
const WS = process.env.PL_WS ?? '/tmp/project-layer-verify/ws';
const NEW_DIR = `${WS}/new`;
const BASE_DIR = `${WS}/base`;
const NEW = 'http://127.0.0.1:3211';
const BASE = 'http://127.0.0.1:3210';
const P1 = '001_空心纪元';
const P2 = '002_试写书';
const sha256 = (p: string): string => (fs.existsSync(p) ? crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex') : 'MISSING');

let fails = 0;
const rec = (name: string, ok: boolean, detail = ''): void => {
  fails += ok ? 0 : 1;
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? `  |  ${detail}` : ''}`);
};
const eq = (a: unknown, b: unknown): boolean => JSON.stringify(a) === JSON.stringify(b);

async function get(base: string, path: string): Promise<{ status: number; body: any }> {
  const res = await fetch(base + path);
  return { status: res.status, body: await res.json().catch(() => null) };
}
async function call(base: string, method: string, path: string, data?: unknown): Promise<{ status: number; body: any }> {
  const text = data === undefined ? undefined : JSON.stringify(data);
  const res = await fetch(base + path, {
    method,
    headers: text === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: text,
  });
  return { status: res.status, body: await res.json().catch(() => null) };
}
const post = (base: string, path: string, data: unknown): Promise<{ status: number; body: any }> =>
  call(base, 'POST', path, data);

const serverLogs: Record<string, string> = { new: '', base: '' };
function startServer(root: string, port: number, key: 'new' | 'base') {
  // 密钥一律换成占位值：万一有模型步骤真跑了，也只会因密钥无效失败，不会发出有效请求
  const env: Record<string, string> = {};
  for (const [k, v] of Object.entries(process.env)) if (!/_API_KEY$/.test(k) && v !== undefined) env[k] = v;
  Object.assign(env, { PORT: String(port), BIGMODEL_API_KEY: 'pl-dummy', CUSTOM_LLM_API_KEY: 'pl-dummy', BAIDU_API_KEY: 'pl-dummy' });
  const child = spawn('npx', ['tsx', 'server.ts'], { cwd: root, env, stdio: ['ignore', 'pipe', 'pipe'] });
  child.stdout.on('data', (d: Buffer) => { serverLogs[key] += d.toString(); });
  child.stderr.on('data', (d: Buffer) => { serverLogs[key] += d.toString(); });
  return child;
}
// 端口上要是有别的服务，健康检查会连到它身上——读数就不是被测代码的了（第 3 轮核对真踩过）。开跑前先确认两个端口上没有监听者。
// 只看监听套接字：浏览器标签页连过来又断掉的客户端连接也会挂在同一个端口号上，它们不挡路，不该被当成占用。
function assertPortsFree(): void {
  for (const port of [3210, 3211]) {
    let holders = '';
    try { holders = execFileSync('lsof', ['-ti', `tcp:${port}`, '-sTCP:LISTEN'], { encoding: 'utf-8' }).trim(); } catch { holders = ''; }
    if (holders) throw new Error(`端口 ${port} 已被进程 ${holders.split('\n').join('、')} 占用：先停掉它再跑，否则会连到别的服务上、读数不可信`);
  }
}
// 同一条连接上把几个请求背靠背发出去（HTTP/1.1 管线）：服务端按先后次序处理，前一个的处理函数跑到第一个 await
// 让出后马上轮到后一个——后一个请求因此必然落在「批次已开始启动、预检还没做完」的那段窗口里。只回状态码与响应原文。
function pipelineRequests(
  port: number,
  reqs: Array<{ method: string; path: string; body?: unknown }>,
): Promise<Array<{ status: number; raw: string }>> {
  return new Promise((resolve, reject) => {
    let payload = '';
    for (const r of reqs) {
      const text = r.body === undefined ? '' : JSON.stringify(r.body);
      payload += `${r.method} ${r.path} HTTP/1.1\r\nHost: 127.0.0.1:${port}\r\nContent-Type: application/json\r\nContent-Length: ${Buffer.byteLength(text)}\r\n\r\n${text}`;
    }
    const socket = net.connect(port, '127.0.0.1');
    const parts: string[] = [];
    // 响应是一个接一个紧挨着写的（上一段的正文后头直接跟下一段的状态行），所以不能按行首切
    const split = (text: string): string[] => text.split(/(?=HTTP\/1\.1 \d{3})/).filter((s) => s.startsWith('HTTP/1.1 '));
    const timer = setTimeout(() => {
      socket.destroy();
      reject(new Error(`管线请求超时：只等到 ${split(parts.join('')).length} 个响应，应有 ${reqs.length} 个`));
    }, 60000);
    socket.on('connect', () => socket.write(payload));
    socket.on('data', (d: Buffer) => {
      parts.push(d.toString('utf-8'));
      const got = split(parts.join(''));
      if (got.length >= reqs.length) {
        clearTimeout(timer);
        socket.end();
        resolve(got.slice(0, reqs.length).map((raw) => ({ status: Number(raw.slice(9, 12)), raw })));
      }
    });
    socket.on('error', (e) => {
      clearTimeout(timer);
      reject(e);
    });
    socket.on('close', () => {
      clearTimeout(timer);
      reject(new Error(`连接提前关闭：只等到 ${split(parts.join('')).length} 个响应，应有 ${reqs.length} 个`));
    });
  });
}
async function stopBatch(): Promise<void> {
  await post(NEW, '/api/studio/pipeline/cancel', {});
  await waitUntil(async () => {
    const st = (await get(NEW, '/api/studio/pipeline/status')).body;
    return st.runState.status !== 'running' ? st : null;
  }, '批次停止');
}
// 给 001 的运行配置动手术：起止章定在第 13 章、只出卡、幕间巡检两层都关、出卡一步指给网页写手——
// 批次第一步就停在「等待网页交稿」，不发任何真实模型请求。返回改之前的原文，用完原样写回。
function writeWebConfig(cfgPath: string): string {
  const backup = fs.readFileSync(cfgPath, 'utf-8');
  const raw = JSON.parse(backup);
  raw.startChapter = 13; raw.endChapter = 13; raw.mode = 'card-only'; raw.recardChapter = 0;
  raw.workMode = 'standalone'; raw.arcCheckpointPolicy = 'ignore';
  const prof = raw.writingProfiles.find((p: any) => p.id === raw.activeWritingProfileId);
  prof.qa = { ...prof.qa, arcCheckpointPolicy: 'ignore' };
  if (!raw.llmProfiles.some((p: any) => p.id === 'web-chatgpt')) {
    raw.llmProfiles.push({ id: 'web-chatgpt', name: '网页 ChatGPT', provider: 'web', presetId: 'web-chatgpt', modelId: 'chatgpt', baseUrl: 'https://chatgpt.com/', apiKeyEnvVar: '', temperature: 0, maxTokens: 0 });
  }
  prof.steps['card-generate'] = { ...(prof.steps['card-generate'] ?? {}), profileId: 'web-chatgpt' };
  writeJson(cfgPath, raw);
  return backup;
}
// 启动预检的那段窗口（写手席 #14 P1-1）：startRun 一进门认定项目，之后要等网络与文件才把状态改成 running。
// 这段时间里切项目、新建后自动切换都必须被拒，流水线的其他入口也不许把它重认到别的书上。
// expectBug=true 是检测器自证：把修法撤掉再跑一遍，这几条必须报出来，否则说明这里测不到那段窗口。
async function startWindowChecks(settingPath: string, expectBug: boolean): Promise<void> {
  const tag = expectBug ? '〔撤掉修法〕' : '';
  const errOf = (raw: string): string => (raw.match(/"error":"([^"]*)"/) ?? [])[1] ?? '';
  const num = (raw: string, key: string): string => (raw.match(new RegExp(`"${key}":(\\d+)`)) ?? [])[1] ?? '?';
  const back = await post(NEW, '/api/projects/switch', { dir: P1 });
  const beforeStart = sha256(settingPath);
  // 三个请求背靠背：启动 → 切项目 → 读流水线配置（第三个模拟页面的轮询，它会触发「重新认当前项目」）
  const trio = await pipelineRequests(3211, [
    { method: 'POST', path: '/api/studio/pipeline/start', body: {} },
    { method: 'POST', path: '/api/projects/switch', body: { dir: P2 } },
    { method: 'GET', path: '/api/studio/pipeline/config' },
  ]);
  const settingsKept = sha256(settingPath) === beforeStart;
  // 修法在：窗口里切项目被拒、点名「正在启动」、设置没变。缺陷的样子：窗口里切走了（200 且设置被改）
  const fixed7 = back.status === 200 && trio[0]?.status === 200 && trio[1]?.status === 409 && errOf(trio[1]?.raw ?? '').includes('有批次正在启动') && settingsKept;
  const bug7 = trio[1]?.status === 200 && !settingsKept;
  rec(`C7${tag} 批次刚启动、预检还没做完时切项目→拒绝并点名「正在启动」，本机设置一字不变`, expectBug ? bug7 : fixed7,
    `启动 ${trio[0]?.status}｜切换 ${trio[1]?.status} ${errOf(trio[1]?.raw ?? '') || '（切走了）'}｜设置${settingsKept ? '没变' : '被改了'}`);
  // 窗口里那次轮询读到的仍是 001 的起止章（13–13），说明流水线没被重认到 002 上。缺陷的样子：轮询或跑起来的批次读的是别的书
  const pollStart = num(trio[2]?.raw ?? '', 'startChapter');
  const pollEnd = num(trio[2]?.raw ?? '', 'endChapter');
  await waitUntil(async () => {
    const st = (await get(NEW, '/api/studio/pipeline/status')).body;
    return st.runState?.status === 'running' || st.runState?.status === 'failed' ? st : null;
  }, '批次跑起来');
  const pinned = (await get(NEW, '/api/studio/pipeline/config')).body;
  const fixed7b = pollStart === '13' && pollEnd === '13' && pinned.config?.startChapter === 13 && pinned.progress?.doneChapters?.length === 12;
  const bug7b = pollStart !== '13' || pollEnd !== '13' || pinned.config?.startChapter !== 13;
  rec(`C7b${tag} 窗口里的轮询与跑起来的批次都认启动时那一本（001 的起止章与进度），没跟着切走`, expectBug ? bug7b : fixed7b,
    `窗口里轮询读到起止 ${pollStart}–${pollEnd}｜跑起来后 起止 ${pinned.config?.startChapter}–${pinned.config?.endChapter}｜已写 ${pinned.progress?.doneChapters?.length} 章`);
  await stopBatch();

  // 书名带一个时间尾码：同一份副本上「修法在」「撤掉修法」各跑一遍，第二遍不能被「已有同名项目」拦掉——那是另一种拒绝，不是这里要看的
  const beforeCreate = sha256(settingPath);
  const pair = await pipelineRequests(3211, [
    { method: 'POST', path: '/api/studio/pipeline/start', body: {} },
    { method: 'POST', path: '/api/projects', body: { title: `启动窗口里建的书${String(Date.now() % 1e6)}` } },
    { method: 'GET', path: '/api/studio/pipeline/config' },
  ]);
  const kept = sha256(settingPath) === beforeCreate;
  // 修法在：照常建、不自动切过去、设置没变。缺陷的样子：建完自动切了过去（switched=true 且设置被改）
  const fixed7c = pair[0]?.status === 200 && pair[1]?.status === 200 && /"switched":false/.test(pair[1]?.raw ?? '') && kept && num(pair[2]?.raw ?? '', 'startChapter') === '13';
  const bug7c = pair[1]?.status === 200 && /"switched":true/.test(pair[1]?.raw ?? '') && !kept;
  rec(`C7c${tag} 同一段窗口里新建项目：照常建，但不自动切过去，本机设置一字不变`, expectBug ? bug7c : fixed7c,
    `启动 ${pair[0]?.status}｜新建 ${pair[1]?.status} ${(pair[1]?.raw ?? '').match(/"switched":(true|false)/)?.[0] ?? errOf(pair[1]?.raw ?? '')}｜设置${kept ? '没变' : '被改了'}`);
  await stopBatch();
  await new Promise((r) => setTimeout(r, expectBug ? 2000 : 0)); // 撤掉修法时会跑出两批，多等一会儿让落单的那一批先停下

  // 写手席 #14 二审 P1-1：两个启动请求背靠背。修法在：第二个被拒（正在启动），只有一个批次；缺陷的样子：两个都进了
  await post(NEW, '/api/projects/switch', { dir: P1 });
  const two = await pipelineRequests(3211, [
    { method: 'POST', path: '/api/studio/pipeline/start', body: {} },
    { method: 'POST', path: '/api/studio/pipeline/start', body: {} },
  ]);
  const st9 = (await get(NEW, '/api/studio/pipeline/status')).body.runState ?? {};
  const fixed9 = two[0]?.status === 200 && two[1]?.status === 400 && errOf(two[1]?.raw ?? '').includes('正在启动') && typeof st9.runId === 'string' && st9.runId.startsWith('run-');
  const bug9 = two[0]?.status === 200 && two[1]?.status === 200;
  rec(`C9${tag} 两个启动请求几乎同时到：只有先到的进得来，后到的被拒并点名「正在启动」`, expectBug ? bug9 : fixed9,
    `第一个 ${two[0]?.status}｜第二个 ${two[1]?.status} ${errOf(two[1]?.raw ?? '') || '（也进了）'}｜进了的启动 ${two.filter((r) => r.status === 200).length} 个`);
  await stopBatch();

  // 写手席 #14 二审 P1-2：切换请求先到（已过「有没有批次在跑」的检查、正在落盘），启动随后到。
  // 修法在：启动被拒（正在切换项目），切换照常完成，没有批次在跑；缺陷的样子：启动也进了——批次认在旧书上（001 的起止章），界面却已是 002
  const pair10 = await pipelineRequests(3211, [
    { method: 'POST', path: '/api/projects/switch', body: { dir: P2 } },
    { method: 'POST', path: '/api/studio/pipeline/start', body: {} },
  ]);
  const cur10 = (await get(NEW, '/api/projects')).body.current?.dir;
  const st10 = (await get(NEW, '/api/studio/pipeline/status')).body.runState ?? {};
  const pinned10 = (await get(NEW, '/api/studio/pipeline/config')).body;
  const fixed10 = pair10[0]?.status === 200 && pair10[1]?.status === 400 && errOf(pair10[1]?.raw ?? '').includes('正在切换项目') && cur10 === P2 && st10.status !== 'running';
  const bug10 = pair10[0]?.status === 200 && pair10[1]?.status === 200 && cur10 === P2 && pinned10?.config?.startChapter === 13;
  rec(`C10${tag} 切换请求先到、启动随后到：启动被拒并点名「正在切换项目」，切换照常完成，没有批次在跑`, expectBug ? bug10 : fixed10,
    `切换 ${pair10[0]?.status}｜启动 ${pair10[1]?.status} ${errOf(pair10[1]?.raw ?? '') || '（也进了）'}｜界面当前 ${cur10}｜批次读到起止 ${pinned10?.config?.startChapter}–${pinned10?.config?.endChapter}｜状态 ${st10.status}`);
  if (st10.status === 'running') await stopBatch();
  await post(NEW, '/api/projects/switch', { dir: P1 });
  if (expectBug) return;

  // 新建项目的请求先到（正在落盘），启动随后到：新建不自动切过去，批次与界面都在 001 上。
  // 不管谁先谁后，「界面上的书」与「批次认的书」都得是同一本
  const pair11 = await pipelineRequests(3211, [
    { method: 'POST', path: '/api/projects', body: { title: `新建先行时建的书${String(Date.now() % 1e6)}` } },
    { method: 'POST', path: '/api/studio/pipeline/start', body: {} },
  ]);
  const cur11 = (await get(NEW, '/api/projects')).body.current?.dir;
  const pinned11 = (await get(NEW, '/api/studio/pipeline/config')).body;
  rec('C11 新建项目的请求先到、启动随后到：新建不自动切过去，批次与界面都在 001 上',
    pair11[0]?.status === 200 && /"switched":false/.test(pair11[0]?.raw ?? '') && pair11[1]?.status === 200 && cur11 === P1 && pinned11?.config?.startChapter === 13 && pinned11?.progress?.doneChapters?.length === 12,
    `新建 ${pair11[0]?.status} ${(pair11[0]?.raw ?? '').match(/"switched":(true|false)/)?.[0] ?? errOf(pair11[0]?.raw ?? '')}｜启动 ${pair11[1]?.status}｜界面当前 ${cur11}｜批次读到起止 ${pinned11?.config?.startChapter}–${pinned11?.config?.endChapter}｜已写 ${pinned11?.progress?.doneChapters?.length} 章`);
  await stopBatch();

  // 预检被拦下要把闸放开：把盲审指到与执笔同一份模型，启动会被「判官≠写手」拦下，之后切换照常通
  const cfgPath = `${NEW_DIR}/projects/${P1}/ledger/studio_runner_config.json`;
  const good = fs.readFileSync(cfgPath, 'utf-8');
  const badRaw = JSON.parse(good);
  const badProf = badRaw.writingProfiles.find((p: any) => p.id === badRaw.activeWritingProfileId);
  badProf.steps['review-blind'] = { ...(badProf.steps['review-blind'] ?? {}), profileId: badProf.steps['draft-write']?.profileId };
  writeJson(cfgPath, badRaw);
  let rejected: { status: number; body: any } = { status: 0, body: null };
  let afterFail: { status: number; body: any } = { status: 0, body: null };
  try {
    rejected = await post(NEW, '/api/studio/pipeline/start', {});
    afterFail = await post(NEW, '/api/projects/switch', { dir: P2 });
  } finally {
    fs.writeFileSync(cfgPath, good, 'utf-8');
  }
  rec('C8 启动被预检拦下后闸要放开：批次没在跑，切换照常通',
    rejected.status === 400 && /独立盲审与正文执笔指向了同一个模型/.test(rejected.body?.error ?? '') && rejected.body?.runState?.status !== 'running' && afterFail.status === 200,
    `${(rejected.body?.error ?? '').slice(0, 24)}…｜之后切换 ${afterFail.status}`);
}
// 认不出当前项目（作者 2026-12-19 裁定：不许猜——报错，让作者自己重新选）：
// 盘上不止一本书，而本机设置文件被删、被写坏，或工作台正指着的书被手删了文件夹。
// 修法在：项目清单说「认不出」并给出原因；凡靠当前项目的接口一律拒绝（409＋代号 NO_CURRENT_PROJECT＋原因），写接口一个字不落盘；
// 流水线启动不了；本机设置原样留着、projects/ 一字不变；在顶栏重选一本后恢复。
// 以前的做法是猜编号最小的那本：人以为在写新书，读写却落在 001 上。
// bugMode 是检测器自证：'guess'＝把「不猜」撤掉（恢复成猜），'mapping'＝把四个路由里的统一映射撤掉——各自的缺陷必须都报出来
async function unresolvedChecks(bugMode: null | 'guess' | 'mapping'): Promise<void> {
  const tag = bugMode ? `〔撤掉${bugMode === 'guess' ? '「不猜」' : '映射'}〕` : '';
  const settingPath = `${NEW_DIR}/studio.local.json`;
  const projectsRoot = `${NEW_DIR}/projects`;
  const settingIs = (dir: string): boolean =>
    fs.existsSync(settingPath) && fs.readFileSync(settingPath, 'utf-8') === `{\n  "currentProject": "${dir}"\n}\n`;
  const back = await post(NEW, '/api/projects/switch', { dir: P1 });
  if (back.status !== 200) throw new Error(`切回 001 失败：${JSON.stringify(back.body)}`);
  const count = ((await get(NEW, '/api/projects')).body.projects as any[]).length;
  if (count < 2) throw new Error(`这一组要盘上至少两本书才测得出「不猜」，现在只有 ${count} 本`);

  // 情形三要的是作者原话那种：建一本书、工作台指着它、然后作者手动删掉它的文件夹
  const doomed = await post(NEW, '/api/projects', { title: `被手删的书${String(Date.now() % 1e6)}` });
  if (doomed.status !== 200 || !doomed.body.projectDir || doomed.body.current?.dir !== doomed.body.projectDir) {
    throw new Error(`建「被手删的书」失败，或建好后没切过去：${JSON.stringify(doomed.body)}`);
  }
  const doomedDir: string = doomed.body.projectDir;
  const settingText = (): string => (fs.existsSync(settingPath) ? fs.readFileSync(settingPath, 'utf-8') : '（文件不存在）');

  const cases = [
    { id: 'E1', name: '本机设置文件被删', books: count + 1, why: '本机还没设置当前项目',
      break: () => fs.rmSync(settingPath) },
    { id: 'E2', name: '本机设置被写坏（不是合法的 JSON）', books: count + 1, why: '本机的当前项目设置损坏',
      break: () => fs.writeFileSync(settingPath, '{坏掉的', 'utf-8') },
    { id: 'E3', name: '工作台正指着的书被手删了文件夹', books: count, why: `本机设置指向的「${doomedDir}」已不存在`,
      break: () => {
        fs.writeFileSync(settingPath, `{\n  "currentProject": "${doomedDir}"\n}\n`, 'utf-8');
        fs.rmSync(`${projectsRoot}/${doomedDir}`, { recursive: true });
      } },
  ];
  // 凡靠当前项目的接口都在这两张单子里：页面会读的，和会写盘的。认不出时一律 409＋代号＋原因，逐个核对状态码、代号、原因
  // （写手席 #14 四审 P2-2：只看「不是 200、错误里带原因」不够——500、400 也带原因，却不是说好的契约；
  //   五审 P2-1：项目级流水线配置的读与写也算「靠当前项目」，漏了就查不出「将来有人把它的映射改回 500」）
  // 运行态例外（写手席 #14 六审 P2-2 把契约说清楚）：/api/studio/pipeline/status 并非「不认当前项目」——
  // 它内部的 loadConfig 会认当前项目，只是认不出时降级：仍回 200（页面靠它轮询运行状态，不能 409），
  // 派生字段 fail-closed——providerConfigured=false、modelLabel=默认值、不带任何项目的配置。E1–E3 对它单独断言这套降级契约
  // （若哪天改成复用旧项目的配置或带出别的项目的模型信息，这里就会报出来）。pipeline/start／cancel 是运行操作：
  // start 在下面单独核对（认不出时 400＋原因、批次起不来），cancel 只管停正在跑的批次
  const READS = ['/api/workspace', '/api/characters', '/api/chapters', '/api/docs-index', '/api/studio/arc-checkpoint',
    '/api/studio/dev-board', '/api/studio/dev-ideas', '/api/studio/beats', '/api/studio/chapters', '/api/studio/chapter/12',
    '/api/studio/pipeline/config'];
  const WRITES: Array<{ method: string; path: string; body: unknown }> = [
    { method: 'PUT', path: '/api/workspace/pipeline-config', body: {} },
    { method: 'PUT', path: '/api/studio/pipeline/config', body: {} },
    { method: 'POST', path: '/api/studio/arc-checkpoint/ack', body: {} },
    { method: 'POST', path: '/api/studio/dev-board/task-status', body: { id: 'T-1', status: 'done' } },
    { method: 'POST', path: '/api/studio/dev-ideas', body: { text: '探针：认不出当前项目时这一条不该落盘' } },
    { method: 'PUT', path: '/api/studio/chapter/13/card', body: { content: '探针' } },
    { method: 'PUT', path: '/api/studio/chapter/13/draft', body: { content: '探针' } },
    { method: 'POST', path: '/api/studio/chapter/13/prefill-constants', body: {} },
    { method: 'POST', path: '/api/studio/chapter/13/check-card', body: {} },
    { method: 'POST', path: '/api/studio/chapter/13/check-draft', body: {} },
  ];
  const REASON = '还没认出当前项目';
  // 检测器自证（写手席 #14 五审 P2-2、六审 P2-1）：只记文件的树哈希看不见「被拒的请求建了个空目录」，
  // 只记链接不记目标的看不见「同一路径改指向另一份文件」。三条探针分开做、每条做玩即清：
  // 先做目录探针并清掉，链接探针另取基准——不然目录探针的残留会让「删掉软链接分支」的假实现也通过
  {
    const tree0 = treeHash(projectsRoot);
    fs.mkdirSync(`${projectsRoot}/.probe-dir`);
    const dirSeen = treeHash(projectsRoot) !== tree0;
    fs.rmSync(`${projectsRoot}/.probe-dir`, { recursive: true, force: true });
    const dirRestored = treeHash(projectsRoot) === tree0;
    fs.symlinkSync(`${P1}/ledger/pipeline_config.json`, `${projectsRoot}/.probe-link`);
    const linkSeen = treeHash(projectsRoot) !== tree0;
    const hashLinkA = treeHash(projectsRoot);
    fs.unlinkSync(`${projectsRoot}/.probe-link`);
    fs.symlinkSync(`${P1}/STATUS.md`, `${projectsRoot}/.probe-link`);
    const relinkSeen = treeHash(projectsRoot) !== hashLinkA;
    fs.rmSync(`${projectsRoot}/.probe-link`);
    const restored = treeHash(projectsRoot) === tree0;
    rec('E0 检测器自证：整树哈希把目录、软链接与其目标都计入——空目录、软链接、同路径改指向都看得见，撤掉后复原',
      dirSeen && dirRestored && linkSeen && relinkSeen && restored,
      `空目录${dirSeen ? '看得见' : '看不见'}｜清掉后${dirRestored ? '复原' : '没复原'}｜软链接${linkSeen ? '看得见' : '看不见'}｜同路径改指向${relinkSeen ? '看得见' : '看不见'}｜全撤掉后${restored ? '复原' : '没复原'}`);
  }
  const conforms = (r: { status: number; body: any }, why: string): boolean =>
    r.status === 409 && r.body?.ok === false && r.body?.code === 'NO_CURRENT_PROJECT' &&
    typeof r.body?.error === 'string' && r.body.error.includes(REASON) && r.body.error.includes(why);
  // 四审点出的那四个没走统一映射的路由（想法池读、写各一条）：撤掉映射自证时，不合规的必须恰好是它们
  const UNMAPPED = ['/api/studio/dev-board', '/api/studio/dev-board/task-status', '/api/studio/dev-ideas'];
  const total = READS.length + WRITES.length;

  for (const c of cases) {
    await c.break();
    // 基准取在「弄坏」之后：情形三弄坏的动作本身就是删掉那本书的文件夹，那一下不算工作台写的
    const settingBefore = settingText();
    const tree0 = treeHash(projectsRoot);
    const list = await get(NEW, '/api/projects');
    const reads: Array<{ path: string; status: number; body: any }> = [];
    for (const path of READS) reads.push({ path, ...(await get(NEW, path)) });
    const ws = reads[0];
    // 运行态例外的降级契约：仍 200，但派生字段 fail-closed（不认不出时它们会带当前项目的真实值）
    const st = await get(NEW, '/api/studio/pipeline/status');
    const stDegraded =
      st.status === 200 && st.body?.providerConfigured === false &&
      st.body?.modelLabel === 'Gemini · gemini-4-hydrogen' && st.body?.config === undefined &&
      st.body?.runState && typeof st.body.runState.status === 'string';
    const start = await post(NEW, '/api/studio/pipeline/start', {});
    if (start.status === 200) await stopBatch(); // 撤掉「不猜」时批次真会跑起来：停掉它再往下看
    const runState = (await get(NEW, '/api/studio/pipeline/status')).body.runState;
    const writes: Array<{ path: string; status: number; body: any }> = [];
    for (const w of WRITES) writes.push({ path: w.path, ...(await call(NEW, w.method, w.path, w.body)) });
    // 本机设置文件原样（坏的就让它坏着，不替作者改写或删掉）、projects/ 整棵树一字不变
    const untouched = settingText() === settingBefore && treeHash(projectsRoot) === tree0;
    const bad = [...reads, ...writes].filter((r) => !conforms(r, c.why)).map((r) => `${r.path} ${r.status}`);
    const fixed =
      list.status === 200 && list.body.current === null && list.body.source === 'unresolved' &&
      String(list.body.note).startsWith(c.why) && list.body.note.includes(`盘上有 ${c.books} 本书`) && list.body.projects.length === c.books &&
      bad.length === 0 && stDegraded &&
      start.status === 400 && String(start.body?.error).includes(REASON) && start.body?.runState?.status !== 'running' && runState?.status !== 'running' &&
      untouched;
    // 缺陷「猜」：清单与总览都认在编号最小的那本上，读接口全给数据，启动也进了
    const guessed =
      list.body?.current?.dir === P1 && list.body.source !== 'unresolved' && ws.status === 200 && ws.body?.projectDir === P1 && start.status === 200;
    // 缺陷「映射没接」：清单仍然说认不出，但那四个路由回的不是 409＋代号（想法池读写各一条，所以是四条、三个路径）
    const mappingBug = list.body?.current === null && bad.length === 4 &&
      bad.every((item) => UNMAPPED.some((path) => item.startsWith(path + ' ')));
    const ok = bugMode === 'guess' ? guessed : bugMode === 'mapping' ? mappingBug : fixed;
    rec(`${c.id}${tag} ${c.name}→说「认不出」并给出原因；${READS.length} 个读接口、${WRITES.length} 个写接口（含流水线配置的读写）一律 409＋代号＋原因；运行态接口降级（200＋fail-closed）；流水线启动不了；盘上一个字不写`, ok,
      `清单 ${list.status} 当前=${list.body?.current?.dir ?? '（认不出）'}｜总览 ${ws.status}｜读写接口合规 ${total - bad.length}/${total}${bad.length ? `（不合规：${bad.join('、')}）` : ''}｜运行态 ${st.status} ${stDegraded ? '降级合规' : '没按降级契约答'}｜启动 ${start.status}｜本机设置与 projects/${untouched ? '一字未动' : '有变化'}`);
  }

  const re = await post(NEW, '/api/projects/switch', { dir: P1 });
  const listR = await get(NEW, '/api/projects');
  const wsR = await get(NEW, '/api/workspace');
  rec('E4 在顶栏重选一本后恢复正常：本机设置落盘、清单认了、总览读的是选的那本',
    re.status === 200 && settingIs(P1) && listR.body.source === 'setting' && listR.body.current?.dir === P1 && wsR.status === 200 && wsR.body.projectDir === P1,
    `切换 ${re.status}｜清单当前 ${listR.body?.current?.dir}｜总览 ${wsR.status} ${wsR.body?.projectDir}`);
}
async function waitHealthy(base: string): Promise<void> {
  for (let i = 0; i < 90; i += 1) {
    try {
      if ((await get(base, '/api/health')).body?.ok === true) return;
    } catch { /* 还没起来 */ }
    await new Promise((r) => setTimeout(r, 1000));
  }
  throw new Error(`服务没起来：${base}`);
}
async function waitUntil<T>(fn: () => Promise<T | null>, what: string, ms = 90000): Promise<T> {
  const t0 = Date.now();
  for (;;) {
    const value = await fn();
    if (value !== null) return value;
    if (Date.now() - t0 > ms) throw new Error(`等「${what}」超时`);
    await new Promise((r) => setTimeout(r, 500));
  }
}

const readJson = (p: string): any => JSON.parse(fs.readFileSync(p, 'utf-8'));
const writeJson = (p: string, value: unknown): void => fs.writeFileSync(p, `${JSON.stringify(value, null, 2)}\n`, 'utf-8');
// 一棵目录树的内容哈希：拒绝路径前后必须一字不变。
// 目录本身与软链接也计入（写手席 #14 五审 P2-2）：只记文件的话，被拒绝的请求哪怕只建了一个空目录也看不出来
function treeHash(dir: string): string {
  const acc: string[] = [];
  const walk = (d: string): void => {
    for (const ent of fs.readdirSync(d, { withFileTypes: true }).sort((x, y) => x.name.localeCompare(y.name))) {
      const abs = `${d}/${ent.name}`;
      if (ent.isSymbolicLink()) acc.push(`${abs.slice(dir.length)}:link→${fs.readlinkSync(abs)}`);
      else if (ent.isDirectory()) { acc.push(`${abs.slice(dir.length)}:dir`); walk(abs); }
      else if (ent.isFile()) acc.push(`${abs.slice(dir.length)}:${sha256(abs)}`);
    }
  };
  walk(dir);
  return crypto.createHash('sha256').update(acc.join('\n')).digest('hex');
}

async function main(): Promise<void> {
  console.log(`api-check  ws=${WS}`);
  console.log(`代码：被测＝当前工作区；对照＝${BASE_DIR}`);
  if (!fs.existsSync(`${NEW_DIR}/server.ts`) || !fs.existsSync(`${BASE_DIR}/server.ts`)) {
    throw new Error('副本不存在：先跑 workspace-copy.sh');
  }
  assertPortsFree();

  // 001 迁移预演：两份副本的 001 配置各补类型、年代两个键（真实 001 的同一改动另行执行）
  const MIGRATION = { genre: '女频 · 科幻末世 · 悬疑推理 · 群像无 CP', era: '2526 年' };
  for (const root of [NEW_DIR, BASE_DIR]) {
    const cfgPath = `${root}/projects/${P1}/ledger/pipeline_config.json`;
    writeJson(cfgPath, { ...readJson(cfgPath), ...MIGRATION });
  }

  const procs = [startServer(NEW_DIR, 3211, 'new'), startServer(BASE_DIR, 3210, 'base')];
  try {
    await Promise.all([waitHealthy(NEW), waitHealthy(BASE)]);
    // 健康的必须是自己刚起的进程：起不来就退出的（多半是端口被占）不算数
    if (procs.some((p) => p.exitCode !== null)) {
      throw new Error(`有服务进程没起来就退出了：\n${serverLogs.new.slice(-400)}\n${serverLogs.base.slice(-400)}`);
    }

    // ---------- A. 001：改动前后只差说好的那几处 ----------
    console.log('\n== A. 001 的接口读数（对照＝改动前代码）==');
    const A: Record<string, { base: any; now: any }> = {};
    for (const [key, base, path] of [
      ['characters', BASE, '/api/characters'], ['characters', NEW, '/api/characters'],
      ['chapters', BASE, '/api/chapters'], ['chapters', NEW, '/api/chapters'],
      ['studioChapters', BASE, '/api/studio/chapters'], ['studioChapters', NEW, '/api/studio/chapters'],
      ['chapter12', BASE, '/api/studio/chapter/12'], ['chapter12', NEW, '/api/studio/chapter/12'],
      ['beats', BASE, '/api/studio/beats'], ['beats', NEW, '/api/studio/beats'],
      ['arc', BASE, '/api/studio/arc-checkpoint'], ['arc', NEW, '/api/studio/arc-checkpoint'],
      ['docs', BASE, '/api/docs-index'], ['docs', NEW, '/api/docs-index'],
      ['statusDoc', BASE, `/api/docs?path=projects/${P1}/STATUS.md`], ['statusDoc', NEW, `/api/docs?path=projects/${P1}/STATUS.md`],
      ['workspace', BASE, '/api/workspace'], ['workspace', NEW, '/api/workspace'],
      ['devIdeas', BASE, '/api/studio/dev-ideas'], ['devIdeas', NEW, '/api/studio/dev-ideas'],
      ['devBoard', BASE, '/api/studio/dev-board'], ['devBoard', NEW, '/api/studio/dev-board'],
      ['pipelineCfg', BASE, '/api/studio/pipeline/config'], ['pipelineCfg', NEW, '/api/studio/pipeline/config'],
    ] as const) {
      (A[key] ??= { base: null, now: null })[base === BASE ? 'base' : 'now'] = await get(base, path);
    }

    const charsNow = structuredClone(A.characters.now.body.characters);
    rec('A1 人物档案：每张卡带回自己的路径', charsNow.every((c: any) => c.path === `projects/${P1}/characters/${c.filename}`), charsNow[0]?.path);
    for (const c of charsNow) delete c.path;
    // 分层标签是「说好的变化」：去掉本书地名（第一卷核心 · 在场→核心 · 在场；阶段 A · 某地→阶段 A），其余逐字相同
    const LABEL = { '第一卷核心 · 在场': '核心 · 在场', '阶段 A · 白水镇': '阶段 A', '阶段 B · 盐道营地': '阶段 B', '阶段 C · 镜湖城': '阶段 C', '阶段 D · 地下档案城': '阶段 D', '阶段 E · 北部能源环': '阶段 E' };
    rec('A2 人物档案：分层标签只去掉本书地名', charsNow.every((c: any, i: number) => c.tierLabel === (LABEL[A.characters.base.body.characters[i].tierLabel] ?? A.characters.base.body.characters[i].tierLabel)), [...new Set(charsNow.map((c: any) => c.tierLabel))].join('、'));
    rec('A2b 人物档案：其余读数与改动前逐字相同', eq(charsNow, A.characters.base.body.characters.map((c: any) => ({ ...c, tierLabel: LABEL[c.tierLabel] ?? c.tierLabel }))), `${charsNow.length} 张`);

    const chNow = structuredClone(A.chapters.now.body);
    const chBase = structuredClone(A.chapters.base.body);
    rec('A3 逐章审阅：「来源」按卷名现拼，与改动前同文', chNow.chapters.every((c: any, i: number) => c.author === `现行第一卷定稿` && c.author === chBase.chapters[i].author));
    rec('A4 逐章审阅：「状态」由写死日期改为该章文件的落盘日期', chNow.chapters.every((c: any) => /^\d{4}-\d{2}-\d{2} 落盘$/.test(c.verified)), `${chBase.chapters[0].verified} → ${chNow.chapters[0].verified}`);
    rec('A5 逐章审阅：提示语去掉本书历史说法', chNow.archivedNotice === '当前展示第一卷现行正文（已同步章节卡与逐行文本），可直接点击行号做逐句批注与导出。');
    for (const c of chNow.chapters) { delete c.author; delete c.verified; }
    for (const c of chBase.chapters) { delete c.author; delete c.verified; }
    delete chNow.archivedNotice; delete chBase.archivedNotice;
    rec('A6 逐章审阅：其余读数与改动前逐字相同', eq(chNow, chBase), `${chNow.chapters.length} 章`);

    rec('A7 工作台章节列表与改动前逐字相同', eq(A.studioChapters.now.body, A.studioChapters.base.body));
    rec('A8 第 12 章详情（卡与正文路径、内容）与改动前逐字相同', eq(A.chapter12.now.body, A.chapter12.base.body), A.chapter12.now.body.cardPath);
    rec('A9 拍点与改动前逐字相同', eq(A.beats.now.body, A.beats.base.body), `${A.beats.now.body.beats.length} 拍`);
    // 说好的变化：幕间五问第 2 问去掉了本书道具示例「（如技术插屏读数）」，其余逐字相同
    const arcExpected = { ...A.arc.base.body, questions: A.arc.base.body.questions.map((q: string) => q.replace('（如技术插屏读数）', '')) };
    rec('A10 幕间巡检：与改动前只差说好的那一处（第 2 问去掉本书道具示例）', eq(A.arc.now.body, arcExpected), A.arc.now.body.questions[1]);
    // 检测器自证：说好的那一处确实发生了（改动前的原文里有那句示例，现在没有）
    rec('A10b 自证：改动前有那句示例、现在没有，且五问数目不变', A.arc.base.body.questions.some((q: string) => q.includes('技术插屏读数')) && !A.arc.now.body.questions.some((q: string) => q.includes('技术插屏')) && A.arc.now.body.questions.length === 5);
    rec('A11 项目权威文档读得到，内容与改动前逐字相同', eq(A.statusDoc.now.body, A.statusDoc.base.body) && A.statusDoc.now.status === 200);

    const docsNow = A.docs.now.body.docs;
    const docsBase = A.docs.base.body.docs;
    rec('A12 文档清单：前六份项目文档的路径与顺序同改动前', eq(docsNow.slice(0, 6).map((d: any) => d.path), docsBase.slice(0, 6).map((d: any) => d.path)), docsNow[1].path);
    rec('A13 文档清单：系统文档与任务票部分逐字相同', eq(docsNow.slice(6), docsBase.slice(6)), `${docsNow.length - 6} 条`);
    rec('A14 文档清单：标题只带卷名、简介不带本书内容',
      eq(docsNow.slice(0, 6).map((d: any) => d.title), ['项目状态声明 (STATUS)', '第一卷规划与拍点蓝图', '全书结构', '世界观', '作者裁定录', '验收变量与标尺']) &&
      docsNow.slice(0, 6).every((d: any) => !/空心纪元|白水镇|六阶段/.test(d.description)),
      docsNow[1].description);

    const wsNow = A.workspace.now.body;
    const wsBase = A.workspace.base.body;
    const ctx = wsNow.cardContext;
    // 说好的变化：年代由项目配置给（「2526 年」，与执笔提示词里那行标题一字不变），改动前是写死的「约 2526 年」
    const wsBaseExpected = { ...wsBase, era: '2526 年' };
    rec('A15 总览：书名、编号、类型、项目配置、状态声明、各项计数与改动前逐字相同；年代只差说好的那一个「约」字',
      ['projectTitle', 'projectCode', 'genre', 'era', 'pipelineConfig', 'statusMarkdown', 'counts', 'diagrams'].every((k) => eq(wsNow[k], wsBaseExpected[k])) && wsBase.era === '约 2526 年',
      `${wsNow.projectTitle}｜${wsNow.genre}｜${wsNow.era}`);
    rec('A16 总览：新增的项目路径字段按 001 的配置派生',
      wsNow.projectDir === P1 && wsNow.volumeName === '第一卷' &&
      eq([wsNow.volumePlanPath, wsNow.worldPath, wsNow.draftsDir, wsNow.cardsDir],
        [`projects/${P1}/outline/第一卷规划.md`, `projects/${P1}/worldbuilding/世界观.md`, `projects/${P1}/manuscript/第一卷`, `projects/${P1}/outline/章节卡`]),
      wsNow.draftsDir);
    rec('A16b 总览：初始化卡用的本书信息按 001 备齐（书名、卷名、年代、人物档案目录、世界观读单、视角人物表、世界观一句话）',
      ctx?.book?.title === '空心纪元' && ctx.book.volumeName === '第一卷' && ctx.book.era === '2526 年' && ctx.book.volumePlanRel === 'outline/第一卷规划.md' &&
      ctx.charactersDirRel === `projects/${P1}/characters` && ctx.worldRel === `projects/${P1}/worldbuilding/世界观.md` &&
      eq(ctx.povNames, ['孙可可', '何欢', '宋也', '陈好静', '梅姨', '魏铭', '阿蔓', '罗医生']) &&
      ctx.worldAnchorLine.startsWith('2526 年：世界还在运行，但已经空了'),
      `${ctx?.book?.title}｜${ctx?.worldAnchorLine?.slice(0, 24)}…`);
    rec('A16c 流水线配置接口：配置、进度、运行状态、模型标签与改动前逐字相同（路径改由当前项目派生后读数不变）',
      ['config', 'progress', 'runState', 'modelLabel', 'providerConfigured', 'geminiConfigured'].every((k) => eq(A.pipelineCfg.now.body[k], A.pipelineCfg.base.body[k])),
      `起止 ${A.pipelineCfg.now.body.config?.startChapter}–${A.pipelineCfg.now.body.config?.endChapter}｜已写 ${A.pipelineCfg.now.body.progress?.doneChapters?.length} 章`);
    rec('A17 想法池与改动前逐字相同', eq(A.devIdeas.now.body, A.devIdeas.base.body));
    rec('A18 开发面板读的是同一个项目的任务表', eq(A.devBoard.now.body.plan, A.devBoard.base.body.plan), `tasks=${A.devBoard.now.body.plan?.tasks?.length}`);

    // ---------- B. 项目发现、新建与切换 ----------
    console.log('\n== B. 项目发现、新建与切换 ==');
    const settingPath = `${NEW_DIR}/studio.local.json`;
    const projectsRoot = `${NEW_DIR}/projects`;
    const settingIs = (dir: string): boolean =>
      fs.existsSync(settingPath) && fs.readFileSync(settingPath, 'utf-8') === `{\n  "currentProject": "${dir}"\n}\n`;
    const P2_DIRS = ['characters', 'worldbuilding', 'outline/章节卡', 'outline/keywords', 'manuscript/第一卷', 'ledger/review_records', 'ledger/runs', 'ledger/state_changes', 'ledger/emergence_assessments'];

    rec('B0 起步时本机没有「当前项目」设置', !fs.existsSync(settingPath));
    const list0 = await get(NEW, '/api/projects');
    rec('B1 只有一个项目时自动认它，并说明是怎么定的',
      eq(list0.body.projects, [{ dir: P1, code: '001', title: '空心纪元' }]) && list0.body.current.dir === P1 &&
      list0.body.source === 'only-one' && list0.body.note === '本机还没设置当前项目，已自动改用唯一项目' && list0.body.nextCode === '002',
      list0.body.note);

    // 检测器自证：整树哈希确实看得见 projects/ 里的变化（写一个探针文件再删掉）
    const tree0 = treeHash(projectsRoot);
    fs.writeFileSync(`${projectsRoot}/.probe`, 'x');
    const probeMoved = treeHash(projectsRoot) !== tree0;
    fs.rmSync(`${projectsRoot}/.probe`);
    rec('B1b 检测器自证：整树哈希随内容变，删掉探针后复原', probeMoved && treeHash(projectsRoot) === tree0);

    // 新建的拒绝用例：每条都要求 projects/ 整棵树一字不变、不落本机设置
    const emptyTitle = await post(NEW, '/api/projects', { title: '   ' });
    rec('D1 书名为空→拒绝并点名，projects/ 一字不变', emptyTitle.status === 400 && emptyTitle.body.error === '书名不能为空' && treeHash(projectsRoot) === tree0 && !fs.existsSync(settingPath), emptyTitle.body.error);
    const badTitle = await post(NEW, '/api/projects', { title: '雪/线' });
    rec('D2 书名含不能做目录名的字符→拒绝并点名，projects/ 一字不变', badTitle.status === 400 && badTitle.body.error === '书名含有不能用于目录名的字符' && treeHash(projectsRoot) === tree0, badTitle.body.error);

    const created = await post(NEW, '/api/projects', { title: '试写书', genre: '古风玄幻', era: '大衍年间' });
    rec('B2 新建：自动取下一个空号 002，铺齐 19 份文件，建好即切过去',
      created.status === 200 && created.body.projectDir === P2 && created.body.files === 19 && created.body.switched === true && created.body.current.dir === P2 && settingIs(P2),
      `${created.status} ${JSON.stringify(created.body).slice(0, 150)}`);
    const p2cfg = readJson(`${projectsRoot}/${P2}/ledger/pipeline_config.json`);
    rec('B3 新项目的配置带着自己的编号、类型、年代与标准目录', p2cfg.project === `projects/${P2}` && p2cfg.genre === '古风玄幻' && p2cfg.era === '大衍年间' && p2cfg.manuscript_dir === 'manuscript/第一卷' && p2cfg.card_dir === 'outline/章节卡');
    rec('B3b 新项目的九个空目录都在', P2_DIRS.every((d) => fs.statSync(`${projectsRoot}/${P2}/${d}`).isDirectory()), P2_DIRS.join('、'));
    rec('B3c 作者红线文件与系统模板逐字节相同', sha256(`${projectsRoot}/${P2}/ledger/author_redlines.md`) === sha256(`${NEW_DIR}/system/templates/author_redlines.default.md`));
    rec('B3d 项目索引（projects/README.md）跟上了新项目', fs.readFileSync(`${projectsRoot}/README.md`, 'utf-8').includes(`- [002《试写书》](${P2}/README.md)`));
    const list1 = await get(NEW, '/api/projects');
    rec('B4 两个项目，当前是新项目，下一个空号是 003', eq(list1.body.projects.map((p: any) => p.dir), [P1, P2]) && list1.body.current.dir === P2 && list1.body.nextCode === '003');
    const treeAfterCreate = treeHash(projectsRoot);
    const cfgNew = (await get(NEW, '/api/studio/pipeline/config')).body;
    rec('B4a 全新项目的流水线默认从第 1 章写起（之前没有正文时写死从第 12 章），读配置不落任何文件',
      cfgNew.config?.startChapter === 1 && cfgNew.config?.endChapter === 4 && cfgNew.progress?.suggestedStartChapter === 1 && cfgNew.progress?.doneChapters?.length === 0 && treeHash(projectsRoot) === treeAfterCreate,
      `起止 ${cfgNew.config?.startChapter}–${cfgNew.config?.endChapter}｜该写第 ${cfgNew.progress?.suggestedStartChapter} 章`);

    // 两条重名闸门各打一次：同名（不带编号）会被自动换号蒙混过去，必须拦；编号撞上已有目录同理
    const tree1 = treeHash(projectsRoot);
    const dupTitle = await post(NEW, '/api/projects', { title: '试写书' });
    rec('D3 同一本书建两次（不带编号）→拒绝并点出已有的那个，不被自动换号，projects/ 一字不变', dupTitle.status === 400 && dupTitle.body.error === `已有同名项目：${P2}` && treeHash(projectsRoot) === tree1 && settingIs(P2), dupTitle.body.error);
    const dupDir = await post(NEW, '/api/projects', { code: '002', title: '另一本书' });
    rec('D3b 编号已被占用（哪怕换了书名）→拒绝并点出占号的项目，projects/ 一字不变', dupDir.status === 400 && dupDir.body.error === `编号已被占用：${P2}` && treeHash(projectsRoot) === tree1 && settingIs(P2), dupDir.body.error);
    const dupTitleAfter = await post(NEW, '/api/projects', { title: ' 试写书 ' });
    rec('D3c 书名首尾带空格也算重名→拒绝，projects/ 一字不变', dupTitleAfter.status === 400 && dupTitleAfter.body.error === `已有同名项目：${P2}` && treeHash(projectsRoot) === tree1 && settingIs(P2), dupTitleAfter.body.error);
    // 盘上有同名目录、但不是在册项目（没有配置文件）：同样不能往上盖文件
    const bare = `${projectsRoot}/009_残缺的书`;
    fs.mkdirSync(bare);
    const tree1b = treeHash(projectsRoot);
    const dupBare = await post(NEW, '/api/projects', { code: '009', title: '残缺的书' });
    rec('D3d 盘上有同名目录但不是在册项目→拒绝并点名，不往上盖文件', dupBare.status === 400 && dupBare.body.error === '项目目录已存在：009_残缺的书' && treeHash(projectsRoot) === tree1b && settingIs(P2), dupBare.body.error);
    fs.rmdirSync(bare);
    rec('D3e 探针目录撤掉后 projects/ 回到打拒绝用例前的样子', treeHash(projectsRoot) === tree1);

    const sw1 = await post(NEW, '/api/projects/switch', { dir: P1 });
    const ws1 = (await get(NEW, '/api/workspace')).body;
    rec('B5 切回 001：接口认了、设置更新，总览读数复原（只差「当前项目说明」）', sw1.status === 200 && settingIs(P1) && ws1.currentProjectNote === '' && eq({ ...ws1, currentProjectNote: null }, { ...wsNow, currentProjectNote: null }));
    await post(NEW, '/api/projects/switch', { dir: P2 });
    const ws2 = (await get(NEW, '/api/workspace')).body;
    rec('B6 再切到新项目：总览读的是新项目',
      settingIs(P2) && ws2.projectDir === P2 && ws2.projectTitle === '《试写书》' && ws2.projectCode === '002' &&
      eq([ws2.body_genre ?? ws2.genre, ws2.era, ws2.volumeName], ['古风玄幻', '大衍年间', '第一卷']) &&
      eq([ws2.counts.characters, ws2.counts.archivedChapters], [0, 0]) &&
      eq([ws2.counts.skills, ws2.counts.collabTasks], [wsBase.counts.skills, wsBase.counts.collabTasks]) &&
      ws2.volumePlanPath === `projects/${P2}/outline/第一卷规划.md`,
      `${ws2.projectTitle}｜${ws2.currentProjectNote}`);
    rec('B6b 新项目的初始化卡信息：书名、年代、目录都是它自己的；没有人物、世界观还只有指引，就是空——不拿 001 的内容顶',
      ws2.cardContext?.book?.title === '试写书' && ws2.cardContext.book.era === '大衍年间' && ws2.cardContext.book.volumeName === '第一卷' &&
      ws2.cardContext.charactersDirRel === `projects/${P2}/characters` && ws2.cardContext.worldRel === `projects/${P2}/worldbuilding/世界观.md` &&
      eq(ws2.cardContext.povNames, []) && ws2.cardContext.worldAnchorLine === '', JSON.stringify(ws2.cardContext));
    const after: Record<string, any> = {};
    for (const [key, path] of [['characters', '/api/characters'], ['chapters', '/api/chapters'], ['studioChapters', '/api/studio/chapters'], ['beats', '/api/studio/beats'], ['docs', '/api/docs-index']] as const) {
      after[key] = (await get(NEW, path)).body;
    }
    rec('B7 人物、章节、拍点读的都是新项目（空项目就是空）',
      eq(after.characters.characters, []) && eq(after.chapters.chapters, []) && eq(after.studioChapters.chapters, []) && eq(after.beats.beats, []));
    rec('B8 文档清单前六份指向新项目', after.docs.docs.slice(0, 6).every((d: any) => d.path.startsWith(`projects/${P2}/`)), after.docs.docs[1].path);
    const p2status = await get(NEW, `/api/docs?path=projects/${P2}/STATUS.md`);
    rec('B9 新项目的状态声明读得到，书名已填', p2status.status === 200 && p2status.body.content.includes('《试写书》') && p2status.body.content.includes('> 最后更新：项目新建，尚未开始写作。'));

    await post(NEW, '/api/projects/switch', { dir: P1 });
    const list2 = await get(NEW, '/api/projects');
    const wsBack = (await get(NEW, '/api/workspace')).body;
    rec('B10 切回 001：各接口读数复原', list2.body.source === 'setting' && list2.body.note === '' && wsBack.currentProjectNote === '' &&
      eq(wsBack, ws1) && eq((await get(NEW, '/api/characters')).body, A.characters.now.body) && eq((await get(NEW, '/api/chapters')).body, A.chapters.now.body));

    // ---------- C. 拒绝路径：切换与「批次在跑」 ----------
    console.log('\n== C. 拒绝路径 ==');
    const before = sha256(settingPath);
    const bad1 = await post(NEW, '/api/projects/switch', { dir: 'nope' });
    rec('C1 切到不存在的项目→拒绝并点名，设置不变', bad1.status === 400 && bad1.body.error === '要切换到的项目不存在：nope' && sha256(settingPath) === before, bad1.body.error);
    const bad2 = await post(NEW, '/api/projects/switch', {});
    rec('C2 缺项目目录名→拒绝，设置不变', bad2.status === 400 && bad2.body.error === '缺少项目目录名' && sha256(settingPath) === before, bad2.body.error);

    // 批次在跑：配置见 writeWebConfig（出卡一步指给网页写手，批次停在「等待网页交稿」）
    const cfgPath = `${NEW_DIR}/projects/${P1}/ledger/studio_runner_config.json`;
    const cfgBackup = writeWebConfig(cfgPath);
    try {
      const started = await post(NEW, '/api/studio/pipeline/start', {});
      const waiting = await waitUntil(async () => {
        const st = (await get(NEW, '/api/studio/pipeline/status')).body;
        return st.runState?.webWait ? st : null;
      }, '等待网页交稿');
      rec('C0 对照：批次确实在跑（停在等待网页交稿）', started.status === 200 && waiting.runState.status === 'running', waiting.runState.currentStage);
      const beforeRun = sha256(settingPath);
      const busy = await post(NEW, '/api/projects/switch', { dir: P2 });
      rec('C3 批次在跑时切换→拒绝并说明原因，本机设置一字不变', busy.status === 409 && busy.body.error === '有批次正在跑，先停止再切换项目' && sha256(settingPath) === beforeRun, busy.body.error);
      rec('C4 被拒后当前项目仍是 001', (await get(NEW, '/api/projects')).body.current.dir === P1);
      const made = await post(NEW, '/api/projects', { title: '跑批时建的书' });
      rec('D4 批次在跑时新建照常建（不碰在跑的项目），但不自动切过去', made.status === 200 && made.body.projectDir === '003_跑批时建的书' && made.body.switched === false && made.body.current.dir === P1 && sha256(settingPath) === beforeRun, `${made.status} switched=${made.body.switched}`);
      // 批次在跑时绕过接口、直接手改本机设置指向别的书：流水线仍认开跑时那一本（起止章与进度都是 001 的，不是 002 的默认值与空进度）
      fs.writeFileSync(settingPath, `{\n  "currentProject": "${P2}"\n}\n`);
      let during: any = null;
      try {
        during = (await get(NEW, '/api/studio/pipeline/config')).body;
      } finally {
        fs.writeFileSync(settingPath, `{\n  "currentProject": "${P1}"\n}\n`);
      }
      rec('C6 批次在跑时手改本机设置指向别的书：流水线不换书，设置文件原样复原',
        during?.config?.startChapter === 13 && during?.config?.endChapter === 13 && during?.progress?.doneChapters?.length === 12 && during?.runState?.status === 'running' &&
        sha256(settingPath) === beforeRun,
        `起止 ${during?.config?.startChapter}–${during?.config?.endChapter}｜已写 ${during?.progress?.doneChapters?.length} 章｜状态 ${during?.runState?.status}`);
      await post(NEW, '/api/studio/pipeline/cancel', {});
      await waitUntil(async () => {
        const st = (await get(NEW, '/api/studio/pipeline/status')).body;
        return st.runState.status !== 'running' ? st : null;
      }, '批次停止');
      const afterRun = await post(NEW, '/api/projects/switch', { dir: P2 });
      rec('C5 批次停了以后切换就通了', afterRun.status === 200 && settingIs(P2));
      rec('D5 三个项目之后下一个空号是 004', (await get(NEW, '/api/projects')).body.nextCode === '004');

      // 启动预检的那段窗口：批次刚启动、状态还没变成 running 时，切项目与新建后的自动切换都必须被拒
      await startWindowChecks(settingPath, false);

      // ---------- E. 认不出当前项目：不猜，报错让作者重选 ----------
      console.log('\n== E. 认不出当前项目时不猜 ==');
      await unresolvedChecks(null);
    } finally {
      fs.writeFileSync(cfgPath, cfgBackup, 'utf-8');
    }
  } finally {
    for (const p of procs) p.kill('SIGTERM');
    fs.mkdirSync(`${WS}/logs`, { recursive: true });
    fs.writeFileSync(`${WS}/logs/server-new.log`, serverLogs.new, 'utf-8');
    fs.writeFileSync(`${WS}/logs/server-base.log`, serverLogs.base, 'utf-8');
  }
  console.log(`\nSUMMARY api-check: ${fails === 0 ? 'ALL PASS' : `${fails} FAIL`}`);
}

// 只测启动与切换的并发窗口：全量跑完之后，在同一份副本上把修法撤掉再跑一遍（--revert-fix），C7 三条与 C9、C10 必须都报出来
async function startWindowOnly(): Promise<void> {
  const expectBug = process.argv.includes('--revert-fix');
  assertPortsFree();
  if (expectBug) {
    // 撤修法＝把两道闸的四处关键代码拿走（启动中／切换中不再被报告，入口也不再拦第二个启动）。
    // 任何一处找不到就直接停：不许静默地测了个寂寞
    const file = `${NEW_DIR}/src/lib/serverPipelineRunner.ts`;
    let src = fs.readFileSync(file, 'utf-8');
    const cuts: Array<[string, string]> = [
      ["    if (this.switching) return 'switching';\n", ''],
      ["    if (this.starting) return 'starting';\n", ''],
      ["    if (this.switching) {\n      throw new Error('正在切换项目，等切换完成再启动');\n    }\n", ''],
      ["    if (this.starting || this.runState.status === 'running') {", "    if (this.runState.status === 'running') {"],
    ];
    for (const [from, to] of cuts) {
      if (!src.includes(from)) throw new Error(`撤修法失败：在 ${file} 里没找到「${from.trim()}」——修法变了，这个自证要跟着改`);
      src = src.replace(from, to);
    }
    fs.writeFileSync(file, src, 'utf-8');
    console.log('已撤掉修法：启动中／切换中不再被报告，第二个启动也不再被拦（改的是副本里的代码，下次建副本会还原）');
  }
  const cfgPath = `${NEW_DIR}/projects/${P1}/ledger/studio_runner_config.json`;
  const settingPath = `${NEW_DIR}/studio.local.json`;
  const procs = [startServer(NEW_DIR, 3211, 'new')];
  const cfgBackup = writeWebConfig(cfgPath);
  try {
    await waitHealthy(NEW);
    if (procs[0].exitCode !== null) throw new Error(`被测服务刚启动就退出了（exit ${procs[0].exitCode}）`);
    if (!(await get(NEW, '/api/projects')).body.projects.some((p: any) => p.dir === P2)) {
      const made = await post(NEW, '/api/projects', { code: '002', title: '试写书' });
      if (made.status !== 200 || made.body.projectDir !== P2) throw new Error(`建第二本书失败：${JSON.stringify(made.body)}`);
    }
    const sw = await post(NEW, '/api/projects/switch', { dir: P1 });
    if (sw.status !== 200) throw new Error(`切回 001 失败：${JSON.stringify(sw.body)}`);
    await startWindowChecks(settingPath, expectBug);
  } finally {
    for (const p of procs) p.kill('SIGTERM');
    fs.writeFileSync(cfgPath, cfgBackup, 'utf-8');
  }
  console.log(`\nSUMMARY start-window${expectBug ? '（撤掉修法后的检测器自证：五条都该报出来，报出来＝PASS）' : ''}: ${fails === 0 ? 'ALL PASS' : `${fails} FAIL`}`);
}

// 只测「认不出当前项目时不猜」：在同一份副本上，修法在跑一遍；再做两种自证——撤掉「不猜」（--revert-fix）、
// 撤掉四个路由里的统一映射（--revert-mapping），各自的缺陷必须都报出来
async function unresolvedOnly(): Promise<void> {
  const revertGuess = process.argv.includes('--revert-fix');
  const revertMapping = process.argv.includes('--revert-mapping');
  if (revertGuess && revertMapping) throw new Error('--revert-fix 与 --revert-mapping 只能带一个');
  const bugMode: null | 'guess' | 'mapping' = revertGuess ? 'guess' : revertMapping ? 'mapping' : null;
  assertPortsFree();
  if (bugMode) {
    // 两种自证各撤一处；另一处先从被测仓库还原，免得上一种自证撤掉的修法还留在副本里。任何一处找不到就直接停：不许静默地测了个寂寞
    const repoFile = (rel: string): string => npath.resolve(SELF_DIR, '../../../../..', rel);
    fs.copyFileSync(repoFile('src/lib/projectRegistry.ts'), `${NEW_DIR}/src/lib/projectRegistry.ts`);
    fs.copyFileSync(repoFile('server.ts'), `${NEW_DIR}/server.ts`);
    const cut = bugMode === 'guess'
      ? { file: `${NEW_DIR}/src/lib/projectRegistry.ts`, from: "    project: null,\n    source: 'unresolved',\n", to: "    project: projects[0],\n    source: 'lowest-code',\n", times: 1 }
      : { file: `${NEW_DIR}/server.ts`, from: "      if (sendUnresolvedProject(res, error)) return;\n", to: '', times: 4 };
    const src = fs.readFileSync(cut.file, 'utf-8');
    const found = src.split(cut.from).length - 1;
    if (found !== cut.times) throw new Error(`撤修法失败：在 ${cut.file} 里找到 ${found} 处「${cut.from.trim()}」，应有 ${cut.times} 处——修法变了，这个自证要跟着改`);
    fs.writeFileSync(cut.file, src.split(cut.from).join(cut.to), 'utf-8');
    console.log(bugMode === 'guess'
      ? '已撤掉修法：认不出当前项目时又去猜编号最小的那本（改的是副本里的代码，下次建副本会还原）'
      : `已撤掉修法：${cut.times} 个路由不再把「认不出当前项目」映射成 409＋代号（改的是副本里的代码，下次建副本会还原）`);
  }
  const cfgPath = `${NEW_DIR}/projects/${P1}/ledger/studio_runner_config.json`;
  const procs = [startServer(NEW_DIR, 3211, 'new')];
  const cfgBackup = writeWebConfig(cfgPath);
  try {
    await waitHealthy(NEW);
    if (procs[0].exitCode !== null) throw new Error(`被测服务刚启动就退出了（exit ${procs[0].exitCode}）`);
    if (!(await get(NEW, '/api/projects')).body.projects.some((p: any) => p.dir === P2)) {
      const made = await post(NEW, '/api/projects', { code: '002', title: '试写书' });
      if (made.status !== 200 || made.body.projectDir !== P2) throw new Error(`建第二本书失败：${JSON.stringify(made.body)}`);
    }
    await unresolvedChecks(bugMode);
  } finally {
    for (const p of procs) p.kill('SIGTERM');
    fs.writeFileSync(cfgPath, cfgBackup, 'utf-8');
  }
  const suffix = bugMode === 'guess' ? '（撤掉「不猜」后的检测器自证：三条都该报出来，报出来＝PASS）'
    : bugMode === 'mapping' ? '（撤掉映射后的检测器自证：三条都该报出来，且不合规的恰好是那四个路由，报出来＝PASS）' : '';
  console.log(`\nSUMMARY project-unresolved${suffix}: ${fails === 0 ? 'ALL PASS' : `${fails} FAIL`}`);
}

const MODE = process.argv[2] ?? 'all';
(MODE === 'start-window' ? startWindowOnly() : MODE === 'project-unresolved' ? unresolvedOnly() : main()).then(() => process.exit(fails ? 1 : 0)).catch((e) => { console.error('HARNESS ERROR', e); process.exit(2); });
