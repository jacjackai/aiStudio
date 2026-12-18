// 项目发现与本机当前项目设置；当前项目只写入仓库根的 studio.local.json。

import type { Dirent } from 'node:fs';
import { readFile, readdir, rename, rm, stat, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { parseProjectDirName } from './projectIdentity.ts';

export const CURRENT_PROJECT_FILE = 'studio.local.json';

export interface WorkspaceProject {
  dir: string;
  code: string;
  title: string;
}

export interface ResolvedCurrentProject {
  project: WorkspaceProject;
  source: 'setting' | 'only-one' | 'lowest-code';
  note: string;
}

function isNodeError(error: unknown): error is NodeJS.ErrnoException {
  return error instanceof Error && 'code' in error;
}

export async function listProjects(repoRoot: string): Promise<WorkspaceProject[]> {
  const projectsRoot = join(repoRoot, 'projects');
  let entries: Dirent[];
  try {
    entries = await readdir(projectsRoot, { withFileTypes: true });
  } catch (error) {
    if (isNodeError(error) && error.code === 'ENOENT') return [];
    throw error;
  }

  const projects: WorkspaceProject[] = [];
  for (const entry of entries) {
    if (!entry.isDirectory()) continue;

    const parsed = parseProjectDirName(entry.name);
    if (!parsed) continue;

    const configPath = join(projectsRoot, entry.name, 'ledger', 'pipeline_config.json');
    try {
      const info = await stat(configPath);
      if (!info.isFile()) continue;
    } catch (error) {
      if (isNodeError(error) && (error.code === 'ENOENT' || error.code === 'ENOTDIR')) {
        continue;
      }
      throw error;
    }

    projects.push({ dir: parsed.dir, code: parsed.code, title: parsed.title });
  }

  projects.sort((left, right) => {
    const leftCode = BigInt(left.code);
    const rightCode = BigInt(right.code);
    if (leftCode < rightCode) return -1;
    if (leftCode > rightCode) return 1;
    if (left.dir < right.dir) return -1;
    if (left.dir > right.dir) return 1;
    return 0;
  });
  return projects;
}

export async function readCurrentProjectDir(repoRoot: string): Promise<string | null> {
  let content: string;
  try {
    content = await readFile(join(repoRoot, CURRENT_PROJECT_FILE), 'utf8');
  } catch (error) {
    if (isNodeError(error) && error.code === 'ENOENT') return null;
    throw error;
  }

  let value: unknown;
  try {
    value = JSON.parse(content);
  } catch {
    return null;
  }

  if (
    !value ||
    typeof value !== 'object' ||
    Array.isArray(value) ||
    !('currentProject' in value)
  ) {
    return null;
  }

  const currentProject = (value as Record<string, unknown>).currentProject;
  return typeof currentProject === 'string' && currentProject.trim()
    ? currentProject.trim()
    : null;
}

export async function resolveCurrentProject(repoRoot: string): Promise<ResolvedCurrentProject> {
  const projects = await listProjects(repoRoot);
  if (projects.length === 0) {
    throw new Error(
      '没有找到任何小说项目（projects/ 下没有「编号_书名/ledger/pipeline_config.json」）',
    );
  }

  const setting = await readCurrentProjectDir(repoRoot);
  const selected = setting ? projects.find((project) => project.dir === setting) : undefined;
  if (selected) {
    return { project: selected, source: 'setting', note: '' };
  }

  if (projects.length === 1) {
    return {
      project: projects[0],
      source: 'only-one',
      note: setting
        ? '本机设置指向的「' + setting + '」已不存在，已自动改用唯一项目'
        : '本机还没设置当前项目，已自动改用唯一项目',
    };
  }

  return {
    project: projects[0],
    source: 'lowest-code',
    note: '本机还没设置当前项目，已自动选用编号最小的项目',
  };
}

export async function setCurrentProjectDir(repoRoot: string, dir: string): Promise<void> {
  const projects = await listProjects(repoRoot);
  if (!projects.some((project) => project.dir === dir)) {
    throw new Error('要切换到的项目不存在：' + dir);
  }

  const settingPath = join(repoRoot, CURRENT_PROJECT_FILE);
  const tempPath = settingPath + '.tmp';
  const content = '{\n  "currentProject": ' + JSON.stringify(dir) + '\n}\n';

  try {
    await writeFile(tempPath, content, 'utf8');
    await rename(tempPath, settingPath);
  } catch (error) {
    await rm(tempPath, { force: true }).catch(() => undefined);
    throw error;
  }
}

export function nextFreeProjectCode(codes: readonly string[]): string {
  const used = new Set(codes);
  for (let number = 1; number <= 999; number += 1) {
    const code = String(number).padStart(3, '0');
    if (!used.has(code)) return code;
  }
  throw new Error('三位编号已用满');
}
