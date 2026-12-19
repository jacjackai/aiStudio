// 项目层改造取证（aiStudio #11 本机接线·第 3 轮）之二：流水线跟「当前项目」走。
// 真实执行器代码＋给 callModel 打桩；只在沙盘目录（默认 /tmp/project-layer-verify）下读写，不碰真实项目，不发真实模型请求。
// 夹具在运行时由 001 自己的第 12 章正文与章节卡派生，不另存小说文本。
//
// 场景（第一个参数）：
//   same-data  同一份资料放到第二本书（002_试跑书）名下、把本机设置指过去，跑第 13 章全闭环：
//              读写的全是 002 的目录；每段提示词与 001 名下那一跑只差书名与路径；001 一字未动；
//              事后把设置拨回 001，流水线下一次读配置读的就是 001 的
//   fresh      全新铺出来的项目（003_空白菜，没有任何正文、卡、人物）直接点启动：
//              默认从第 1 章写起；在它自己的目录下起跑；空卡被卡检拦停待复核；001、002 一字未动
//
// 环境变量：PL_WORK（工作目录）、PL_REF（001 名下同一配置那一跑的产物目录，供 same-data 逐段对照提示词；
//          默认 /tmp/project-layer-verify/cap-post-r3，由 capture-001.ts capture 产出）、
//          PL_PROJECT_SRC（001 源目录，默认本仓库的 001——必须与拍 PL_REF 那一跑用的是同一份快照，否则 N5 的逐段对照会对不上）
// 用法：cd <仓库> && npx tsx system/development/engineering/evidence/2026-12-18_project-layer/run-second-project.ts same-data
import fs from 'node:fs';
import crypto from 'node:crypto';
import npath from 'node:path';
import { fileURLToPath } from 'node:url';

const SCENARIO = process.argv[2] ?? 'same-data';
const SELF_DIR = npath.dirname(fileURLToPath(import.meta.url));
const REPO = npath.resolve(SELF_DIR, '../../../../..');
const WORK = process.env.PL_WORK ?? '/tmp/project-layer-verify';
const REF = process.env.PL_REF ?? `${WORK}/cap-post-r3`;
const OUT = `${WORK}/out-second-${SCENARIO}`;
const SB = `${WORK}/sb-second`;
const SRC001 = process.env.PL_PROJECT_SRC ?? `${REPO}/projects/001_空心纪元`;
const P1 = `${SB}/projects/001_空心纪元`;
const P2 = `${SB}/projects/002_试跑书`;
const P3 = `${SB}/projects/003_空白菜`;
const SETTING = `${SB}/studio.local.json`;
const sha256 = (buf: Buffer | string): string => crypto.createHash('sha256').update(buf).digest('hex');

