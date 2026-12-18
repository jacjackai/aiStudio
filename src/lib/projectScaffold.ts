// 新项目骨架生成：先在内存备齐全部内容，再写临时目录并原子改名。

import { randomBytes } from 'node:crypto';
import { mkdir, readFile, lstat, rename, rm, writeFile } from 'node:fs/promises';
import { dirname, join, resolve, relative, isAbsolute } from 'node:path';
import { isSafeProjectRelativePath } from './projectIdentity.ts';

export interface ScaffoldInput {
  code: string;
  title: string;
  genre: string;
  era: string;
  repo: string;
}

export interface ScaffoldFile {
  relPath: string;
  content: string;
}

export const PROJECT_TEMPLATE_DIR_REL = 'system/templates/project';

export const PROJECT_TEMPLATE_FILES: readonly string[] = [
  'README.md',
  'STATUS.md',
  '作者裁定录.md',
  '验收变量.md',
  'characters/README.md',
  'worldbuilding/README.md',
  'worldbuilding/世界观.md',
  'outline/README.md',
  'outline/全书结构.md',
  'outline/第一卷规划.md',
  'manuscript/README.md',
];

export const PROJECT_SCAFFOLD_DIRS: readonly string[] = [
  'characters',
  'worldbuilding',
  'outline/章节卡',
  'outline/keywords',
  'manuscript/第一卷',
  'ledger/review_records',
  'ledger/runs',
  'ledger/state_changes',
  'ledger/emergence_assessments',
];

