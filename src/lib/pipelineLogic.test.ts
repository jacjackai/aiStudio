import test from 'node:test';
import assert from 'node:assert/strict';
import {
  applyObjectLedgerUpdates,
  buildCardGenerationPrompt,
  buildCardRevisePrompt,
  buildCardSelfReviewPrompt,
  buildChapterRange,
  buildDraftRethinkPrompt,
  buildDraftWritePrompt,
  createProfileFromPreset,
  DEFAULT_LLM_CONFIG,
  DEFAULT_RUNNER_CONFIG,
  formatLlmErrorMessage,
  formatObjectLedgerForPrompt,
  isValidApiKeyEnvVar,
  normalizeObjectLedger,
  normalizeRunnerConfig,
  parseArcMemoJson,
  parseObjectLedgerUpdatesJson,
  parseReaderReviewSummary,
  parseRethinkJson,
  resolveProfileById,
  resolveStageProfile,
  stripGlobalRedlinesForWriter,
  validateLlmBaseUrl,
} from './pipelineLogic';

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
  assert.equal(valid.thinkingLevel, 'XHIGH');
  assert.equal(valid.arcCheckpointPolicy, 'pause');
  assert.equal(valid.enableCardSelfReview, false);
  assert.equal(valid.enableRethinkRevise, false);
  assert.equal(valid.autoRetryOnVerifyFail, true);
  assert.equal(valid.backupBeforeOverwrite, false);
  assert.equal(valid.targetWordRange, '3500-4800');
  assert.equal(valid.activeProfileId, 'default-writer');
  assert.equal(valid.llmProfiles.length, 1);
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
  assert.equal(clamped.thinkingLevel, DEFAULT_RUNNER_CONFIG.thinkingLevel);
  assert.equal(clamped.enableCardSelfReview, true);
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

test('multi-profile config supports creating multiple models and switching active writer/planner', () => {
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
    stageModels: {
      arc: third.id,
      card: second.id,
      draft: first.id,
      reviewLedger: third.id,
    },
  });
  assert.equal(cfg.llmProfiles.length, 3);
  assert.equal(cfg.workMode, 'standalone');
  assert.equal(cfg.activeProfileId, first.id);
  assert.equal(cfg.plannerProfileId, second.id);
  assert.equal(cfg.llm.modelId, 'glm-4.7');
  assert.equal(resolveProfileById(cfg, cfg.activeProfileId).name, '智谱主写手');
  assert.equal(resolveStageProfile(cfg, 'arc').presetId, 'gemini');
  assert.equal(resolveStageProfile(cfg, 'card').name, 'DeepSeek 逻辑写手');
  assert.equal(resolveStageProfile(cfg, 'draft').name, '智谱主写手');
  assert.equal(resolveStageProfile(cfg, 'reviewLedger').presetId, 'gemini');

  const singleModelCfg = normalizeRunnerConfig({
    llmProfiles: [first],
    activeProfileId: first.id,
    stageModels: { arc: 'nonexistent', card: 'nonexistent' },
  });
  assert.equal(singleModelCfg.workMode, 'collaborative');
  assert.equal(resolveStageProfile(singleModelCfg, 'arc').id, first.id);
  assert.equal(resolveStageProfile(singleModelCfg, 'card').id, first.id);
  assert.equal(resolveStageProfile(singleModelCfg, 'draft').id, first.id);
  assert.equal(resolveStageProfile(singleModelCfg, 'reviewLedger').id, first.id);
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
    priorFactIds: ['F011'],
    activeObjectsSummary: '- [O03] 半截金属管',
  });
  assert.match(cardPrompt, /\[O03\] 半截金属管/);
  assert.match(cardPrompt, /严禁写进非 POV 角色的内心活动/);
  assert.match(cardPrompt, /1\. 全书常驻：〈废名旧名清单〉/);
  assert.match(cardPrompt, /严禁自行把它替换成具体名字/);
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
  });
  assert.match(cardRevisePrompt, /红线段第 1 行「全书常驻：…」整行按原文保留/);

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
    targetWordRange: '2800-3800',
    absentKeywords: ['罗医生'],
    activeObjectsSummary: '- [O03] 半截金属管',
  });
  assert.match(draftPrompt, /第 12 章/);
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

test('PIPELINE_STAGE_STEPS covers all 4 macro stages with contiguous 0..33 step indices', async () => {
  const { PIPELINE_STAGE_STEPS } = await import('./pipelineLogic');
  assert.equal(PIPELINE_STAGE_STEPS.length, 34);
  PIPELINE_STAGE_STEPS.forEach((step, idx) => {
    assert.equal(step.no, idx);
    assert.ok(step.title.trim().length > 0);
    assert.ok(step.detail.trim().length > 0);
  });
  const counts = new Map<string, number>();
  for (const step of PIPELINE_STAGE_STEPS) {
    counts.set(step.stage, (counts.get(step.stage) ?? 0) + 1);
  }
  assert.equal(counts.get('arc'), 7);
  assert.equal(counts.get('card'), 15);
  assert.equal(counts.get('draft'), 8);
  assert.equal(counts.get('reviewLedger'), 4);
});

