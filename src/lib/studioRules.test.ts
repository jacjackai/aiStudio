import test from 'node:test';
import assert from 'node:assert/strict';
import {
  ARC_CHECKPOINT_QUESTIONS,
  buildChapterCardFromBeats,
  extractWorldAnchorLine,
  evaluateArcCheckpoint,
  extractAbsentCharacters,
  summarizeCardCast,
  extractPlannerCast,
  extractPresentCharacters,
  extractUncardedCast,
  lintChapterCard,
  lintChapterDraft,
  normalizeChapterNum,
  parseVolumeOneBeats,
  summarizeCheckFailure,
} from './studioRules';

test('normalizeChapterNum validates 01..99 and rejects unsafe input', () => {
  assert.equal(normalizeChapterNum('1'), '01');
  assert.equal(normalizeChapterNum('09'), '09');
  assert.equal(normalizeChapterNum('25'), '25');
  assert.equal(normalizeChapterNum('0'), null);
  assert.equal(normalizeChapterNum('100'), null);
  assert.equal(normalizeChapterNum('../01'), null);
});

test('parseVolumeOneBeats extracts markdown table beats accurately', () => {
  const sample = `
### 第一幕：接风（5 拍）
| 拍 | 内容 | 发动机 | 钟/接口 | 承重拍点 |
|---|---|---|---|---|
| 1 | **回乡炸钩**——进镇见血 | 关系 | 01 个人生存钟 | 人回来了 |
| 2 | **场子全景**——接客分钱 | 关系·生活岛 | 轻钟 | 察觉不对 |
`;
  const beats = parseVolumeOneBeats(sample);
  assert.equal(beats.length, 2);
  assert.equal(beats[0].beat, 1);
  assert.equal(beats[0].title, '回乡炸钩');
  assert.equal(beats[1].act, '第一幕：接风（5 拍）');
});

test('lintChapterDraft counts non-ASCII-whitespace characters and detects banned/forbid hits', () => {
  const text = '# 第01章　测试\n\n这本账不对，伊莲来了。\u3000';
  const result = lintChapterDraft({
    text,
    charMin: 10,
    charMax: 50,
    forbidNames: ['伊莲', '梅姐'],
    bannedWords: ['账', '名单'],
  });
  // Full-width space \u3000 is preserved per verify_chapter.py
  assert.equal(result.charsNoWs, text.replace(/[ \t\r\n\f\v]/g, '').length);
  assert.equal(result.lengthStatus, 'ok');
  assert.equal(result.hits.length, 2);
  assert.deepEqual(
    result.hits.map((h) => ({ word: h.word, kind: h.kind, lines: h.lines })),
    [
      { word: '账', kind: 'banned', lines: [3] },
      { word: '伊莲', kind: 'forbid', lines: [3] },
    ],
  );
});

