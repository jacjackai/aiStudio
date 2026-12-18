import test from 'node:test';
import assert from 'node:assert/strict';
import {
  mkdir,
  mkdtemp,
  readFile,
  readdir,
  rm,
  stat,
  writeFile,
} from 'node:fs/promises';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import {
  PROJECT_SCAFFOLD_DIRS,
  PROJECT_TEMPLATE_DIR_REL,
  PROJECT_TEMPLATE_FILES,
  buildStructuralFiles,
  createProject,
  renderProjectTemplate,
  validateScaffoldInput,
} from './projectScaffold.ts';

const validInput = {
  code: '007',
  title: '新项目',
  genre: '科幻',
  era: '近未来',
  repo: 'jacjackai/aiStudio',
};

async function withTempRepo(run: (repoRoot: string) => Promise<void>): Promise<void> {
  const repoRoot = await mkdtemp(join(tmpdir(), 'project-scaffold-test-'));
  try {
    await run(repoRoot);
  } finally {
    await rm(repoRoot, { recursive: true, force: true });
  }
}

async function makeTemplateFixture(
  repoRoot: string,
  options: { omitTemplate?: string; omitRedlines?: boolean } = {},
): Promise<string> {
  for (const relPath of PROJECT_TEMPLATE_FILES) {
    if (relPath === options.omitTemplate) continue;
    const templatePath = join(repoRoot, PROJECT_TEMPLATE_DIR_REL, ...relPath.split('/'));
    await mkdir(join(templatePath, '..'), { recursive: true });
    await writeFile(
      templatePath,
      relPath + ' :: {{title}} :: {{code}} :: {{genre}} :: {{era}}\n',
      'utf8',
    );
  }

  const redlinesRel = 'system/templates/author_redlines.default.md';
  const redlinesPath = join(repoRoot, redlinesRel);
  if (!options.omitRedlines) {
    await mkdir(join(redlinesPath, '..'), { recursive: true });
    await writeFile(redlinesPath, Buffer.from([0x23, 0x20, 0xe4, 0xb8, 0xad, 0xe6, 0x96, 0x87, 0x0a]));
  }
  return redlinesRel;
}

async function assertNoProjectOrTempDir(repoRoot: string): Promise<void> {
  try {
    const entries = await readdir(join(repoRoot, 'projects'));
    assert.equal(entries.some((entry) => entry.startsWith('.creating-')), false);
    assert.equal(entries.includes('007_新项目'), false);
  } catch (error) {
    assert.ok(error instanceof Error && 'code' in error && (error as NodeJS.ErrnoException).code === 'ENOENT');
  }
}

test('输入校验拒绝非法编号、书名及目录名禁用字符', () => {
  const invalidCases: Array<{ input: typeof validInput; message: RegExp }> = [
    { input: { ...validInput, code: '07' }, message: /编号/ },
    { input: { ...validInput, code: '000' }, message: /编号/ },
    { input: { ...validInput, code: '0A7' }, message: /编号/ },
    { input: { ...validInput, title: '   ' }, message: /书名不能为空/ },
    { input: { ...validInput, title: '书'.repeat(41) }, message: /书名不能超过 40 字/ },
  ];

  for (const item of invalidCases) {
    assert.throws(() => validateScaffoldInput(item.input), item.message);
  }

  for (const forbidden of ['/', '\\', ':', '*', '?', '"', '<', '>', '|']) {
    assert.throws(
      () => validateScaffoldInput({ ...validInput, title: '书' + forbidden + '名' }),
      /书名含有不能用于目录名的字符/,
      '应拒绝字符 ' + forbidden,
    );
  }
  assert.throws(
    () => validateScaffoldInput({ ...validInput, title: '书\u0001名' }),
    /书名含有不能用于目录名的字符/,
  );
  assert.doesNotThrow(() => validateScaffoldInput({
    ...validInput,
    title: '  合法书名  ',
    genre: ' ',
    era: ' ',
    repo: ' ',
  }));
});

test('buildStructuralFiles 恰好生成七份结构文件且键序、默认值固定', () => {
  const files = buildStructuralFiles(validInput);
  assert.deepEqual(
    files.map((file) => file.relPath),
    [
      'ledger/pipeline_config.json',
      'ledger/planning_state.json',
      'ledger/emergence_registry.json',
      'ledger/objects.json',
      'ledger/ledger.json',
      'ledger/events.jsonl',
      'outline/state-snapshot.json',
    ],
  );

  const config = JSON.parse(files[0].content);
  assert.deepEqual(Object.keys(config), [
    'schema',
    'project',
    'repo',
    'genre',
    'era',
    'manuscript_dir',
    'chapter_file',
    'card_dir',
    'card_file',
    'keywords_file',
    'object_ledger',
    'char_min',
    'char_max',
    'target_word_range',
    'forbid_names',
    'banned_words',
    'allowed_latin_tokens',
    'pov_names',
  ]);
  assert.deepEqual(config, {
    schema: 1,
    project: 'projects/007_新项目',
    repo: 'jacjackai/aiStudio',
    genre: '科幻',
    era: '近未来',
    manuscript_dir: 'manuscript/第一卷',
    chapter_file: '第{num:02d}章.md',
    card_dir: 'outline/章节卡',
    card_file: '第{num:02d}章.md',
    keywords_file: 'outline/keywords/第{num:02d}章.txt',
    object_ledger: 'objects.json',
    char_min: 2000,
    char_max: 5200,
    target_word_range: '2800-3800',
    forbid_names: '',
    banned_words: '',
    allowed_latin_tokens: '',
    pov_names: '',
  });

  const planning = JSON.parse(files[1].content);
  assert.deepEqual(Object.keys(planning), [
    'schema_version',
    'project_id',
    'plan_version',
    'last_arc_checkpoint_chapter',
    'arc_checkpoint_interval',
    'author_constraints',
    'author_approvals',
    'facts',
    'artifacts',
    'decisions',
    'evidence_registry',
  ]);
  assert.equal(planning.plan_version, 2);
  assert.equal(planning.last_arc_checkpoint_chapter, 0);
  assert.equal(planning.arc_checkpoint_interval, 4);
  assert.deepEqual(JSON.parse(files[2].content), {
    schema_version: 1,
    project_id: 'projects/007_新项目',
    entries: [],
  });
  assert.equal(files[3].content, '[]\n');
  assert.equal(files[4].content, '{}\n');
  assert.equal(files[5].content, '');
  assert.deepEqual(JSON.parse(files[6].content), {
    schema_version: 1,
    project_id: 'projects/007_新项目',
    entries: [],
  });
  for (const file of files.filter((item) => item.relPath.endsWith('.json'))) {
    assert.equal(file.content.endsWith('\n'), true);
  }
  for (const index of [0, 1, 2, 6]) {
    assert.equal(files[index].content.includes('  "'), true);
  }
});

