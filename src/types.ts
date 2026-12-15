export type TabKey =
  | 'overview'
  | 'studio'
  | 'characters'
  | 'reader'
  | 'docs'
  | 'settings';

export interface DiagramEntry {
  id: string;
  title: string;
  url: string;
}

export interface PipelineConfig {
  project?: string;
  manuscript_dir?: string;
  card_dir?: string;
  char_min?: number;
  char_max?: number;
  forbid_names?: string;
  banned_words?: string;
  pov_names?: string;
}

export interface WorkspaceSummary {
  projectTitle: string;
  projectCode: string;
  genre: string;
  era: string;
  pipelineConfig: PipelineConfig;
  statusMarkdown: string;
  counts: {
    characters: number;
    skills: number;
    collabTasks: number;
    archivedChapters: number;
  };
  diagrams: DiagramEntry[];
}

export interface CharacterItem {
  id: string;
  name: string;
  filename: string;
  tier:
    | 'core'
    | 'stage-a'
    | 'stage-b'
    | 'stage-c'
    | 'stage-d'
    | 'stage-e'
    | 'other';
  tierLabel: string;
  summary: string;
  lineCount: number;
  content: string;
}

export interface ChapterPara {
  line: number;
  text: string;
}

export interface ChapterItem {
  n: number;
  label: string;
  title: string;
  chars: number;
  lines: number;
  paras: number;
  paras_data: ChapterPara[];
  card: string;
  author: string;
  verified: string;
  path: string;
  card_path: string;
}

export interface DocIndexItem {
  id: string;
  title: string;
  group: string;
  path: string;
  description: string;
}

export interface StudioChapterSummary {
  chapterNum: string;
  title: string;
  hasCard: boolean;
  hasDraft: boolean;
  draftChars: number;
}

export interface StudioChapterDetail {
  chapterNum: string;
  cardPath: string;
  draftPath: string;
  hasCard: boolean;
  hasDraft: boolean;
  cardContent: string;
  draftContent: string;
}

export interface CardCheckItem {
  check: string;
  verdict: 'PASS' | 'FAIL' | 'WARN' | 'SKIP';
  msg: string;
}

export interface CardCheckResult {
  exitCode: number;
  report: {
    file: string;
    rc: number;
    checks: CardCheckItem[];
  } | null;
  rawOutput: string;
}

export interface DraftCheckResult {
  exitCode: number;
  metrics: {
    rc: number;
    chars_no_ws: number;
    total_chars: number;
    hanzi: number;
    hits: Record<string, number>;
    in_range: boolean;
    over_target: boolean;
    target_max: number;
    hard_max: number;
    trim_required: boolean;
  } | null;
  rawOutput: string;
}

export interface ArcCheckpointStatus {
  due: boolean;
  reasons: Array<'interval' | 'emergence'>;
  latestChapter: number;
  lastCheckpointChapter: number;
  chaptersSince: number;
  interval: number;
  pendingEmergences: number;
  message: string;
}

export interface ArcCheckpointResponse {
  status: ArcCheckpointStatus;
  questions: string[];
}

export type PipelineMode = 'full' | 'card-only' | 'draft-only';
export type PipelineWorkMode = 'collaborative' | 'standalone';
export type PipelineStageKey = 'arc' | 'card' | 'draft' | 'reviewLedger';
export type PipelineThinkingLevel = 'LOW' | 'MEDIUM' | 'HIGH' | 'XHIGH';
export type ArcCheckpointPolicy = 'auto-calibrate' | 'pause' | 'ignore';
export type TargetWordRange = '2400-3600' | '2800-3800' | '3500-4800';
export type LlmProviderType = 'gemini' | 'openai-compatible' | 'anthropic';
export type AllowedApiKeyEnvVar = string;

export interface LlmModelConfig {
  provider: LlmProviderType;
  presetId: string;
  modelId: string;
  baseUrl: string;
  apiKeyEnvVar: AllowedApiKeyEnvVar;
  temperature: number;
  maxTokens: number;
}

