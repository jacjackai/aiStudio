// 项目身份与路径只由项目目录名、项目自己的管线配置派生；本模块不访问文件系统。

export const STANDARD_LAYOUT = {
  volumeDir: 'manuscript/第一卷',
  cardDir: 'outline/章节卡',
  keywordsDir: 'outline/keywords',
  worldFile: 'worldbuilding/世界观.md',
  charactersDir: 'characters',
  objectLedgerFile: 'objects.json',
} as const;

export interface ParsedProjectDir {
  dir: string;
  code: string;
  title: string;
}

export type ProjectPipelineConfig = Record<string, unknown>;

const CONTROL_CHARS = /[\u0000-\u001f]/;

export function parseProjectDirName(dir: string): ParsedProjectDir | null {
  if (typeof dir !== 'string') return null;
  const normalized = dir.trim();
  const match = /^(\d{3,})_(.+)$/.exec(normalized);
  if (!match) return null;

  const title = match[2].trim();
  if (
    !title ||
    Array.from(title).length > 80 ||
    title.includes('/') ||
    title.includes('\\') ||
    CONTROL_CHARS.test(title)
  ) {
    return null;
  }

  return { dir: normalized, code: match[1], title };
}

export function isSafeProjectRelativePath(value: string): boolean {
  if (typeof value !== 'string') return false;
  const normalized = value.endsWith('/') ? value.slice(0, -1) : value;
  if (
    !normalized ||
    normalized.startsWith('/') ||
    normalized.includes('\\') ||
    CONTROL_CHARS.test(normalized)
  ) {
    return false;
  }

  const segments = normalized.split('/');
  return segments.every((segment) => segment !== '' && segment !== '.' && segment !== '..');
}

export interface ProjectPaths {
  projectDir: string;
  projectRel: string;
  ledgerRel: string;
  configRel: string;
  runnerConfigRel: string;
  planningStateRel: string;
  objectLedgerRel: string;
  emergenceRel: string;
  reviewRecordsRel: string;
  stateChangesRel: string;
  eventsRel: string;
  ledgerJsonRel: string;
  runsRel: string;
  devPlanRel: string;
  devIdeasRel: string;
  statusRel: string;
  historyRel: string;
  authorRedlinesRel: string;
  cardsRel: string;
  keywordsRel: string;
  draftsRel: string;
  planRel: string;
  worldRel: string;
  charsRel: string;
}

function configuredRelativePath(
  cfg: ProjectPipelineConfig | null | undefined,
  key: string,
  fallback: string,
): string {
  const raw = cfg?.[key];
  if (typeof raw !== 'string' || !raw.trim()) return fallback;

  const value = raw.trim();
  if (!isSafeProjectRelativePath(value)) {
    throw new Error('项目配置的 ' + key + ' 无效（必须是项目内的相对路径）：' + raw);
  }
  return value.endsWith('/') ? value.slice(0, -1) : value;
}

function requireProjectDir(projectDir: string): ParsedProjectDir {
  const parsed = parseProjectDirName(projectDir);
  if (!parsed) {
    throw new Error('项目目录名不合规（应为「编号_书名」）：' + projectDir);
  }
  return parsed;
}

export function resolveProjectPaths(
  projectDir: string,
  cfg: ProjectPipelineConfig | null | undefined,
): ProjectPaths {
  const parsed = requireProjectDir(projectDir);
  const projectRel = 'projects/' + parsed.dir;
  const ledgerRel = projectRel + '/ledger';

  const manuscriptDir = configuredRelativePath(cfg, 'manuscript_dir', STANDARD_LAYOUT.volumeDir);
  const cardDir = configuredRelativePath(cfg, 'card_dir', STANDARD_LAYOUT.cardDir);
  const objectLedger = configuredRelativePath(
    cfg,
    'object_ledger',
    STANDARD_LAYOUT.objectLedgerFile,
  );
  const volumePlan = configuredRelativePath(
    cfg,
    'volume_plan',
    'outline/' + manuscriptDir.split('/').at(-1) + '规划.md',
  );

  return {
    projectDir: parsed.dir,
    projectRel,
    ledgerRel,
    configRel: ledgerRel + '/pipeline_config.json',
    runnerConfigRel: ledgerRel + '/studio_runner_config.json',
    planningStateRel: ledgerRel + '/planning_state.json',
    objectLedgerRel: ledgerRel + '/' + objectLedger,
    emergenceRel: ledgerRel + '/emergence_registry.json',
    reviewRecordsRel: ledgerRel + '/review_records',
    stateChangesRel: ledgerRel + '/state_changes',
    eventsRel: ledgerRel + '/events.jsonl',
    ledgerJsonRel: ledgerRel + '/ledger.json',
    runsRel: ledgerRel + '/runs',
    devPlanRel: ledgerRel + '/dev_plan.json',
    devIdeasRel: ledgerRel + '/dev_ideas.json',
    statusRel: projectRel + '/STATUS.md',
    historyRel: projectRel + '/.history',
    authorRedlinesRel: ledgerRel + '/author_redlines.md',
    cardsRel: projectRel + '/' + cardDir,
    keywordsRel: projectRel + '/' + STANDARD_LAYOUT.keywordsDir,
    draftsRel: projectRel + '/' + manuscriptDir,
    planRel: projectRel + '/' + volumePlan,
    worldRel: projectRel + '/' + STANDARD_LAYOUT.worldFile,
    charsRel: projectRel + '/' + STANDARD_LAYOUT.charactersDir,
  };
}

export interface ProjectIdentity {
  dir: string;
  code: string;
  title: string;
  volumeName: string;
  genre: string;
  era: string;
}

function configText(cfg: ProjectPipelineConfig | null | undefined, key: string): string {
  const value = cfg?.[key];
  return typeof value === 'string' ? value.trim() : '';
}

export function resolveProjectIdentity(
  projectDir: string,
  cfg: ProjectPipelineConfig | null | undefined,
): ProjectIdentity {
  const parsed = requireProjectDir(projectDir);
  const manuscriptDir = configuredRelativePath(cfg, 'manuscript_dir', STANDARD_LAYOUT.volumeDir);

  return {
    dir: parsed.dir,
    code: parsed.code,
    title: parsed.title,
    volumeName: manuscriptDir.split('/').at(-1) ?? '',
    genre: configText(cfg, 'genre'),
    era: configText(cfg, 'era'),
  };
}

// 提示词与初始化卡里要提这本书时用的书目信息：全部由项目目录名与项目配置派生，哪本书都从这里取。
export interface BookIdentity {
  title: string;
  volumeName: string;
  genre: string;
  era: string;
  // 卷规划在项目内的相对路径（不带 projects/<项目>/ 前缀），登记与提示词里引用
  volumePlanRel: string;
}

export function resolveBookIdentity(
  projectDir: string,
  cfg: ProjectPipelineConfig | null | undefined,
): BookIdentity {
  const identity = resolveProjectIdentity(projectDir, cfg);
  const volumePlan = configuredRelativePath(
    cfg,
    'volume_plan',
    'outline/' + identity.volumeName + '规划.md',
  );
  return {
    title: identity.title,
    volumeName: identity.volumeName,
    genre: identity.genre,
    era: identity.era,
    volumePlanRel: volumePlan,
  };
}