test('buildChapterCardFromBeats generates v2 card and lintChapterCard validates sections', () => {
  // 初始化卡只认项目自己备齐的信息：另一本书的项目上下文，卡面不得带出《空心纪元》的人物与路径
  const project = {
    book: { title: '试写书', volumeName: '第一卷', genre: '武侠悬疑', era: '大明永乐年间', volumePlanRel: 'outline/第一卷规划.md' },
    charactersDirRel: 'projects/002_试写书/characters',
    worldRel: 'projects/002_试写书/worldbuilding/世界观.md',
    povNames: ['沈砚', '阿萝'],
    worldAnchorLine: '大明永乐年间：锦衣卫的缇骑四出，江湖门派各自结寨自保',
  };
  const card = buildChapterCardFromBeats({
    project,
    chapterNum: '01',
    workingTitle: '水喝完再走',
    selectedBeats: [
      {
        beat: 1,
        act: '第一幕：接风（5 拍）',
        title: '回乡炸钩',
        summary:
          '进镇第一眼街心暴力无人管，被打者的眼睛看她一眼她没停；钱见底天黑进场子',
        engine: '关系',
        clock: '01 个人生存钟',
        weightPoint: '人回来了＋看见了不该看见的＋进了场子',
      },
    ],
  });
  assert.match(card, /# 第01章　水喝完再走/);
  assert.match(card, /<!-- planning-dependencies:/);
  const lint = lintChapterCard(card, ['伊莲']);
  assert.deepEqual(lint.missingSections, []);
  assert.equal(lint.forbidHitsOutsideRedline.length, 0);
  // 出场栏前两行取自项目的视角人物表；资料指针与世界观锚点都指向这本书自己的文件
  const present = extractPresentCharacters(card, ['沈砚', '阿萝', '宋也']);
  assert.deepEqual(present, ['沈砚', '阿萝']);
  assert.match(card, /人物档案集＝projects\/002_试写书\/characters\//);
  assert.match(card, /世界观读单＝projects\/002_试写书\/worldbuilding\/世界观\.md/);
  assert.match(card, /\*\*世界观锚点\*\*\n- 大明永乐年间：锦衣卫的缇骑四出/);
  assert.match(card, /"source_ref":"outline\/第一卷规划\.md 拍 1（回乡炸钩）"/);
  assert.doesNotMatch(card, /孙可可|梅姨|001_空心纪元|空而不毁|未知索引|旧场子/);
});

test('初始化卡：没配视角人物、没写世界观时留占位，不编内容', () => {
  const card = buildChapterCardFromBeats({
    project: {
      book: { title: '新书', volumeName: '第一卷', genre: '', era: '', volumePlanRel: 'outline/第一卷规划.md' },
      charactersDirRel: 'projects/003_新书/characters',
      worldRel: 'projects/003_新书/worldbuilding/世界观.md',
      povNames: [],
      worldAnchorLine: '',
    },
    chapterNum: '01',
    workingTitle: '',
    selectedBeats: [],
  });
  assert.match(card, /- 〈视角人物〉——本章核心在场视角人物/);
  assert.match(card, /- 〈其余在场人物〉——/);
  assert.match(card, /第一卷规划待指定拍/);
  assert.match(card, /\*\*世界观锚点\*\*\n- （待补：世界观写成后，这里自动带一句话）/);
  assert.doesNotMatch(card, /孙可可|梅姨|2526/);
});

test('extractWorldAnchorLine：优先「一句话世界观」，年代冠前，只有指引的空世界观返回空串', () => {
  const world = [
    '# 《某书》世界观',
    '',
    '> 本文为世界观的单一现行权威版本。',
    '',
    '## 一、一句话世界观与故事年代',
    '',
    '- **故事年代**：约 **3000 年**。',
    '- **一句话世界观**：**海平面吞掉了旧大陆，人们在沉城上重建了秩序**。',
  ].join('\n');
  assert.equal(extractWorldAnchorLine(world, '3000 年'), '3000 年：海平面吞掉了旧大陆，人们在沉城上重建了秩序');
  assert.equal(extractWorldAnchorLine(world, ''), '海平面吞掉了旧大陆，人们在沉城上重建了秩序');
  // 没有那一行时取正文第一句实句（指引、标题、引用都不算）
  assert.equal(extractWorldAnchorLine('# 甲\n\n> 引文。\n\n## 设定\n\n旧大陆沉了以后，幸存者迁到山上。\n', ''), '旧大陆沉了以后，幸存者迁到山上');
  // 新项目模板：标题、指引与「（待填）」都算空
  const template = '# 《某书》世界观\n\n工作台每次出卡都会把本文件全文提供给规划模型。\n\n（待填）\n';
  assert.equal(extractWorldAnchorLine(template, '3000 年'), '');
  // 超长的一句截到 110 字并加省略号
  const long = '- **一句话世界观**：' + '甲'.repeat(130);
  const clipped = extractWorldAnchorLine(long, '');
  assert.equal(Array.from(clipped).length, 111);
  assert.ok(clipped.endsWith('…'));
});

test('幕间五问不带任何一本书的专名', () => {
  assert.doesNotMatch(ARC_CHECKPOINT_QUESTIONS.join('\n'), /读屏|插屏|孙可可|空心/);
  assert.equal(ARC_CHECKPOINT_QUESTIONS.length, 5);
});

test('extractPresentCharacters 只认普通出场行，extractAbsentCharacters 收齐全部「不出场」点名行', () => {
  // 真实卡形（第 16 章同款）：多行不出场声明——旧子串匹配会把「某某不出场」也当成在场
  const card = [
    '# 第16章　往北走',
    '',
    '## 梗概',
    '小队合流北上。',
    '',
    '## 出场',
    '',
    '- 孙可可——主角视角（本章唯一POV），左掌缝合伤未愈',
    '- 何欢——医官，只写可观察动作',
    '- 宋也——配给终端技术员，重卡驾驶位',
    '- 陈好静——退伍押运手，押车',
    '- 梅姨不出场',
    '- 罗医生不出场',
    '- 阿蔓不出场',
    '- 魏铭不出场',
    '',
    '## 红线（≤4 行）',
    '1. 废名「阿蔓」旧名不出场。',
    '',
    '## 执行边界与创作自由',
    '本卡约束分三类：必须满足、只规定结果、背景参考。自由。',
  ].join('\n');
  const roster = ['孙可可', '何欢', '宋也', '陈好静', '梅姨', '罗医生', '阿蔓', '魏铭'];

  // 不出场点名行不再计入在场；红线段的「不出场」字样（出场段之外）两函数都不认
  assert.deepEqual(extractPresentCharacters(card, roster), [
    '孙可可',
    '何欢',
    '宋也',
    '陈好静',
  ]);
  assert.deepEqual(extractAbsentCharacters(card, roster), [
    '梅姨',
    '罗医生',
    '阿蔓',
    '魏铭',
  ]);
});

test('summarizeCardCast 抓「既列在场又声明不出场」的卡面自相矛盾', () => {
  const roster = ['孙可可', '何欢', '梅姨', '阿蔓'];
  const clean = [
    '## 出场',
    '- 孙可可——主角视角',
    '- 梅姨不出场',
  ].join('\n');
  assert.deepEqual(summarizeCardCast(clean, roster), {
    present: ['孙可可'],
    absent: ['梅姨'],
    conflicts: [],
  });

  const contradictory = [
    '## 出场',
    '- 孙可可——主角视角',
    '- 阿蔓——同行的向导',
    '- 阿蔓不出场',
  ].join('\n');
  const summarized = summarizeCardCast(contradictory, roster);
  assert.deepEqual(summarized.conflicts, ['阿蔓']);
  assert.deepEqual(summarized.present, ['孙可可', '阿蔓']);
});

test('出场解析与 parse_cast 同口径：等值匹配＋只认列表项＋多名声明＋修饰尾注过滤', () => {
  // P1（#7 验收）：名册短名是长名子串时，子串匹配会误命中——等值匹配下「阿」不得被「阿蔓」带出
  const substringCard = [
    '## 出场',
    '- 阿蔓——同行向导',
  ].join('\n');
  assert.deepEqual(extractPresentCharacters(substringCard, ['阿', '阿蔓']), ['阿蔓']);

  // parse_cast 同款：一行声明多人（、，, 切分）；修饰尾注「不命名」不入名单
  const multiAbsent = [
    '## 出场',
    '- 张三、李四不出场',
    '- 头目不出场，不命名',
    '- 王五——马夫',
  ].join('\n');
  const multiRoster = ['张三', '李四', '王五', '头目'];
  assert.deepEqual(extractPresentCharacters(multiAbsent, multiRoster), ['王五']);
  assert.deepEqual(extractAbsentCharacters(multiAbsent, multiRoster), [
    '张三',
    '李四',
    '头目',
  ]);

  // 出场段之外的「不出场」字样（含执行边界段）一律不入名单
  const leaked = [
    '## 出场',
    '- 阿蔓——向导',
    '',
    '## 执行边界与创作自由',
    '罗医生本章不出场的设定不改写；自由。',
  ].join('\n');
  const leakRoster = ['阿蔓', '罗医生'];
  assert.deepEqual(extractPresentCharacters(leaked, leakRoster), ['阿蔓']);
  assert.deepEqual(extractAbsentCharacters(leaked, leakRoster), []);

  // 无「## 出场」标题时回退全文，仍只认列表项（正文没有列表项，所以行 14 出卡不再喂正文，
  // 改喂上一章卡——见 extractPlannerCast）
  const noHeading = [
    '上一章正文……',
    '- 阿蔓——向导',
    '罗医生只是被顺嘴提起。',
  ].join('\n');
  assert.deepEqual(extractPresentCharacters(noHeading, ['阿蔓', '罗医生']), ['阿蔓']);
  assert.deepEqual(extractAbsentCharacters(noHeading, ['阿蔓', '罗医生']), []);
});

test('extractPlannerCast：上一章卡出场栏 ∪ 本章拍点点名；正文喂进去认不出人', () => {
  const prevCard = [
    '## 出场',
    '',
    '- 孙可可——主角视角',
    '- 宋也——驾驶位',
    '- 纳迪娅——盐道调度（首现）',
    '- 梅姨不出场',
    '- 罗医生不出场（已逝）',
    '',
    '## 执行边界与创作自由',
    '',
    '何欢留下的扳手还在。',
  ].join('\n');
  const roster = ['何欢', '孙可可', '宋也', '梅姨', '罗医生', '阿蔓', '阿'];
  // 拍点点到何欢、阿蔓；上一章卡的在场者照收；不出场的梅姨、罗医生不收；纳迪娅不在册不收
  assert.deepEqual(extractPlannerCast(prevCard, '何欢与阿蔓往北走', roster), [
    '何欢',
    '孙可可',
    '宋也',
    '阿蔓',
  ]);
  // 拍点只写了「阿蔓」：在册的「阿」只是它的一部分，不算点到名
  assert.deepEqual(extractPlannerCast('', '阿蔓开车', ['阿', '阿蔓']), ['阿蔓']);
  // 没有上一章卡：只认拍点
  assert.deepEqual(extractPlannerCast('', '何欢骂了句娘', roster), ['何欢']);
  // 上一章正文（不是卡）喂进去：没有出场栏也没有列表项，一个人也认不出
  const prevProse = '孙可可立在盐道碱尘上。\n宋也把地图铺开。';
  assert.deepEqual(extractPlannerCast(prevProse, '', roster), []);
  // 两头都空：空名单（调用点据此回退喂全量）
  assert.deepEqual(extractPlannerCast('', '', roster), []);
});

test('extractUncardedCast：出场栏点了名却没有人物卡的人；标「不立卡」的与不出场的都不算', () => {
  const card = [
    '## 出场',
    '',
    '- 孙可可——主角视角',
    '- 纳迪娅——盐道车队调度（首现），敲车窗报人数',
    '- 报信的司机——车队成员（路人，不立卡）',
    '- 梅姨、罗医生不出场',
    '- 魏铭不出场',
    '',
    '## 红线（≤4 行）',
    '',
    '1. 全书常驻：阿蔓',
  ].join('\n');
  const roster = ['孙可可', '梅姨', '罗医生', '魏铭', '阿蔓'];
  // 只剩纳迪娅：在册的不算、声明不出场的不算、标了不立卡的路人不算、红线段里的名字更不算
  assert.deepEqual(extractUncardedCast(card, roster), [
    { name: '纳迪娅', raw: '- 纳迪娅——盐道车队调度（首现），敲车窗报人数' },
  ]);
  // 全在册＝没有要立卡的
  assert.deepEqual(extractUncardedCast('- 孙可可——主角视角', ['孙可可']), []);
  // 同一个无卡人物在出场栏出现两次只算一次；名字口径与在场提取一致（括号说明不算名字）
  assert.deepEqual(
    extractUncardedCast('- 纳迪娅（盐道调度）——敲车窗\n- 纳迪娅——报人数', ['孙可可']).map(
      (x) => x.name,
    ),
    ['纳迪娅'],
  );
  // 「视角安排」栏目行写成了列表项（带「-」）不是人：不当新人物送去立卡（2026-12-19 副本真跑实证：
  // 曾白调一次立卡模型，模型答「这是叙事结构标注，并非一个角色」）
  assert.deepEqual(
    extractUncardedCast(
      ['## 出场', '', '- 视角安排：单视角跨场景', '- 孙可可——主角视角', '- 梅姨不出场', ''].join('\n'),
      ['孙可可', '梅姨'],
    ),
    [],
  );
});

test('evaluateArcCheckpoint triggers on interval or pending emergences without blocking early chapters', () => {
  const quiet = evaluateArcCheckpoint({
    latestChapter: 10,
    lastCheckpointChapter: 9,
    interval: 4,
    pendingEmergences: 0,
  });
  assert.equal(quiet.due, false);
  assert.equal(quiet.chaptersSince, 1);
  assert.deepEqual(quiet.reasons, []);

  const dueByInterval = evaluateArcCheckpoint({
    latestChapter: 13,
    lastCheckpointChapter: 9,
    interval: 4,
    pendingEmergences: 0,
  });
  assert.equal(dueByInterval.due, true);
  assert.deepEqual(dueByInterval.reasons, ['interval']);
  assert.match(dueByInterval.message, /已推进 4 章/);

  const dueByEmergence = evaluateArcCheckpoint({
    latestChapter: 10,
    lastCheckpointChapter: 10,
    interval: 4,
    pendingEmergences: 2,
  });
  assert.equal(dueByEmergence.due, true);
  assert.deepEqual(dueByEmergence.reasons, ['emergence']);
  assert.match(dueByEmergence.message, /2 条待处理重大涌现/);

  const clamped = evaluateArcCheckpoint({
    latestChapter: 5,
    lastCheckpointChapter: 8,
  });
  assert.equal(clamped.chaptersSince, 0);
  assert.equal(clamped.due, false);
});

test('summarizeCheckFailure：机检没过时摘出脚本原话——只取判死的行，警告不算', () => {
  // 依赖闸的回话：警告在前、判死在后
  const deps = [
    '[WARN] 距离上次幕间巡检（第 12 章）已推进 1 章（阈值 4 章），建议先跑一次「幕间五问巡检」校准下批章节卡',
    '[BLOCKED] 依赖事实不存在: F013',
    'BLOCKED',
  ].join('\n');
  assert.equal(summarizeCheckFailure(deps), '[BLOCKED] 依赖事实不存在: F013');
  // 多条判死用「；」连起来
  assert.equal(
    summarizeCheckFailure('[FAIL] 甲\n[WARN] 乙\n[FAIL] 丙\nFAIL'),
    '[FAIL] 甲；[FAIL] 丙',
  );
  // 一行判死的都没有（脚本报错、文件读不了）：退回非 PASS 的话
  assert.equal(summarizeCheckFailure('Traceback: 文件读不了'), 'Traceback: 文件读不了');
  assert.equal(summarizeCheckFailure('PASS — 可派工'), '');
  assert.equal(summarizeCheckFailure(''), '');
  // 太长截断并标出来
  assert.ok(summarizeCheckFailure(`[BLOCKED] ${'长'.repeat(300)}`).endsWith('…'));
});
