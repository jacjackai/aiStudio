import test from 'node:test';
import assert from 'node:assert/strict';
import {
  BOARD_SECTION_IDS,
  computeBoardDropMode,
  defaultBoardGroups,
  moveBoardSection,
  moveBoardSectionByNumber,
  normalizeBoardGroups,
  numberBoardSections,
  parseBoardNumberInput,
} from './boardLayout';

test('默认是 8 个区块各占一列，编号 01..08（Diary 2026-12-20 增补在末位）', () => {
  const groups = defaultBoardGroups();
  assert.equal(groups.length, 8);
  assert.deepEqual(groups.map((g) => g.length), [1, 1, 1, 1, 1, 1, 1, 1]);
  const numbers = numberBoardSections(groups);
  assert.deepEqual(
    BOARD_SECTION_IDS.map((id) => numbers[id]),
    ['01', '02', '03', '04', '05', '06', '07', '08'],
  );
});

test('同组多张自动变成 02.1 / 02.2；单张仍是 02', () => {
  assert.deepEqual(numberBoardSections([['overview', 'tasks'], ['principles']]), {
    overview: '01.1',
    tasks: '01.2',
    principles: '02',
  });
});

test('normalize 过滤重复/未知 id、删空组、补齐漏掉的区块', () => {
  const got = normalizeBoardGroups([['tasks', 'tasks'], ['overview', 'bogus'], ['tasks', 'qc'], []]);
  assert.deepEqual(got, [
    ['tasks'],
    ['overview'],
    ['qc'],
    ['principles'],
    ['framework'],
    ['plan'],
    ['risks'],
    ['diary'],
  ]);
  assert.deepEqual(normalizeBoardGroups(null), defaultBoardGroups());
  assert.deepEqual(normalizeBoardGroups([['junk']]), defaultBoardGroups());
  assert.deepEqual(normalizeBoardGroups(['overview', 'tasks']).slice(0, 2), [['overview'], ['tasks']]);
});

test('拖到边缘＝另起一列；拖到上下半＝同列插前/插后', () => {
  const base = defaultBoardGroups();
  assert.deepEqual(moveBoardSection(base, 'overview', 'tasks', 'group-after')[0], ['tasks']);
  assert.deepEqual(moveBoardSection(base, 'overview', 'tasks', 'group-after')[1], ['overview']);

  const grouped = moveBoardSection(base, 'overview', 'tasks', 'before');
  assert.deepEqual(grouped[0], ['overview', 'tasks']);
  assert.equal(grouped.length, 7);
  assert.equal(numberBoardSections(grouped).overview, '01.1');
  assert.equal(numberBoardSections(grouped).tasks, '01.2');
  assert.equal(numberBoardSections(grouped).principles, '02');

  const after = moveBoardSection(grouped, 'overview', 'tasks', 'after');
  assert.deepEqual(after[0], ['tasks', 'overview']);
  const gb = moveBoardSection(base, 'risks', 'principles', 'group-before');
  assert.deepEqual(gb[2], ['risks']);
  assert.deepEqual(gb[3], ['principles']);
});

test('拖拽不改原数组，拖到自己身上不变', () => {
  const base = defaultBoardGroups();
  const snapshot = JSON.parse(JSON.stringify(base));
  const next = moveBoardSection(base, 'tasks', 'principles', 'before');
  assert.deepEqual(base, snapshot);
  assert.notEqual(next, base);
  assert.deepEqual(moveBoardSection(base, 'tasks', 'tasks', 'before'), base);
});

test('编号输入解析："3" 和 "2.1" 合法，其余非法', () => {
  assert.deepEqual(parseBoardNumberInput('3'), [3]);
  assert.deepEqual(parseBoardNumberInput('02.01'), [2, 1]);
  assert.equal(parseBoardNumberInput('2.x'), null);
  assert.equal(parseBoardNumberInput('0'), null);
  assert.equal(parseBoardNumberInput('1.2.3'), null);
});

test('手输编号："3" 单成一列放到第 3；"2.1" 插进第 2 组第 1 位', () => {
  const base = defaultBoardGroups();
  const three = moveBoardSectionByNumber(base, 'overview', '3');
  assert.deepEqual(three, [
    ['tasks'],
    ['principles'],
    ['overview'],
    ['framework'],
    ['qc'],
    ['plan'],
    ['risks'],
    ['diary'],
  ]);
  const twoOne = moveBoardSectionByNumber(base, 'overview', '2.1');
  assert.deepEqual(twoOne[1], ['overview', 'principles']);
  assert.deepEqual(moveBoardSectionByNumber(base, 'overview', '99.1'), base);
});

test('落点三段：15% 边缘（不超过 120px）成组，中间按上下半', () => {
  assert.equal(computeBoardDropMode(10, 100, 1000, 500), 'group-before');
  assert.equal(computeBoardDropMode(990, 100, 1000, 500), 'group-after');
  assert.equal(computeBoardDropMode(500, 100, 1000, 500), 'before');
  assert.equal(computeBoardDropMode(500, 400, 1000, 500), 'after');
  // 500 宽时边缘区只有 75px；119 已经不属于边缘区。
  assert.equal(computeBoardDropMode(74, 100, 500, 500), 'group-before');
  assert.equal(computeBoardDropMode(119, 100, 500, 500), 'before');
  assert.equal(computeBoardDropMode(200, 100, 500, 500), 'before');
});
