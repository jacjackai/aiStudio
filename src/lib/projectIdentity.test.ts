import test from 'node:test';
import assert from 'node:assert/strict';
import {
  isSafeProjectRelativePath,
  parseProjectDirName,
  resolveProjectIdentity,
  resolveProjectPaths,
} from './projectIdentity.ts';

test('目录名按编号_书名解析，并拒绝不合规目录名', () => {
  assert.deepEqual(parseProjectDirName('001_空心纪元'), {
    dir: '001_空心纪元',
    code: '001',
    title: '空心纪元',
  });

  const invalid = [
    'README.md',
    '001',
    '_书',
    '001_',
    '01_书',
    '001_带/斜杠',
    '001_坏\u0001字符',
    '001_' + '书'.repeat(81),
  ];
  for (const value of invalid) {
    assert.equal(parseProjectDirName(value), null, value);
  }
  assert.deepEqual(parseProjectDirName('  001_书名  '), {
    dir: '001_书名',
    code: '001',
    title: '书名',
  });
});

test('项目内相对路径安全检查拒绝绝对路径、穿越和异常分段', () => {
  assert.equal(isSafeProjectRelativePath('manuscript/第一卷'), true);
  assert.equal(isSafeProjectRelativePath('outline/章节卡/'), true);

  for (const value of ['', '/abs', '../x', 'a/../b', 'a//b', './a', 'a\\b', 'a//']) {
    assert.equal(isSafeProjectRelativePath(value), false, value);
  }
});

test('默认配置解析出全部 24 个项目路径字段', () => {
  const paths = resolveProjectPaths('001_空心纪元', {
    manuscript_dir: 'manuscript/第一卷',
    card_dir: 'outline/章节卡',
  });

  assert.deepEqual(paths, {
    projectDir: '001_空心纪元',
    projectRel: 'projects/001_空心纪元',
    ledgerRel: 'projects/001_空心纪元/ledger',
    configRel: 'projects/001_空心纪元/ledger/pipeline_config.json',
    runnerConfigRel: 'projects/001_空心纪元/ledger/studio_runner_config.json',
    planningStateRel: 'projects/001_空心纪元/ledger/planning_state.json',
    objectLedgerRel: 'projects/001_空心纪元/ledger/objects.json',
    emergenceRel: 'projects/001_空心纪元/ledger/emergence_registry.json',
    reviewRecordsRel: 'projects/001_空心纪元/ledger/review_records',
    stateChangesRel: 'projects/001_空心纪元/ledger/state_changes',
    eventsRel: 'projects/001_空心纪元/ledger/events.jsonl',
    ledgerJsonRel: 'projects/001_空心纪元/ledger/ledger.json',
    runsRel: 'projects/001_空心纪元/ledger/runs',
    devPlanRel: 'projects/001_空心纪元/ledger/dev_plan.json',
    devIdeasRel: 'projects/001_空心纪元/ledger/dev_ideas.json',
    statusRel: 'projects/001_空心纪元/STATUS.md',
    historyRel: 'projects/001_空心纪元/.history',
    authorRedlinesRel: 'projects/001_空心纪元/ledger/author_redlines.md',
    cardsRel: 'projects/001_空心纪元/outline/章节卡',
    keywordsRel: 'projects/001_空心纪元/outline/keywords',
    draftsRel: 'projects/001_空心纪元/manuscript/第一卷',
    planRel: 'projects/001_空心纪元/outline/第一卷规划.md',
    worldRel: 'projects/001_空心纪元/worldbuilding/世界观.md',
    charsRel: 'projects/001_空心纪元/characters',
  });
});

test('空配置走标准布局；卷目录改变时正文、卷名和默认规划随之改变', () => {
  const defaults = resolveProjectPaths('001_空心纪元', null);
  assert.equal(defaults.draftsRel, 'projects/001_空心纪元/manuscript/第一卷');
  assert.equal(defaults.cardsRel, 'projects/001_空心纪元/outline/章节卡');

  const changed = resolveProjectPaths('001_空心纪元', {
    manuscript_dir: 'manuscript/第二卷',
    card_dir: 'outline/新章节卡',
  });
  assert.equal(changed.draftsRel, 'projects/001_空心纪元/manuscript/第二卷');
  assert.equal(changed.planRel, 'projects/001_空心纪元/outline/第二卷规划.md');
  assert.equal(changed.cardsRel, 'projects/001_空心纪元/outline/新章节卡');
  assert.equal(changed.keywordsRel, defaults.keywordsRel);
});

test('volume_plan 显式路径优先；不安全配置路径与不合规目录名抛错', () => {
  const paths = resolveProjectPaths('001_空心纪元', {
    manuscript_dir: 'manuscript/第二卷',
    volume_plan: 'outline/自定义卷计划.md',
  });
  assert.equal(paths.planRel, 'projects/001_空心纪元/outline/自定义卷计划.md');

  assert.throws(
    () => resolveProjectPaths('001_空心纪元', { card_dir: '../x' }),
    (error: unknown) =>
      error instanceof Error &&
      error.message.includes('card_dir') &&
      error.message.includes('../x'),
  );
  assert.throws(
    () => resolveProjectPaths('001', null),
    /项目目录名不合规/,
  );
});

test('项目身份提取卷名与 genre、era；非字符串或空白值归为空串', () => {
  assert.deepEqual(
    resolveProjectIdentity('001_空心纪元', {
      manuscript_dir: 'manuscript/第二卷',
      genre: '  科幻  ',
      era: '  未来  ',
    }),
    {
      dir: '001_空心纪元',
      code: '001',
      title: '空心纪元',
      volumeName: '第二卷',
      genre: '科幻',
      era: '未来',
    },
  );

  const empty = resolveProjectIdentity('001_空心纪元', {
    genre: '  ',
    era: 2049,
  });
  assert.equal(empty.genre, '');
  assert.equal(empty.era, '');
});
