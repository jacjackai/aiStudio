import test from 'node:test';
import assert from 'node:assert/strict';
import { oneLineIssueSummary, splitIssueTag } from './githubIssues';

test('issue 标题的 [验收] 前缀会拆成标签，其余留给标题', () => {
  assert.deepEqual(splitIssueTag('[验收] d656615 修复批静态核验——请写手席出判词'), {
    tag: '验收',
    title: 'd656615 修复批静态核验——请写手席出判词',
  });
  assert.deepEqual(splitIssueTag('【咨询】模型配置提案'), {
    tag: '咨询',
    title: '模型配置提案',
  });
  assert.deepEqual(splitIssueTag('普通标题：没有标签'), {
    tag: '',
    title: '普通标题：没有标签',
  });
});

test('issue 正文摘要去掉 Markdown 记号，超长截断并加省略号', () => {
  const body = '## 验收任务\n\n作者令：把**修复批**验证一遍。\n\n```bash\nnpm test\n```\n[详情](https://example.com)';
  const got = oneLineIssueSummary(body);
  assert.equal(got, '验收任务 作者令：把修复批验证一遍。 详情');
  assert.equal(oneLineIssueSummary(''), '');
  assert.equal(oneLineIssueSummary(null), '');
  const long = oneLineIssueSummary('字'.repeat(200), 20);
  assert.equal(long.length, 21);
  assert.equal(long.endsWith('…'), true);
});