let fails = 0;
const rec = (name: string, ok: boolean, detail = ''): void => {
  fails += ok ? 0 : 1;
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? `  |  ${detail}` : ''}`);
};

function walk(dir: string, base: string, acc: string[] = []): string[] {
  for (const ent of fs.readdirSync(dir, { withFileTypes: true })) {
    const abs = `${dir}/${ent.name}`;
    if (ent.isDirectory()) walk(abs, base, acc);
    else if (ent.isFile()) acc.push(npath.relative(base, abs).split(npath.sep).join('/'));
  }
  return acc;
}
// 整个目录的内容指纹：相对路径＋原始字节，一字节不同就变
function treeHash(dir: string): string {
  const h = crypto.createHash('sha256');
  for (const rel of walk(dir, dir).sort()) {
    h.update(rel);
    h.update('\0');
    h.update(fs.readFileSync(`${dir}/${rel}`));
    h.update('\0');
  }
  return h.digest('hex');
}
const readJson = (p: string): any => JSON.parse(fs.readFileSync(p, 'utf-8'));
const setCurrent = (dir: string): void => {
  fs.writeFileSync(SETTING, `{"currentProject":${JSON.stringify(dir)}}\n`, 'utf-8');
};

// 沙盘：001 的一份副本，再原样复制成第二本书；机检脚本与技能文件按仓库相对路径带齐
function prepareRoot(): void {
  fs.rmSync(SB, { recursive: true, force: true });
  fs.mkdirSync(`${SB}/projects`, { recursive: true });
  for (const rel of ['system/review', 'system/contracts']) {
    fs.cpSync(`${REPO}/${rel}`, `${SB}/${rel}`, { recursive: true });
  }
  for (const rel of [
    'system/skills/novel-chapter-planner/SKILL.md',
    'system/skills/novel-chapter-collab/templates/dispatch-sheet.md',
    'system/templates/author_redlines.default.md',
  ]) {
    fs.mkdirSync(npath.dirname(`${SB}/${rel}`), { recursive: true });
    fs.copyFileSync(`${REPO}/${rel}`, `${SB}/${rel}`);
  }
  // 新建项目要铺的默认文件模板
  fs.cpSync(`${REPO}/system/templates/project`, `${SB}/system/templates/project`, { recursive: true });
  fs.cpSync(SRC001, P1, { recursive: true });
  fs.rmSync(`${P1}/.history`, { recursive: true, force: true });
  fs.rmSync(`${P1}/ledger/runs`, { recursive: true, force: true });
  fs.cpSync(P1, P2, { recursive: true });
  // 第二本书的资料要自洽：卡片、账本、文档里凡是提到 001 的目录名与书名的地方一并改过去，
  // 否则账本里记的还是别人的项目路径（涌现登记核对会因此报错，那是数据不自洽，不是代码的事）
  let rewritten = 0;
  for (const rel of walk(P2, P2)) {
    if (!/\.(md|json|jsonl|txt)$/i.test(rel)) continue;
    const abs = `${P2}/${rel}`;
    const text = fs.readFileSync(abs, 'utf-8');
    const next = text.split('001_空心纪元').join('002_试跑书').split('空心纪元').join('试跑书');
    if (next !== text) { fs.writeFileSync(abs, next, 'utf-8'); rewritten += 1; }
  }
  console.log(`第二本书的资料已改到它自己名下：改写 ${rewritten} 个文件`);
  const cfgPath = `${P2}/ledger/pipeline_config.json`;
  const cfg = readJson(cfgPath);
  cfg.project = 'projects/002_试跑书';
  for (const name of ['GEMINI_API_KEY', 'BIGMODEL_API_KEY', 'CUSTOM_LLM_API_KEY', 'BAIDU_API_KEY', 'OPENAI_API_KEY', 'ANTHROPIC_API_KEY']) {
    if (!process.env[name]) process.env[name] = 'pl-dummy';
  }
}

// 夹具：取第 12 章正文换成第 13 章标题、换掉结尾；取第 12 章卡改名改编号（与 capture-001.ts 同一派生法）
const TAIL = '\n\n车灯把前头的盐霜照成一条惨白的路，风从门缝里灌进来，没人再回头看那座镇子。\n';
function buildFixtures(src: string): { CLEAN: string; CARD: string } {
  const draftLines = fs.readFileSync(`${src}/manuscript/第一卷/第12章.md`, 'utf-8').split('\n');
  draftLines[0] = '# 第13章　雪线之外';
  const ls = draftLines.join('\n').replace(/\n+$/, '').split('\n');
  let j = -1;
  ls.forEach((l, k) => { if (l.trim()) j = k; });
  const CLEAN = `${ls.slice(0, j).join('\n').replace(/\n+$/, '')}\n${TAIL}`;
  let CARD = fs.readFileSync(`${src}/outline/章节卡/第12章.md`, 'utf-8');
  CARD = CARD
    .replace('# 第12章　大门关死', '# 第13章　雪线之外')
    .replace('chapter-card-12', 'chapter-card-13')
    .replace('"chapter":"12"', '"chapter":"13"')
    .replace('F011', 'F012')
    .replace('F010', 'F011');
  CARD = CARD.split('\n').filter((l) => !l.includes('不出场')).join('\n');
  return { CLEAN, CARD };
}

function classify(prompt: string): string {
  if (prompt.includes('【宏观与中观校准编辑')) return 'arc-calibrate';
  if (prompt.includes('你现在是小说规划师（novel-chapter-planner），请为')) return 'card-generate';
  if (prompt.includes('执行「卡面自省五问」')) return 'card-self-review';
  if (prompt.includes('指出的问题，外科微调第')) return 'card-revise';
  if (prompt.includes('你现在是小说正文作者（novel-chapter-writer）')) return 'draft-write';
  if (prompt.includes('你现在担任写后冷静反省编辑')) return 'draft-rethink';
  if (prompt.includes('【条件外科微调（revise）】')) return prompt.includes('## 机械校验报错（必须彻底消除）') ? 'draft-verify-retry' : 'draft-revise';
  if (prompt.includes('你现在是小说《') && prompt.includes('的人物档案师')) return 'character-card-create';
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
  'character-card-create': '',
  'review-blind': JSON.stringify({ verdict: 'PASS', summary: '读感测试。', fIssues: [], fixPlan: '', emergences: [] }),
  'fact-summary': '沙箱事实摘要：重卡冲出北闸后驶上盐道，众人带伤北上。',
  'object-ledger': JSON.stringify({ updates: [] }),
  'state-change': JSON.stringify({ statuses: { knowledge: '无变化', beliefs: '无变化', relationships: '无变化', objects_resources: '无变化', commitments_secrets: '无变化', place_time: '无变化', rules_facts: '无变化' }, changes: [] }),
};
const calls: { seq: number; kind: string; prompt: string }[] = [];
function makeMgr(mod: any, draftText: string) {
  const mgr = new mod.ServerPipelineManager(SB) as any;
  mgr.callModel = async (_llm: any, prompt: string): Promise<string> => {
    const kind = classify(prompt);
    calls.push({ seq: calls.length + 1, kind, prompt });
    if (kind === 'draft-write') return draftText;
    return RESP[kind];
  };
  return mgr;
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
// 与 capture-001.ts 同口径的易变值归一化：运行号、时间戳、日期、配置版本戳
const normalize = (text: string): string =>
  text
    .replace(/run-\d{13}/g, 'run-<TS>')
    .replace(/\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z/g, '<ISO>')
    .replace(/(?<![\d-])\d{4}-\d{2}-\d{2}(?![\d-])/g, '<日期>')
    .replace(/配置版本 [0-9a-f]{8}/g, '配置版本 <配置>');

async function sameData(): Promise<void> {
  prepareRoot();
  // 夹具取自已改到 002 名下的那份资料：卡片里的资料指针指向 002 自己
  const { CLEAN, CARD } = buildFixtures(P2);
  RESP['card-generate'] = CARD; RESP['card-revise'] = CARD;
  RESP['draft-revise'] = CLEAN; RESP['draft-verify-retry'] = CLEAN;
  // 002 的运行配置：第 13 章全闭环、幕间校准照常跑（与 001 名下那一跑同一配置）；001 的配置拨成别的起止章，便于分辨读的是谁的
  const tune = (projectDir: string, start: number, end: number): void => {
    const cfPath = `${projectDir}/ledger/studio_runner_config.json`;
    const raw = readJson(cfPath);
    raw.startChapter = start; raw.endChapter = end; raw.mode = 'full'; raw.workMode = 'standalone'; raw.recardChapter = 0;
    const prof = raw.writingProfiles.find((p: any) => p.id === raw.activeWritingProfileId);
    prof.qa = { ...prof.qa, backupBeforeOverwrite: false, arcCheckpointPolicy: 'auto-calibrate' };
    fs.writeFileSync(cfPath, `${JSON.stringify(raw, null, 2)}\n`, 'utf-8');
  };
  tune(P2, 13, 13);
  tune(P1, 7, 8);
  const psPath = `${P2}/ledger/planning_state.json`;
  const ps = readJson(psPath);
  ps.last_arc_checkpoint_chapter = 8;
  fs.writeFileSync(psPath, `${JSON.stringify(ps, null, 2)}\n`, 'utf-8');
  setCurrent('002_试跑书');
  const before001 = treeHash(P1);
  const before002 = treeHash(P2);

  const mod: any = await import(`${REPO}/src/lib/serverPipelineRunner.ts`);
  const mgr = makeMgr(mod, CLEAN);
  console.log(`scenario=same-data 沙盘=${SB} 对照=${REF}`);
  await mgr.startRun();
  const st = await waitEnd(mgr);
  const ch = st.chapters[0];
  const evidencePath = walk(`${P2}/ledger/runs`, P2, []).find((p) => p.endsWith('/evidence.json'));
  const evidence = evidencePath ? readJson(`${P2}/${evidencePath}`) : null;

  rec('N1 第 13 章在 002 名下全闭环跑完', st.status === 'completed' && ch.status === 'done' && evidence?.verdict === 'PASS',
    `终态=${st.status} 章节=${ch.status} 证据=${evidence?.verdict ?? '无'}` +
    (ch.status === 'done' ? '' : `\n    阶段：${ch.stage}\n    诊断：${(ch.diagnosticNotes ?? []).join('｜').slice(0, 900)}`));
  const wrote = ['manuscript/第一卷/第13章.md', 'outline/章节卡/第13章.md', 'outline/keywords/第13章.txt', 'ledger/state_changes/chapter-13.md'];
  const reviewOk = fs.existsSync(`${P2}/ledger/review_records`) && fs.readdirSync(`${P2}/ledger/review_records`).length > 0;
  rec('N2 新产物都落在 002 的目录下', wrote.every((rel) => fs.existsSync(`${P2}/${rel}`)) && reviewOk && Boolean(evidencePath),
    `${wrote.filter((rel) => fs.existsSync(`${P2}/${rel}`)).length}/4 份产物＋审稿记录＋证据包`);
  const untouched001 = treeHash(P1) === before001;
  const untouched001Side = ['manuscript/第一卷/第13章.md', 'outline/章节卡/第13章.md'].every((rel) => !fs.existsSync(`${P1}/${rel}`));
  rec('N3 001 一字未动（跑前跑后整目录指纹相同，也没有多出第 13 章的文件）', untouched001 && untouched001Side,
    untouched001 ? '指纹相同' : '指纹变了');
  rec('N4 002 确实被写了（整目录指纹变了）', treeHash(P2) !== before002);

  // 每段提示词与 001 名下那一跑对照：只许差书名与项目路径
  const refCalls: Array<{ seq: number; kind: string }> = JSON.parse(fs.readFileSync(`${REF}/calls.json`, 'utf-8'));
  const extra: string[] = [];
  const retitled: string[] = [];
  if (JSON.stringify(refCalls.map((c) => c.kind)) !== JSON.stringify(calls.map((c) => c.kind))) extra.push('调用序列与 001 名下那一跑不同');
  else {
    for (const c of calls) {
      const ref = fs.readFileSync(`${REF}/prompts/${String(c.seq).padStart(2, '0')}-${c.kind}.txt`, 'utf-8');
      const expected = normalize(ref).split('001_空心纪元').join('002_试跑书').split('空心纪元').join('试跑书');
      const actual = normalize(c.prompt);
      if (actual !== expected) extra.push(c.kind);
      else if (normalize(ref) !== actual) retitled.push(c.kind);
      if (actual.includes('001_空心纪元')) extra.push(`${c.kind}（提到了 001 的目录）`);
    }
  }
  rec('N5 每段提示词与 001 名下那一跑只差书名与路径（《空心纪元》→《试跑书》、001_空心纪元→002_试跑书）', extra.length === 0,
    extra.length ? `对不上：${extra.join('、')}` : `${calls.length} 段里 ${retitled.length} 段换了书名或路径（${retitled.join('、')}），其余逐字相同`);
  // 提到书名的六段里，五段是代码按项目拼的（幕间、出卡、事实摘要、盲审、状态变化），执笔那段是连世界观全文一起带进去的
  const titleSteps = calls.filter((c) => c.prompt.includes('《试跑书》')).map((c) => c.kind);
  rec('N6 提到书名的提示词说的都是《试跑书》，没有一处还叫《空心纪元》',
    ['arc-calibrate', 'card-generate', 'fact-summary', 'review-blind', 'state-change'].every((k) => titleSteps.includes(k)) &&
    calls.every((c) => !c.prompt.includes('《空心纪元》')), `提到书名：${titleSteps.join('、')}`);

  // 登记里的路径不带项目前缀、也不带别的项目的目录
  const review = readJson(`${P2}/ledger/review_records/${fs.readdirSync(`${P2}/ledger/review_records`)[0]}`);
  const state = readJson(`${P2}/ledger/planning_state.json`);
  const cardArt = (state.artifacts ?? []).find((a: any) => a.artifact_id === 'chapter-card-13');
  rec('N7 审稿记录与卡登记里的路径是 002 自己的（项目内相对路径）',
    review.prose_path === 'manuscript/第一卷/第13章.md' && review.card_path === 'outline/章节卡/第13章.md' &&
    cardArt?.chapter === '13' && String(cardArt?.dependency_audit?.source_ref).startsWith('outline/第一卷规划.md'),
    `${review.prose_path}｜${review.card_path}｜${cardArt?.dependency_audit?.source_ref}`);

  // 事后把本机设置拨回 001：空闲状态下一次读配置读的就是 001 的
  setCurrent('001_空心纪元');
  const cfg001 = await mgr.loadConfig();
  setCurrent('002_试跑书');
  const cfg002 = await mgr.loadConfig();
  rec('N8 设置拨到哪本书，流水线就读谁的配置', cfg001.startChapter === 7 && cfg001.endChapter === 8 && cfg002.startChapter === 13 && cfg002.endChapter === 13,
    `001→起止 ${cfg001.startChapter}–${cfg001.endChapter}；002→起止 ${cfg002.startChapter}–${cfg002.endChapter}`);
  rec('N9 读配置不改任何文件', treeHash(P1) === before001);

  fs.mkdirSync(OUT, { recursive: true });
  for (const c of calls) fs.writeFileSync(`${OUT}/${String(c.seq).padStart(2, '0')}-${c.kind}.txt`, c.prompt, 'utf-8');
  console.log(`SUMMARY same-data: ${fails === 0 ? 'ALL PASS' : `${fails} FAIL`}`);
}

async function fresh(): Promise<void> {
  prepareRoot();
  const scaffold: any = await import(`${REPO}/src/lib/projectScaffold.ts`);
  // 全新铺出来的项目：与工作台「＋ 新建项目」走同一个函数
  await scaffold.createProject(
    SB,
    { code: '003', title: '空白菜', genre: '武侠悬疑', era: '大明年间', repo: 'jacjackai/aiStudio' },
    { authorRedlinesDefaultRel: 'system/templates/author_redlines.default.md' },
  );
  setCurrent('003_空白菜');
  const before001 = treeHash(P1);
  const before002 = treeHash(P2);
  const before003 = treeHash(P3);

  const mod: any = await import(`${REPO}/src/lib/serverPipelineRunner.ts`);
  const mgr = makeMgr(mod, '');
  console.log(`scenario=fresh 沙盘=${SB}`);
  const cfg = await mgr.loadConfig();
  rec('F1 全新项目没有运行配置时默认从第 1 章写起', cfg.startChapter === 1 && cfg.endChapter === 4, `起止 ${cfg.startChapter}–${cfg.endChapter}`);
  const progress = await mgr.getProgress();
  rec('F2 进度：一章没写，该写的是第 1 章', progress.lastDoneChapter === 0 && progress.suggestedStartChapter === 1 && progress.doneChapters.length === 0,
    `已写 ${progress.lastDoneChapter} 章，下一章 ${progress.suggestedStartChapter}`);
  const cfgPath = `${P3}/ledger/studio_runner_config.json`;

  // 默认配置只有一份模型：写手与盲审是同一个，启动会被预检拦下——被拦下的启动不落任何文件
  let rejected = '';
  try { await mgr.startRun(); } catch (e) { rejected = String((e as Error).message); }
  rec('F3 默认配置点启动被预检拦下并说明原因（判官≠写手是硬规矩），拦下后项目里一个文件都没多',
    /判官会跟着写手走眼/.test(rejected) && treeHash(P3) === before003 && !fs.existsSync(cfgPath), rejected.slice(0, 60));

  // 作者在工作台「系统配置」里做的事：给这本书配两份不同的模型，起止章设成第 1 章
  const raw001 = readJson(`${P1}/ledger/studio_runner_config.json`);
  raw001.startChapter = 1; raw001.endChapter = 1; raw001.mode = 'full'; raw001.workMode = 'standalone'; raw001.recardChapter = 0;
  const prof = raw001.writingProfiles.find((p: any) => p.id === raw001.activeWritingProfileId);
  prof.qa = { ...prof.qa, backupBeforeOverwrite: false, arcCheckpointPolicy: 'auto-calibrate' };
  await mgr.saveConfig(raw001);
  const cfgExistedBefore = fs.existsSync(cfgPath);
  calls.length = 0;

  await mgr.startRun();
  const st = await waitEnd(mgr);
  const ch = st.chapters[0];
  rec('F4 配好模型后起跑：这一批在 003 自己的目录下跑到卡检，被拦停待复核（模型给的是空卡）', st.status === 'paused' && /卡检/.test(st.pauseReason ?? '') && ch?.cardCheckRc > 0,
    `终态=${st.status}｜${(st.pauseReason ?? st.error ?? '').slice(0, 80)}`);
  // 在卡检处拦停的批次不出证据包（证据包是整章走完才落）；留下的运行配置、卡与回避词文件、规划状态都在 003 自己的目录下
  const left = ['ledger/studio_runner_config.json', 'outline/章节卡/第01章.md', 'outline/keywords/第01章.txt', 'ledger/planning_state.json'];
  rec('F5 这一批落下的文件都在 003 自己的目录下', left.every((rel) => fs.existsSync(`${P3}/${rel}`)) && treeHash(P3) !== before003,
    left.filter((rel) => fs.existsSync(`${P3}/${rel}`)).map((rel) => rel).join('、'));
  rec('F6 001、002 一字未动', treeHash(P1) === before001 && treeHash(P2) === before002);
  const cardPrompt = calls.find((c) => c.kind === 'card-generate')?.prompt ?? '';
  rec('F7 出卡提示词说的是这本书：书名、人物档案目录都是 003 的', /请为《空白菜》第 0?1 章/.test(cardPrompt) && cardPrompt.includes('人物卡目录＝projects/003_空白菜/characters/'),
    cardPrompt.slice(0, 60));
  rec('F8 提示词里没有提到别的项目', calls.every((c) => !/001_空心纪元|002_试跑书|空心纪元/.test(c.prompt)), `${calls.length} 段提示词`);
  rec('F9 本机设置没被流水线改写（仍指向 003）', readJson(SETTING).currentProject === '003_空白菜');
  fs.mkdirSync(OUT, { recursive: true });
  for (const c of calls) fs.writeFileSync(`${OUT}/${String(c.seq).padStart(2, '0')}-${c.kind}.txt`, c.prompt, 'utf-8');
  console.log(`SUMMARY fresh: ${fails === 0 ? 'ALL PASS' : `${fails} FAIL`}`);
}

(async () => {
  if (SCENARIO === 'same-data') await sameData();
  else if (SCENARIO === 'fresh') await fresh();
  else throw new Error(`未知场景：${SCENARIO}`);
})()
  .then(() => { process.exit(fails ? 1 : 0); })
  .catch((e) => { console.error('HARNESS ERROR', e); process.exit(2); });
