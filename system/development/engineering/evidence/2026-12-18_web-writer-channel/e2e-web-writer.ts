// 网页写手通道（issue #8 第一步）沙盘取证：真实执行器代码＋给 callModel 打桩；只在沙盘目录（默认 /tmp/web-writer-verify）下读写。
// 夹具在运行时由项目自己的第 12 章正文与章节卡派生（换标题、换结尾），不另存小说文本。
//
// 场景（第一个参数）：
//   api          对照组：全部步骤走 API 桩（回归对照的基准；产出执笔提示词供 web 场景逐字比对）
//   web          执笔步选网页写手：出料包→等稿→交稿→续跑，含接口拒绝路径与留痕
//   cancel       执笔步等稿时停止
//   cancel-late  审校／台账步（盲审／物件账／状态账）各自选网页写手、等稿时停止——停止信号不得被步骤级保护层吞掉
//   cancel-race  停止请求恰好落在「本轮查过停止」之后、「看到稿件已稳定」之前（确定性复现检查—动作间隙）
//   empty        空稿（只有引导语）：接口拒绝；绕过接口直接写文件时失败关闭
//   preflight    启动预检：未验证写手即拦／API 密钥缺失照旧拦／执笔与盲审同指一个网页写手即拦
//
// 环境变量：WW_CODE_ROOT（执行器代码所在仓库，默认本仓库）、WW_OUT（产物目录，默认 <工作目录>/out-<场景>）
// 用法：cd <仓库> && npx tsx system/development/engineering/evidence/2026-12-18_web-writer-channel/e2e-web-writer.ts <场景>
import fs from 'node:fs';
import crypto from 'node:crypto';
import npath from 'node:path';
import { fileURLToPath } from 'node:url';

