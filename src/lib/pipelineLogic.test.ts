import test from 'node:test';
import assert from 'node:assert/strict';
import {
  applyObjectLedgerUpdates,
  buildCardGenerationPrompt,
  buildCardRevisePrompt,
  buildDraftRevisePrompt,
  buildCardSelfReviewPrompt,
  buildChapterRange,
  buildDraftRethinkPrompt,
  buildDraftWritePrompt,
  buildStateChangeMarkdown,
  buildStateChangePrompt,
  canonicalJson,
  buildDefaultProfileName,
  buildProvidersFromProfiles,
  createProfileFromPreset,
  DEFAULT_LLM_CONFIG,
  DEFAULT_RUNNER_CONFIG,
  findCrossChapterNgramOverlaps,
  formatLlmErrorMessage,
  firstMissingChapter,
  formatObjectLedgerForPrompt,
  isValidApiKeyEnvVar,
  MODEL_STEP_CATALOG,
  normalizeLlmConfig,
  normalizeObjectLedger,
  normalizeRunnerConfig,
  openAiThinkingParams,
  parseArcMemoJson,
  resolveStepAssign,
  resolveStepLlm,
  stageModelSummaries,
  parseObjectLedgerUpdatesJson,
  parseReaderReviewResult,
  parseReaderReviewSummary,
  parseRethinkJson,
  parseStateChangeJson,
  pickPreviousFacts,
  resolveProfileById,
  resolveProjectWordRange,
  stripGlobalRedlinesForWriter,
  validateLlmBaseUrl,
  type WritingProfile,
} from './pipelineLogic';
import { isWebWriterProfile, WEB_WRITER_REGISTRY } from './webWriter';

test('normalizeRunnerConfig sanitizes chapter ranges, clamps batch size, and normalizes llm config', () => {
  const valid = normalizeRunnerConfig({
    startChapter: 12,
    endChapter: 15,
    mode: 'full',
    thinkingLevel: 'XHIGH',
    arcCheckpointPolicy: 'pause',
    enableCardSelfReview: false,
    enableRethinkRevise: false,
    autoRetryOnVerifyFail: true,
    backupBeforeOverwrite: false,
    targetWordRange: '3500-4800',
    llm: {
      provider: 'openai-compatible',
      presetId: 'deepseek',
      modelId: 'deepseek-reasoner',
      baseUrl: 'https://api.deepseek.com/v1/',
      apiKeyEnvVar: 'DEEPSEEK_API_KEY',
      temperature: 0.6,
      maxTokens: 16384,
    },
  });
  assert.equal(valid.startChapter, 12);
  assert.equal(valid.endChapter, 15);
  assert.equal(valid.mode, 'full');
  assert.equal(valid.arcCheckpointPolicy, 'pause');
  assert.equal(valid.backupBeforeOverwrite, false);
  assert.equal(valid.targetWordRange, '3500-4800');
  assert.equal(valid.activeProfileId, 'default-writer');
  // 1 个 API 档案 ＋ 自动上架的 1 个网页写手（网页 ChatGPT）
  assert.equal(valid.llmProfiles.length, 2);
  assert.equal(valid.llmProfiles[0].provider, 'openai-compatible');
  assert.deepEqual(valid.llm, {
    provider: 'openai-compatible',
    presetId: 'deepseek',
    modelId: 'deepseek-reasoner',
    baseUrl: 'https://api.deepseek.com/v1',
    apiKeyEnvVar: 'DEEPSEEK_API_KEY',
    temperature: 0.6,
    maxTokens: 16384,
  });

  const clamped = normalizeRunnerConfig(
    {
      startChapter: 20,
      endChapter: 5, // end < start should clamp up to start
      mode: 'unknown-mode' as never,
      thinkingLevel: 'INVALID' as never,
      llm: {
        provider: 'bad-provider' as never,
        apiKeyEnvVar: 'PATH' as never,
        temperature: 99,
      } as never,
    },
    12,
  );
  assert.equal(clamped.startChapter, 20);
  assert.equal(clamped.endChapter, 20);
  assert.equal(clamped.mode, DEFAULT_RUNNER_CONFIG.mode);
  assert.equal(clamped.backupBeforeOverwrite, true);
  assert.equal(clamped.llm.provider, DEFAULT_LLM_CONFIG.provider);
  assert.equal(clamped.llm.apiKeyEnvVar, DEFAULT_LLM_CONFIG.apiKeyEnvVar);
  assert.equal(clamped.llm.temperature, DEFAULT_LLM_CONFIG.temperature);

  const bigmodelNormalized = normalizeRunnerConfig({
    llm: {
      presetId: 'bigmodel-coding',
      provider: 'openai-compatible',
      modelId: 'glm-4.7',
      baseUrl: 'https://open.bigmodel.cn/api/coding/paas/v4/',
      apiKeyEnvVar: 'BIGMODEL_API_KEY',
    },
  });
  assert.equal(bigmodelNormalized.llm.presetId, 'bigmodel-coding');
  assert.equal(bigmodelNormalized.llm.baseUrl, 'https://open.bigmodel.cn/api/coding/paas/v4');
  assert.equal(bigmodelNormalized.llm.apiKeyEnvVar, 'BIGMODEL_API_KEY');

  const cappedSpan = normalizeRunnerConfig({ startChapter: 10, endChapter: 40 });
  assert.equal(cappedSpan.endChapter, 19);
});

