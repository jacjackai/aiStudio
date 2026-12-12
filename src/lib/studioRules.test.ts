import test from 'node:test';
import assert from 'node:assert/strict';
import {
  buildChapterCardFromBeats,
  evaluateArcCheckpoint,
  extractPresentCharacters,
  lintChapterCard,
  lintChapterDraft,
  normalizeChapterNum,
  parseVolumeOneBeats,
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
  const card = buildChapterCardFromBeats({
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
  const present = extractPresentCharacters(card, ['孙可可', '梅姨', '宋也']);
  assert.deepEqual(present, ['孙可可', '梅姨']);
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
