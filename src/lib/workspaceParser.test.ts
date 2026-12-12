import test from 'node:test';
import assert from 'node:assert/strict';
import path from 'node:path';
import {
  extractEmbeddedReviewData,
  formatReviewNotesMarkdown,
  parseCharacterMarkdown,
  resolveSafeRepoPath,
} from './workspaceParser';

test('resolveSafeRepoPath allows whitelisted repo paths and blocks traversal', () => {
  const root = '/tmp/mock-repo';
  assert.equal(
    resolveSafeRepoPath(root, 'projects/001_空心纪元/STATUS.md'),
    path.resolve(root, 'projects/001_空心纪元/STATUS.md'),
  );
  assert.equal(
    resolveSafeRepoPath(root, 'README.md'),
    path.resolve(root, 'README.md'),
  );
  assert.equal(resolveSafeRepoPath(root, '../etc/passwd'), null);
  assert.equal(resolveSafeRepoPath(root, 'projects/../../secret'), null);
  assert.equal(resolveSafeRepoPath(root, '.git/config'), null);
  assert.equal(resolveSafeRepoPath(root, 'package.json'), null);
});

test('parseCharacterMarkdown classifies core and stage characters accurately', () => {
  const coreCard = parseCharacterMarkdown(
    '孙可可.md',
    '# 孙可可 · 人物卡（卷一在场·全量档案）\n\n①**想要（外在目标）**：活下去。\n',
  );
  assert.equal(coreCard.name, '孙可可');
  assert.equal(coreCard.tier, 'core');
  assert.equal(coreCard.summary, '活下去。');

  const stageCard = parseCharacterMarkdown(
    '维克托·陈.md',
    '> # 维克托·陈 · 人物卡（全量档案）\n> 来源＝`characters/README.md` · 阶段 C·镜湖城\n- **身份与动机**：医疗负责人\n',
  );
  assert.equal(stageCard.tier, 'stage-c');
  assert.equal(stageCard.summary, '医疗负责人');
});

test('extractEmbeddedReviewData extracts JSON array safely', () => {
  const sampleHtml =
    '<script>const DATA = [{"n":1,"label":"v2-01","title":"第01章","chars":100,"lines":4,"paras":2,"paras_data":[{"line":1,"text":"[a]"}],"card":"c","author":"z","verified":"ok","path":"p","card_path":"cp"}]; render();</script>';
  const parsed = extractEmbeddedReviewData(sampleHtml);
  assert.equal(parsed.length, 1);
  assert.equal(parsed[0].title, '第01章');
  assert.equal(parsed[0].paras_data[0].text, '[a]');
});

test('formatReviewNotesMarkdown exports non-empty chapter notes cleanly', () => {
  const md = formatReviewNotesMarkdown(
    '《空心纪元》',
    [
      { id: 'ch1', label: 'v2-01', title: '第01章' },
      { id: 'ch2', label: 'v2-02', title: '第02章' },
    ],
    { ch1: 'L12 节奏很好', ch2: '   ' },
    '2026-12-11',
  );
  assert.match(md, /## v2-01 第01章/);
  assert.match(md, /L12 节奏很好/);
  assert.doesNotMatch(md, /v2-02/);
});