test('legacy top-level stage fields are ignored: profiles come from writingProfiles, bare legacy configs materialize to the active model', () => {
  const first = createProfileFromPreset('bigmodel-coding', [], {
    name: '智谱主写手',
  });
  const second = createProfileFromPreset('deepseek', [first], {
    name: 'DeepSeek 逻辑写手',
    modelId: 'deepseek-reasoner',
  });
  const third = createProfileFromPreset('gemini', [first, second], {
    name: 'Gemini 规划编排',
  });

  const cfg = normalizeRunnerConfig({
    workMode: 'standalone',
    enableStandaloneReaderReview: true,
    llmProfiles: [first, second, third],
    activeProfileId: first.id,
    // 旧顶层字段：不再读取，也不落盘——方案表是唯一真源
    stageModels: {
      arc: third.id,
      card: second.id,
      draft: first.id,
      reviewLedger: third.id,
    },
    plannerProfileId: second.id,
    writingProfiles: [
      {
        id: 'p',
        name: '显式指派',
        workMode: 'standalone',
        steps: {
          'card-generate': { profileId: second.id, temperature: 0.7, maxTokens: 8192, thinking: 'MEDIUM' },
          'review-blind': { profileId: third.id, temperature: 0.2, maxTokens: 4096, thinking: 'LOW' },
        },
      },
    ],
    activeWritingProfileId: 'p',
  });
  // 3 个 API 档案 ＋ 自动上架的 1 个网页写手
  assert.equal(cfg.llmProfiles.filter((p) => p.provider !== 'web').length, 3);
  assert.equal(cfg.llmProfiles.length, 4);
  assert.equal(cfg.workMode, 'standalone');
  assert.equal(cfg.activeProfileId, first.id);
  assert.equal(cfg.llm.modelId, 'glm-4.7');
  // 旧字段在归一化结果里不存在
  assert.equal('stageModels' in cfg, false);
  assert.equal('plannerProfileId' in cfg, false);
  // 指派只认方案表：出卡=DeepSeek、盲审=Gemini、执笔=物化为当前主模型
  assert.equal(resolveStepLlm(cfg, 'card-generate')!.llm.id, second.id);
  assert.equal(resolveStepLlm(cfg, 'review-blind')!.llm.id, third.id);
  assert.equal(resolveStepLlm(cfg, 'draft-write')!.llm.id, first.id);

  // 连 writingProfiles 都没有的最老配置：全部步骤物化为当时主模型（旧 stageModels 不再参与）
  const bareLegacyCfg = normalizeRunnerConfig({
    llmProfiles: [first, second],
    activeProfileId: second.id,
    stageModels: { arc: 'nonexistent', card: 'nonexistent', draft: first.id },
  });
  assert.equal(bareLegacyCfg.workMode, 'collaborative');
  for (const step of MODEL_STEP_CATALOG) {
    assert.equal(resolveStepLlm(bareLegacyCfg, step.id)!.llm.id, second.id);
  }
});

test('validateLlmBaseUrl allows public HTTPS hosts and blocks SSRF targets', () => {
  const okUrl = validateLlmBaseUrl('https://api.deepseek.com/v1/', 'openai-compatible');
  assert.deepEqual(okUrl, { ok: true, normalized: 'https://api.deepseek.com/v1' });

  for (const bad of [
    'http://api.openai.com/v1',
    'https://localhost:8080/v1',
    'https://127.0.0.1/v1',
    'https://169.254.169.254/latest/meta-data',
    'https://192.168.1.10/v1',
    'https://user:pass@api.openai.com/v1',
  ]) {
    const res = validateLlmBaseUrl(bad, 'openai-compatible');
    assert.equal(res.ok, false, `Expected ${bad} to be rejected`);
  }
});

test('buildChapterRange returns zero-padded inclusive chapter numbers', () => {
  assert.deepEqual(buildChapterRange(9, 12), ['09', '10', '11', '12']);
  assert.deepEqual(buildChapterRange(12, 10), ['12']);
});

test('parseRethinkJson parses fenced JSON responses and handles clean pass fallback', () => {
  const fenced = `\`\`\`json
{
  "needsRevise": true,
  "summary": "整体紧绷有戏，但结尾连续用了4个猛地。",
  "issues": ["第18行与第42行连续出现「猛地」", "第60行手推车轮子前后矛盾"],
  "plan": "替换重复动词并统一右前轮受损描述"
}
\`\`\``;
  const parsed = parseRethinkJson(fenced);
  assert.equal(parsed.needsRevise, true);
  assert.equal(parsed.issues.length, 2);
  assert.match(parsed.plan, /右前轮/);

  const emptyIssues = parseRethinkJson(
    '{"needsRevise": true, "summary": "ok", "issues": [], "plan": ""}',
  );
  assert.equal(emptyIssues.needsRevise, false);

  const plain = parseRethinkJson('初稿通顺，可直接保留。');
  assert.equal(plain.needsRevise, false);
  assert.match(plain.summary, /初稿通顺/);
});

test('object ledger helpers normalize, format, parse updates, and apply upserts/removals', () => {
  assert.deepEqual(normalizeObjectLedger({}), []);
  const initial = normalizeObjectLedger([
    {
      id: 'O03',
      name: '半截金属管',
      aliases: ['金属管'],
      location: '孙可可右掌心',
      holder: '孙可可',
      condition: '内部空',
      since_chapter: 11,
    },
    {
      id: 'O08',
      name: '重油库大铁钥匙',
      aliases: [],
      location: '梅姨背心扣环',
      holder: '梅姨',
      condition: '留守红砖院',
      since_chapter: 11,
    },
  ]);
  assert.equal(initial.length, 2);
  assert.match(formatObjectLedgerForPrompt(initial), /\[O03\] 半截金属管/);

  const rawJson = `\`\`\`json
{
  "updates": [
    {
      "id": "O03",
      "name": "半截金属管",
      "location": "孙可可工装内兜",
      "holder": "孙可可",
      "condition": "随人撤离完好",
      "action": "upsert"
    },
    {
      "name": "重油库大铁钥匙",
      "location": "已塌红砖院",
      "holder": "梅姨",
      "condition": "随塌方遗留",
      "action": "remove"
    },
    {
      "name": "散热器修补铁片",
      "aliases": ["窄铁片"],
      "location": "重卡车头水箱",
      "holder": "宋也",
      "condition": "胶垫压住止漏",
      "action": "upsert"
    }
  ]
}
\`\`\``;
  const updates = parseObjectLedgerUpdatesJson(rawJson);
  assert.equal(updates.length, 3);

  const merged = applyObjectLedgerUpdates(initial, updates, 12);
  assert.equal(merged.length, 2);
  assert.equal(merged[0].location, '孙可可工装内兜');
  assert.equal(merged[0].since_chapter, 12);
  assert.equal(merged[1].id, 'O09');
  assert.equal(merged[1].name, '散热器修补铁片');
});

