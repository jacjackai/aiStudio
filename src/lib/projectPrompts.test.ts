import test from 'node:test';
import assert from 'node:assert/strict';
import {
  buildArcCalibrationPrompt,
  buildCardGenerationPrompt,
  buildCharacterCardPrompt,
  buildDraftRethinkPrompt,
  buildDraftWritePrompt,
  buildFactSummaryPrompt,
  buildStandaloneReaderReviewPrompt,
  buildStateChangePrompt,
  DEFAULT_RUNNER_CONFIG,
  PIPELINE_STAGE_STEPS,
} from './pipelineLogic.ts';

// 另一本书：提示词里提这本书的地方都得跟着它走
const OTHER = {
  title: '试写书',
  volumeName: '卷一',
  genre: '武侠悬疑',
  era: '大明永乐年间',
  volumePlanRel: '大纲/卷一规划.md',
};

const CARD_PARAMS = {
  chapterNum: '3',
  planVersion: 2,
  beatHint: '拍 3',
  prevFactSummary: '上一章摘要',
  prevChapterEnding: '上一章结尾',
  worldAnchorSnippet: '世界观摘录',
  forbidNames: [] as string[],
  arcMemo: '',
  allCharacterNames: ['沈砚'],
  characterProfiles: '',
  recentChapterBriefs: '',
  priorFactIds: [] as string[],
  sourcePaths: [] as string[],
  authorRedlines: [] as string[],
  cardTemplateRules: '卡模板规矩',
  cardTemplateSkeleton: '卡模板骨架',
  plannerCardRules: '规划师条款',
};

test('提示词里的书名、卷名、年代、类型、卷规划路径都取自项目', () => {
  const arc = buildArcCalibrationPrompt({
    chapterNum: '5',
    questions: ['问一'],
    recentSummaries: '无',
    volumePlanText: '拍点',
    lastCheckpointChapter: 4,
    book: OTHER,
  });
  assert.match(arc, /你现在担任小说《试写书》（武侠悬疑）的【宏观与中观校准编辑/);
  assert.match(arc, /请对照《卷一规划》与最近几章事实记录/);
  assert.match(arc, /## 《卷一规划》相关段落/);
  // 没配类型：只说是哪本书
  const bare = buildArcCalibrationPrompt({
    chapterNum: '5',
    questions: ['问一'],
    recentSummaries: '无',
    volumePlanText: '拍点',
    lastCheckpointChapter: 4,
    book: { ...OTHER, genre: '' },
  });
  assert.match(bare, /你现在担任小说《试写书》的【宏观与中观校准编辑/);

  const card = buildCardGenerationPrompt({ ...CARD_PARAMS, book: OTHER });
  assert.match(card, /请为《试写书》第 3 章产出标准 Markdown 章节卡/);
  assert.match(card, /- 对应卷一规划拍点：/);
  // 机器标记行整行不给模型（程序写回，2026-12-20 定）——提示词里不许出现它的任何字段
  assert.doesNotMatch(card, /planning-dependencies/);
  assert.doesNotMatch(card, /空心纪元|第一卷/);

  const draft = buildDraftWritePrompt({
    book: OTHER,
    chapterNum: '3',
    cardMarkdown: '# 第3章　甲',
    characterProfiles: '',
    prevChapterText: '',
    worldExcerpt: '',
    targetWordRange: '2800-3800',
    absentKeywords: [],
  });
  assert.match(draft, /## 大明永乐年间世界观物质底盘/);
  const noEra = buildDraftWritePrompt({
    book: { ...OTHER, era: '' },
    chapterNum: '3',
    cardMarkdown: '# 第3章　甲',
    characterProfiles: '',
    prevChapterText: '',
    worldExcerpt: '',
    targetWordRange: '2800-3800',
    absentKeywords: [],
  });
  assert.match(noEra, /## 世界观物质底盘/);

  const create = buildCharacterCardPrompt({
    book: OTHER,
    name: '阿萝',
    chapterNum: '3',
    cardLines: [],
    planLines: [],
    proseExcerpts: [],
    exemplarCard: '# 样例卡',
    forbidNames: [],
  });
  assert.match(create, /你现在是小说《试写书》的人物档案师/);
  assert.match(create, /### 卷一规划里写到他的拍点/);

  assert.match(
    buildFactSummaryPrompt({ book: OTHER, chapterNum: '3', draftText: '正文' }),
    /概括《试写书》第 3 章/,
  );
  assert.match(
    buildStandaloneReaderReviewPrompt({ book: OTHER, chapterNum: '3', draftText: '正文', cardMarkdown: '# 第3章　甲' }),
    /审读《试写书》第 3 章正文/,
  );
  assert.match(
    buildStateChangePrompt({
      book: OTHER,
      chapterNum: '3',
      numberedDraftLines: '1: 正文',
      cardMarkdown: '# 第3章　甲',
      activeObjectsSummary: '',
      chapterEmergences: [],
    }),
    /请对照《试写书》第 3 章/,
  );
});

test('示例句不点某一本的人物与物件；步骤表与新项目默认起止章不写死', () => {
  const card = buildCardGenerationPrompt({ ...CARD_PARAMS, book: OTHER });
  assert.match(card, /视角安排：按场景切换（场1 人物甲／场2 人物乙）/);
  assert.match(card, /例如「人物名——主角视角，…」/);
  assert.doesNotMatch(card, /孙可可|宋也|黄铜扳手/);

  const rethink = buildDraftRethinkPrompt({
    chapterNum: '3',
    draftText: '正文',
    prevChapterEnding: '',
    cardMarkdown: '# 第3章　甲',
  });
  assert.match(rethink, /同一人＋同一套手段破局/);
  assert.doesNotMatch(rethink, /读屏仪/);

  // 还没有正文的新项目从第 1 章写起
  assert.equal(DEFAULT_RUNNER_CONFIG.startChapter, 1);
  assert.equal(DEFAULT_RUNNER_CONFIG.endChapter, 4);
  assert.doesNotMatch(JSON.stringify(PIPELINE_STAGE_STEPS), /第一卷|manuscript\//);
});