test('模板渲染替换四种占位符，空 genre 与 era 写成待定', () => {
  const rendered = renderProjectTemplate(
    '{{title}}|{{code}}|{{genre}}|{{era}}',
    { ...validInput, title: '  新书  ', genre: '  ', era: '  ' },
  );
  assert.equal(rendered, '新书|007|待定|待定');
  assert.equal(
    renderProjectTemplate('{{title}}', { ...validInput, title: '$&新书' }),
    '$&新书',
  );
});

test('createProject 成功时先铺齐模板、结构文件、九个目录并逐字节复制红线', async () => {
  await withTempRepo(async (repoRoot) => {
    const redlinesRel = await makeTemplateFixture(repoRoot);
    const expectedRedlines = await readFile(join(repoRoot, redlinesRel));
    const result = await createProject(repoRoot, validInput, {
      authorRedlinesDefaultRel: redlinesRel,
    });

    assert.equal(result.projectDir, '007_新项目');
    assert.deepEqual(result.dirs, [...PROJECT_SCAFFOLD_DIRS]);
    assert.equal(result.files.length, 19);

    const projectRoot = join(repoRoot, 'projects', result.projectDir);
    for (const relPath of result.files) {
      await stat(join(projectRoot, ...relPath.split('/')));
    }
    for (const relDir of PROJECT_SCAFFOLD_DIRS) {
      assert.equal((await stat(join(projectRoot, ...relDir.split('/')))).isDirectory(), true);
    }
    assert.deepEqual(
      await readFile(join(projectRoot, 'ledger', 'author_redlines.md')),
      expectedRedlines,
    );

    const actualFiles: string[] = [];
    async function walk(directory: string, prefix = ''): Promise<void> {
      for (const entry of await readdir(directory, { withFileTypes: true })) {
        const rel = prefix ? prefix + '/' + entry.name : entry.name;
        if (entry.isDirectory()) {
          await walk(join(directory, entry.name), rel);
        } else {
          actualFiles.push(rel);
        }
      }
    }
    await walk(projectRoot);
    assert.deepEqual(actualFiles.sort(), [...result.files].sort());

    for (const relPath of PROJECT_TEMPLATE_FILES) {
      const rendered = await readFile(join(projectRoot, ...relPath.split('/')), 'utf8');
      assert.equal(rendered.includes('{{'), false, relPath);
      assert.equal(rendered.includes('新项目'), true, relPath);
      assert.equal(rendered.includes('007'), true, relPath);
      assert.equal(rendered.includes('科幻'), true, relPath);
      assert.equal(rendered.includes('近未来'), true, relPath);
    }
  });
});

test('目标目录已存在时拒绝且不改变原目录、不产生临时目录', async () => {
  await withTempRepo(async (repoRoot) => {
    const target = join(repoRoot, 'projects', '007_新项目');
    await mkdir(target, { recursive: true });
    await writeFile(join(target, 'keep.txt'), 'keep', 'utf8');
    const before = await readdir(join(repoRoot, 'projects'));

    await assert.rejects(
      () => createProject(repoRoot, validInput, {
        authorRedlinesDefaultRel: 'system/templates/missing.md',
      }),
      /项目目录已存在：007_新项目/,
    );

    assert.deepEqual(await readdir(join(repoRoot, 'projects')), before);
    assert.equal(await readFile(join(target, 'keep.txt'), 'utf8'), 'keep');
  });
});

test('缺任一项目模板时点名失败，且不留下项目目录或临时目录', async () => {
  await withTempRepo(async (repoRoot) => {
    const missing = PROJECT_TEMPLATE_FILES[4];
    const redlinesRel = await makeTemplateFixture(repoRoot, { omitTemplate: missing });

    await assert.rejects(
      () => createProject(repoRoot, validInput, {
        authorRedlinesDefaultRel: redlinesRel,
      }),
      (error: unknown) =>
        error instanceof Error &&
        error.message.includes(PROJECT_TEMPLATE_DIR_REL + '/' + missing),
    );
    await assertNoProjectOrTempDir(repoRoot);
  });
});

test('缺作者红线模板时点名失败，且不留下项目目录或临时目录', async () => {
  await withTempRepo(async (repoRoot) => {
    const redlinesRel = await makeTemplateFixture(repoRoot, { omitRedlines: true });

    await assert.rejects(
      () => createProject(repoRoot, validInput, {
        authorRedlinesDefaultRel: redlinesRel,
      }),
      (error: unknown) =>
        error instanceof Error && error.message.includes(redlinesRel),
    );
    await assertNoProjectOrTempDir(repoRoot);
  });
});
