import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import {
  applyAuthorRedlinesToSkeleton,
  applyObjectLedgerUpdates,
  AUTHOR_REDLINES_DEFAULT_REL,
  buildCardGenerationPrompt,
  buildCardDependenciesLine,
  pinCardDependenciesLine,
  buildCardRevisePrompt,
  buildDraftRevisePrompt,
  buildCardSelfReviewPrompt,
  buildChapterRange,
  buildCharacterCardPrompt,
  characterCardFileName,
  buildDialogueReviewPrompt,
  buildDraftRethinkPrompt,
  buildDraftWritePrompt,
  buildStateChangeMarkdown,
  buildStandaloneReaderReviewPrompt,
  buildStateChangePrompt,
  callJsonStepWithRetry,
  callWholeTextStepWithRewrite,
  describeCutOff,
  ensureCardConstantsLine,
  isOutputCapFinish,
  normalizeCardTitleLine,
  normalizeDraftText,
  normalizeQuoteMarks,
  stripCardHtmlComments,
  stripMarkdownFence,
  stripObjectCodeTokens,
  stripBeforeTitle,
  stripSummaryShell,
  canonicalJson,
  CARD_TEMPLATE_REL,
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
  normalizeCardPointerLabels,
  normalizeLlmConfig,
  normalizeObjectLedger,
  normalizeRunnerConfig,
  openAiThinkingParams,
  parseCharacterCardReply,
  validateCharacterCard,
  parseArcMemoJson,
  parseAuthorRedlines,
  parseDialogueReviewJson,
  resolveStepAssign,
  resolveStepLlm,
  stageModelSummaries,
  parseObjectLedgerUpdatesJson,
  parseReaderReviewResult,
  parseCardTemplate,
  parseReaderReviewSummary,
  parseRethinkJson,
  parseStateChangeJson,
  pickPreviousFacts,
  readPovArrangement,
  resolveAuthorRedlinesSource,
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

test('parseRethinkJson parses fenced JSON responses；读不出结论时标 parseOk=false（不再是「视为通过」）', () => {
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
  assert.equal(parsed.parseOk, true);

  const emptyIssues = parseRethinkJson(
    '{"needsRevise": true, "summary": "ok", "issues": [], "plan": ""}',
  );
  assert.equal(emptyIssues.needsRevise, false);
  assert.equal(emptyIssues.parseOk, true);

  // 模型用大白话回「不用改」＝没按约定交结论：parseOk=false，总评里明说，不再伪装成通过
  const plain = parseRethinkJson('初稿通顺，可直接保留。');
  assert.equal(plain.needsRevise, false);
  assert.equal(plain.parseOk, false);
  assert.match(plain.summary, /没解析出结论/);
  assert.match(plain.summary, /初稿通顺/);

  // 结论写到一半被输出额度截断（2026-12-19 副本真跑实证：反省推理烧到 15550 令牌，结论只剩半截）
  const cutTail = parseRethinkJson('{"needsRevise": true, "summary": "单视角有两处越界', );
  assert.equal(cutTail.parseOk, false);
  const cutNested = parseRethinkJson(
    '{"needsRevise": true, "summary": "要改", "issues": ["A", "B"], "plan": {"first": {"step": 1}',
  );
  assert.equal(cutNested.parseOk, false);
  assert.equal(parseRethinkJson('').parseOk, false);
});

test('callJsonStepWithRetry：结论读不出来就再叫一次，最多两次；两次都没有返回 null 交调用方拦停', async () => {
  const ok = '{"needsRevise": false, "summary": "过关", "issues": []}';
  const bad = '{"needsRevise": true, "summary": "被截断';
  // 第一次就交出结论：只叫一次
  let calls1 = 0;
  const first = await callJsonStepWithRetry(
    async () => { calls1 += 1; return ok; },
    parseRethinkJson,
  );
  assert.equal(calls1, 1);
  assert.equal(first.attempts, 1);
  assert.equal(first.parsed?.summary, '过关');
  assert.equal(first.failedRaw.length, 0);
  // 第一次被截断、第二次交出结论：叫两次，拿第二次的，第一次的回话开头留档
  const replies = [bad, ok];
  let calls2 = 0;
  const second = await callJsonStepWithRetry(
    async () => { calls2 += 1; return replies[calls2 - 1]; },
    parseRethinkJson,
  );
  assert.equal(calls2, 2);
  assert.equal(second.attempts, 2);
  assert.equal(second.parsed?.summary, '过关');
  assert.deepEqual(second.failedRaw, [bad]);
  // 两次都被截断：parsed=null（调用方据此把这一章拦下待复核），不再叫第三次
  let calls3 = 0;
  const both = await callJsonStepWithRetry(
    async () => { calls3 += 1; return bad; },
    parseRethinkJson,
  );
  assert.equal(calls3, 2);
  assert.equal(both.parsed, null);
  assert.equal(both.attempts, 2);
  assert.equal(both.failedRaw.length, 2);
});

test('normalizeQuoteMarks：引号体例由代码统一（作者 2026-12-20 定）——弯引号直接换，直引号按嵌套深度配对，引文里再套用『』', () => {
  // 弯双引号有方向，直接换
  assert.equal(normalizeQuoteMarks('他说“别动”。'), '他说「别动」。');
  // 英文直引号按出现次序配对
  assert.equal(
    normalizeQuoteMarks('"给冷链箱续上。"何欢说，"能稳住几分钟？"'),
    '「给冷链箱续上。」何欢说，「能稳住几分钟？」',
  );
  // 「」里再出现引号＝内层，换『』
  assert.equal(normalizeQuoteMarks('「他说“嗨”就跑了」'), '「他说『嗨』就跑了」');
  assert.equal(normalizeQuoteMarks('「外头喊道"回来！"」'), '「外头喊道『回来！』」');
  // 弯单引号换内层『』
  assert.equal(normalizeQuoteMarks('她心里念着‘快走’。'), '她心里念着『快走』。');
  // 混用也照配对走
  assert.equal(normalizeQuoteMarks('“一”和"二"'), '「一」和「二」');
  // 原有「」也要计入深度：直引号出现在「」里＝内层
  assert.equal(normalizeQuoteMarks('「外面」里"直接"说'), '「外面」里「直接」说');
  // 配不成对的（半截稿断在引号上）不硬造右半边——留给机检的「不配对」去拦
  assert.equal(normalizeQuoteMarks('他开口："还没说完'), '他开口：「还没说完');
  // 纯 ASCII 单引号不动（英文所有格/缩写不是引号体例问题）
  assert.equal(normalizeQuoteMarks("it's fine"), "it's fine");
});

test('normalizeCardTitleLine／stripCardHtmlComments／ensureCardConstantsLine：卡面三样杂务由代码统一（作者 2026-12-20 定）', () => {
  // 标题行：剥掉模型自带的「第N章」与尖括号，前缀按本章重建，尾注保留
  assert.equal(
    normalizeCardTitleLine('# 第13章　雪线之外\n\n正文', '13'),
    '# 第13章　雪线之外\n\n正文',
  );
  assert.equal(
    normalizeCardTitleLine('# 13章 雪线之外\n\n正文', '13'),
    '# 第13章　雪线之外\n\n正文',
  );
  assert.equal(
    normalizeCardTitleLine('# 〈雪线之外〉（暂定）\n\n正文', '13'),
    '# 第13章　雪线之外（暂定）\n\n正文',
  );
  // 一行标题都没有：补占位行
  assert.equal(normalizeCardTitleLine('正文直接开始', '13'), '# 第13章　未定标题\n\n正文直接开始');
  // 注释清光：模板头注、分段标记、多余的机器标记都删，连续空行并掉
  assert.equal(
    stripCardHtmlComments('<!-- 头注 -->\n# 第13章　雪线之外\n\n<!-- section: x -->\n<!-- planning-dependencies: {} -->\n\n\n正文'),
    '# 第13章　雪线之外\n\n正文',
  );
  // 红线第 1 行漏写：补占位行，其余编号行顺延
  assert.equal(
    ensureCardConstantsLine('## 红线（≤4 行）\n\n1. 本章专属：不写遗言\n2. 血腥点到为止'),
    '## 红线（≤4 行）\n\n1. 全书常驻：〈废名旧名清单〉\n2. 本章专属：不写遗言\n3. 血腥点到为止',
  );
  // 红线第 1 行在：原样不动
  assert.equal(
    ensureCardConstantsLine('## 红线（≤4 行）\n\n1. 全书常驻：〈废名旧名清单〉\n2. 本章专属：不写遗言'),
    '## 红线（≤4 行）\n\n1. 全书常驻：〈废名旧名清单〉\n2. 本章专属：不写遗言',
  );
});

test('normalizeDraftText：正文杂务由代码统一——标题前缀重建、引号换、注释删、独立成行的章号标题删、文末「全文完」删', () => {
  // 标题前缀按本章重建（模型写成「13章」或忘了 # 都兜住）
  assert.equal(normalizeDraftText('# 13章 雪线之外\n\n正文', '13'), '# 第13章　雪线之外\n\n正文');
  assert.equal(normalizeDraftText('雪线之外\n\n正文', '13'), '# 第13章　雪线之外\n\n正文');
  // 引号统一顺带完成
  assert.equal(normalizeDraftText('# 雪\n\n"来。"', '13'), '# 第13章　雪\n\n「来。」');
  // 注释删
  assert.equal(normalizeDraftText('# 雪\n<!-- 注释 -->\n正文', '13'), '# 第13章　雪\n正文');
  // 第一行之外独立成行的章号标题删（模型爱在结尾再挂一次）；句子里的「第十三章」不动
  assert.equal(
    normalizeDraftText('# 雪\n\n正文一\n\n第13章\n', '13'),
    '# 第13章　雪\n\n正文一',
  );
  assert.equal(normalizeDraftText('# 雪\n\n她想起第十三章的事', '13'), '# 第13章　雪\n\n她想起第十三章的事');
  // 文末「全文完」删（真稿末尾常挂着换行，得先掐尾空白再认）
  assert.equal(normalizeDraftText('# 雪\n\n正文\n\n全文完', '13'), '# 第13章　雪\n\n正文');
  assert.equal(normalizeDraftText('# 雪\n\n正文\n\n全文完\n', '13'), '# 第13章　雪\n\n正文');
  // 首行是长句（不是标题）时不冒充标题，补占位行
  assert.equal(
    normalizeDraftText('雪下了一夜，风把帐篷布吹得哗啦响，谁也没睡着。', '13'),
    '# 第13章　未定标题\n\n雪下了一夜，风把帐篷布吹得哗啦响，谁也没睡着。',
  );
});

test('stripSummaryShell：事实摘要的外壳由代码剥掉——「摘要：」头、成对引号，只剥一层', () => {
  assert.equal(stripSummaryShell('摘要：何欢接过了医疗担子。'), '何欢接过了医疗担子。');
  assert.equal(stripSummaryShell('「何欢接过了医疗担子。」'), '何欢接过了医疗担子。');
  assert.equal(stripSummaryShell('"何欢接过了医疗担子。"'), '何欢接过了医疗担子。');
  assert.equal(stripSummaryShell('  第13章摘要：何欢接过了医疗担子。  '), '何欢接过了医疗担子。');
  // 摘要正文里自己的引号不动（只剥首尾一层）
  assert.equal(stripSummaryShell('何欢说了「走吧」，众人上车。'), '何欢说了「走吧」，众人上车。');
});

test('stripMarkdownFence／stripBeforeTitle／stripObjectCodeTokens：回话外壳与机器代号由代码剥掉（作者 2026-12-20 定）', () => {
  // 代码栅栏：成对包裹才剥，不成对不动
  assert.equal(stripMarkdownFence('```markdown\n# 第13章　雪\n\n正文\n```'), '# 第13章　雪\n\n正文');
  assert.equal(stripMarkdownFence('```\n内容\n```'), '内容');
  assert.equal(stripMarkdownFence('```markdown\n只有头没有尾'), '```markdown\n只有头没有尾');
  assert.equal(stripMarkdownFence('# 雪\n\n正文'), '# 雪\n\n正文');
  // 标题前客套话：从第一行 # 标题起算；没有标题行退 null 交调用方兜底
  assert.equal(
    stripBeforeTitle('好的，以下是本章内容：\n\n# 第13章　雪\n\n正文'),
    '# 第13章　雪\n\n正文',
  );
  assert.equal(stripBeforeTitle('没有标题的正文'), null);
  // 账本代号：〔O03〕、[O03]、（O03）、裸 O03 都剥；「编号O03」连带「编号」剥；名字本体与普通词不动
  assert.equal(stripObjectCodeTokens('〔O03〕黄铜扳手随葬'), '黄铜扳手随葬');
  assert.equal(stripObjectCodeTokens('[O03] 半截金属管'), '半截金属管');
  assert.equal(stripObjectCodeTokens('编号O03的金属管'), '的金属管');
  assert.equal(stripObjectCodeTokens('扳手（O07）入土'), '扳手入土');
  assert.equal(stripObjectCodeTokens('血型底册 O06 留在铁盒旁'), '血型底册留在铁盒旁');
  assert.equal(stripObjectCodeTokens('XO03X 不是代号，不动'), 'XO03X 不是代号，不动');
  assert.equal(stripObjectCodeTokens('甲物件、、乙物件'), '甲物件、乙物件');
});

test('normalizeDraftText：客套话与代码栅栏也由代码兜（2026-12-20 二轮）——栅栏剥壳、标题行当锚、标题之前的一律删', () => {
  // 整份裹在代码块里
  assert.equal(
    normalizeDraftText('```markdown\n# 13章 雪\n\n正文\n```', '13'),
    '# 第13章　雪\n\n正文',
  );
  // 正文前有客套话：标题行当锚，之前的一律删（不再把客套话挤进正文、也不再补「未定标题」）
  assert.equal(
    normalizeDraftText('好的，以下是微调后的正文：\n\n# 第13章　雪\n\n正文', '13'),
    '# 第13章　雪\n\n正文',
  );
  // 客套话里带 ### 小标题也不带偏（锚只认单 # 的标题行）
  assert.equal(
    normalizeDraftText('### 微调说明\n都改好了。\n\n# 第13章　雪\n\n正文', '13'),
    '# 第13章　雪\n\n正文',
  );
  // 没有标题行时才走兜底
  assert.equal(
    normalizeDraftText('好的，以下是正文：雪下了一夜。', '13'),
    '# 第13章　未定标题\n\n好的，以下是正文：雪下了一夜。',
  );
});

test('isOutputCapFinish：只有接口明说「写到输出上限才停」才算掐断（三家接口的三种说法）', () => {
  assert.equal(isOutputCapFinish('length'), true); // OpenAI 兼容口
  assert.equal(isOutputCapFinish('MAX_TOKENS'), true); // Gemini
  assert.equal(isOutputCapFinish('max_tokens'), true); // Anthropic
  assert.equal(isOutputCapFinish(' length '), true); // 大小写与首尾空白都认
  // 正常收尾、拒答、没给：都不算
  for (const reason of ['stop', 'STOP', 'end_turn', 'content_filter', 'SAFETY', '', null, undefined]) {
    assert.equal(isOutputCapFinish(reason), false, String(reason));
  }
});

test('describeCutOff：半截稿断在哪儿要留痕（去空白字数＋末尾一小段）', () => {
  assert.equal(
    describeCutOff('  第一行\n\n第二行写到一半就  '),
    '共 11 字，末尾「第一行 第二行写到一半就」',
  );
});

test('callWholeTextStepWithRewrite：执笔被输出上限掐断＝半截稿不落盘、原样再叫一次；两次都被掐断返回 null 交调用方拦停', async () => {
  const whole = { text: '完整的一章', truncated: false };
  const half = { text: '写到一半', truncated: true };
  // 没被掐断：只叫一次
  let calls1 = 0;
  const first = await callWholeTextStepWithRewrite(async () => {
    calls1 += 1;
    return whole;
  });
  assert.equal(calls1, 1);
  assert.equal(first.attempts, 1);
  assert.equal(first.reply, whole);
  assert.deepEqual(first.cutOffs, []);
  // 第一次被掐断、第二次完整：叫两次，交回第二次的；第一次断在哪儿留档
  const replies = [half, whole];
  let calls2 = 0;
  const second = await callWholeTextStepWithRewrite(async () => {
    calls2 += 1;
    return replies[calls2 - 1];
  });
  assert.equal(calls2, 2);
  assert.equal(second.attempts, 2);
  assert.equal(second.reply, whole);
  assert.deepEqual(second.cutOffs, ['共 4 字，末尾「写到一半」']);
  // 两次都被掐断：reply=null（调用方据此把这一章拦下待复核），不再叫第三次，半截稿不交出去
  let calls3 = 0;
  const both = await callWholeTextStepWithRewrite(async () => {
    calls3 += 1;
    return half;
  });
  assert.equal(calls3, 2);
  assert.equal(both.reply, null);
  assert.equal(both.attempts, 2);
  assert.equal(both.cutOffs.length, 2);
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

// 测试用书目：与 001 同名同卷，另备一本别的书验证「提示词跟着项目走」
const BOOK_001 = {
  title: '空心纪元',
  volumeName: '第一卷',
  genre: '女频 · 科幻末世 · 悬疑推理 · 群像无 CP',
  era: '2526 年',
  volumePlanRel: 'outline/第一卷规划.md',
};

test('upgraded card, self-review, draft, and rethink prompts follow the card POV arrangement, syntax voice, and object tracking', () => {
  // 出卡用的卡模板是编排器自己的文件（作者 2026-12-19：步骤不调用任何技能，模板统一放 system/templates/）——
  // 出卡提示词不读任何技能文件，读的是这个文件里的三段
  const repoRoot = new URL('../../', import.meta.url);
  const readSkill = (rel: string) =>
    readFileSync(fileURLToPath(new URL(rel, repoRoot)), 'utf-8');
  const cardTemplate = parseCardTemplate(readSkill(CARD_TEMPLATE_REL));
  assert.match(cardTemplate.cardTemplateRules, /本卡不设翻页钩/);
  // 2026-12-20 按作者令去掉对出卡模型没用的说明：跑脚本、查校验、文件自述、验收术语、写给规划席事后用的一条
  // （「红线第 1 行由 prefill 脚本自动填」这句留着——它告诉模型那一行别手填）
  for (const gone of ['check_dispatch.py', 'chapter_pipeline.sh', '唯一规范卡模板。\n产出方', '验收同级核', '不替写手堵死好点子', '定义见下方']) {
    const whole = [cardTemplate.plannerCardRules, cardTemplate.cardTemplateRules, cardTemplate.cardTemplateSkeleton].join('\n');
    assert.ok(!whole.includes(gone), `模板里还留着「${gone}」`);
  }
  // 骨架的四个必需段与资料指针原样在
  for (const heading of ['## 梗概', '## 出场', '## 红线', '## 执行边界与创作自由', '**世界观锚点**', '**资料指针**']) {
    assert.ok(cardTemplate.cardTemplateSkeleton.includes(heading), `模板骨架缺 ${heading}`);
  }

  const cardPrompt = buildCardGenerationPrompt({
    book: BOOK_001,
    planVersion: 2,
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
    sourcePaths: ['人物卡目录＝projects/demo/characters/'],
    authorRedlines: ['不得出现狗', '不写闪回'],
    ...cardTemplate,
  });
  assert.match(cardPrompt, /\[O03\] 半截金属管/);
  // 作者红线文件：条目拼进骨架红线段，取代模板自带的示例行，其后编号顺延（标题 2026-12-20 去「已拼进…」自述）
  assert.match(cardPrompt, /## 全书常驻红线/);
  assert.match(cardPrompt, /2\. 不得出现狗\n3\. 不写闪回\n4\. 本章专属/);
  assert.doesNotMatch(cardPrompt, /\n2\. 无色情描写\n/);
  // 现行真源路径喂给出卡模型（资料指针不再靠猜路径；路径自述句 2026-12-20 改为选填指令）
  assert.match(cardPrompt, /人物卡目录＝projects\/demo\/characters\//);
  assert.match(cardPrompt, /资料指针从以下路径中按用途选填/);
  // 模板头注之后的维护脚注不喂（喂了会把现行规划误写成「旧版」）
  assert.doesNotMatch(cardPrompt, /旧派工单六节制已退役/);
  // 出卡照真源拼装：模板（出卡规矩＋骨架）与规划师两节条款原文进提示词（标题 2026-12-20 去自述）
  assert.match(cardPrompt, /## 卡模板\n按以下卡面内容与格式规则生成章节卡/);
  assert.match(cardPrompt, /章节卡标准结构/);
  assert.match(cardPrompt, /规划铁律/);
  assert.match(cardPrompt, /本卡约束分三类/);
  // 按节取：读什么、校验命令、自省五问是席位会话的事，不进出卡提示词
  assert.doesNotMatch(cardPrompt, /出卡前读什么|出卡校验命令|卡面自省五问/);
  // 不再是代码里手抄的那套清单骨架与字数带
  assert.doesNotMatch(cardPrompt, /严格按下面的骨架书写|160—240/);
  // 模板里的填写指引不进卡（真跑第 13 章时模型把「抄…正向样例」原句写进了世界观锚点）
  assert.match(cardPrompt, /## 模板填写说明不进卡/);
  // 骨架的标题行按本章填实，模板里的示例占位值不进提示词；机器标记行整行不给模型（程序写回，2026-12-20 定）
  assert.match(cardPrompt, /# 第12章　〈工作标题〉/);
  assert.doesNotMatch(cardPrompt, /planning-dependencies/);
  assert.doesNotMatch(cardPrompt, /"plan_version":1/);
  // 物件要求降为一句话：交代去向与结果即可——揉进梗概或红线，不单列清单；账本代号由代码剥掉
  // （真跑第 13 章时 agnes 版照旧写法在卡上单列了一块带 O 编号的「物件去向」，2026-12-20 改代码统一）
  assert.match(cardPrompt, /不单列物件清单、不写成逐步动作清单/);
  assert.doesNotMatch(cardPrompt, /卡面不出现账本编号/);
  assert.match(cardPrompt, /卡是给写手读的故事指令，不是对账单/);
  assert.match(cardPrompt, /严禁写进他们的内心活动/);
  // 视角安排四选一写在出场栏第一行；默认单视角，确有必要才用另外三种（作者 2026-12-18「干」）
  assert.match(cardPrompt, /出场栏第一行写明本章视角安排/);
  for (const option of ['视角安排：单视角`', '视角安排：单视角跨场景`', '视角安排：按场景切换（场1 人物甲／场2 人物乙）`', '视角安排：客观视角`']) {
    assert.ok(cardPrompt.includes(option), `出卡提示词缺选项 ${option}`);
  }
  assert.match(cardPrompt, /默认用单视角/);
  assert.match(cardPrompt, /越视角泄底/);
  // 首现新人物：该立卡的正常列入（第 21 步自动立卡），过场路人由规划师标「（不立卡）」
  // （「系统会自动立卡」的流程自述 2026-12-20 按作者令删——筛选标准保留）
  assert.match(cardPrompt, /正常列入出场栏/);
  assert.doesNotMatch(cardPrompt, /系统会自动给他立人物卡/);
  assert.match(cardPrompt, /（不立卡）/);
  // 骨架里红线第 1 行的占位照旧保留，但怎么填不再交代（程序按配置写死＋覆盖，2026-12-20 定）
  assert.match(cardPrompt, /1\. 全书常驻：〈废名旧名清单〉/);
  assert.doesNotMatch(cardPrompt, /严禁自行把它替换成具体名字/);
  // 出卡喂料带在场人物卡全文（人物状态衔接参考）
  assert.match(cardPrompt, /在场人物档案全文/);
  assert.match(cardPrompt, /左前臂缝合后吊在三角巾内/);
  // 出卡喂料带近几章脉络（看见最近几步棋，防重复设梗）
  assert.match(cardPrompt, /近几章脉络/);
  assert.match(cardPrompt, /第11章　两路险着｜场景发动机：双线并进/);
  // 未检出在场人物时给兜底指引，不留空白段
  const fallbackPrompt = buildCardGenerationPrompt({
    book: BOOK_001,
    planVersion: 2,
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
    sourcePaths: [],
    authorRedlines: [],
    ...cardTemplate,
  });
  assert.match(fallbackPrompt, /未检出明确在场人物/);
  // 没有红线文件（或作者一条也不写）时，骨架红线段保持模板原样
  assert.match(fallbackPrompt, /1\. 全书常驻：〈废名旧名清单〉\n2\. 本章专属/);
  assert.doesNotMatch(fallbackPrompt, /## 作者红线/);
  // 卡模板自带的「无色情描写」已按作者令删掉（2026-12-18）；搬进编排器的这两块里同样没有这一行，
  // 提示词里也不替模板做任何遮掩
  assert.doesNotMatch(cardTemplate.cardTemplateRules + cardTemplate.cardTemplateSkeleton, /无色情描写/);
  assert.doesNotMatch(fallbackPrompt, /无色情描写/);
  // 作者红线：一行的说明与空行忽略、列表符容错、去重；条目插在「本章专属」前，其后编号顺延
  assert.deepEqual(
    parseAuthorRedlines('# 说明\n\n不得出现狗\n- 不写闪回\n1. 不写狗\n不得出现狗\n'),
    ['不得出现狗', '不写闪回', '不写狗'],
  );
  assert.equal(
    applyAuthorRedlinesToSkeleton('## 红线（≤4 行）\n\n1. 全书常驻：X\n2. 本章专属：Y', ['A', 'B']),
    '## 红线（≤4 行）\n\n1. 全书常驻：X\n2. A\n3. B\n4. 本章专属：Y',
  );
  // 骨架红线段里若还夹着别的常驻行，换成作者条目
  assert.equal(
    applyAuthorRedlinesToSkeleton('## 红线\n\n1. 全书常驻：X\n2. 别的常驻行\n3. 本章专属：Y', ['A']),
    '## 红线\n\n1. 全书常驻：X\n2. A\n3. 本章专属：Y',
  );
  const bareSkeleton = '## 红线\n\n1. 全书常驻：X\n2. 本章专属：Y';
  assert.equal(applyAuthorRedlinesToSkeleton(bareSkeleton, []), bareSkeleton);
  assert.match(fallbackPrompt, /本卷开篇，暂无前章/);
  // 作者红线文件每个项目一份：系统层默认模板在仓库里；项目里没有才照它生成，已有的一字不动
  const redlinesDefault = readSkill(AUTHOR_REDLINES_DEFAULT_REL);
  // 系统默认模板一条常驻红线也不带（作者令：不替作者预设红线）
  assert.deepEqual(parseAuthorRedlines(redlinesDefault), []);
  assert.deepEqual(resolveAuthorRedlinesSource('不得出现狗\n', redlinesDefault), {
    text: '不得出现狗\n',
    provision: null,
  });
  // 空文件＝作者一条红线也不加，是选择不是缺文件：照用、不生成
  assert.deepEqual(resolveAuthorRedlinesSource('', redlinesDefault), {
    text: '',
    provision: null,
  });
  assert.deepEqual(resolveAuthorRedlinesSource(null, redlinesDefault), {
    text: redlinesDefault,
    provision: redlinesDefault,
  });
  assert.deepEqual(resolveAuthorRedlinesSource(null, null), { text: '', provision: null });
  const redlineSection = cardPrompt.slice(cardPrompt.indexOf('## 红线'));
  assert.ok(!redlineSection.includes('1. 全书常驻：伊莲'));

  // 编排器自己的卡模板要齐、要像样：规划师的铁律「不写微观指令」在（「不替写手堵死好点子」是写给规划席事后用的，
  // 对出卡模型没用，2026-12-20 按作者令去掉），且不带「出卡前读什么」那类席位操作步骤；
  // 文件里不指向技能文件夹；骨架以标题行开头、只留 planning-dependencies 这一种注释
  assert.match(cardTemplate.plannerCardRules, /不写微观指令/);
  assert.doesNotMatch(cardTemplate.plannerCardRules, /出卡前读什么|出卡校验命令|卡面自省五问/);
  assert.doesNotMatch(readSkill(CARD_TEMPLATE_REL), /system\/skills\//);
  assert.match(cardTemplate.cardTemplateSkeleton, /^# 第NN章/m);
  assert.match(cardTemplate.cardTemplateSkeleton, /<!-- planning-dependencies: /);
  assert.doesNotMatch(cardTemplate.cardTemplateSkeleton, /<!--(?!\s*planning-dependencies:)/, '骨架里只许留机器元数据块这一种注释');
  // 出卡提示词原样嵌入这三段，标题不写「技能条款原文」，角色名不带技能括号
  assert.ok(cardPrompt.includes(cardTemplate.plannerCardRules));
  assert.ok(cardPrompt.includes(cardTemplate.cardTemplateRules));
  assert.doesNotMatch(cardPrompt, /技能条款|原文，节选|（novel-[a-z-]+[^）]*）/);
  // 分段标记必须独占一行：写在句子里的不算；缺哪段报哪段；文件不在报「不存在」
  assert.deepEqual(
    parseCardTemplate('头注\n<!-- section: planner-rules -->\nP\n<!-- section: template-rules -->\nR\n<!-- section: skeleton -->\nS\n'),
    { plannerCardRules: 'P', cardTemplateRules: 'R', cardTemplateSkeleton: 'S' },
  );
  // 报错说人话：缺的那段叫什么、标记行长什么样，都写出来
  assert.throws(
    () => parseCardTemplate('<!-- section: planner-rules -->\nA\n'),
    /CARD_TEMPLATE_MISSING.*「出卡规矩」（标记行 <!-- section: template-rules -->）、「卡面骨架」（标记行 <!-- section: skeleton -->）/,
  );
  assert.throws(() => parseCardTemplate('说明：用「<!-- section: … -->」分段'), /CARD_TEMPLATE_MISSING/);
  assert.throws(() => parseCardTemplate(''), /CARD_TEMPLATE_MISSING:.*不存在或是空的/);

test('卡上机检标记行由程序写回：行由程序算，盖回时抹掉模型抄走样的（含重复的），放回标题之下，其余一字不动', () => {
  const depsLine = buildCardDependenciesLine({
    chapterNum: '13',
    planVersion: 2,
    priorFactIds: ['F011', 'F012'],
    volumePlanRel: 'outline/第一卷规划.md',
  });
  assert.equal(
    depsLine,
    '<!-- planning-dependencies: {"artifact_id":"chapter-card-13","chapter":"13","plan_version":2,"dependencies_complete":true,"fact_dependencies":[{"fact_id":"F011","relation":"requires"},{"fact_id":"F012","relation":"requires"}],"dependency_audit":{"start_state":true,"core_events":true,"redlines":true,"end_state":true,"reviewed_by":"novel-chapter-planner","source_ref":"outline/第一卷规划.md 第13章"}} -->',
  );
  // 规划版本跟着账本走，不再写死 2
  assert.match(
    buildCardDependenciesLine({ chapterNum: '14', planVersion: 5, priorFactIds: [], volumePlanRel: 'p.md' }),
    /"chapter":"14","plan_version":5,"dependencies_complete":true,"fact_dependencies":\[\]/,
  );
  const wrongLine = '<!-- planning-dependencies: {"artifact_id":"chapter-card-13","chapter":"13","plan_version":3} -->';
  // 真跑见过的走样：版本号被写成 3；另有一份重复的标记行夹在卡中间
  const modelCard = [
    '# 第13章　雪线之外',
    '',
    wrongLine,
    '',
    '',
    '> 规划依据：承接上章',
    '> 场景发动机：水箱将漏',
    '',
    '## 梗概',
    '',
    wrongLine,
    '梗概正文。',
    '',
    '## 出场',
    '',
    '- 何欢——主角视角',
  ].join('\n');
  assert.equal(
    pinCardDependenciesLine(modelCard, depsLine),
    [
      '# 第13章　雪线之外',
      '',
      depsLine,
      '',
      '> 规划依据：承接上章',
      '> 场景发动机：水箱将漏',
      '',
      '## 梗概',
      '',
      '梗概正文。',
      '',
      '## 出场',
      '',
      '- 何欢——主角视角',
    ].join('\n'),
  );
  // 模型漏了标记行：照样补回标题之下
  const noMarker = pinCardDependenciesLine('# 第13章　雪线之外\n\n## 梗概\n\n正文', depsLine);
  assert.equal(noMarker, `# 第13章　雪线之外\n\n${depsLine}\n\n## 梗概\n\n正文`);
  // 首行不是标题：标记行放最前面，交给卡检去报
  assert.ok(pinCardDependenciesLine('前言\n# 第13章', depsLine).startsWith(`${depsLine}\n\n前言\n# 第13章`));
  // 提示词里给模型照抄的那行与盖回去的那行是同一行；版本跟着入参
  const base = {
    book: BOOK_001,
    chapterNum: '13',
    beatHint: '拍13',
    prevFactSummary: 'x',
    prevChapterEnding: 'y',
    worldAnchorSnippet: 'z',
    forbidNames: [],
    arcMemo: '',
    allCharacterNames: ['何欢'],
    characterProfiles: '',
    recentChapterBriefs: '',
    priorFactIds: ['F012'],
    sourcePaths: [],
    authorRedlines: [],
    ...parseCardTemplate(readSkill(CARD_TEMPLATE_REL)),
  };
  const prompt = buildCardGenerationPrompt({ ...base, planVersion: 5 });
  // 机器标记行整行不给模型（程序写回）——提示词里不该出现；盖回的行由 buildCardDependenciesLine 算
  assert.ok(
    !prompt.includes(
      buildCardDependenciesLine({
        chapterNum: '13',
        planVersion: 5,
        priorFactIds: ['F012'],
        volumePlanRel: BOOK_001.volumePlanRel,
      }),
    ),
  );
});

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
  assert.match(selfReviewPrompt, /视角安排自洽吗/);
  assert.match(selfReviewPrompt, /卡面没写视角安排的，按单视角查/);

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
  // 红线第 1 行由程序写死＋覆盖（2026-12-20 定），修卡提示词不再交代这一行怎么写
  assert.doesNotMatch(cardRevisePrompt, /整行按原文保留/);
  assert.match(cardRevisePrompt, /发车！/);
  assert.match(cardRevisePrompt, /\[O03\] 半截金属管/);
  assert.match(cardRevisePrompt, /下一拍 13 雪线之外/);

  assert.match(cardRevisePrompt, /与卡面「视角安排」不符的视角越界/);
  assert.doesNotMatch(cardRevisePrompt, /非 POV 视角越界/);

  const draftPrompt = buildDraftWritePrompt({
    book: BOOK_001,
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
  // 写法上的要求不进执笔提示词（归写完后的对话审查与反省）——作者 2026-12-19 定稿
  assert.doesNotMatch(draftPrompt, /人物声线落到句法上|危机戏短句快切|演完不再讲/);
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

  // 执笔纪律 3 缩成一句：视角按卡上写的执行，一场戏里只写视角人物的内外，别的人物只写外表和言行
  assert.match(draftPrompt, /视角按卡上写的执行/);
  assert.match(draftPrompt, /换视角就另起一段/);
  assert.doesNotMatch(draftPrompt, /单章单 POV 严守|单视角跨场景＝|客观视角＝/);

  const rethinkPrompt = buildDraftRethinkPrompt({
    chapterNum: '12',
    draftText: '正文内容',
    prevChapterEnding: '上章结尾',
    cardMarkdown: '# 第12章　大门关死',
    diagnosticSignals: ['对话形状：22轮｜润滑0｜礼貌0'],
  });
  // 写后反省六问（作者 2026-12-19：新增第 6 问「主角自己动了吗」，第 3 问补「段末旁白复述」）
  assert.match(rethinkPrompt, /写后反省六问/);
  assert.match(rethinkPrompt, /视角与卡面必满足核对/);
  assert.match(rethinkPrompt, /换视角是否换了场/);
  assert.match(rethinkPrompt, /有没有在段末又用旁白复述一遍/);
  assert.match(rethinkPrompt, /主角自己动了吗/);
  assert.match(rethinkPrompt, /对话形状：22轮/);
  // 没给对话审查结果时不出现线索板块（判据说明那句话常驻，不算板块）
  assert.doesNotMatch(rethinkPrompt, /## 对话审查线索/);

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

test('PIPELINE_STAGE_STEPS is the single 42-step source used by the settings table', async () => {
  const { PIPELINE_STAGE_STEPS, PIPELINE_STAGE_ORDER, PIPELINE_STAGE_NAMES, MODEL_STEP_CATALOG } =
    await import('./pipelineLogic');
  assert.equal(PIPELINE_STAGE_STEPS.length, 42);
  // 编号 0..41 各出现一次（3–6 幕间巡检挂在统筹段，0–2 批次初始化挂在出卡段展示）
  const nos = PIPELINE_STAGE_STEPS.map((s) => s.no).sort((a, b) => a - b);
  assert.deepEqual(nos, Array.from({ length: 42 }, (_, i) => i));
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
  assert.equal(counts.get('card'), 19);
  assert.equal(counts.get('draft'), 10);
  assert.equal(counts.get('reviewLedger'), 9);
  // 第 21 步＝新人物立卡：卡定稿（第 20 步）之后、card-only 结束判定之前（作者 2026-12-18 同意「加一行、后面顺延一号」）
  assert.equal(PIPELINE_STAGE_STEPS.find((s) => s.no === 20)?.title, '提取标题并更新章节记录');
  assert.equal(PIPELINE_STAGE_STEPS.find((s) => s.no === 21)?.stepId, 'character-card-create');
  assert.equal(PIPELINE_STAGE_STEPS.find((s) => s.no === 22)?.title, 'card-only 结束判定');
  assert.equal(PIPELINE_STAGE_STEPS.find((s) => s.stepId === 'draft-write')?.no, 25);
  // 第 28 步＝对话审查：机检定位（第 27 步）之后、写后反省（第 29 步）之前——它的线索要赶在反省定夺之前到手
  assert.equal(PIPELINE_STAGE_STEPS.find((s) => s.no === 27)?.title, '诊断三件套与接缝检查');
  assert.equal(PIPELINE_STAGE_STEPS.find((s) => s.no === 28)?.stepId, 'dialogue-review');
  assert.equal(PIPELINE_STAGE_STEPS.find((s) => s.no === 29)?.stepId, 'draft-rethink');
  assert.equal(PIPELINE_STAGE_STEPS.find((s) => s.no === 29)?.title, '写后反省六问');
  assert.equal(PIPELINE_STAGE_STEPS.find((s) => s.stepId === 'review-blind')?.no, 33);
  assert.equal(PIPELINE_STAGE_STEPS.find((s) => s.no === 41)?.title, '事件账本与 STATUS.md 归档');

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
    assert.ok(row, `目录 stepId ${id} 在 42 步表中无对应行`);
    assert.ok(row.title.trim().length > 0);
  }
});

test('第 21 步新人物立卡：提示词只给三样材料与体例样例；回复两种形态；入库前把关', () => {
  const prompt = buildCharacterCardPrompt({
    book: BOOK_001,
    name: '纳迪娅',
    chapterNum: '15',
    cardLines: ['- 纳迪娅——盐道车队调度（首现），敲车窗报人数'],
    planLines: ['| 15 | **会合**——宋也认出是盐道北段调度纳迪娅的车队呼号 |'],
    proseExcerpts: [],
    exemplarCard: '# 孙可可 · 人物卡（卷一在场·全量档案）\n\n①**想要（外在目标）**：查清登记册上的亏空。',
    forbidNames: ['伊莲'],
  });
  assert.match(prompt, /「纳迪娅」还没有人物卡/);
  assert.match(prompt, /只写一行「不立卡：<一句话理由>」/);
  assert.match(prompt, /材料没有的，这一栏写「待补」/);
  assert.match(prompt, /不许脑补身世、经历、关系、台词/);
  assert.match(prompt, /样例卡里那个人物的内容一个字都不能带进来/);
  assert.match(prompt, /废名旧名：伊莲/);
  assert.match(prompt, /### 以前各章正文里写到他的段落\n（无）/);
  assert.match(prompt, /- 纳迪娅——盐道车队调度（首现），敲车窗报人数/);
  assert.ok(
    prompt.indexOf('## 样例卡（只看体例）') < prompt.indexOf('# 孙可可 · 人物卡'),
    '样例卡在提示词末尾',
  );

  // 回复两种形态：首行「不立卡：理由」＝路人；其余＝人物卡全文
  assert.deepEqual(parseCharacterCardReply('不立卡：只出现一次的守夜人\n'), {
    kind: 'skip',
    reason: '只出现一次的守夜人',
  });
  assert.deepEqual(parseCharacterCardReply('\n不立卡： 路人\n后面不该有的话'), {
    kind: 'skip',
    reason: '路人',
  });
  assert.equal(parseCharacterCardReply('# 纳迪娅 · 人物卡\n①…').kind, 'card');

  // 入库把关
  const filler = '把车队一个不少地带到盐道北段的换水点。'.repeat(12);
  const good = `# 纳迪娅 · 人物卡（卷一在场·全量档案）\n\n①**想要（外在目标）**：${filler}\n②**怕／内在缺陷**：待补`;
  assert.equal(validateCharacterCard(good, '纳迪娅', ['伊莲']), null);
  assert.match(validateCharacterCard('', '纳迪娅', []) ?? '', /空内容/);
  assert.match(validateCharacterCard('# 纳迪娅\n太短', '纳迪娅', []) ?? '', /太短/);
  assert.match(validateCharacterCard('没有标题行\n' + filler, '纳迪娅', []) ?? '', /缺标题行/);
  assert.match(validateCharacterCard(`${good}\n③〈待填〉`, '纳迪娅', []) ?? '', /尖括号/);
  assert.match(validateCharacterCard(good.replace(/纳迪娅/g, 'X'), '纳迪娅', []) ?? '', /没有出现人物名/);
  assert.match(validateCharacterCard(`${good}\n⑥**关系**：伊莲的旧部`, '纳迪娅', ['伊莲']) ?? '', /废名：伊莲/);
  const almostAllTbd = `# 纳迪娅 · 人物卡（卷一在场·全量档案）\n${Array.from(
    { length: 8 },
    (_, i) => `⑧**栏目${i}**：待补。这一栏材料里没有写，等以后有了再补上，现在不编。`,
  ).join('\n')}`;
  assert.match(validateCharacterCard(almostAllTbd, '纳迪娅', []) ?? '', /待补/);

  // 文件名：只去路径符号与空白
  assert.equal(characterCardFileName('纳迪娅'), '纳迪娅.md');
  assert.equal(characterCardFileName('老 王/../\\x'), '老王x.md');
  assert.equal(characterCardFileName('///'), null);
});

test('第 25/28/29 步：执笔只背硬线与创作总授权；对话审查判据一句话写死在提示词里；反省六问定夺（作者 2026-12-19 定稿）', () => {
  // ── 执笔提示词：写法上的要求全部移出，只留「事前不知道就会写错」的硬线＋一段授权 ──
  const draftPrompt = buildDraftWritePrompt({
    book: BOOK_001,
    chapterNum: '12',
    cardMarkdown: '# 第12章　大门关死\n\n## 执行边界与创作自由\n本卡约束分三类。',
    characterProfiles: '# 梅姨',
    prevChapterText: '# 第11章　红砖院绝笔',
    worldExcerpt: '2526 空而不毁',
    targetWordRange: '2800-3800',
    absentKeywords: ['罗医生'],
    activeObjectsSummary: '- [O03] 半截金属管',
  });
  // 创作总授权：卡以外归写手、只对读者负责、不因怕违检或图省事而干瘪、允许有益偏离（已并入）
  assert.match(draftPrompt, /## 创作总授权/);
  assert.match(draftPrompt, /卡只管本章的结果、人物动机、在场名单和红线/);
  assert.match(draftPrompt, /按事件逻辑和人物性格自由发挥创作/);
  assert.match(draftPrompt, /读者爱不爱看/);
  assert.match(draftPrompt, /写得干瘪保守、只图省事/);
  assert.match(draftPrompt, /只要不碰硬约束和前文事实，可以直接写出彩/);
  // 「规律」二字按作者令去掉（怕模型读成「守规矩」）
  assert.doesNotMatch(draftPrompt, /规律/);
  // 纪律只剩五条：标题字数／视角一句／承接上一章事实／格式与回避词（写法类要求全移出）
  const discipline = draftPrompt.slice(
    draftPrompt.indexOf('## 核心写作纪律'),
    draftPrompt.indexOf('## 创作总授权'),
  );
  assert.match(discipline, /^3\. \*\*视角按卡上写的执行\*\*/m);
  assert.match(discipline, /严格承接上一章末尾的人物位置、伤势（不可满血重启）/);
  // 引号指令按作者令去掉（2026-12-20：写手爱用什么引号都行，落盘前代码统一成「」）——
  // 纪律里不许再出现引号要求；第 5 条只剩「不得出现第X章字样」
  assert.doesNotMatch(discipline, /引号/);
  assert.match(discipline, /^5\. 正文中不得出现「第X章」字样/m);
  assert.match(discipline, /本章不出场回避词.*罗医生/);
  assert.equal((discipline.match(/^\d+\. /gm) ?? []).length, 5);
  // 回避词不单独编号（纪律只有五条，回避词挂在格式那条后面，不冒充第六条纪律）
  assert.doesNotMatch(discipline, /^\d+\. \*\*本章不出场回避词/m);
  // 写法类要求不进执笔：声线句法、节奏口令、段末旁白、章末同质化、主角动作、三种 AI 腔
  assert.doesNotMatch(
    draftPrompt,
    /声线|短句快切|演完不再讲|旁白复述|章末同质|改变了局面|电报腔|禅机|科普|世界异象/,
  );

  // ── 对话审查：判据一句话总括、直接写在提示词里——不读对话技能文件、不举例、不列豁免清单（作者 2026-12-19 定）──
  const dialoguePrompt = buildDialogueReviewPrompt({
    chapterNum: '12',
    draftText: '「走。」\n「行。」',
    characterProfiles: '# 陈好静\n③大嗓门',
  });
  assert.match(dialoguePrompt, /只审第 12 章正文里的对话/);
  assert.match(dialoguePrompt, /像不像活人在来往/);
  // 人物卡整张喂进去（不是只摘声线那一栏）
  assert.match(dialoguePrompt, /## 在场人物档案\n# 陈好静\n③大嗓门/);
  // 给判官的话只有两行：一句身份范围、一句判据——不带清单、不带例子
  assert.equal(dialoguePrompt.split('\n## 在场人物档案')[0].trim().split('\n').length, 2);
  assert.doesNotMatch(dialoguePrompt, /标尺|豁免|技能|novel-dialogue|比如|例如/);
  assert.match(dialoguePrompt, /改不改由后面的写后反省决定/);
  // 对话审查不下「要改」的结论：输出结构里只有总评与可琢磨之处，没有判级、没有修改方案
  assert.doesNotMatch(dialoguePrompt, /"verdict"|"fixPlan"|F_REWORK|F-REWORK|退修/);
  assert.match(dialoguePrompt, /你只挑毛病，不下「必须改」的结论/);

  const parsedDialogue = parseDialogueReviewJson(
    '```json\n{"summary":"像活人，抢话自然","issues":[" L31 好静与宋也两句功能相同可互换",""]}\n```',
  );
  assert.deepEqual(parsedDialogue, {
    summary: '像活人，抢话自然',
    issues: ['L31 好静与宋也两句功能相同可互换'],
    parseOk: true,
  });
  // 模型没按 JSON 回（或 issues 不是数组）→ 当作没有可改之处，不拦流程
  const emptyDialogue = parseDialogueReviewJson('对话自然，无需修改');
  assert.equal(emptyDialogue.issues.length, 0);
  // 判官没按约定格式回话＝parseOk=false（运行器据此记一行留痕），不是「审过了没问题」
  assert.equal(emptyDialogue.parseOk, false);
  assert.equal(parsedDialogue.parseOk, true);

  // ── 反省六问：对话线索只作参考，进不进 issues 由反省定 ──
  const withClues = buildDraftRethinkPrompt({
    chapterNum: '12',
    draftText: '正文',
    prevChapterEnding: '上章结尾',
    cardMarkdown: '# 第12章',
    dialogueReview: parsedDialogue,
  });
  assert.match(withClues, /## 对话审查线索（定位非判官，改不改由你定）/);
  assert.match(withClues, /总评：像活人，抢话自然/);
  assert.match(withClues, /- L31 好静与宋也两句功能相同可互换/);
  assert.match(withClues, /对话审查线索里的问题，你判断确实伤了活人感、且外科改得动的，才计为要改/);
  const noIssues = buildDraftRethinkPrompt({
    chapterNum: '12',
    draftText: '正文',
    prevChapterEnding: '上章结尾',
    cardMarkdown: '# 第12章',
    dialogueReview: emptyDialogue,
  });
  assert.doesNotMatch(noIssues, /## 对话审查线索/);
});

test('对话审查在旧配置里缺省跟盲审模型，不落到写手头上（判官≠写手）', () => {
  const profiles = [
    { id: 'writer-1', name: '写手', provider: 'openai-compatible', modelId: 'writer-model', baseUrl: 'https://example.com/v1', apiKeyEnvVar: 'CUSTOM_LLM_API_KEY' },
    { id: 'judge-1', name: '判官', provider: 'openai-compatible', modelId: 'judge-model', baseUrl: 'https://example.com/v1', apiKeyEnvVar: 'CUSTOM_LLM_API_KEY' },
  ];
  // 旧配置：写手步骤与盲审各自显式指派，没有 dialogue-review 这一项
  const config = normalizeRunnerConfig({
    startChapter: 13,
    endChapter: 13,
    mode: 'full',
    llmProfiles: profiles,
    activeProfileId: 'writer-1',
    writingProfiles: [
      {
        id: 'p1',
        name: '方案',
        steps: {
          'draft-write': { profileId: 'writer-1' },
          'draft-rethink': { profileId: 'writer-1' },
          'review-blind': { profileId: 'judge-1' },
        },
      },
    ],
    activeWritingProfileId: 'p1',
  });
  const steps = config.writingProfiles[0].steps;
  assert.equal(steps['dialogue-review']?.profileId, 'judge-1');
  assert.equal(steps['dialogue-review']?.temperature, 0.2);
  // 作者显式指派了就以作者为准（哪怕指回写手——判官≠写手由启动预检提醒，不在归一化里替作者改）
  const explicit = normalizeRunnerConfig({
    startChapter: 13,
    endChapter: 13,
    mode: 'full',
    llmProfiles: profiles,
    activeProfileId: 'writer-1',
    writingProfiles: [
      {
        id: 'p1',
        name: '方案',
        steps: { 'dialogue-review': { profileId: 'writer-1' }, 'review-blind': { profileId: 'judge-1' } },
      },
    ],
    activeWritingProfileId: 'p1',
  });
  assert.equal(explicit.writingProfiles[0].steps['dialogue-review']?.profileId, 'writer-1');
  // 连盲审也没显式指派的更老配置：退回主模型，不留空指派
  const oldest = normalizeRunnerConfig({
    startChapter: 13,
    endChapter: 13,
    mode: 'full',
    llmProfiles: profiles,
    activeProfileId: 'writer-1',
  });
  assert.equal(oldest.writingProfiles[0].steps['dialogue-review']?.profileId, 'writer-1');
});

test('视角安排：卡面出场栏第一行四选一；没写的按单视角（旧卡都算单视角）', () => {
  const card = (line: string | null) =>
    ['## 出场', '', ...(line ? [line] : []), '', '- 孙可可——主角视角', ''].join('\n');
  assert.deepEqual(readPovArrangement(card('视角安排：按场景切换（场1 孙可可／场2 宋也）')), {
    kind: 'scene-switch',
    declared: true,
    text: '按场景切换（场1 孙可可／场2 宋也）',
  });
  assert.equal(readPovArrangement(card('视角安排：客观视角')).kind, 'objective');
  assert.equal(readPovArrangement(card('视角安排：单视角跨场景')).kind, 'single-multi-scene');
  assert.equal(readPovArrangement(card('视角安排：单视角')).kind, 'single');
  // 没写＝单视角（第 01–12 章的旧卡都没有这一行）
  assert.deepEqual(readPovArrangement(card(null)), { kind: 'single', declared: false, text: '' });
  // 必须行首就是「视角安排：」；人物行里带「视角」二字不算
  assert.equal(readPovArrangement('- 孙可可——视角人物').declared, false);
  // 出卡模型把这一行写成了列表项（带「-」）也照常读到，不当成卡面没写（2026-12-19 副本真跑实证）
  assert.deepEqual(readPovArrangement(card('- 视角安排：单视角跨场景')), {
    kind: 'single-multi-scene',
    declared: true,
    text: '单视角跨场景',
  });
  assert.equal(readPovArrangement(card('* 视角安排：按场景切换（场1 孙可可／场2 宋也）')).kind, 'scene-switch');

  // 盲审第 2 问与 F 级口径跟着卡面视角安排走，不再写死「主视角」
  const blindPrompt = buildStandaloneReaderReviewPrompt({
    book: BOOK_001,
    chapterNum: '12',
    draftText: '正文',
    cardMarkdown: card('视角安排：按场景切换（场1 孙可可／场2 宋也）'),
  });
  assert.match(blindPrompt, /视角是否照卡面「视角安排」写的/);
  assert.match(blindPrompt, /按场景切换的章，一场里有没有出现两个视角、换视角有没有换场/);
  assert.match(blindPrompt, /明显违背卡面视角安排/);
  assert.doesNotMatch(blindPrompt, /越出主 POV/);
});

test('卡面固定字段名按模板纠正：全角斜杠、半角等号、多余空格都掰回模板写法，内容与其它行不动', () => {
  const card = [
    '> 规划依据：承接上一章',
    '**资料指针**',
    '',
    '- 人物档案集 = projects/x/characters/（一人一卡）',
    '- 写破／不写破＝不揭示底层机制',
    '- 世界观读单=projects/x/worldbuilding/世界观.md',
    '- 勿引旧版 ＝ 旧版大纲',
    '- 写破 / 不写破 ＝ 带空格的变体',
    '- 人物档案集备份＝不是固定字段，不动',
    '- 写破/不写破＝本来就是对的',
    '普通一行 写破／不写破＝不在行首，不动',
  ].join('\n');
  // 真跑实证：模型把「写破/不写破」写成全角斜杠，结构机检只认半角，一字之差判「固定字段缺失」
  assert.equal(
    normalizeCardPointerLabels(card),
    [
      '> 规划依据：承接上一章',
      '**资料指针**',
      '',
      '- 人物档案集＝projects/x/characters/（一人一卡）',
      '- 写破/不写破＝不揭示底层机制',
      '- 世界观读单＝projects/x/worldbuilding/世界观.md',
      '- 勿引旧版＝旧版大纲',
      '- 写破/不写破＝带空格的变体',
      '- 人物档案集备份＝不是固定字段，不动',
      '- 写破/不写破＝本来就是对的',
      '普通一行 写破／不写破＝不在行首，不动',
    ].join('\n'),
  );
  assert.equal(normalizeCardPointerLabels('没有指针行的卡'), '没有指针行的卡');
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
  // 反省的思考与结论共用「上限＋思考余量 12288」：上限 4096 时偶尔被思考吃光、结论被截断（2026-12-19 实证），默认留到 8192
  assert.equal(rethink.maxTokens, 8192);
  assert.equal(rethink.source, 'recommended');
  // 执笔同理：写手动笔前先思考、思考与正文共用上限，8192 时正文写到一千七百字就被掐断（2026-12-20 实证），默认留到 16384
  const write = resolveStepAssign(profile, 'draft-write')!;
  assert.equal(write.maxTokens, 16384);
  assert.equal(write.source, 'recommended');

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
  // 未指派步骤物化为当时的主模型（activeProfileId = 第一个档案 agnes-1），参数用目录推荐；
  // 新加进目录的步骤（第 21 步新人物立卡）在旧配置里没有记录，同样物化、不留空指派
  assert.equal(steps['draft-write']?.profileId, 'agnes-1');
  assert.equal(steps['draft-write']?.temperature, 0.8);
  assert.equal(steps['character-card-create']?.profileId, 'agnes-1');
  // 全表无任何间接引用：14 步 profileId 全部非空
  assert.equal(Object.keys(steps).length, 14);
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
  // 正文阶段现在是混合的：执笔／反省／修文归 agnes，对话审查是判官、缺省跟盲审的 judge（判官≠写手）
  assert.deepEqual(summary.draft, ['agnes-3.0-flash', 'judge-model']);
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
  // 涌现编号一律由代码按本章顺序重排（2026-12-20 定）：模型自报的 ID 合不合法都不采纳
  assert.equal(rework.emergences[0].emergence_id, 'EM-13-01');
  assert.equal(rework.emergences[0].impact_scope, 'volume');
  assert.equal(rework.emergences[0].initial_suggestion, 'HOLD');
  // F_REWORK 才带硬伤清单与修补方案；判 PASS/WARN 时模型多嘴的字段清空再落账
  const warnNoisy = parseReaderReviewResult(
    '{"verdict":"WARN","summary":"略","fIssues":["多嘴的一条"],"fixPlan":"多嘴的方案","emergences":[]}',
    '13',
  );
  assert.equal(warnNoisy.verdict, 'WARN');
  assert.deepEqual(warnNoisy.fIssues, []);
  assert.equal(warnNoisy.fixPlan, '');

  // F_REWORK without any issues downgrades to WARN so writer isn't forced into empty rewrite
  const emptyF = parseReaderReviewResult('{"verdict":"F_REWORK","summary":"略","fIssues":[]}', '13');
  assert.equal(emptyF.verdict, 'WARN');
  assert.deepEqual(emptyF.fIssues, []);
  assert.equal(emptyF.fixPlan, '');
});

test('parseStateChangeJson and buildStateChangeMarkdown enforce consistency with check_state_change_record.py schema', () => {
  const prompt = buildStateChangePrompt({
    book: BOOK_001,
    chapterNum: '13',
    numberedDraftLines: '1: # 第13章　雪线之外\n2: 卡车熄火停在盐道边。',
    cardMarkdown: '# 第13章　雪线之外',
    activeObjectsSummary: '- [O01] 重卡',
    chapterEmergences: [{ emergence_id: 'EM-13-01', summary: '旧信标残响' }],
  });
  // 内部落账路径自述 2026-12-20 改为用途描述（文件路径模型用不上）
  assert.match(prompt, /供后续章节查询、承接和核对/);
  assert.doesNotMatch(prompt, /ledger\/state_changes/);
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
