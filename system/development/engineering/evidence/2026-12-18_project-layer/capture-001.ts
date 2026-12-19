// 项目层改造取证（aiStudio #11 本机接线·第 3 轮）：给 001 拍「代码改动前」的基线，改动后同法再拍一份，逐字比对。
// 真实执行器代码＋给 callModel 打桩；只在沙盘目录（默认 /tmp/project-layer-verify）下读写，不碰真实项目，不发真实模型请求。
// 夹具在运行时由 001 自己的第 12 章正文与章节卡派生（换标题、换结尾、改编号），不另存小说文本。
//
// 场景（第一个参数）：
//   capture  在 001 副本上跑完第 13 章全闭环（幕间校准→出卡→…→台账），记下调用序列、每一步提示词原文、
//            跑完后副本里每个文件的内容哈希；另用固定输入直接调四段只在失败路径才会出现的拼装函数与初始化卡
//   compare  比对两份 capture 产物（改动前 vs 改动后）：capture <A 目录> <B 目录>
//            差异只许是下面 DECLARED 里逐条写明的「说好的变化」：声明了却没发生＝不过，多出一处不同＝不过
//
// 环境变量：PL_CODE_ROOT（执行器代码所在目录，默认本仓库——拍「改动前」基线时指向代码快照目录）、
//          PL_PROJECT_SRC（001 源目录，默认本仓库的 001）、PL_SYSTEM_SRC（机检脚本与技能文件所在仓库，默认本仓库）、
//          PL_WORK（工作目录）、PL_OUT（产物目录）
// 用法：cd <仓库> && npx tsx system/development/engineering/evidence/2026-12-18_project-layer/capture-001.ts capture
import fs from 'node:fs';
import crypto from 'node:crypto';
import npath from 'node:path';
import { fileURLToPath } from 'node:url';

const SCENARIO = process.argv[2] ?? 'capture';
const SELF_DIR = npath.dirname(fileURLToPath(import.meta.url));
const REPO = npath.resolve(SELF_DIR, '../../../../..');
const CODE = process.env.PL_CODE_ROOT ?? REPO;
const PROJECT_SRC = process.env.PL_PROJECT_SRC ?? `${REPO}/projects/001_空心纪元`;
const PROJECT_DIR = npath.basename(PROJECT_SRC);
const SYSTEM_SRC = process.env.PL_SYSTEM_SRC ?? REPO;
const WORK = process.env.PL_WORK ?? '/tmp/project-layer-verify';
const OUT = process.env.PL_OUT ?? `${WORK}/out-${SCENARIO}`;
const RUNNER = `${CODE}/src/lib/serverPipelineRunner.ts`;
const SB = `${WORK}/sandbox`;
const PROJ = `${SB}/projects/${PROJECT_DIR}`;
const CF = `${PROJ}/ledger/studio_runner_config.json`;
const DRAFT = `${PROJ}/manuscript/第一卷/第13章.md`;
const sha256 = (buf: Buffer | string): string => crypto.createHash('sha256').update(buf).digest('hex');

