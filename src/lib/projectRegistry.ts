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
  source: 'setting' | 'only-one';
  note: string;
}

// 认不出当前项目：盘上不止一本书，而本机设置缺失、损坏，或指向的项目已经不在了。
// 这时不替作者猜（猜最低编号的话，人以为在写新书，读写却落在 001 上）——报出原因，等作者在顶栏重新选一本
export type UnresolvedReason = 'missing' | 'broken' | 'stale';

export interface UnresolvedCurrentProject {
  project: null;
  source: 'unresolved';
  reason: UnresolvedReason;
  note: string;
  // 本机设置里记的项目目录名（缺失或损坏时为 null）
  settingDir: string | null;
}

export type CurrentProjectResolution = ResolvedCurrentProject | UnresolvedCurrentProject;

// 本机当前项目设置的原样读数
export type CurrentProjectSetting =
  | { state: 'missing' }
  | { state: 'broken' }
  | { state: 'ok'; dir: string };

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

export async function readCurrentProjectSetting(repoRoot: string): Promise<CurrentProjectSetting> {
  let content: string;
  try {
    content = await readFile(join(repoRoot, CURRENT_PROJECT_FILE), 'utf8');
  } catch (error) {
    if (isNodeError(error) && error.code === 'ENOENT') return { state: 'missing' };
    throw error;
  }

  let value: unknown;
  try {
    value = JSON.parse(content);
  } catch {
    return { state: 'broken' };
  }

  if (
    !value ||
    typeof value !== 'object' ||
    Array.isArray(value) ||
    !('currentProject' in value)
  ) {
    return { state: 'broken' };
  }

  const currentProject = (value as Record<string, unknown>).currentProject;
  return typeof currentProject === 'string' && currentProject.trim()
    ? { state: 'ok', dir: currentProject.trim() }
    : { state: 'broken' };
}

export async function readCurrentProjectDir(repoRoot: string): Promise<string | null> {
  const setting = await readCurrentProjectSetting(repoRoot);
  return setting.state === 'ok' ? setting.dir : null;
}

// 本机设置没指向一个在册项目时，说明是哪一种情况
function describeSetting(setting: CurrentProjectSetting): { reason: UnresolvedReason; short: string } {
  if (setting.state === 'missing') return { reason: 'missing', short: '本机还没设置当前项目' };
  if (setting.state === 'broken') {
    return {
      reason: 'broken',
      short: '本机的当前项目设置损坏（' + CURRENT_PROJECT_FILE + ' 不是合法的 JSON，或缺「currentProject」一项）',
    };
  }
  return { reason: 'stale', short: '本机设置指向的「' + setting.dir + '」已不存在' };
}

export async function resolveCurrentProject(repoRoot: string): Promise<CurrentProjectResolution> {
  const projects = await listProjects(repoRoot);
  if (projects.length === 0) {
    throw new Error(
      '没有找到任何小说项目（projects/ 下没有「编号_书名/ledger/pipeline_config.json」）',
    );
  }

  const setting = await readCurrentProjectSetting(repoRoot);
  const settingDir = setting.state === 'ok' ? setting.dir : null;
  const selected = settingDir
    ? projects.find((project) => project.dir === settingDir)
    : undefined;
  if (selected) {
    return { project: selected, source: 'setting', note: '' };
  }

  const why = describeSetting(setting);

  // 只有一本书：没有别的可选，照旧自动认它，并说明是怎么定下来的
  if (projects.length === 1) {
    return {
      project: projects[0],
      source: 'only-one',
      note: why.short + '，已自动改用唯一项目',
    };
  }

  // 不止一本：不猜。报出原因，由作者在顶栏重新选一本——猜最低编号的话，
  // 人以为在写新书，读写却落在编号最小的那本上
  return {
    project: null,
    source: 'unresolved',
    reason: why.reason,
    note: why.short + '——盘上有 ' + projects.length + ' 本书，工作台不猜是哪一本，请在右上角重新选择',
    settingDir,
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