export interface LlmModelProfile extends LlmModelConfig {
  id: string;
  name: string;
  roleNote?: string;
}

export interface LlmProviderModel {
  id: string;
  name?: string;
  contextWindow?: number;
  maxTokens?: number;
}

export interface LlmProviderConfig {
  api: LlmProviderType;
  apiKeyEnv: AllowedApiKeyEnvVar;
  baseURL: string;
  displayName: string;
  models: LlmProviderModel[];
}

export interface StageModelAssignments {
  arc?: string;
  card?: string;
  draft?: string;
  reviewLedger?: string;
}

// 写作方案的步骤级指派：模型档案 + 手感参数。缺省字段 = 继承上一层级。
export interface StepModelAssign {
  profileId?: string;
  temperature?: number;
  maxTokens?: number;
  thinking?: PipelineThinkingLevel;
  // 该步骤是否执行（false = 整步跳过）
  enabled?: boolean;
}

export interface WritingProfileQa {
  targetWordRange: TargetWordRange;
  // 幕间闸门的执行方式（auto-calibrate / pause）；跳过与否由校准步骤的 enabled 表达
  arcCheckpointPolicy: ArcCheckpointPolicy;
  backupBeforeOverwrite: boolean;
}

export interface WritingProfile {
  id: string;
  name: string;
  workMode: PipelineWorkMode;
  // 每个模型步骤的具体指派与参数——是什么就是什么，直接呈现，不做继承。
  // 键 = 步骤目录 id；未出现的步骤按目录推荐值执行。
  steps: Partial<Record<string, StepModelAssign>>;
  qa: WritingProfileQa;
}

export interface ObjectLedgerItem {
  id: string;
  name: string;
  aliases: string[];
  location: string;
  holder: string;
  condition: string;
  since_chapter: number;
  since_line?: number;
}

export interface PipelineRunnerConfig {
  startChapter: number;
  endChapter: number;
  mode: PipelineMode;
  workMode: PipelineWorkMode;
  thinkingLevel: PipelineThinkingLevel;
  arcCheckpointPolicy: ArcCheckpointPolicy;
  enableCardSelfReview: boolean;
  enableRethinkRevise: boolean;
  enableStandaloneReaderReview: boolean;
  autoRetryOnVerifyFail: boolean;
  backupBeforeOverwrite: boolean;
  targetWordRange: TargetWordRange;
  activeProfileId: string;
  plannerProfileId?: string;
  stageModels: StageModelAssignments;
  writingProfiles: WritingProfile[];
  activeWritingProfileId: string;
  llmProfiles: LlmModelProfile[];
  providers?: Record<string, LlmProviderConfig>;
  llm: LlmModelConfig;
}

export type ChapterStepStatus =
  | 'pending'
  | 'running'
  | 'done'
  | 'skipped'
  | 'paused'
  | 'failed';

export interface ChapterRunRecord {
  chapterNum: string;
  title: string;
  status: ChapterStepStatus;
  stage: string;
  draftChars?: number;
  cardCheckRc?: number;
  cardSelfReviewed?: boolean;
  cardRevised?: boolean;
  draftCheckRc?: number;
  rethinkNote?: string;
  revised?: boolean;
  arcCalibrated?: boolean;
  snapshotPath?: string;
  diagnosticNotes?: string[];
  error?: string;
  startedAt?: string;
  finishedAt?: string;
}

export interface PipelineRunState {
  runId: string | null;
  status: 'idle' | 'running' | 'paused' | 'completed' | 'failed' | 'cancelled';
  currentChapter: string | null;
  currentStage: string;
  pauseReason?: string;
  error?: string;
  startedAt?: string;
  finishedAt?: string;
  chapters: ChapterRunRecord[];
}

export interface EnvVarKeyStatus {
  name: AllowedApiKeyEnvVar;
  configured: boolean;
}

export interface PipelineConfigResponse {
  config: PipelineRunnerConfig;
  providerConfigured: boolean;
  geminiConfigured: boolean;
  modelLabel: string;
  envStatuses: EnvVarKeyStatus[];
  runState: PipelineRunState;
}