const CONTROL_CHARS = /[\u0000-\u001f]/;
const FORBIDDEN_TITLE_CHARS = /[\/\\:*?"<>|]/;

function normalizedInput(input: ScaffoldInput): ScaffoldInput {
  return {
    code: input.code,
    title: input.title.trim(),
    genre: input.genre.trim(),
    era: input.era.trim(),
    repo: input.repo.trim(),
  };
}

function isNodeError(error: unknown): error is NodeJS.ErrnoException {
  return error instanceof Error && 'code' in error;
}

export function validateScaffoldInput(input: ScaffoldInput): void {
  if (!/^\d{3}$/.test(input.code) || input.code === '000') {
    throw new Error('编号须为三位数字且不能是 000');
  }

  const title = typeof input.title === 'string' ? input.title.trim() : '';
  if (!title) throw new Error('书名不能为空');
  if (Array.from(title).length > 40) throw new Error('书名不能超过 40 字');
  if (FORBIDDEN_TITLE_CHARS.test(title) || CONTROL_CHARS.test(title)) {
    throw new Error('书名含有不能用于目录名的字符');
  }

  // 其余三个字段仅做去首尾空白；允许为空。
  if (typeof input.genre !== 'string' || typeof input.era !== 'string' || typeof input.repo !== 'string') {
    throw new Error('类型、故事年代和仓库字段必须是字符串');
  }
}

function jsonFile(relPath: string, value: unknown): ScaffoldFile {
  return { relPath, content: JSON.stringify(value, null, 2) + '\n' };
}

export function buildStructuralFiles(input: ScaffoldInput): ScaffoldFile[] {
  validateScaffoldInput(input);
  const normalized = normalizedInput(input);
  const projectDir = normalized.code + '_' + normalized.title;
  const projectId = 'projects/' + projectDir;

  const pipelineConfig = {
    schema: 1,
    project: projectId,
    repo: normalized.repo,
    genre: normalized.genre,
    era: normalized.era,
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
  };

  const planningState = {
    schema_version: 1,
    project_id: projectId,
    plan_version: 2,
    last_arc_checkpoint_chapter: 0,
    arc_checkpoint_interval: 4,
    author_constraints: [],
    author_approvals: [],
    facts: [],
    artifacts: [],
    decisions: [],
    evidence_registry: [],
  };

  return [
    jsonFile('ledger/pipeline_config.json', pipelineConfig),
    jsonFile('ledger/planning_state.json', planningState),
    jsonFile('ledger/emergence_registry.json', {
      schema_version: 1,
      project_id: projectId,
      entries: [],
    }),
    { relPath: 'ledger/objects.json', content: '[]\n' },
    { relPath: 'ledger/ledger.json', content: '{}\n' },
    { relPath: 'ledger/events.jsonl', content: '' },
    jsonFile('outline/state-snapshot.json', {
      schema_version: 1,
      project_id: projectId,
      entries: [],
    }),
  ];
}

export function renderProjectTemplate(template: string, input: ScaffoldInput): string {
  const normalized = normalizedInput(input);
  const values: Record<string, string> = {
    title: normalized.title,
    code: normalized.code,
    genre: normalized.genre || '待定',
    era: normalized.era || '待定',
  };

  return template.replace(/\{\{(title|code|genre|era)\}\}/g, (_match, key: string) => values[key]);
}

function toAbsoluteRepoPath(repoRoot: string, relativePath: string): string {
  if (!isSafeProjectRelativePath(relativePath) || isAbsolute(relativePath)) {
    throw new Error('模板路径无效（必须是仓库内的相对路径）：' + relativePath);
  }
  const root = resolve(repoRoot);
  const absolute = resolve(root, ...relativePath.split('/'));
  const rel = relative(root, absolute);
  const separator = process.platform === 'win32' ? '\\' : '/';
  if (rel === '..' || rel.startsWith('..' + separator) || isAbsolute(rel)) {
    throw new Error('模板路径超出仓库范围：' + relativePath);
  }
  return absolute;
}

export async function createProject(
  repoRoot: string,
  input: ScaffoldInput,
  options: { authorRedlinesDefaultRel: string },
): Promise<{ projectDir: string; files: string[]; dirs: string[] }> {
  validateScaffoldInput(input);
  const normalized = normalizedInput(input);
  const projectDir = normalized.code + '_' + normalized.title;
  const projectsRoot = join(repoRoot, 'projects');
  const targetDir = join(projectsRoot, projectDir);

  let targetExists = false;
  try {
    await lstat(targetDir);
    targetExists = true;
  } catch (error) {
    if (!isNodeError(error) || error.code !== 'ENOENT') throw error;
  }
  if (targetExists) throw new Error('项目目录已存在：' + projectDir);

  const redlinesPath = toAbsoluteRepoPath(repoRoot, options.authorRedlinesDefaultRel);
  let redlinesContent: Buffer;
  try {
    redlinesContent = await readFile(redlinesPath);
  } catch (error) {
    throw new Error('读取作者红线模板失败：' + options.authorRedlinesDefaultRel, { cause: error });
  }

  const renderedTemplates: ScaffoldFile[] = [];
  for (const relPath of PROJECT_TEMPLATE_FILES) {
    const templatePath = join(repoRoot, PROJECT_TEMPLATE_DIR_REL, ...relPath.split('/'));
    let template: string;
    try {
      template = await readFile(templatePath, 'utf8');
    } catch (error) {
      throw new Error('读取项目模板失败：' + PROJECT_TEMPLATE_DIR_REL + '/' + relPath, { cause: error });
    }
    renderedTemplates.push({ relPath, content: renderProjectTemplate(template, normalized) });
  }

  const structuralFiles = buildStructuralFiles(normalized);
  const files = [
    ...structuralFiles,
    ...renderedTemplates,
    { relPath: 'ledger/author_redlines.md', content: redlinesContent },
  ];
  const filePaths = files.map((file) => file.relPath);

  await mkdir(projectsRoot, { recursive: true });

  let tempDir = '';
  for (let attempt = 0; attempt < 8; attempt += 1) {
    const suffix = randomBytes(3).toString('hex');
    const candidate = join(projectsRoot, '.creating-' + projectDir + '-' + suffix);
    try {
      await mkdir(candidate);
      tempDir = candidate;
      break;
    } catch (error) {
      if (!isNodeError(error) || error.code !== 'EEXIST') throw error;
    }
  }
  if (!tempDir) throw new Error('无法创建项目临时目录，请重试');

  try {
    for (const relDir of PROJECT_SCAFFOLD_DIRS) {
      await mkdir(join(tempDir, ...relDir.split('/')), { recursive: true });
    }

    for (const file of files) {
      const absolutePath = join(tempDir, ...file.relPath.split('/'));
      await mkdir(dirname(absolutePath), { recursive: true });
      await writeFile(absolutePath, file.content);
    }

    await rename(tempDir, targetDir);
  } catch (error) {
    await rm(tempDir, { recursive: true, force: true }).catch(() => undefined);
    throw error;
  }

  return { projectDir, files: filePaths, dirs: [...PROJECT_SCAFFOLD_DIRS] };
}