test('upgraded card, self-review, draft, and rethink prompts enforce single-POV, syntax voice, and object tracking', () => {
  const cardPrompt = buildCardGenerationPrompt({
    chapterNum: '12',
    beatHint: '拍12 大门关死',
    prevFactSummary: '梅姨交托重卡',
    prevChapterEnding: '发车！',
    worldAnchorSnippet: '2526',
    forbidNames: ['伊莲'],
    arcMemo: '',
    allCharacterNames: ['孙可可', '魏铭'],
    characterProfiles: '孙可可档案全文片段：左前臂缝合后吊在三角巾内',
    recentChapterBriefs: '- 第11章　两路险着｜场景发动机：双线并进',
    priorFactIds: ['F011'],
    activeObjectsSummary: '- [O03] 半截金属管',
  });
  assert.match(cardPrompt, /\[O03\] 半截金属管/);
  assert.match(cardPrompt, /严禁写进非 POV 角色的内心活动/);
  assert.match(cardPrompt, /1\. 全书常驻：〈废名旧名清单〉/);
  assert.match(cardPrompt, /严禁自行把它替换成具体名字/);
  // 出卡喂料带在场人物卡全文（人物状态衔接参考）
  assert.match(cardPrompt, /在场人物档案全文/);
  assert.match(cardPrompt, /左前臂缝合后吊在三角巾内/);
  // 出卡喂料带近几章脉络（看见最近几步棋，防重复设梗）
  assert.match(cardPrompt, /近几章脉络/);
  assert.match(cardPrompt, /第11章　两路险着｜场景发动机：双线并进/);
  // 未检出在场人物时给兜底指引，不留空白段
  const fallbackPrompt = buildCardGenerationPrompt({
    chapterNum: '13',
    beatHint: '拍13',
    prevFactSummary: 'x',
    prevChapterEnding: 'y',
    worldAnchorSnippet: 'z',
    forbidNames: [],
    arcMemo: '',
    allCharacterNames: ['孙可可'],
    characterProfiles: '',
    recentChapterBriefs: '',
    priorFactIds: [],
    activeObjectsSummary: '',
  });
  assert.match(fallbackPrompt, /未检出明确在场人物/);
  assert.match(fallbackPrompt, /本卷开篇，暂无前章/);
  const redlineSection = cardPrompt.slice(cardPrompt.indexOf('## 红线'));
  assert.ok(!redlineSection.includes('1. 全书常驻：伊莲'));

  const reviewSummary = parseReaderReviewSummary(
    '{"verdict":"PASS","summary":"压迫感逐段加码，梅姨交钥匙一幕立住了。"}',
  );
  assert.match(reviewSummary, /独立读者盲审（PASS）：压迫感逐段加码/);

  const selfReviewPrompt = buildCardSelfReviewPrompt({
    chapterNum: '12',
    cardMarkdown: '# 第12章　大门关死',
    prevChapterEnding: '发车！',
    nextBeatHint: '下一拍 13 雪线之外',
    activeObjectsSummary: '- [O03] 半截金属管',
  });
  assert.match(selfReviewPrompt, /卡面自省五问/);
  assert.match(selfReviewPrompt, /单章单 POV/);

  const cardRevisePrompt = buildCardRevisePrompt({
    chapterNum: '12',
    cardMarkdown: '# 第12章　大门关死',
    issues: ['缺少前置条件'],
    plan: '补写点火源头',
    forbidNames: ['伊莲'],
    prevChapterEnding: '发车！',
    activeObjectsSummary: '- [O03] 半截金属管',
    nextBeatHint: '下一拍 13 雪线之外',
  });
  assert.match(cardRevisePrompt, /红线段第 1 行「全书常驻：…」整行按原文保留/);
  assert.match(cardRevisePrompt, /发车！/);
  assert.match(cardRevisePrompt, /\[O03\] 半截金属管/);
  assert.match(cardRevisePrompt, /下一拍 13 雪线之外/);

  const draftPrompt = buildDraftWritePrompt({
    chapterNum: '12',
    cardMarkdown: `# 第12章　大门关死

## 红线（≤4 行）
1. 全书常驻：伊莲、梅姐
2. 严禁提前写出第13章雪线哨所坐标
3. 孙可可右腕伤势未愈，不可单手引体

## 执行边界与创作自由
- 必须满足：四人上车离开红砖院。`,
    characterProfiles: '# 梅姨',
    prevChapterText: '# 第11章　红砖院绝笔',
    worldExcerpt: '2526 空而不毁',
    targetWordRange: '3500-4800',
    charMin: 2600,
    charMax: 6000,
    absentKeywords: ['罗医生'],
    activeObjectsSummary: '- [O03] 半截金属管',
  });
  assert.match(draftPrompt, /第 12 章/);
  assert.match(draftPrompt, /3500-4800 字/);
  assert.match(draftPrompt, /硬区间 2600–6000 字/);
  assert.match(draftPrompt, /人物声线落到句法上/);
  assert.match(draftPrompt, /\[O03\] 半截金属管/);
  assert.doesNotMatch(draftPrompt, /伊莲|梅姐|全书常驻/);
  assert.match(draftPrompt, /1\. 严禁提前写出第13章雪线哨所坐标/);
  assert.match(draftPrompt, /2\. 孙可可右腕伤势未愈，不可单手引体/);

  const onlyGlobalStripped = stripGlobalRedlinesForWriter(`# 第12章　测试
## 红线（≤4 行）
1. 全书常驻：伊莲、梅姐
## 执行边界与创作自由
- 必须满足：上车`);
  assert.doesNotMatch(onlyGlobalStripped, /伊莲|全书常驻/);
  assert.match(onlyGlobalStripped, /全书通用禁忌交由写后机检自动兜底/);

  const rethinkPrompt = buildDraftRethinkPrompt({
    chapterNum: '12',
    draftText: '正文内容',
    prevChapterEnding: '上章结尾',
    cardMarkdown: '# 第12章　大门关死',
    diagnosticSignals: ['对话形状：22轮｜润滑0｜礼貌0'],
  });
  assert.match(rethinkPrompt, /单 POV 与卡面必满足核对/);
  assert.match(rethinkPrompt, /对话形状：22轮/);

  const draftRevisePrompt = buildDraftRevisePrompt({
    chapterNum: '12',
    draftText: '正文内容',
    rethinkIssues: ['POV 越界'],
    rethinkPlan: '删掉非 POV 内心描写',
    forbidNames: ['伊莲'],
    absentKeywords: ['罗医生'],
    targetWordRange: '2400-3600',
    charMin: 1800,
    charMax: 4500,
    cardMarkdown: '# 第12章　大门关死',
    prevChapterEnding: '发车！',
    activeObjectsSummary: '- [O03] 半截金属管',
  });
  assert.match(draftRevisePrompt, /# 第12章　大门关死/);
  assert.match(draftRevisePrompt, /发车！/);
  assert.match(draftRevisePrompt, /\[O03\] 半截金属管/);
  assert.match(draftRevisePrompt, /2400-3600.*硬区间 1800–4500/);
  assert.match(draftRevisePrompt, /严禁重写整章/);

  assert.equal(resolveProjectWordRange('3500-4800', '2800-3800'), '3500-4800');
  assert.equal(resolveProjectWordRange('invalid-range', '2400-3600'), '2400-3600');
  assert.equal(resolveProjectWordRange(undefined), '2800-3800');
});

test('formatLlmErrorMessage explains missing env var, bad URL, and auth/quota errors clearly', () => {
  assert.match(
    formatLlmErrorMessage(new Error('MISSING_API_KEY:DEEPSEEK_API_KEY')),
    /DEEPSEEK_API_KEY/,
  );
  assert.match(
    formatLlmErrorMessage(new Error('INVALID_BASE_URL:仅允许 https://')),
    /https:\/\//,
  );
  assert.match(
    formatLlmErrorMessage(new Error('RESOURCE_EXHAUSTED 429')),
    /429/,
  );
  assert.match(
    formatLlmErrorMessage(new Error('PERMISSION_DENIED 403')),
    /密钥无效/,
  );
});

test('parseArcMemoJson validates memo shape and records deviations without blocking', () => {
  const good = parseArcMemoJson(
    '{"memo":"①节奏该换挡了；②破局别再用插屏读数；③罗医生伤势要持续折旧","highlights":["a"]}',
  );
  assert.equal(good.memo, '①节奏该换挡了；②破局别再用插屏读数；③罗医生伤势要持续折旧');
  assert.match(good.note, /格式合格/);

  const fenced = parseArcMemoJson('```json\n{"memo":"①一条就够；②两条凑数"}\n```');
  assert.equal(fenced.memo, '①一条就够；②两条凑数');
  assert.match(fenced.note, /格式合格/);

  const badJson = parseArcMemoJson('这不是 JSON，只是模型随手写的备忘，被截取前 260 字当作 memo 使用。');
  assert.match(badJson.memo, /^这不是 JSON/);
  assert.match(badJson.note, /JSON 解析失败/);

  const offShape = parseArcMemoJson(
    `{"memo":"①这一条正常；②${'这一条故意写得非常长'.repeat(6)}"}`,
  );
  assert.match(offShape.note, /超 45 字/);
  assert.doesNotMatch(offShape.note, /拆出/);
});

test('isValidApiKeyEnvVar accepts multi-account Secrets names and rejects unsafe keys', () => {
  assert.equal(isValidApiKeyEnvVar('BIGMODEL_API_KEY'), true);
  assert.equal(isValidApiKeyEnvVar('BIGMODEL_API_KEY_2'), true);
  assert.equal(isValidApiKeyEnvVar('OPENAI_ALT_API_KEY'), true);
  assert.equal(isValidApiKeyEnvVar('PATH'), false);
  assert.equal(isValidApiKeyEnvVar('bigmodel_api_key'), false);
  assert.equal(isValidApiKeyEnvVar('BIGMODEL_API_KEY=bad'), false);
});

test('PIPELINE_STAGE_STEPS is the single 40-step source used by the settings table', async () => {
  const { PIPELINE_STAGE_STEPS, PIPELINE_STAGE_ORDER, PIPELINE_STAGE_NAMES, MODEL_STEP_CATALOG } =
    await import('./pipelineLogic');
  assert.equal(PIPELINE_STAGE_STEPS.length, 40);
  // 编号 0..39 各出现一次（3–6 幕间巡检挂在统筹段，0–2 批次初始化挂在出卡段展示）
  const nos = PIPELINE_STAGE_STEPS.map((s) => s.no).sort((a, b) => a - b);
  assert.deepEqual(nos, Array.from({ length: 40 }, (_, i) => i));
  for (const step of PIPELINE_STAGE_STEPS) {
    assert.ok(step.title.trim().length > 0);
    assert.ok(step.detail.trim().length > 0);
    assert.ok(step.actorLabel.trim().length > 0);
  }
  const counts = new Map<string, number>();
  for (const step of PIPELINE_STAGE_STEPS) {
    counts.set(step.stage, (counts.get(step.stage) ?? 0) + 1);
  }
  assert.equal(counts.get('arc'), 4);
  assert.equal(counts.get('card'), 18);
  assert.equal(counts.get('draft'), 9);
  assert.equal(counts.get('reviewLedger'), 9);

  // 四个大阶段都有名称与展示顺序
  assert.deepEqual(PIPELINE_STAGE_ORDER, ['arc', 'card', 'draft', 'reviewLedger']);
  for (const stage of PIPELINE_STAGE_ORDER) {
    assert.ok(PIPELINE_STAGE_NAMES[stage].trim().length > 0);
  }

  // 表内 stepId 与模型步骤目录一一对应，不得出现目录外的 id
  const catalogIds = new Set(MODEL_STEP_CATALOG.map((s) => s.id));
  const tableIds = PIPELINE_STAGE_STEPS.filter((s) => s.stepId).map((s) => s.stepId as string);
  assert.equal(tableIds.length, catalogIds.size);
  for (const id of tableIds) {
    assert.ok(catalogIds.has(id), `步骤表引用了目录外的 stepId: ${id}`);
  }
  // 步骤名字只存总表一份：目录每个 stepId 都能在表里查到非空名字（读屏标签用表名）
  for (const id of catalogIds) {
    const row = PIPELINE_STAGE_STEPS.find((s) => s.stepId === id);
    assert.ok(row, `目录 stepId ${id} 在 40 步表中无对应行`);
    assert.ok(row.title.trim().length > 0);
  }
});

test('step catalog is complete and resolveStepAssign reads concrete per-step values', () => {
  const ids = MODEL_STEP_CATALOG.map((s) => s.id);
  assert.equal(new Set(ids).size, ids.length, '步骤 id 不得重复');
  for (const step of MODEL_STEP_CATALOG) {
    assert.ok(['arc', 'card', 'draft', 'reviewLedger'].includes(step.stage));
    assert.ok(step.recommended.temperature >= 0 && step.recommended.temperature <= 1.5);
    assert.ok(step.recommended.maxTokens >= 1024);
  }

  const profile: WritingProfile = {
    id: 'p1',
    name: '试水档',
    workMode: 'standalone',
    steps: {
      'card-generate': { profileId: 'agnes-1', temperature: 0.7, maxTokens: 8192, thinking: 'MEDIUM' },
      'review-blind': { profileId: 'judge-b', temperature: 0.2, maxTokens: 4096, thinking: 'LOW' },
    },
    qa: {
      targetWordRange: '2800-3800',
      backupBeforeOverwrite: true,
      arcCheckpointPolicy: 'auto-calibrate',
    },
  };

  const gen = resolveStepAssign(profile, 'card-generate')!;
  assert.equal(gen.profileId, 'agnes-1');
  assert.equal(gen.source, 'step');

  // 未显式配置的步骤回退目录推荐值
  const rethink = resolveStepAssign(profile, 'draft-rethink')!;
  assert.equal(rethink.temperature, 0.3);
  assert.equal(rethink.thinking, 'HIGH');
  assert.equal(rethink.source, 'recommended');

  assert.equal(resolveStepAssign(profile, 'nonexistent-step'), null);
});

test('legacy config migrates into a concrete per-step profile', () => {
  const legacy = normalizeRunnerConfig({
    startChapter: 13,
    endChapter: 14,
    mode: 'full',
    workMode: 'standalone',
    enableCardSelfReview: false,
    autoRetryOnVerifyFail: false,
    // 旧顶层 stageModels：不再读取——迁移后全部步骤物化为当时的主模型
    stageModels: { card: 'agnes-1', reviewLedger: 'judge-b' },
    llmProfiles: [
      { id: 'agnes-1', name: 'agnes flash', provider: 'openai-compatible', modelId: 'agnes-3.0-flash', baseUrl: 'https://apihub.agnes-ai.com/v1', apiKeyEnvVar: 'CUSTOM_LLM_API_KEY' },
      { id: 'judge-b', name: 'judge', provider: 'openai-compatible', modelId: 'judge-model', baseUrl: 'https://example.com/v1', apiKeyEnvVar: 'CUSTOM_LLM_API_KEY' },
    ],
  });
  assert.equal(legacy.writingProfiles.length, 1);
  assert.equal(legacy.writingProfiles[0].id, 'default-migrated');
  assert.equal(legacy.writingProfiles[0].workMode, 'standalone');
  const steps = legacy.writingProfiles[0].steps;
  // 旧字段不参与：card/reviewLedger 指派被忽略，全表物化为 activeProfileId = agnes-1
  assert.equal(steps['card-generate']?.profileId, 'agnes-1');
  assert.equal(steps['card-revise']?.profileId, 'agnes-1');
  assert.equal(steps['review-blind']?.profileId, 'agnes-1');
  assert.equal(steps['fact-summary']?.profileId, 'agnes-1');
  // 未指派步骤物化为当时的主模型（activeProfileId = 第一个档案 agnes-1），参数用目录推荐
  assert.equal(steps['draft-write']?.profileId, 'agnes-1');
  assert.equal(steps['draft-write']?.temperature, 0.8);
  // 全表无任何间接引用：12 步 profileId 全部非空
  assert.equal(Object.keys(steps).length, 12);
  for (const step of Object.values(steps)) {
    assert.notEqual(step?.profileId, '');
  }
  // 软审回路不再有开关：所有步骤一律必跑，enabled 字段已退役
  assert.equal('enabled' in (steps['card-self-review'] ?? {}), false);
  assert.equal('enabled' in (steps['draft-verify-retry'] ?? {}), false);
  assert.equal(legacy.activeWritingProfileId, 'default-migrated');

  const blind = resolveStepLlm(legacy, 'review-blind')!;
  assert.equal(blind.llm.id, 'agnes-1');
  assert.equal(blind.llm.temperature, 0.2);
  assert.equal(blind.thinking, 'LOW');
  const write = resolveStepLlm(legacy, 'draft-write')!;
  assert.equal(write.llm.id, 'agnes-1');
  assert.equal(write.llm.temperature, 0.8);
  assert.equal(write.thinking, 'HIGH');
});

test('explicit profiles normalize with concrete steps, clamp params, and drop retired step ids', () => {
  const withProfiles = normalizeRunnerConfig({
    writingProfiles: [
      {
        id: 'quality',
        name: '质量档',
        workMode: 'collaborative',
        steps: {
          'draft-write': { temperature: 0.9 },
          'removed-old-step': { temperature: 0.5 },
          'card-generate': { temperature: 5, maxTokens: 99 },
        },
        qa: { targetWordRange: '3500-4800', cardSelfReview: false },
      },
      { id: 'quality', name: '重名方案' },
    ],
    activeWritingProfileId: 'quality',
  });
  assert.equal(withProfiles.writingProfiles.length, 2);
  assert.equal(withProfiles.writingProfiles[0].id, 'quality');
  assert.equal(withProfiles.writingProfiles[1].id, 'quality-2');
  assert.equal(withProfiles.activeWritingProfileId, 'quality');

  const steps = withProfiles.writingProfiles[0].steps;
  assert.equal(steps['draft-write']?.temperature, 0.9);
  // 目录外步骤 id 被丢弃
  assert.equal(steps['removed-old-step'], undefined);
  // 越界参数夹到界内
  assert.equal(steps['card-generate']?.temperature, 1.5);
  assert.equal(steps['card-generate']?.maxTokens, 1024);
  // 其余步骤物化为推荐值
  assert.equal(steps['review-blind']?.temperature, 0.2);
  assert.equal(withProfiles.writingProfiles[0].qa.targetWordRange, '3500-4800');
  // qa 里已不含步骤开关——开关在步骤 enabled 上
  assert.equal('cardSelfReview' in withProfiles.writingProfiles[0].qa, false);
  assert.equal(withProfiles.writingProfiles[0].steps['draft-write']?.temperature, 0.9);
});

test('dangling step assignments are materialized to the active profile instead of silently falling back at run time', () => {
  const cfg = normalizeRunnerConfig({
    startChapter: 13,
    endChapter: 13,
    mode: 'full',
    workMode: 'standalone',
    activeProfileId: 'agnes-1',
    llmProfiles: [
      { id: 'agnes-1', name: 'agnes flash', provider: 'openai-compatible', modelId: 'agnes-3.0-flash', baseUrl: 'https://apihub.agnes-ai.com/v1', apiKeyEnvVar: 'CUSTOM_LLM_API_KEY' },
      { id: 'judge-b', name: 'judge', provider: 'openai-compatible', modelId: 'judge-model', baseUrl: 'https://example.com/v1', apiKeyEnvVar: 'CUSTOM_LLM_API_KEY' },
    ],
    writingProfiles: [
      {
        id: 'p',
        name: '悬空指派',
        workMode: 'standalone',
        steps: {
          // 指向档案库里不存在的 id
          'card-generate': { profileId: 'ghost-profile', temperature: 0.7, maxTokens: 8192, thinking: 'MEDIUM' },
          'review-blind': { profileId: 'judge-b', temperature: 0.2, maxTokens: 4096, thinking: 'LOW' },
        },
      },
    ],
    activeWritingProfileId: 'p',
  });
  const steps = cfg.writingProfiles[0].steps;
  // 悬空指派物化为当前主模型；有效指派原样保留
  assert.equal(steps['card-generate']?.profileId, 'agnes-1');
  assert.equal(steps['review-blind']?.profileId, 'judge-b');
  // 表上显示的 = runner 实际解析到的
  assert.equal(resolveStepLlm(cfg, 'card-generate')!.llm.id, 'agnes-1');
  assert.equal(resolveStepLlm(cfg, 'review-blind')!.llm.id, 'judge-b');
});

test('canonicalJson is key-order independent and value sensitive (basis of the unsaved-changes check)', () => {
  // 键序不同、内容相同 → 视为相等
  assert.equal(
    canonicalJson({ a: 1, b: { x: [1, 2], y: 's' } }),
    canonicalJson({ b: { y: 's', x: [1, 2] }, a: 1 }),
  );
  // 值不同 → 不等
  assert.notEqual(
    canonicalJson({ a: 1 }),
    canonicalJson({ a: 2 }),
  );
  // undefined 字段与缺失等价（草稿展开可能引入 undefined 键）
  assert.equal(
    canonicalJson({ a: 1, b: undefined }),
    canonicalJson({ a: 1 }),
  );
  // 数组顺序敏感（步骤表顺序是内容）
  assert.notEqual(
    canonicalJson([1, 2]),
    canonicalJson([2, 1]),
  );
});

test('stageModelSummaries collects distinct models of every model step per stage (mixed stages surface both)', () => {
  const cfg = normalizeRunnerConfig({
    startChapter: 13,
    endChapter: 13,
    mode: 'full',
    workMode: 'standalone',
    llmProfiles: [
      { id: 'agnes-1', name: 'agnes flash', provider: 'openai-compatible', modelId: 'agnes-3.0-flash', baseUrl: 'https://apihub.agnes-ai.com/v1', apiKeyEnvVar: 'AGNES_API_KEY' },
      { id: 'judge-b', name: 'judge', provider: 'openai-compatible', modelId: 'judge-model', baseUrl: 'https://example.com/v1', apiKeyEnvVar: 'CUSTOM_LLM_API_KEY' },
    ],
    writingProfiles: [
      {
        id: 'p',
        name: '混合阶段',
        workMode: 'standalone',
        steps: {
          // 审校台账阶段混用两家：盲审 judge、事实摘要 agnes
          'review-blind': { profileId: 'judge-b', temperature: 0.2, maxTokens: 4096, thinking: 'LOW' },
          'fact-summary': { profileId: 'agnes-1', temperature: 0.3, maxTokens: 4096, thinking: 'LOW' },
        },
      },
    ],
    activeWritingProfileId: 'p',
  });
  const summary = stageModelSummaries(cfg);
  // 单模型的阶段＝该阶段全部模型步骤共用的那家
  assert.deepEqual(summary.arc, ['agnes-3.0-flash']);
  assert.deepEqual(summary.card, ['agnes-3.0-flash']);
  assert.deepEqual(summary.draft, ['agnes-3.0-flash']);
  // 混合阶段按步骤表顺序列出两家，摘要不再只报主步骤
  assert.deepEqual(summary.reviewLedger, ['judge-model', 'agnes-3.0-flash']);
});

test('recardChapter sanitizes to 1-99 or 0 (single-chapter forced recard in draft-only mode)', () => {
  assert.equal(normalizeRunnerConfig({ recardChapter: 13 }).recardChapter, 13);
  assert.equal(normalizeRunnerConfig({ recardChapter: 1 }).recardChapter, 1);
  assert.equal(normalizeRunnerConfig({ recardChapter: 99 }).recardChapter, 99);
  assert.equal(normalizeRunnerConfig({ recardChapter: 0 }).recardChapter, 0);
  assert.equal(normalizeRunnerConfig({}).recardChapter, 0);
  assert.equal(normalizeRunnerConfig({ recardChapter: 'abc' }).recardChapter, 0);
  assert.equal(normalizeRunnerConfig({ recardChapter: 120 }).recardChapter, 0);
  assert.equal(normalizeRunnerConfig({ recardChapter: 12.5 }).recardChapter, 0);
});

test('firstMissingChapter finds the next chapter to write from existing drafts', () => {
  // 真实项目形状：01–12 全有正文 → 该写 13
  assert.equal(firstMissingChapter([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]), 13);
  // 开篇
  assert.equal(firstMissingChapter([]), 1);
  // 中间有洞就停在洞上（洞前的章视为已完成）
  assert.equal(firstMissingChapter([1, 2, 4, 5]), 3);
  // 第 1 章都没有
  assert.equal(firstMissingChapter([2, 3]), 1);
  // 非法值忽略
  assert.equal(firstMissingChapter([1, 0, -2, 3.5, 4]), 2);
  // 1–99 全满：返回 100（超出可填上限，由调用方钳到 99）
  assert.equal(firstMissingChapter(Array.from({ length: 99 }, (_, i) => i + 1)), 100);
});

test('parseReaderReviewResult handles F_REWORK, WARN downgrades, and strict emergence keys', () => {
  const rework = parseReaderReviewResult(
    JSON.stringify({
      verdict: 'F_REWORK',
      summary: '罗医生伤势与前章断链',
      fIssues: ['L18 罗医生无伤下车，与第12章重伤昏迷矛盾'],
      fixPlan: '改由宋也与可可搀扶下车',
      emergences: [
        {
          emergence_id: 'bad id with spaces',
          summary: '雪线外出现旧信标频率',
          source_locator: 'L44',
          impact_scope: 'volume',
          initial_suggestion: 'HOLD',
        },
      ],
    }),
    '13',
  );
  assert.equal(rework.verdict, 'F_REWORK');
  assert.equal(rework.fIssues.length, 1);
  assert.equal(rework.emergences.length, 1);
  assert.equal(rework.emergences[0].emergence_id, 'badidwithspaces');
  assert.equal(rework.emergences[0].impact_scope, 'volume');
  assert.equal(rework.emergences[0].initial_suggestion, 'HOLD');

  // F_REWORK without any issues downgrades to WARN so writer isn't forced into empty rewrite
  const emptyF = parseReaderReviewResult('{"verdict":"F_REWORK","summary":"略","fIssues":[]}', '13');
  assert.equal(emptyF.verdict, 'WARN');
});

test('parseStateChangeJson and buildStateChangeMarkdown enforce consistency with check_state_change_record.py schema', () => {
  const prompt = buildStateChangePrompt({
    chapterNum: '13',
    numberedDraftLines: '1: # 第13章　雪线之外\n2: 卡车熄火停在盐道边。',
    cardMarkdown: '# 第13章　雪线之外',
    activeObjectsSummary: '- [O01] 重卡',
    chapterEmergences: [{ emergence_id: 'EM-13-01', summary: '旧信标残响' }],
  });
  assert.match(prompt, /ledger\/state_changes\/chapter-13\.md/);
  assert.match(prompt, /EM-13-01/);

  const parsed = parseStateChangeJson(
    JSON.stringify({
      statuses: {
        knowledge: '无变化',
        place_time: '无变化', // deliberately inconsistent with change below -> builder/parser fixes to 有变化
      },
      changes: [
        {
          id: 'SC-13-01',
          category: 'place_time',
          description: '重卡在盐道外围抛锚 | 停靠检修',
          line: 999, // out of range -> clamped to maxLineCount=12
        },
      ],
      dispositions: [
        {
          emergence_id: 'EM-13-01',
          kind: '状态变化',
          target: 'NONEXISTENT', // invalid target -> falls back to SC-13-01
          reason: '已落入本章状态条目',
          owner: '规划席',
        },
      ],
    }),
    '13',
    12,
  );
  assert.equal(parsed.statuses.place_time, '有变化');
  assert.equal(parsed.changes[0].line, 12);
  assert.ok(!parsed.changes[0].description.includes('|'));

  const sha = 'a'.repeat(64);
  const md = buildStateChangeMarkdown({
    chapterNum: '13',
    proseRelPath: 'manuscript/第一卷/第13章.md',
    proseSha256: sha,
    cardRelPath: 'outline/章节卡/第13章.md',
    cardSha256: sha,
    parsed,
    chapterEmergences: [{ emergence_id: 'EM-13-01', summary: '旧信标残响' }],
    checkedAtIso: '2026-12-15T18:00:00Z',
  });
  assert.match(md, /<!-- state-change-metadata \{.*"chapter_id":"13".*"record_check_status":"verified"/);
  assert.match(md, /\| place_time \| 有变化 \|/);
  assert.match(md, /\| SC-13-01 \| place_time \| .* \| L12 \| 已核实 \|/);
  assert.match(md, /\| EM-13-01 \| 状态变化 \| SC-13-01 \|/);
  assert.match(md, /正文→记录.*记录→正文/);
  assert.match(md, /结论：已核实/);
});

test('findCrossChapterNgramOverlaps detects 12-char sentence reuse across sibling chapters', () => {
  const overlaps = findCrossChapterNgramOverlaps(
    '# 第13章　雪线\n\n冷风顺着门缝往驾驶室里钻，像一把钝锯子来回拉扯铁皮。',
    [
      { file: '第11章.md', text: '# 第11章\n\n冷风顺着门缝往驾驶室里钻，她把袖口勒紧。' },
      { file: '第12章.md', text: '# 第12章\n\n红砖院大门轰然倒塌。' },
    ],
    12,
  );
  assert.equal(overlaps.length, 1);
  assert.equal(overlaps[0].otherFile, '第11章.md');
  assert.ok(overlaps[0].count >= 1);
});

test('openAiThinkingParams maps depth to real provider params with reserved thinking budget (probe-verified 2026-12-16)', () => {
  // 智谱：enabled/disabled 二值 + 思考余量常备（glm 默认自带深度推理，撤参数也吃预算）
  assert.deepEqual(
    openAiThinkingParams('https://open.bigmodel.cn/api/coding/paas/v4', 'LOW'),
    { params: { thinking: { type: 'disabled' } }, extraMaxTokens: 12288 },
  );
  assert.deepEqual(
    openAiThinkingParams('https://open.bigmodel.cn/api/coding/paas/v4', 'HIGH'),
    { params: { thinking: { type: 'enabled' } }, extraMaxTokens: 12288 },
  );
  // 降级重试撤掉显式推理参数后，思考余量仍然保留
  assert.deepEqual(
    openAiThinkingParams('https://open.bigmodel.cn/api/coding/paas/v4'),
    { params: { thinking: { type: 'enabled' } }, extraMaxTokens: 12288 },
  );
  // agnes：reasoning_effort，LOW＝不下发（默认不推理，无需余量）
  assert.deepEqual(openAiThinkingParams('https://apihub.agnes-ai.com/v1', 'LOW'), {
    params: {},
    extraMaxTokens: 0,
  });
  assert.deepEqual(
    openAiThinkingParams('https://apihub.agnes-ai.com/v1', 'MEDIUM'),
    { params: { reasoning_effort: 'medium' }, extraMaxTokens: 8192 },
  );
  assert.deepEqual(
    openAiThinkingParams('https://apihub.agnes-ai.com/v1', 'XHIGH'),
    { params: { reasoning_effort: 'high' }, extraMaxTokens: 8192 },
  );
  // 未验证接口：不下发（宁缺勿炸）
  assert.deepEqual(openAiThinkingParams('https://api.example.com/v1', 'HIGH'), {
    params: {},
    extraMaxTokens: 0,
  });
});

test('pickPreviousFacts picks the previous chapter by fact-id number, not array order (rework out-of-order safe)', () => {
  // 真实事故形态：第 14 章返工补录后 F015 排在 F014 前——按数组末尾取会拿错「上一章」
  const facts = [
    { fact_id: 'F012', claim: '第十二章事实', status: 'accepted_fact' },
    { fact_id: 'F013', claim: '第十三章事实', status: 'accepted_fact' },
    { fact_id: 'F015', claim: '第十五章事实', status: 'accepted_fact' },
    { fact_id: 'F014', claim: '第十四章事实', status: 'accepted_fact' },
  ];
  // 第 16 章出卡：上一章＝15（F015），prior＝[F015, F014]
  assert.deepEqual(pickPreviousFacts(facts, 16), {
    prevFact: '第十五章事实',
    priorFactIds: ['F014', 'F015'], // 按章号升序的最近两条
  });
  // 第 15 章出卡：上一章＝14（F014），尽管它排在数组末尾之外的乱序位置
  assert.deepEqual(pickPreviousFacts(facts, 15).prevFact, '第十四章事实');
  // prior 只取章号 ≤ 14 的两条（F015 超界被排除——这正是按章号排序的意义）
  assert.deepEqual(pickPreviousFacts(facts, 15).priorFactIds, ['F013', 'F014']);
  const empty = pickPreviousFacts([], 5);
  assert.equal(empty.prevFact, '承接上一章末尾状态');
  assert.deepEqual(empty.priorFactIds, []);
});

test('normalizeStepAssign raises maxTokens cap to 98304 and keeps allowThinkingFallback (default true via resolveStepAssign)', () => {
  const base = JSON.parse(JSON.stringify(DEFAULT_RUNNER_CONFIG));
  base.writingProfiles = [
    {
      id: 'test-profile',
      name: '测试方案',
      workMode: 'standalone',
      steps: {},
      qa: { targetWordRange: '2800-3800', arcCheckpointPolicy: 'auto-calibrate', backupBeforeOverwrite: true },
    },
  ];
  base.activeWritingProfileId = 'test-profile';
  const wp = base.writingProfiles.find((p: WritingProfile) => p.id === base.activeWritingProfileId);
  if (!wp) throw new Error('测试方案未物化');
  wp.steps['draft-write'] = { profileId: base.activeProfileId, temperature: 0.8, maxTokens: 86016, thinking: 'HIGH', allowThinkingFallback: false };
  const cfg = normalizeRunnerConfig(base);
  const profile = cfg.writingProfiles.find((p: WritingProfile) => p.id === cfg.activeWritingProfileId);
  if (!profile) throw new Error('归一化后方案丢失');
  assert.equal(profile.steps['draft-write']?.maxTokens, 86016); // 32768 旧上限会静默截断质量档配置
  assert.equal(profile.steps['draft-write']?.allowThinkingFallback, false);
  const resolved = resolveStepAssign(profile, 'draft-write');
  assert.equal(resolved?.allowThinkingFallback, false);
  // 未写该字段的步骤＝默认允许（旧行为不变）
  assert.equal(resolveStepAssign(profile, 'review-blind')?.allowThinkingFallback, true);
  // 超接口上限仍被钳住
  wp.steps['draft-write'].maxTokens = 200000;
  const cfg2 = normalizeRunnerConfig(base);
  const profile2 = cfg2.writingProfiles.find((p: WritingProfile) => p.id === cfg2.activeWritingProfileId);
  assert.equal(profile2?.steps['draft-write']?.maxTokens, 98304);
});

test('网页写手自动上架：归一化后末尾补上已验证可用的写手档案，幂等，不进供应商管理区，指派不回落', () => {
  const base = JSON.parse(JSON.stringify(DEFAULT_RUNNER_CONFIG));
  const once = normalizeRunnerConfig(base);
  const web = once.llmProfiles.filter((p) => isWebWriterProfile(p));
  // 只有已验证可用的写手（登记表里 ready 的那一个）会上架，且追加在末尾、不动原有档案
  assert.equal(web.length, WEB_WRITER_REGISTRY.filter((e) => e.ready).length);
  assert.equal(web[0].id, 'web-chatgpt');
  assert.equal(web[0].modelId, 'chatgpt');
  assert.equal(once.llmProfiles[once.llmProfiles.length - 1].id, 'web-chatgpt');
  assert.equal(once.llmProfiles[0].id, 'default-writer');
  // 幂等：再归一化一次结果相同
  const twice = normalizeRunnerConfig(JSON.parse(JSON.stringify(once)));
  assert.deepEqual(twice.llmProfiles, once.llmProfiles);
  // 不进供应商管理区；磁盘上残留的 web 条目也会被丢弃
  assert.equal(Object.values(once.providers ?? {}).some((p) => p.api === 'web'), false);
  const stale = normalizeRunnerConfig({
    ...JSON.parse(JSON.stringify(once)),
    providers: {
      junk: {
        api: 'web',
        apiKeyEnv: 'CUSTOM_LLM_API_KEY',
        baseURL: 'https://chatgpt.com/',
        displayName: '残留',
        models: [{ id: 'chatgpt' }],
      },
    },
  });
  assert.equal(Object.values(stale.providers ?? {}).some((p) => p.api === 'web'), false);
  // 指派给网页写手的步骤不会被判成「悬空指派」而回落到主模型
  base.writingProfiles = [
    {
      id: 'wp-web',
      name: '网页执笔方案',
      workMode: 'standalone',
      steps: {
        'draft-write': { profileId: 'web-chatgpt', temperature: 0.8, maxTokens: 8192, thinking: 'HIGH' },
      },
      qa: { targetWordRange: '2800-3800', arcCheckpointPolicy: 'auto-calibrate', backupBeforeOverwrite: true },
    },
  ];
  base.activeWritingProfileId = 'wp-web';
  const assigned = normalizeRunnerConfig(base);
  const resolved = resolveStepLlm(assigned, 'draft-write');
  assert.equal(resolved?.llm.provider, 'web');
  assert.equal(resolved?.llm.modelId, 'chatgpt');
  assert.equal(resolved?.thinking, 'HIGH');
  // 其余步骤仍是 API 模型
  assert.notEqual(resolveStepLlm(assigned, 'review-blind')?.llm.provider, 'web');
});

test('网页写手档案归一化：密钥变量保持空串、地址取登记站点、默认名称取登记名称、反推供应商时跳过', () => {
  const llm = normalizeLlmConfig({
    provider: 'web',
    presetId: 'web-chatgpt',
    modelId: 'chatgpt',
    baseUrl: 'https://chatgpt.com/',
    apiKeyEnvVar: '',
    temperature: 0,
    maxTokens: 0,
  });
  assert.equal(llm.provider, 'web');
  assert.equal(llm.apiKeyEnvVar, '');
  // 地址走与 API 档案同一套归一化（去结尾斜杠），保证两次保存结果一致
  assert.equal(llm.baseUrl, 'https://chatgpt.com');
  assert.equal(buildDefaultProfileName(llm), '网页 ChatGPT');
  assert.deepEqual(
    Object.keys(buildProvidersFromProfiles([{ ...llm, id: 'web-chatgpt', name: '网页 ChatGPT' }])),
    [],
  );
});

test('执行台四阶段分工：网页写手显示登记名称，而不是 modelId', () => {
  const base = JSON.parse(JSON.stringify(DEFAULT_RUNNER_CONFIG));
  base.writingProfiles = [
    {
      id: 'wp-web2',
      name: '网页执笔方案',
      workMode: 'standalone',
      steps: {
        'draft-write': { profileId: 'web-chatgpt', temperature: 0.8, maxTokens: 8192, thinking: 'HIGH' },
      },
      qa: { targetWordRange: '2800-3800', arcCheckpointPolicy: 'auto-calibrate', backupBeforeOverwrite: true },
    },
  ];
  base.activeWritingProfileId = 'wp-web2';
  const summary = stageModelSummaries(normalizeRunnerConfig(base));
  assert.ok(summary.draft.includes('网页 ChatGPT'));
  assert.equal(summary.draft.includes('chatgpt'), false);
});

test('网页写手自动上架不占 20 条 API 档案额度，且不会与已有档案撞 id', () => {
  const many = JSON.parse(JSON.stringify(DEFAULT_RUNNER_CONFIG));
  many.llmProfiles = Array.from({ length: 22 }, (_, i) => ({
    ...DEFAULT_RUNNER_CONFIG.llmProfiles[0],
    id: `api-${i + 1}`,
    name: `API ${i + 1}`,
    modelId: `m${i + 1}`,
  }));
  const cfg = normalizeRunnerConfig(many);
  // API 档案仍只留 20 条；网页写手照常上架，不占这个额度
  assert.equal(cfg.llmProfiles.filter((p) => p.provider !== 'web').length, 20);
  assert.equal(cfg.llmProfiles.filter(isWebWriterProfile).length, 1);
  // 已有 API 档案占了 web-chatgpt 这个 id：自动上架的网页档案换 id，全库 id 不重复
  const clash = JSON.parse(JSON.stringify(DEFAULT_RUNNER_CONFIG));
  clash.llmProfiles = [{ ...DEFAULT_RUNNER_CONFIG.llmProfiles[0], id: 'web-chatgpt', name: '冒名的 API 档案' }];
  const cfg2 = normalizeRunnerConfig(clash);
  const ids = cfg2.llmProfiles.map((p) => p.id);
  assert.equal(new Set(ids).size, ids.length);
  assert.equal(cfg2.llmProfiles.filter(isWebWriterProfile).length, 1);
  assert.notEqual(cfg2.llmProfiles.find(isWebWriterProfile)?.id, 'web-chatgpt');
  // 再归一化一次结果不变
  assert.deepEqual(normalizeRunnerConfig(JSON.parse(JSON.stringify(cfg2))).llmProfiles, cfg2.llmProfiles);
});
