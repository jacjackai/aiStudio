import test from 'node:test';
import assert from 'node:assert/strict';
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

test('resolveCurrentProject 覆盖 setting、only-one 与 lowest-code 三种来源', async () => {
  await withTempRepo(async (repoRoot) => {
    await addProject(repoRoot, '002_第二');
    await addProject(repoRoot, '001_第一');

    await writeFile(
      join(repoRoot, CURRENT_PROJECT_FILE),
      '{"currentProject":"002_第二"}',
      'utf8',
    );
    const selected = await resolveCurrentProject(repoRoot);
    assert.equal(selected.project.dir, '002_第二');
    assert.equal(selected.source, 'setting');
    assert.equal(selected.note, '');

    await rm(join(repoRoot, CURRENT_PROJECT_FILE));
    const fallback = await resolveCurrentProject(repoRoot);
    assert.equal(fallback.project.dir, '001_第一');
    assert.equal(fallback.source, 'lowest-code');
    assert.equal(fallback.note, '本机还没设置当前项目，已自动选用编号最小的项目');
  });

  await withTempRepo(async (repoRoot) => {
    await addProject(repoRoot, '008_唯一');
    const fallback = await resolveCurrentProject(repoRoot);
    assert.equal(fallback.source, 'only-one');
    assert.equal(fallback.note, '本机还没设置当前项目，已自动改用唯一项目');

    await writeFile(
      join(repoRoot, CURRENT_PROJECT_FILE),
      '{"currentProject":"999_已删除"}',
      'utf8',
    );
    const stale = await resolveCurrentProject(repoRoot);
    assert.equal(stale.source, 'only-one');
    assert.equal(stale.note, '本机设置指向的「999_已删除」已不存在，已自动改用唯一项目');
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