let fails = 0;
const rec = (name: string, ok: boolean, detail: string): void => {
  fails += ok ? 0 : 1;
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}  |  ${detail}`);
};

// 归一化只抹掉两次运行之间必然不同的东西：运行号、时间戳、耗时、裸日期（跨天就变）、
// 卡面「配置版本」的哈希戳（它是配置文件的哈希，配置文件本身另在文件清单里逐字节比）。其余字节原样参与比对。
const VOLATILE_JSON_KEYS = new Set<string>();
const normalize = (text: string): string =>
  text
    .replace(/run-\d{13}/g, 'run-<TS>')
    .replace(/\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z/g, '<ISO>')
    .replace(/(?<![\d-])\d{4}-\d{2}-\d{2}(?![\d-])/g, '<日期>')
    .replace(/配置版本 [0-9a-f]{8}/g, '配置版本 <配置>')
    .replace(/"([A-Za-z_]*(?:elapsed|duration|latency|millis|_ms|Ms)[A-Za-z_]*)"\s*:\s*[\d.]+/g, (_m, key: string) => {
      VOLATILE_JSON_KEYS.add(key);
      return `"${key}":<NUM>`;
    });

// 「说好的变化」：001 的提示词里，本书专名换成「读项目」之后原文这几处必然不同。比对时按原文替换逐条核对。
const DECLARED_TEXT: Array<{ step: string; from: string; to: string; why: string }> = [
  { step: 'arc-calibrate', from: '你现在担任长篇科幻悬疑小说《空心纪元》的', to: '你现在担任小说《空心纪元》（女频 · 科幻末世 · 悬疑推理 · 群像无 CP）的', why: '类型口径改读项目配置' },
  { step: 'arc-calibrate', from: '（如技术插屏读数）', to: '', why: '幕间五问去掉本书道具示例' },
  { step: 'arc-questions', from: '（如技术插屏读数）', to: '', why: '幕间五问去掉本书道具示例' },
  { step: 'card-generate', from: '（场1 孙可可／场2 宋也）', to: '（场1 人物甲／场2 人物乙）', why: '视角示例不点本书人物' },
  { step: 'card-generate', from: '（例如「孙可可——主角视角，…」；', to: '（例如「人物名——主角视角，…」；', why: '视角示例不点本书人物' },
  { step: 'card-generate', from: '（如「黄铜扳手随老人下葬」）；', to: '（如用一句话交代「某件关键物件本章落到谁手里、是留是弃」）；', why: '物件去向示例不点本书物件' },
  { step: 'draft-rethink', from: '同一人＋同套读屏仪破局', to: '同一人＋同一套手段破局', why: '写后反省去掉本书道具' },
  { step: 'stage-steps', from: '"title": "第一卷规划定位当前拍与下一拍"', to: '"title": "卷规划定位当前拍与下一拍"', why: '步骤表第 9 行不写死卷名' },
  { step: 'stage-steps', from: '"detail": "读取第一卷规划并定位拍点"', to: '"detail": "读取卷规划并定位拍点"', why: '步骤表第 9 行不写死卷名' },
  { step: 'stage-steps', from: '"detail": "落盘 manuscript/第一卷/第NN章.md"', to: '"detail": "落盘正文目录/第NN章.md"', why: '步骤表第 26 行不写死卷目录' },
];
// 初始化卡整张改了内容（人物、红线、世界观锚点都从项目取），没法按句替换核对——改成核对「必须有的」与「不许有的」
const INIT_CARD_MUST_HAVE = [
  '- 孙可可——本章核心在场视角人物（请按实际拍点增补或调整在场人物）。',
  '- 何欢——（请补一句身份；按实际拍点增删或增补其余在场人物）。',
  '- 人物档案集＝projects/001_空心纪元/characters/；',
  '- 世界观读单＝projects/001_空心纪元/worldbuilding/世界观.md',
  '**世界观锚点**\n- 2526 年：世界还在运行，但已经空了',
  '2. 保持类型基调由细节与逻辑推进，不作空洞设定说教。',
  '3. 本章专属：不提前泄露后续幕级真相与核心谜底。',
  '- 勿引旧版＝严禁沿用已废弃的旧设定、旧版线索与退役废名',
];
const INIT_CARD_MUST_NOT = /梅姨——红砖院|」：四百年预制公寓|未知索引|旧场子|2526 年「空而不毁」/;
// 跑完后文件清单里允许不同的文件及原因（001 迁移改了配置文件；第 3 轮代码本身不该让任何文件不同）
const DECLARED_FILES: Array<{ path: string; why: string }> = [
  { path: 'ledger/pipeline_config.json', why: '001 迁移：配置补「类型、年代」两个键' },
];

// 夹具：取第 12 章正文换成第 13 章标题、换掉结尾；取第 12 章卡改名改编号（与网页写手通道取证包同一派生法）。
const TAIL = '\n\n车灯把前头的盐霜照成一条惨白的路，风从门缝里灌进来，没人再回头看那座镇子。\n';
function buildFixtures(): { CLEAN: string; CARD: string } {
  const draftLines = fs.readFileSync(`${PROJECT_SRC}/manuscript/第一卷/第12章.md`, 'utf-8').split('\n');
  draftLines[0] = '# 第13章　雪线之外';
  const ls = draftLines.join('\n').replace(/\n+$/, '').split('\n');
  let j = -1;
  ls.forEach((l, k) => { if (l.trim()) j = k; });
  const CLEAN = `${ls.slice(0, j).join('\n').replace(/\n+$/, '')}\n${TAIL}`;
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

function setup(): { raw: any } {
  fs.rmSync(SB, { recursive: true, force: true });
  fs.mkdirSync(`${SB}/projects`, { recursive: true });
  fs.cpSync(PROJECT_SRC, PROJ, { recursive: true });
  fs.rmSync(`${PROJ}/.history`, { recursive: true, force: true });
  fs.rmSync(`${PROJ}/ledger/runs`, { recursive: true, force: true });
  // 执行器与机检脚本在沙盘根下按仓库相对路径读这些文件
  for (const rel of ['system/review', 'system/contracts']) {
    fs.cpSync(`${SYSTEM_SRC}/${rel}`, `${SB}/${rel}`, { recursive: true });
  }
  for (const rel of [
    'system/skills/novel-chapter-planner/SKILL.md',
    'system/skills/novel-chapter-collab/templates/dispatch-sheet.md',
    'system/templates/author_redlines.default.md',
  ]) {
    if (!fs.existsSync(`${SYSTEM_SRC}/${rel}`)) throw new Error(`沙盘要带的文件在本仓库不存在：${rel}`);
    fs.mkdirSync(npath.dirname(`${SB}/${rel}`), { recursive: true });
    fs.copyFileSync(`${SYSTEM_SRC}/${rel}`, `${SB}/${rel}`);
  }
  const raw = JSON.parse(fs.readFileSync(CF, 'utf-8'));
  raw.startChapter = 13; raw.endChapter = 13; raw.mode = 'full'; raw.workMode = 'standalone'; raw.recardChapter = 0;
  const prof = raw.writingProfiles.find((p: any) => p.id === raw.activeWritingProfileId);
  // 幕间校准照常跑（不设 ignore）：幕间提示词也在比对范围内；基线设成第 8 章，第 13 章前恰好到期
  prof.qa = { ...prof.qa, backupBeforeOverwrite: false, arcCheckpointPolicy: 'auto-calibrate' };
  fs.writeFileSync(CF, `${JSON.stringify(raw, null, 2)}\n`, 'utf-8');
  const psPath = `${PROJ}/ledger/planning_state.json`;
  const ps = JSON.parse(fs.readFileSync(psPath, 'utf-8'));
  ps.last_arc_checkpoint_chapter = 8;
  fs.writeFileSync(psPath, `${JSON.stringify(ps, null, 2)}\n`, 'utf-8');
  for (const p of raw.llmProfiles) if (!process.env[p.apiKeyEnvVar]) process.env[p.apiKeyEnvVar] = 'pl-dummy';
  return { raw };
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
  'fact-summary': '沙箱事实摘要：重卡冲出白水镇北闸后驶上盐道，众人带伤北上。',
  'object-ledger': JSON.stringify({ updates: [] }),
  'state-change': JSON.stringify({ statuses: { knowledge: '无变化', beliefs: '无变化', relationships: '无变化', objects_resources: '无变化', commitments_secrets: '无变化', place_time: '无变化', rules_facts: '无变化' }, changes: [] }),
};
const calls: { seq: number; kind: string; promptSha256: string; promptChars: number }[] = [];
function makeMgr(mod: any, draftText: string, outPrompts: string) {
  const mgr = new mod.ServerPipelineManager(SB) as any;
  mgr.callModel = async (_llm: any, prompt: string): Promise<string> => {
    const kind = classify(prompt);
    const seq = calls.length + 1;
    calls.push({ seq, kind, promptSha256: sha256(prompt), promptChars: prompt.length });
    fs.writeFileSync(`${outPrompts}/${String(seq).padStart(2, '0')}-${kind}.txt`, prompt, 'utf-8');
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

function walk(dir: string, base: string, acc: string[] = []): string[] {
  for (const ent of fs.readdirSync(dir, { withFileTypes: true })) {
    const abs = `${dir}/${ent.name}`;
    if (ent.isDirectory()) walk(abs, base, acc);
    else if (ent.isFile()) acc.push(npath.relative(base, abs));
  }
  return acc;
}

async function capture(): Promise<void> {
  const { CLEAN, CARD } = buildFixtures();
  RESP['card-generate'] = CARD; RESP['card-revise'] = CARD;
  RESP['draft-revise'] = CLEAN; RESP['draft-verify-retry'] = CLEAN;
  const { raw } = setup();
  const outPrompts = `${OUT}/prompts`;
  fs.mkdirSync(outPrompts, { recursive: true });
  console.log(`scenario=capture code=${CODE} project=${PROJECT_SRC} system=${SYSTEM_SRC} work=${WORK}`);

  const mod: any = await import(RUNNER);
  const logic: any = await import(`${CODE}/src/lib/pipelineLogic.ts`);
  const rules: any = await import(`${CODE}/src/lib/studioRules.ts`);
  const mgr = makeMgr(mod, CLEAN, outPrompts);
  await mgr.startRun();
  const st = await waitEnd(mgr);
  const ch = st.chapters[0];
  const evidencePath = fs.existsSync(`${PROJ}/ledger/runs`)
    ? walk(`${PROJ}/ledger/runs`, PROJ, []).find((p) => p.endsWith('/evidence.json'))
    : undefined;
  const evidence = evidencePath ? JSON.parse(fs.readFileSync(`${PROJ}/${evidencePath}`, 'utf-8')) : null;

  fs.writeFileSync(`${OUT}/calls.json`, `${JSON.stringify(calls, null, 2)}\n`, 'utf-8');
  fs.writeFileSync(`${OUT}/run-state.json`, `${JSON.stringify(st, null, 2)}\n`, 'utf-8');
  // 跑完后副本里每个文件的内容哈希（归一化后）——「同样的运行结果」的逐文件凭据
  const manifest = walk(PROJ, PROJ, []).sort().map((rel) => {
    const text = fs.readFileSync(`${PROJ}/${rel}`, 'utf-8');
    return { path: rel.split(npath.sep).join('/').replace(/run-\d{13}/g, 'run-<TS>'), sha256: sha256(normalize(text)), bytes: Buffer.byteLength(text) };
  });
  fs.writeFileSync(`${OUT}/manifest.json`, `${JSON.stringify(manifest, null, 2)}\n`, 'utf-8');

  // 只在失败路径才会经执行器出现的四段提示词＋初始化卡、幕间五问、步骤表：固定输入直接调。
  // 新代码要的「书目信息／项目上下文」这里按 001 备齐传入；旧代码不认这些参数、照旧输出——所以同一份脚本两头的代码都能拍。
  const card = fs.readFileSync(`${PROJECT_SRC}/outline/章节卡/第12章.md`, 'utf-8');
  const draft = fs.readFileSync(`${PROJECT_SRC}/manuscript/第一卷/第12章.md`, 'utf-8');
  const plan = fs.readFileSync(`${PROJECT_SRC}/outline/第一卷规划.md`, 'utf-8');
  const cfg = JSON.parse(fs.readFileSync(`${PROJECT_SRC}/ledger/pipeline_config.json`, 'utf-8'));
  const book001 = {
    title: '空心纪元', volumeName: '第一卷',
    genre: String(cfg.genre ?? ''), era: String(cfg.era ?? ''), volumePlanRel: 'outline/第一卷规划.md',
  };
  const worldText = fs.readFileSync(`${PROJECT_SRC}/worldbuilding/世界观.md`, 'utf-8');
  const project001 = {
    book: book001,
    charactersDirRel: `projects/${PROJECT_DIR}/characters`,
    worldRel: `projects/${PROJECT_DIR}/worldbuilding/世界观.md`,
    povNames: String(cfg.pov_names ?? '').split(',').map((s: string) => s.trim()).filter(Boolean),
    // 世界观锚点由服务端同一个函数摘（旧代码没有这个函数时留空，旧代码也不读它）
    worldAnchorLine: typeof rules.extractWorldAnchorLine === 'function' ? rules.extractWorldAnchorLine(worldText, book001.era) : '',
  };
  const roster = fs.readdirSync(`${PROJECT_SRC}/characters`).filter((f) => f.endsWith('.md') && f !== 'README.md').sort();
  const exemplar = fs.readFileSync(`${PROJECT_SRC}/characters/${roster[0]}`, 'utf-8');
  const directDir = `${OUT}/prompts-direct`;
  fs.mkdirSync(directDir, { recursive: true });
  const write = (name: string, text: string) => fs.writeFileSync(`${directDir}/${name}.txt`, text, 'utf-8');
  write('card-revise', logic.buildCardRevisePrompt({
    chapterNum: '13', cardMarkdown: card, issues: ['幕内推进偏慢'], plan: '收紧节拍',
    forbidNames: [], prevChapterEnding: draft.slice(-300), activeObjectsSummary: '', nextBeatHint: '下一拍：雪线',
  }));
  write('draft-revise', logic.buildDraftRevisePrompt({
    chapterNum: '13', draftText: draft, rethinkIssues: ['口癖扎堆'], rethinkPlan: '外科微调',
    verifyErrorOutput: '字数不足', forbidNames: [], absentKeywords: ['梅姨'], targetWordRange: '2800-3800',
    cardMarkdown: card, prevChapterEnding: draft.slice(-300), activeObjectsSummary: '',
  }));
  write('draft-revise-verify', logic.buildDraftRevisePrompt({
    chapterNum: '13', draftText: draft, rethinkIssues: ['机检不过'], rethinkPlan: '', verifyErrorOutput: '【FAIL】废名命中',
    forbidNames: ['伊莲'], absentKeywords: [], targetWordRange: '2800-3800', charMin: 2000, charMax: 5200,
    cardMarkdown: card, prevChapterEnding: draft.slice(-300), activeObjectsSummary: '',
  }));
  write('character-card-create', logic.buildCharacterCardPrompt({
    book: book001,
    name: '纳迪娅', chapterNum: '13', cardLines: card.split('\n').filter((l) => l.includes('罗医生')),
    planLines: plan.split('\n').filter((l) => l.includes('罗医生')).slice(0, 3), proseExcerpts: [draft.slice(0, 400)],
    exemplarCard: exemplar, forbidNames: [],
  }));
  const beats = rules.parseVolumeOneBeats(plan);
  write('chapter-card-from-beats', rules.buildChapterCardFromBeats({
    project: project001,
    chapterNum: '13', workingTitle: '雪线之外', selectedBeats: beats.filter((b: any) => b.beat === 13 || b.beat === 14),
    prevChapterSummary: '大门关死',
  }));
  write('chapter-card-no-beats', rules.buildChapterCardFromBeats({
    project: project001, chapterNum: '13', workingTitle: '', selectedBeats: [], prevChapterSummary: undefined,
  }));
  write('arc-questions', rules.ARC_CHECKPOINT_QUESTIONS.join('\n'));
  write('stage-steps', JSON.stringify(logic.PIPELINE_STAGE_STEPS, null, 2));

  rec('C1 第 13 章全闭环跑完', st.status === 'completed' && ch.status === 'done', `终态=${st.status} 章节=${ch.status} 证据=${evidence?.verdict ?? '无'}`);
  rec('C2 十类模型步骤各按预期次数调用',
    calls.filter((c) => c.kind === 'arc-calibrate').length === 1 &&
    ['card-generate', 'card-self-review', 'draft-write', 'draft-rethink', 'review-blind', 'fact-summary', 'object-ledger', 'state-change'].every((k) => calls.some((c) => c.kind === k)),
    calls.map((c) => c.kind).join(' → '));
  rec('C3 证据包落盘', evidence !== null, evidencePath ?? '未找到 evidence.json');
  rec('C4 提示词与文件清单已存', calls.every((c) => fs.existsSync(`${outPrompts}/${String(c.seq).padStart(2, '0')}-${c.kind}.txt`)) && manifest.length > 0, `${calls.length} 段提示词，副本内 ${manifest.length} 个文件`);
  console.log('VOLATILE_KEYS', JSON.stringify([...VOLATILE_JSON_KEYS].sort()));
  console.log(`SUMMARY capture: ${fails === 0 ? 'ALL PASS' : `${fails} FAIL`}`);
}

// 把 A 的原文按「说好的变化」替换一遍；返回替换后的文本与逐条命中情况
function applyDeclared(text: string, step: string): { text: string; hits: Array<{ why: string; hit: boolean }> } {
  const hits: Array<{ why: string; hit: boolean }> = [];
  for (const d of DECLARED_TEXT.filter((x) => x.step === step)) {
    const hit = text.includes(d.from);
    hits.push({ why: d.why, hit });
    if (hit) text = text.split(d.from).join(d.to);
  }
  return { text, hits };
}
const firstDiff = (a: string, b: string): string => {
  let i = 0;
  while (i < a.length && i < b.length && a[i] === b[i]) i += 1;
  return `第 ${i} 字起不同：A「${a.slice(Math.max(0, i - 20), i + 60)}」 B「${b.slice(Math.max(0, i - 20), i + 60)}」`;
};

function compare(): void {
  const [dirA, dirB] = [process.argv[3], process.argv[4]];
  if (!dirA || !dirB) throw new Error('用法：compare <改动前产物目录> <改动后产物目录>');
  const read = (p: string): string | null => (fs.existsSync(p) ? fs.readFileSync(p, 'utf-8') : null);
  const json = <T,>(p: string): T | null => { const t = read(p); return t ? (JSON.parse(t) as T) : null; };
  console.log(`compare\n  A=${dirA}\n  B=${dirB}`);
  const declaredHit = new Map<string, number>(); // why → 命中次数
  const noteHits = (hits: Array<{ why: string; hit: boolean }>): void => {
    for (const h of hits) if (h.hit) declaredHit.set(h.why, (declaredHit.get(h.why) ?? 0) + 1);
  };

  const callsA = json<any[]>(`${dirA}/calls.json`) ?? [];
  const callsB = json<any[]>(`${dirB}/calls.json`) ?? [];
  rec('K1 调用序列相同', JSON.stringify(callsA.map((c) => c.kind)) === JSON.stringify(callsB.map((c) => c.kind)),
    `${callsA.length} 步：${callsA.map((c) => c.kind).join(' → ')}`);
  const kindsSame = JSON.stringify(callsA.map((c) => c.kind)) === JSON.stringify(callsB.map((c) => c.kind));
  const promptDiffs: string[] = [];
  const declaredSteps: string[] = [];
  if (kindsSame) {
    for (let i = 0; i < callsA.length; i += 1) {
      const kind = callsA[i].kind;
      const a = read(`${dirA}/prompts/${String(i + 1).padStart(2, '0')}-${kind}.txt`);
      const b = read(`${dirB}/prompts/${String(i + 1).padStart(2, '0')}-${callsB[i].kind}.txt`);
      if (a === null || b === null) { promptDiffs.push(`${kind}（缺产物）`); continue; }
      if (normalize(a) === normalize(b)) continue;
      const applied = applyDeclared(normalize(a), kind);
      noteHits(applied.hits);
      if (applied.text === normalize(b)) declaredSteps.push(kind);
      else promptDiffs.push(`${kind}：${firstDiff(applied.text, normalize(b))}`);
    }
  }
  rec('K2 每一步提示词：相同，或只差「说好的变化」', kindsSame && promptDiffs.length === 0,
    (promptDiffs.length ? `多出的不同：${promptDiffs.join('；')}\n    ` : '') +
    (declaredSteps.length ? `只差说好的变化的步骤：${declaredSteps.join('、')}` : `${callsA.length} 段全同`));

  const sameDirect: string[] = [];
  const declaredDirect: string[] = [];
  const badDirect: string[] = [];
  const directA = fs.existsSync(`${dirA}/prompts-direct`) ? fs.readdirSync(`${dirA}/prompts-direct`).sort() : [];
  for (const f of directA) {
    const name = f.replace(/\.txt$/, '');
    const a = read(`${dirA}/prompts-direct/${f}`);
    const b = read(`${dirB}/prompts-direct/${f}`);
    if (a === null || b === null) { badDirect.push(`${name}（缺产物）`); continue; }
    if (normalize(a) === normalize(b)) { sameDirect.push(name); continue; }
    const applied = applyDeclared(normalize(a), name);
    noteHits(applied.hits);
    if (applied.text === normalize(b)) { declaredDirect.push(name); continue; }
    // 初始化卡：整张改了内容，核对「必须有的」与「不许有的」
    if (name.startsWith('chapter-card-') && INIT_CARD_MUST_HAVE.every((s) => b.includes(s)) && !INIT_CARD_MUST_NOT.test(b)) {
      declaredHit.set('初始化卡：人物、红线、世界观锚点、资料指针改从项目取', (declaredHit.get('初始化卡：人物、红线、世界观锚点、资料指针改从项目取') ?? 0) + 1);
      declaredDirect.push(name);
      continue;
    }
    badDirect.push(`${name}：${firstDiff(applied.text, normalize(b))}`);
  }
  rec('K3 固定输入直调的八份产物：相同，或只差「说好的变化」', directA.length === 8 && badDirect.length === 0,
    directA.length !== 8 ? `A 目录产物数=${directA.length}` :
      badDirect.length ? `多出的不同：${badDirect.join('；')}` :
        `全同 ${sameDirect.length} 份；只差说好的变化 ${declaredDirect.length} 份（${declaredDirect.join('、') || '无'}）`);

  const manA = json<Array<{ path: string; sha256: string }>>(`${dirA}/manifest.json`) ?? [];
  const manB = json<Array<{ path: string; sha256: string }>>(`${dirB}/manifest.json`) ?? [];
  const mapA = new Map(manA.map((m) => [m.path, m.sha256]));
  const mapB = new Map(manB.map((m) => [m.path, m.sha256]));
  const onlyA = manA.filter((m) => !mapB.has(m.path)).map((m) => m.path);
  const onlyB = manB.filter((m) => !mapA.has(m.path)).map((m) => m.path);
  const changed = manA.filter((m) => mapB.has(m.path) && mapB.get(m.path) !== m.sha256).map((m) => m.path);
  const undeclared = changed.filter((p) => !DECLARED_FILES.some((d) => d.path === p));
  rec('K4 跑完后副本里的文件清单与内容相同（归一化运行号、时间戳、日期、配置版本戳后）',
    manA.length > 0 && onlyA.length === 0 && onlyB.length === 0 && undeclared.length === 0,
    `${manA.length} 个文件；只在改动前=${onlyA.length} 只在改动后=${onlyB.length} 内容不同=${changed.length}` +
    (changed.length ? `\n    内容不同：${changed.map((p) => `${p}${DECLARED_FILES.some((d) => d.path === p) ? '（说好的变化：' + DECLARED_FILES.find((d) => d.path === p)?.why + '）' : ''}`).join('、')}` : '') +
    (onlyA.length || onlyB.length ? `\n    只在改动前：${onlyA.join('、')}\n    只在改动后：${onlyB.join('、')}` : ''));

  // 说好的变化逐条回执：触发过的那几条必须全部命中（声明了却没发生＝清单不实）
  const hitWhys = new Set(declaredHit.keys());
  const byWhy = new Map<string, number>();
  for (const d of DECLARED_TEXT) byWhy.set(d.why, (byWhy.get(d.why) ?? 0) + 1);
  const touchedKinds = new Set([...callsA.map((c) => c.kind), ...directA.map((f) => f.replace(/\.txt$/, ''))]);
  const expectedWhys = [...new Set(DECLARED_TEXT.filter((d) => touchedKinds.has(d.step)).map((d) => d.why))];
  const anyDeclared = hitWhys.size > 0;
  const missing = anyDeclared ? expectedWhys.filter((w) => !hitWhys.has(w)) : [];
  const lines = [...declaredHit.entries()].map(([why, n]) => `    ${why}：命中 ${n} 处`);
  rec('K5 说好的变化逐条回执', !anyDeclared || missing.length === 0,
    anyDeclared ? `${lines.join('\n')}${missing.length ? `\n    声明了却没发生：${missing.join('、')}` : ''}` : '本次比对两份产物没有触发任何说好的变化（同一份代码的两次拍摄）');
  console.log(`SUMMARY compare: ${fails === 0 ? 'ALL PASS' : `${fails} FAIL`}`);
}

(SCENARIO === 'compare' ? (async () => compare())() : capture())
  .then(() => { process.exit(fails ? 1 : 0); })
  .catch((e) => { console.error('HARNESS ERROR', e); process.exit(2); });
