// 「当前项目」的唯一入口：接口层与流水线共用——认当前项目、读项目自己的管线配置、派生全部路径。
// 不缓存：每次调用都现认，顶栏切换项目后下一次调用读到的就是新项目。
import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import {
  resolveProjectPaths,
  type ProjectPaths,
  type ProjectPipelineConfig,
} from './projectIdentity.ts';
import { resolveCurrentProject, type ResolvedCurrentProject } from './projectRegistry.ts';

export interface ActiveProjectPaths {
  current: ResolvedCurrentProject;
  // 项目自己的 ledger/pipeline_config.json（字数、废名、正文目录等）；文件不存在＝空配置
  pipelineCfg: ProjectPipelineConfig;
  paths: ProjectPaths;
}

// 项目解析失败（认不出当前项目、一个项目都没有、配置不是合法 JSON、配置里的路径不合规）：
// 调用方把原因原样回给界面，不吞成「读取失败」
export class ActiveProjectError extends Error {
  // unresolved＝认不出当前项目（盘上不止一本书，本机设置缺失、损坏或指向已删的项目）：
  // 不是服务坏了，是等作者在顶栏选一本——界面按这个代号显示「请选择项目」
  constructor(message: string, readonly kind: 'unresolved' | 'invalid' = 'invalid') {
    super(message);
  }
}

function isNodeError(error: unknown): error is NodeJS.ErrnoException {
  return error instanceof Error && 'code' in error;
}

export async function loadActiveProjectPaths(repoRoot: string): Promise<ActiveProjectPaths> {
  try {
    const resolved = await resolveCurrentProject(repoRoot);
    if (!resolved.project) {
      throw new ActiveProjectError('还没认出当前项目：' + resolved.note, 'unresolved');
    }
    const current: ResolvedCurrentProject = resolved;
    const dir = current.project.dir;
    const configRel = `projects/${dir}/ledger/pipeline_config.json`;
    // 配置坏了就拦下点名：悄悄按默认目录读写，会把文件落到别处去
    let raw: string | null = null;
    try {
      raw = await readFile(join(repoRoot, configRel), 'utf8');
    } catch (error) {
      if (!(isNodeError(error) && error.code === 'ENOENT')) throw error;
    }
    let pipelineCfg: ProjectPipelineConfig = {};
    if (raw !== null) {
      let parsed: unknown;
      try {
        parsed = JSON.parse(raw);
      } catch {
        throw new Error(`项目配置不是合法的 JSON：${configRel}`);
      }
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
        throw new Error(`项目配置不是一个 JSON 对象：${configRel}`);
      }
      pipelineCfg = parsed as ProjectPipelineConfig;
    }
    return { current, pipelineCfg, paths: resolveProjectPaths(dir, pipelineCfg) };
  } catch (error) {
    if (error instanceof ActiveProjectError) throw error;
    throw new ActiveProjectError(error instanceof Error ? error.message : String(error));
  }
}
