import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync } from 'node:fs';
import { mkdir, mkdtemp, readFile, readdir, rm, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import {
  CURRENT_PROJECT_FILE,
  listProjects,
  nextFreeProjectCode,
  readCurrentProjectDir,
  resolveCurrentProject,
  setCurrentProjectDir,
  type ResolvedCurrentProject,
} from './projectRegistry.ts';

async function withTempRepo(run: (repoRoot: string) => Promise<void>): Promise<void> {
  const repoRoot = await mkdtemp(join(tmpdir(), 'project-registry-test-'));
  try {
    await run(repoRoot);
  } finally {
    await rm(repoRoot, { recursive: true, force: true });
  }
}

async function addProject(repoRoot: string, dir: string, withConfig = true): Promise<void> {
  const projectRoot = join(repoRoot, 'projects', dir);
  await mkdir(projectRoot, { recursive: true });
  if (withConfig) {
    const ledgerRoot = join(projectRoot, 'ledger');
    await mkdir(ledgerRoot, { recursive: true });
    await writeFile(join(ledgerRoot, 'pipeline_config.json'), '{}\n', 'utf8');
  }
}

// 断言「认出了」并收窄类型：认不出（project 为 null）时直接判失败，把原因带出来
function resolvedOf(result: Awaited<ReturnType<typeof resolveCurrentProject>>): ResolvedCurrentProject {
  assert.ok(result.project, `以为认出了当前项目，实际认不出：${result.note}`);
  return result as ResolvedCurrentProject;
}

test('projects 不存在时返回空列表，解析当前项目会明确报错', async () => {
  await withTempRepo(async (repoRoot) => {
    assert.deepEqual(await listProjects(repoRoot), []);
    await assert.rejects(
      () => resolveCurrentProject(repoRoot),
      /没有找到任何小说项目/,
    );
  });
});

test('只发现一层合规目录且配置文件必须存在；项目按编号数值升序排列', async () => {
  await withTempRepo(async (repoRoot) => {
    await addProject(repoRoot, '010_十');
    await addProject(repoRoot, '002_二');
    await addProject(repoRoot, '001_一');
    await addProject(repoRoot, '003_缺配置', false);
    await addProject(repoRoot, 'README.md');
    await mkdir(join(repoRoot, 'projects'), { recursive: true });
    await writeFile(join(repoRoot, 'projects', '004_普通文件'), 'not a directory', 'utf8');
    await addProject(repoRoot, '005_嵌套无关', false);
    await writeFile(
      join(repoRoot, 'projects', '005_嵌套无关', 'nested.txt'),
      'not a project config',
      'utf8',
    );

    const projects = await listProjects(repoRoot);
    assert.deepEqual(
      projects.map((project) => project.dir),
      ['001_一', '002_二', '010_十'],
    );
  });
});

test('本机设置缺失、坏 JSON、错误形状或空值时返回 null', async () => {
  await withTempRepo(async (repoRoot) => {
    assert.equal(await readCurrentProjectDir(repoRoot), null);

    const settingPath = join(repoRoot, CURRENT_PROJECT_FILE);
    await writeFile(settingPath, '{bad json', 'utf8');
    assert.equal(await readCurrentProjectDir(repoRoot), null);

    await writeFile(settingPath, '[]', 'utf8');
    assert.equal(await readCurrentProjectDir(repoRoot), null);

    await writeFile(settingPath, '{"currentProject": 42}', 'utf8');
    assert.equal(await readCurrentProjectDir(repoRoot), null);

    await writeFile(settingPath, '{"currentProject":"   "}', 'utf8');
    assert.equal(await readCurrentProjectDir(repoRoot), null);

    await writeFile(settingPath, '{"currentProject":"  001_书名  "}', 'utf8');
    assert.equal(await readCurrentProjectDir(repoRoot), '001_书名');
  });
});

test('resolveCurrentProject：本机设置指向在册项目时就认它', async () => {
  await withTempRepo(async (repoRoot) => {
    await addProject(repoRoot, '002_第二');
    await addProject(repoRoot, '001_第一');

    await writeFile(
      join(repoRoot, CURRENT_PROJECT_FILE),
      '{"currentProject":"002_第二"}',
      'utf8',
    );
    const selected = await resolveCurrentProject(repoRoot);
    assert.equal(resolvedOf(selected).project.dir, '002_第二');
    assert.equal(selected.source, 'setting');
    assert.equal(selected.note, '');
  });
});

test('盘上只有一本书：本机设置缺失、损坏或指向已删的书，都自动认它并说明是怎么定的', async () => {
  await withTempRepo(async (repoRoot) => {
    await addProject(repoRoot, '008_唯一');
    const missing = await resolveCurrentProject(repoRoot);
    assert.equal(resolvedOf(missing).project.dir, '008_唯一');
    assert.equal(missing.source, 'only-one');
    assert.equal(missing.note, '本机还没设置当前项目，已自动改用唯一项目');

    const settingPath = join(repoRoot, CURRENT_PROJECT_FILE);
    await writeFile(settingPath, '{bad json', 'utf8');
    const broken = await resolveCurrentProject(repoRoot);
    assert.equal(resolvedOf(broken).project.dir, '008_唯一');
    assert.equal(broken.source, 'only-one');
    assert.equal(broken.note, '本机的当前项目设置损坏（studio.local.json 不是合法的 JSON，或缺「currentProject」一项），已自动改用唯一项目');

    await writeFile(settingPath, '{"currentProject":"999_已删除"}', 'utf8');
    const stale = await resolveCurrentProject(repoRoot);
    assert.equal(resolvedOf(stale).project.dir, '008_唯一');
    assert.equal(stale.source, 'only-one');
    assert.equal(stale.note, '本机设置指向的「999_已删除」已不存在，已自动改用唯一项目');
  });
});

test('盘上不止一本书而认不出当前项目：不猜，报出原因（设置缺失／损坏／指向已删的书），不动盘上任何文件', async () => {
  await withTempRepo(async (repoRoot) => {
    await addProject(repoRoot, '002_第二');
    await addProject(repoRoot, '001_第一');
    const settingPath = join(repoRoot, CURRENT_PROJECT_FILE);

    // 设置文件不存在：以前会落到编号最小的 001 上，现在认不出就是认不出
    const missing = await resolveCurrentProject(repoRoot);
    assert.equal(missing.project, null);
    assert.equal(missing.source, 'unresolved');
    assert.equal(missing.reason, 'missing');
    assert.equal(missing.settingDir, null);
    assert.equal(missing.note, '本机还没设置当前项目——盘上有 2 本书，工作台不猜是哪一本，请在右上角重新选择');
    assert.equal(existsSync(settingPath), false);

    const brokenRaw = '{"currentProject": 42}';
    await writeFile(settingPath, brokenRaw, 'utf8');
    const broken = await resolveCurrentProject(repoRoot);
    assert.equal(broken.project, null);
    assert.equal(broken.source, 'unresolved');
    assert.equal(broken.reason, 'broken');
    assert.ok(broken.note.startsWith('本机的当前项目设置损坏（studio.local.json'));
    // 坏文件原样留着：认不出就报错，不替作者改写或删掉本机设置
    assert.equal(await readFile(settingPath, 'utf8'), brokenRaw);

    await writeFile(settingPath, '{"currentProject":"999_已删除"}', 'utf8');
    const stale = await resolveCurrentProject(repoRoot);
    assert.equal(stale.project, null);
    assert.equal(stale.source, 'unresolved');
    assert.equal(stale.reason, 'stale');
    assert.equal(stale.settingDir, '999_已删除');
    assert.equal(stale.note, '本机设置指向的「999_已删除」已不存在——盘上有 2 本书，工作台不猜是哪一本，请在右上角重新选择');
    assert.deepEqual((await readdir(join(repoRoot, 'projects'))).sort(), ['001_第一', '002_第二']);
  });
});

test('切换不存在项目时不写文件；切换成功时内容精确且不残留 tmp', async () => {
  await withTempRepo(async (repoRoot) => {
    await addProject(repoRoot, '003_三');
    await assert.rejects(
      () => setCurrentProjectDir(repoRoot, '004_不存在'),
      /要切换到的项目不存在：004_不存在/,
    );
    assert.equal(await readCurrentProjectDir(repoRoot), null);

    await setCurrentProjectDir(repoRoot, '003_三');
    assert.equal(
      await readFile(join(repoRoot, CURRENT_PROJECT_FILE), 'utf8'),
      '{\n  "currentProject": "003_三"\n}\n',
    );
    assert.equal(
      (await readdir(repoRoot)).includes(CURRENT_PROJECT_FILE + '.tmp'),
      false,
    );
  });
});

test('nextFreeProjectCode 从 001 找起，跳过已占编号并在满额时报错', () => {
  assert.equal(nextFreeProjectCode([]), '001');
  assert.equal(nextFreeProjectCode(['001', '002']), '003');
  assert.equal(nextFreeProjectCode(['001', '003']), '002');
  assert.throws(
    () => nextFreeProjectCode(Array.from({ length: 999 }, (_value, index) =>
      String(index + 1).padStart(3, '0'),
    )),
    /三位编号已用满/,
  );
});