const SCENARIO = process.argv[2] ?? 'web';
const SELF_DIR = npath.dirname(fileURLToPath(import.meta.url));
const CODE = process.env.WW_CODE_ROOT ?? npath.resolve(SELF_DIR, '../../../../..');
const WORK = process.env.WW_WORK ?? '/tmp/web-writer-verify';
const OUT = process.env.WW_OUT ?? `${WORK}/out-${SCENARIO}`;
const RUNNER = `${CODE}/src/lib/serverPipelineRunner.ts`;
const PROJECT_SRC = process.env.WW_PROJECT_SRC ?? `${CODE}/projects/001_空心纪元`;
const REVIEW_SRC = process.env.WW_REVIEW_SRC ?? `${CODE}/system/review`;
const SB = `${WORK}/sandbox-${SCENARIO}`;
const PROJ = `${SB}/projects/001_空心纪元`;
const CF = `${PROJ}/ledger/studio_runner_config.json`;
const DRAFT = `${PROJ}/manuscript/第一卷/第13章.md`;
fs.mkdirSync(OUT, { recursive: true });
let fails = 0;
const rec = (name: string, ok: boolean, detail: string) => {
  fails += ok ? 0 : 1;
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}  |  ${detail}`);
};
const sha = (p: string) => (fs.existsSync(p) ? crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex').slice(0, 16) : 'MISSING');

// 夹具：取第 12 章正文换成第 13 章标题、换掉结尾（确保不含「上一章结尾」那 30 个字）；取第 12 章卡改名改编号。
const TAIL = '\n\n车灯把前头的盐霜照成一条惨白的路，风从门缝里灌进来，没人再回头看那座镇子。\n';
function swapTail(text: string): string {
  const ls = text.replace(/\n+$/, '').split('\n');
  let j = -1;
  ls.forEach((l, k) => { if (l.trim()) j = k; });
  return `${ls.slice(0, j).join('\n').replace(/\n+$/, '')}\n${TAIL}`;
}
function buildFixtures(): { CLEAN: string; CARD: string } {
  const draftLines = fs.readFileSync(`${PROJECT_SRC}/manuscript/第一卷/第12章.md`, 'utf-8').split('\n');
  draftLines[0] = '# 第13章　雪线之外';
  const CLEAN = swapTail(draftLines.join('\n'));
  let CARD = fs.readFileSync(`${PROJECT_SRC}/outline/章节卡/第12章.md`, 'utf-8');
  CARD = CARD
    .replace('# 第12章　大门关死', '# 第13章　雪线之外')
    .replace('chapter-card-12', 'chapter-card-13')
    .replace('"chapter":"12"', '"chapter":"13"')
    .replace('F011', 'F012')
    .replace('F010', 'F011');
  CARD = CARD.split('\n').filter((l) => !l.includes('不出场')).join('\n');
  return { CLEAN, CARD };
}

function setup(): { raw: any; prof: any } {
  fs.rmSync(SB, { recursive: true, force: true });
  fs.mkdirSync(`${SB}/projects`, { recursive: true });
  fs.cpSync(PROJECT_SRC, PROJ, { recursive: true });
  fs.rmSync(`${PROJ}/.history`, { recursive: true, force: true });
  fs.cpSync(REVIEW_SRC, `${SB}/system/review`, { recursive: true });
  // 执行器出卡时按仓库相对路径读技能卡模板、规划师条款、作者红线默认模板与契约件（2026-12-18 起）：
  // 沙箱不带齐，启动预检就按 CARD_SKILL_SOURCE_MISSING 拦停。系统件取自 WW_SYSTEM_SRC（默认与被测代码同根）。
  const SYSTEM_SRC = process.env.WW_SYSTEM_SRC ?? CODE;
  for (const rel of [
    'system/skills/novel-chapter-planner/SKILL.md',
    'system/skills/novel-chapter-collab/templates/dispatch-sheet.md',
    'system/templates/author_redlines.default.md',
  ]) {
    if (!fs.existsSync(`${SYSTEM_SRC}/${rel}`)) throw new Error(`沙箱要带的文件不存在：${SYSTEM_SRC}/${rel}`);
    fs.mkdirSync(npath.dirname(`${SB}/${rel}`), { recursive: true });
    fs.copyFileSync(`${SYSTEM_SRC}/${rel}`, `${SB}/${rel}`);
  }
  fs.cpSync(`${SYSTEM_SRC}/system/contracts`, `${SB}/system/contracts`, { recursive: true });
  const raw = JSON.parse(fs.readFileSync(CF, 'utf-8'));
  raw.startChapter = 13; raw.endChapter = 13; raw.mode = 'full'; raw.workMode = 'standalone'; raw.recardChapter = 0;
  const prof = raw.writingProfiles.find((p: any) => p.id === raw.activeWritingProfileId);
  prof.qa = { ...prof.qa, backupBeforeOverwrite: false, arcCheckpointPolicy: 'ignore' };
  const psPath = `${PROJ}/ledger/planning_state.json`;
  const ps = JSON.parse(fs.readFileSync(psPath, 'utf-8'));
  ps.last_arc_checkpoint_chapter = 12;
  fs.writeFileSync(psPath, `${JSON.stringify(ps, null, 2)}\n`, 'utf-8');
  for (const p of raw.llmProfiles) if (!process.env[p.apiKeyEnvVar]) process.env[p.apiKeyEnvVar] = 'ww-dummy';
  return { raw, prof };
}
function classify(prompt: string): string {
  if (prompt.includes('【宏观与中观校准编辑')) return 'arc-calibrate';
  if (prompt.includes('你现在是小说规划师（novel-chapter-planner），请为')) return 'card-generate';
  if (prompt.includes('执行「卡面自省五问」')) return 'card-self-review';
  if (prompt.includes('指出的问题，外科微调第')) return 'card-revise';
  if (prompt.includes('你现在是小说正文作者（novel-chapter-writer）')) return 'draft-write';
  if (prompt.includes('你现在担任写后冷静反省编辑')) return 'draft-rethink';
  if (prompt.includes('【条件外科微调（revise）】')) return prompt.includes('## 机械校验报错（必须彻底消除）') ? 'draft-verify-retry' : 'draft-revise';
  if (prompt.includes('独立普通读者与盲审把关人的视角')) return 'review-blind';
  if (prompt.includes('小说规划与状态审计席')) return 'state-change';
  if (prompt.includes('的客观事件摘要')) return 'fact-summary';
  if (prompt.includes('抽取本章中**位置、持有者或完好度发生明确变化的关键跨章物件**')) return 'object-ledger';
  throw new Error(`未知提示词形态：${prompt.slice(0, 50)}`);
}
const RESP: Record<string, string> = {
  'arc-calibrate': JSON.stringify({ memo: '①沙箱备忘', highlights: [] }),
  'card-generate': '',
  'card-self-review': JSON.stringify({ needsRevise: false, summary: '过', issues: [], plan: '' }),
  'card-revise': '',
  'draft-rethink': JSON.stringify({ needsRevise: false, summary: '过', issues: [], plan: '' }),
  'draft-revise': '',
  'draft-verify-retry': '',
  'review-blind': JSON.stringify({ verdict: 'PASS', summary: '读感测试。', fIssues: [], fixPlan: '', emergences: [] }),
  'fact-summary': '沙箱事实摘要：重卡冲出白水镇北闸后驶上盐道，众人带伤北上。',
  'object-ledger': JSON.stringify({ updates: [] }),
  'state-change': JSON.stringify({ statuses: { knowledge: '无变化', beliefs: '无变化', relationships: '无变化', objects_resources: '无变化', commitments_secrets: '无变化', place_time: '无变化', rules_facts: '无变化' }, changes: [] }),
};
const calls: { seq: number; kind: string; promptLen: number }[] = [];
const drafts: string[] = [];
function makeMgr(mod: any, draftText: string) {
  const mgr = new mod.ServerPipelineManager(SB) as any;
  mgr.callModel = async (_llm: any, prompt: string): Promise<string> => {
    const kind = classify(prompt);
    calls.push({ seq: calls.length + 1, kind, promptLen: prompt.length });
    if (kind === 'draft-write') { drafts.push(prompt); return draftText; }
    return RESP[kind];
  };
  return mgr;
}
async function waitUntil(mgr: any, pred: (st: any) => boolean, what: string, ms = 240000): Promise<any> {
  const t0 = Date.now();
  for (;;) {
    const st = mgr.getRunState();
    if (pred(st)) return st;
    if (st.status !== 'running') throw new Error(`等「${what}」时批次已结束：${st.status} ${st.error ?? ''}`);
    if (Date.now() - t0 > ms) throw new Error(`等「${what}」超时`);
    await new Promise((r) => setTimeout(r, 200));
  }
}
async function waitEnd(mgr: any): Promise<any> {
  const t0 = Date.now();
  for (;;) {
    const st = mgr.getRunState();
    if (st.status !== 'running') return st;
    if (Date.now() - t0 > 240000) throw new Error('等批次结束超时');
    await new Promise((r) => setTimeout(r, 200));
  }
}
const kinds = () => calls.map((c) => c.kind);
const n = (k: string) => calls.filter((c) => c.kind === k).length;
const LATER = ['draft-rethink', 'draft-revise', 'draft-verify-retry', 'review-blind', 'fact-summary', 'object-ledger', 'state-change'];
const laterCalls = () => calls.filter((c) => LATER.includes(c.kind)).length;
const readEvidence = (st: any, ch: any) => {
  try { return JSON.parse(fs.readFileSync(`${PROJ}/ledger/runs/${st.runId}-ch${ch.chapterNum}/evidence.json`, 'utf-8')); } catch { return null; }
};

async function main(): Promise<void> {
  const { CLEAN, CARD } = buildFixtures();
  RESP['card-generate'] = CARD; RESP['card-revise'] = CARD;
  RESP['draft-revise'] = CLEAN; RESP['draft-verify-retry'] = CLEAN;
  console.log(`scenario=${SCENARIO} code=${CODE} work=${WORK}`);
  const patchDraftStep = (prof: any, stepId: string) => {
    prof.steps[stepId] = { ...(prof.steps[stepId] ?? {}), profileId: 'web-chatgpt' };
  };
  const saveConfig = (raw: any) => fs.writeFileSync(CF, `${JSON.stringify(raw, null, 2)}\n`, 'utf-8');

  if (SCENARIO === 'api') {
    const { raw } = setup();
    saveConfig(raw);
    const mod: any = await import(RUNNER);
    const mgr = makeMgr(mod, CLEAN);
    await mgr.startRun();
    const st = await waitEnd(mgr);
    const ch = st.chapters[0];
    const evidence = readEvidence(st, ch);
    fs.writeFileSync(`${OUT}/api-draft-prompt.txt`, drafts[0] ?? '', 'utf-8');
    fs.writeFileSync(`${OUT}/api-summary.json`, `${JSON.stringify({ status: st.status, chapter: ch.status, kinds: kinds(), draftSha: sha(DRAFT), verdict: evidence?.verdict ?? null, checks: evidence?.checks ?? null, draftPromptLen: drafts[0]?.length ?? 0 }, null, 2)}\n`, 'utf-8');
    fs.writeFileSync(`${OUT}/api-manuscript.txt`, fs.readFileSync(DRAFT, 'utf-8'), 'utf-8');
    rec('A1 对照组（全 API）跑完', st.status === 'completed' && ch.status === 'done', `终态=${st.status} 章节=${ch.status} 证据=${evidence?.verdict}`);
    rec('A2 执笔经 callModel 1 次', n('draft-write') === 1, `执笔 ${n('draft-write')} 次`);
    rec('A3 证据包落盘', evidence !== null, `verdict=${evidence?.verdict}`);
    console.log('CALLS', JSON.stringify(kinds()));
  }

  if (SCENARIO === 'web') {
    const controlDir = process.env.WW_CONTROL_OUT ?? `${WORK}/out-api`;
    const { raw, prof } = setup();
    prof.steps['draft-write'] = { ...(prof.steps['draft-write'] ?? {}), profileId: 'web-chatgpt', thinking: 'HIGH' };
    saveConfig(raw);
    const mod: any = await import(RUNNER);
    const mgr = makeMgr(mod, CLEAN);
    const draftBefore = sha(DRAFT);
    const t0 = Date.now();
    await mgr.startRun();
    const waiting = await waitUntil(mgr, (st) => Boolean(st.webWait), '等待网页交稿');
    const waitMs = Date.now() - t0;
    const w = waiting.webWait;
    rec('W1 进入等待：状态仍是 running，等的是第 13 章 执笔步、写手名正确', waiting.status === 'running' && w.stepId === 'draft-write' && w.chapter === '13' && w.writerName === '网页 ChatGPT', `status=${waiting.status} step=${w.stepId} ch=${w.chapter} writer=${w.writerName}`);
    rec('W2 文案：运行阶段与章节工序都写明「等待网页交稿」', String(waiting.currentStage).includes('等待网页交稿：第 13 章') && String(waiting.chapters[0].stage).includes('等待网页交稿'), `stage=${waiting.currentStage}`);
    const reqAbs = `${SB}/${w.requestPath}`;
    const metaAbs = w.requestPath.replace(/\.md$/, '.json');
    const reqText = fs.existsSync(reqAbs) ? fs.readFileSync(reqAbs, 'utf-8') : '';
    const meta = fs.existsSync(`${SB}/${metaAbs}`) ? JSON.parse(fs.readFileSync(`${SB}/${metaAbs}`, 'utf-8')) : null;
    rec('W3 料包已落盘且带元数据（运行号/章号/步骤/写手/深度/交稿协议）', reqText.length > 1000 && meta?.runId === waiting.runId && meta?.chapter === '13' && meta?.stepId === 'draft-write' && meta?.writer?.id === 'chatgpt' && meta?.thinkingOn === true && meta?.responseProtocol === 'atomic', `料包 ${reqText.length} 字；meta=${JSON.stringify(meta && { runId: meta.runId, chapter: meta.chapter, stepId: meta.stepId, writer: meta.writer?.id, thinking: meta.thinking, thinkingOn: meta.thinkingOn, responseProtocol: meta.responseProtocol })}`);
    rec('W4 等稿期间：执笔与后续步骤零 API 调用、正文文件未被改写', n('draft-write') === 0 && laterCalls() === 0 && sha(DRAFT) === draftBefore, `执笔 ${n('draft-write')} 次；后续 ${laterCalls()} 次；正文 sha ${sha(DRAFT)}（之前 ${draftBefore}）`);
    rec('W4b 料包目录里没有残留的 .tmp 半成品', !fs.readdirSync(npath.dirname(reqAbs)).some((f) => f.endsWith('.tmp')), `files=${fs.readdirSync(npath.dirname(reqAbs)).join(',')}`);
    const respAbs = `${SB}/${w.responsePath}`;
    const rejects = [
      await mgr.deliverWebWriterResponse({ runId: 'run-bogus', chapter: '13', stepId: 'draft-write', text: CLEAN }),
      await mgr.deliverWebWriterResponse({ runId: waiting.runId, chapter: '12', stepId: 'draft-write', text: CLEAN }),
      await mgr.deliverWebWriterResponse({ runId: waiting.runId, chapter: '13', stepId: 'review-blind', text: CLEAN }),
      await mgr.deliverWebWriterResponse({ runId: waiting.runId, chapter: '13', stepId: 'draft-write', text: '   \n ' }),
    ];
    rec('W5 交稿接口拒绝路径：运行号/章号/步骤不符→409，正文为空→400', rejects.map((r) => r.ok === false && r.status).join(',') === '409,409,409,400', JSON.stringify(rejects.map((r) => (r.ok ? 'OK' : r.status))));
    rec('W6 拒绝后没写任何文件（稿件文件与元数据都不存在）', !fs.existsSync(respAbs) && !fs.existsSync(respAbs.replace(/\.md$/, '.json')), `response.md 存在=${fs.existsSync(respAbs)}`);
    const badRead = await mgr.readWebWriterRequest({ runId: waiting.runId, chapter: '13', stepId: 'review-blind' });
    const okRead = await mgr.readWebWriterRequest({ runId: waiting.runId, chapter: '13', stepId: 'draft-write' });
    rec('W7 取料包接口：步骤不符→404；相符→返回的全文与磁盘上的料包逐字相等', badRead.ok === false && badRead.status === 404 && okRead.ok === true && okRead.text === reqText, `bad=${badRead.ok ? 'OK' : badRead.status} ok=${okRead.ok} equal=${okRead.ok && okRead.text === reqText}`);
    rec('W7b 拒绝之后仍在等待（没被误续跑）', Boolean(mgr.getRunState().webWait) && laterCalls() === 0, `webWait=${Boolean(mgr.getRunState().webWait)}`);
    const WRAPPED = `以下是第 13 章正文：\n\n${CLEAN}\n`;
    const delivered = await mgr.deliverWebWriterResponse({ runId: waiting.runId, chapter: '13', stepId: 'draft-write', text: WRAPPED, model: '沙箱模型X', via: 'iab' });
    rec('W8 正常交稿被接受', delivered.ok === true, JSON.stringify(delivered));
    const tDeliver = Date.now();
    const st = await waitEnd(mgr);
    const ch = st.chapters[0];
    const evidence = readEvidence(st, ch);
    const manuscript = fs.readFileSync(DRAFT, 'utf-8');
    const control = JSON.parse(fs.readFileSync(`${controlDir}/api-summary.json`, 'utf-8'));
    const controlPrompt = fs.readFileSync(`${controlDir}/api-draft-prompt.txt`, 'utf-8');
    rec('W9 交稿后自动续跑：批次完成、章节写完', st.status === 'completed' && ch.status === 'done', `终态=${st.status} 章节=${ch.status} 交稿到结束 ${((Date.now() - tDeliver) / 1000).toFixed(1)}s`);
    rec('W10 正文文件＝剥壳后的稿件（引导语与空行已去掉）', manuscript === CLEAN, `正文 ${manuscript.length} 字；开头=${JSON.stringify(manuscript.slice(0, 24))}`);
    rec('W11 料包与「同配置下 API 路径发给执笔模型的提示词」逐字相等', reqText === controlPrompt, `料包 ${reqText.length} 字 / 对照 ${controlPrompt.length} 字 / 相等=${reqText === controlPrompt}`);
    rec('W12 调用序列＝对照组去掉执笔一步，其余一步不少一步不多', JSON.stringify(kinds()) === JSON.stringify(control.kinds.filter((k: string) => k !== 'draft-write')), `实际=${JSON.stringify(kinds())}`);
    rec('W13 证据留痕：写手、等待时长、交付模型名都记了', (evidence?.diagnostics ?? []).some((d: string) => d.includes('网页写手步骤 draft-write') && d.includes('网页 ChatGPT') && d.includes('沙箱模型X')), JSON.stringify((evidence?.diagnostics ?? []).filter((d: string) => d.includes('网页写手'))));
    rec('W14 证据包判定与对照组一致', evidence?.verdict === control.verdict && JSON.stringify(evidence?.checks) === JSON.stringify(control.checks), `verdict=${evidence?.verdict}（对照 ${control.verdict}）checks 相等=${JSON.stringify(evidence?.checks) === JSON.stringify(control.checks)}`);
    rec('W15 结束后等待状态已清空，料包与稿件留档', st.webWait === null && fs.existsSync(reqAbs) && fs.existsSync(respAbs), `webWait=${JSON.stringify(st.webWait)} files=${fs.readdirSync(npath.dirname(reqAbs)).join(',')}`);
    rec('W16 执笔步从头到尾没经 callModel', n('draft-write') === 0, `执笔 API 调用 ${n('draft-write')} 次`);
    console.log('CALLS', JSON.stringify(kinds()), `进入等待耗时 ${waitMs}ms`);
  }

  if (SCENARIO === 'cancel') {
    const { raw, prof } = setup();
    patchDraftStep(prof, 'draft-write');
    saveConfig(raw);
    const mod: any = await import(RUNNER);
    const mgr = makeMgr(mod, CLEAN);
    const before = sha(DRAFT);
    await mgr.startRun();
    const waiting = await waitUntil(mgr, (st) => Boolean(st.webWait), '等待网页交稿');
    const reqAbs = `${SB}/${waiting.webWait.requestPath}`;
    mgr.cancelRun();
    const st = await waitEnd(mgr);
    const ch = st.chapters[0];
    rec('X1 等稿时停止：批次按「已停止」收尾，不算执行失败', st.status === 'cancelled' && !st.error, `终态=${st.status} error=${st.error ?? '—'} stage=${st.currentStage}`);
    rec('X2 等待状态已清空', st.webWait === null, `webWait=${JSON.stringify(st.webWait)}`);
    rec('X3 停止后不再往下跑：正文未改写、后续步骤零调用', sha(DRAFT) === before && laterCalls() === 0 && n('draft-write') === 0, `正文 sha 相等=${sha(DRAFT) === before} 后续 ${laterCalls()} 次`);
    rec('X4 料包保留在运行目录（没被删）', fs.existsSync(reqAbs), `exists=${fs.existsSync(reqAbs)}`);
    rec('X5 章节记录＝已跳过（正文还没写）', ch.status === 'skipped' && String(ch.stage).includes('等待网页交稿时已按请求停止'), `status=${ch.status} stage=${ch.stage}`);
    console.log('CHAPTER', JSON.stringify({ status: ch.status, stage: ch.stage }));
  }

  if (SCENARIO === 'cancel-late') {
    const mod: any = await import(RUNNER);
    for (const stepId of ['review-blind', 'object-ledger', 'state-change']) {
      const { raw, prof } = setup();
      patchDraftStep(prof, stepId);
      saveConfig(raw);
      const mgr = makeMgr(mod, CLEAN);
      await mgr.startRun();
      const waiting = await waitUntil(mgr, (st) => st.webWait?.stepId === stepId, `${stepId} 步等待网页交稿`);
      const callsBefore = calls.length;
      const shaAtWait = sha(DRAFT); // 这几步排在正文写完之后：正文在进入等待前就已由 API 桩写好，以「进入等待时」为基准
      rec(`Y1[${stepId}] 选网页写手后停在该步的「等待网页交稿」`, waiting.status === 'running' && waiting.webWait?.stepId === stepId, `stage=${waiting.currentStage}`);
      mgr.cancelRun();
      const st = await waitEnd(mgr);
      const ch = st.chapters[0];
      const after = calls.slice(callsBefore).map((c) => c.kind);
      const chText = JSON.stringify(ch);
      rec(`Y2[${stepId}] 等稿时停止→批次「已停止」收尾（没被保护层吞掉变成继续跑或失败）`, st.status === 'cancelled' && !st.error && st.webWait === null, `终态=${st.status} error=${st.error ?? '—'}`);
      rec(`Y3[${stepId}] 停止后零模型调用`, after.length === 0, `停止后调用=${JSON.stringify(after)}`);
      rec(`Y4[${stepId}] 没有落「未审／账本失败」之类的假结论`, !chText.includes('调用异常') && !chText.includes('模型调用失败'), `章节记录=${chText.slice(0, 160)}`);
      rec(`Y5[${stepId}] 停止时正文文件没被改写`, sha(DRAFT) === shaAtWait, `sha 相等=${sha(DRAFT) === shaAtWait}`);
      rec(`Y6[${stepId}] 章节记录＝待复核（正文已写、审校与台账未完成），工序写明是等稿时停止`, ch.status === 'needs_review' && String(ch.stage).includes('等待网页交稿时已按请求停止'), `status=${ch.status} stage=${ch.stage}`);
      console.log('CHAPTER', JSON.stringify({ status: ch.status, stage: ch.stage }));
    }
  }

  if (SCENARIO === 'cancel-race') {
    // 确定性复现「检查—动作间隙」：稿件文件先就位且稳定；停止请求在本轮取消检查之后、stat 返回之前到达。
    // 做法＝给 fs.stat 打桩：对稿件路径的第 2 次 stat（此刻上一轮已记下相同尺寸）先调 cancelRun() 再返回真实结果。
    const { raw, prof } = setup();
    patchDraftStep(prof, 'draft-write');
    saveConfig(raw);
    const mod: any = await import(RUNNER);
    const mgr = makeMgr(mod, CLEAN);
    const before = sha(DRAFT);
    await mgr.startRun();
    const waiting = await waitUntil(mgr, (st) => Boolean(st.webWait), '等待网页交稿');
    const respAbs = `${SB}/${waiting.webWait.responsePath}`;
    const respJsonAbs = respAbs.replace(/\.md$/, '.json');
    fs.writeFileSync(respAbs, CLEAN, 'utf-8');
    const fsp: any = await import('node:fs/promises');
    const realStat = fsp.default.stat.bind(fsp.default);
    let statHits = 0;
    let cancelFiredIn = '';
    fsp.default.stat = async (...args: any[]) => {
      const target = String(args[0]);
      const res = await realStat(...args);
      if (target === respAbs) {
        statHits += 1;
        if (statHits === 2) { cancelFiredIn = `第 ${statHits} 次 stat（返回前）`; mgr.cancelRun(); }
      }
      return res;
    };
    const st = await waitEnd(mgr);
    fsp.default.stat = realStat;
    const ch = st.chapters[0];
    rec('R1 停止请求确实落在间隙里（第 2 次 stat 返回前触发）', cancelFiredIn !== '' && statHits === 2, `触发=${cancelFiredIn || '未触发'} stat 命中 ${statHits} 次`);
    rec('R2 间隙里到达的停止仍然生效：批次「已停止」收尾', st.status === 'cancelled' && !st.error, `终态=${st.status} error=${st.error ?? '—'} stage=${st.currentStage}`);
    rec('R3 没有读稿续跑：后续步骤零模型调用、正文未改写', laterCalls() === 0 && n('draft-write') === 0 && sha(DRAFT) === before, `后续 ${laterCalls()} 次；正文 sha 相等=${sha(DRAFT) === before}`);
    rec('R4 等待状态已清空、章节记录＝已跳过', st.webWait === null && ch.status === 'skipped', `webWait=${JSON.stringify(st.webWait)} 章节=${ch.status}`);
    console.log('CHAPTER', JSON.stringify({ status: ch.status, stage: ch.stage }));
  }

  if (SCENARIO === 'empty') {
    const { raw, prof } = setup();
    patchDraftStep(prof, 'draft-write');
    saveConfig(raw);
    const mod: any = await import(RUNNER);
    const mgr = makeMgr(mod, CLEAN);
    const before = sha(DRAFT);
    await mgr.startRun();
    const waiting = await waitUntil(mgr, (st) => Boolean(st.webWait), '等待网页交稿');
    const respAbs = `${SB}/${waiting.webWait.responsePath}`;
    const viaApi = await mgr.deliverWebWriterResponse({ runId: waiting.runId, chapter: '13', stepId: 'draft-write', text: '以下是正文：\n\n' });
    rec('E1 只有引导语/空白的稿件走接口→400 拒绝且不落文件', viaApi.ok === false && viaApi.status === 400 && !fs.existsSync(respAbs), JSON.stringify(viaApi));
    fs.writeFileSync(respAbs, '以下是正文：\n\n   \n', 'utf-8'); // 绕过接口直接写（模拟外部交稿方写了空稿）
    const st = await waitEnd(mgr);
    const ch = st.chapters[0];
    rec('E2 空稿→批次失败、原因写明「网页写手返回空内容」', st.status === 'failed' && String(st.error).includes('网页写手返回空内容'), `终态=${st.status} error=${st.error}`);
    rec('E3 空稿不落正文、不往下跑', sha(DRAFT) === before && laterCalls() === 0, `正文 sha 相等=${sha(DRAFT) === before} 后续 ${laterCalls()} 次`);
    console.log('CHAPTER', JSON.stringify({ status: ch.status, stage: ch.stage, error: ch.error }));
  }

  if (SCENARIO === 'preflight') {
    const mod: any = await import(RUNNER);
    const tryStart = async (label: string, mutate?: (raw: any, prof: any) => void) => {
      const ctx = setup();
      if (mutate) mutate(ctx.raw, ctx.prof);
      saveConfig(ctx.raw);
      const mgr = makeMgr(mod, CLEAN);
      try { await mgr.startRun(); mgr.cancelRun(); return `${label}: 未拦（已启动）`; } catch (e) { return `${label}: 拦下 → ${(e as Error).message.slice(0, 90)}`; }
    };
    const unready = await tryStart('P1 未验证写手', (raw, prof) => {
      raw.llmProfiles.push({ id: 'web-deepseek', name: '网页 DeepSeek', provider: 'web', presetId: 'web-deepseek', modelId: 'deepseek', baseUrl: 'https://chat.deepseek.com/', apiKeyEnvVar: '', temperature: 0, maxTokens: 0 });
      prof.steps['draft-write'] = { ...(prof.steps['draft-write'] ?? {}), profileId: 'web-deepseek' };
    });
    rec('P1 指到未验证写手→启动即拦并点名', unready.includes('拦下') && unready.includes('尚未验证可用'), unready);
    const missingKey = await tryStart('P2 API 密钥缺失', (_raw, prof) => {
      const apiId = prof.steps['card-generate']?.profileId || prof.steps['draft-write']?.profileId || _raw.activeProfileId;
      const p = _raw.llmProfiles.find((x: any) => x.id === apiId);
      delete process.env[p.apiKeyEnvVar];
    });
    rec('P2 API 步骤密钥缺失照旧拦（网页写手的豁免不外溢）', missingKey.includes('拦下') && missingKey.includes('密钥'), missingKey);
    const sameJudge = await tryStart('P3 判官＝网页写手', (_raw, prof) => {
      patchDraftStep(prof, 'draft-write');
      prof.steps['review-blind'] = { ...(prof.steps['review-blind'] ?? {}), profileId: 'web-chatgpt' };
    });
    rec('P3 执笔与盲审都指到同一个网页写手→启动即拦', sameJudge.includes('拦下') && sameJudge.includes('同一个模型'), sameJudge);
  }
}
main()
  .then(() => { console.log(`SUMMARY ${SCENARIO}: ${fails === 0 ? 'ALL PASS' : `${fails} FAIL`}`); process.exit(fails ? 1 : 0); })
  .catch((e) => { console.error('HARNESS ERROR', e); process.exit(2); });
