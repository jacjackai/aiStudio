import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { ActiveProjectError, loadActiveProjectPaths } from './activeProject.ts';
import { resolveBookIdentity } from './projectIdentity.ts';

async function withTempRepo(run: (repoRoot: string) => Promise<void>): Promise<void> {
  const repoRoot = await mkdtemp(join(tmpdir(), 'active-project-test-'));
  try {
    await run(repoRoot);
  } finally {
    await rm(repoRoot, { recursive: true, force: true });
  }
}

async function addProject(repoRoot: string, dir: string, config: string): Promise<void> {
  const ledgerRoot = join(repoRoot, 'projects', dir, 'ledger');
  await mkdir(ledgerRoot, { recursive: true });
  await writeFile(join(ledgerRoot, 'pipeline_config.json'), config, 'utf8');
}

test('当前项目：认本机设置指向的项目，路径与书目信息按它自己的配置派生；换了设置下一次调用读新项目', async () => {
  await withTempRepo(async (repoRoot) => {
    await addProject(
      repoRoot,
      '001_甲书',
      JSON.stringify({ manuscript_dir: 'manuscript/卷一', card_dir: '规划/卡' }),
    );
    await addProject(
      repoRoot,
      '002_乙书',
      JSON.stringify({ genre: '武侠', era: '大明', volume_plan: '大纲/卷一.md' }),
    );
    await writeFile(join(repoRoot, 'studio.local.json'), '{"currentProject":"002_乙书"}\n', 'utf8');

    const first = await loadActiveProjectPaths(repoRoot);
    assert.equal(first.current.project.dir, '002_乙书');
    assert.equal(first.current.source, 'setting');
    // 没配的键按标准目录，配了的键照配置
    assert.equal(first.paths.draftsRel, 'projects/002_乙书/manuscript/第一卷');
    assert.equal(first.paths.planRel, 'projects/002_乙书/大纲/卷一.md');
    assert.deepEqual(resolveBookIdentity(first.paths.projectDir, first.pipelineCfg), {
      title: '乙书',
      volumeName: '第一卷',
      genre: '武侠',
      era: '大明',
      volumePlanRel: '大纲/卷一.md',
    });

    await writeFile(join(repoRoot, 'studio.local.json'), '{"currentProject":"001_甲书"}\n', 'utf8');
    const second = await loadActiveProjectPaths(repoRoot);
    assert.equal(second.paths.draftsRel, 'projects/001_甲书/manuscript/卷一');
    assert.equal(second.paths.cardsRel, 'projects/001_甲书/规划/卡');
    // 卷名跟着正文目录走；没配卷规划时默认落在 outline/<卷名>规划.md
    const book = resolveBookIdentity(second.paths.projectDir, second.pipelineCfg);
    assert.equal(book.volumeName, '卷一');
    assert.equal(book.volumePlanRel, 'outline/卷一规划.md');
    assert.equal(book.genre, '');
    assert.equal(book.era, '');
  });
});

test('配置坏了就拦下点名：不悄悄按默认目录读写', async () => {
  await withTempRepo(async (repoRoot) => {
    await addProject(repoRoot, '001_甲书', '{ 不是 JSON');
    await assert.rejects(
      () => loadActiveProjectPaths(repoRoot),
      (error: unknown) =>
        error instanceof ActiveProjectError &&
        /不是合法的 JSON：projects\/001_甲书\/ledger\/pipeline_config\.json/.test(error.message),
    );
    await addProject(repoRoot, '001_甲书', '[1,2]');
    await assert.rejects(
      () => loadActiveProjectPaths(repoRoot),
      (error: unknown) => error instanceof ActiveProjectError && /不是一个 JSON 对象/.test(error.message),
    );
    await addProject(repoRoot, '001_甲书', JSON.stringify({ manuscript_dir: '../别处' }));
    await assert.rejects(() => loadActiveProjectPaths(repoRoot), /manuscript_dir 无效/);
  });
});

test('一个项目都没有：把原因原样报出来', async () => {
  await withTempRepo(async (repoRoot) => {
    await assert.rejects(
      () => loadActiveProjectPaths(repoRoot),
      (error: unknown) =>
        error instanceof ActiveProjectError && /没有找到任何小说项目/.test(error.message),
    );
  });
});
