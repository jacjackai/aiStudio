import type { CardProjectContext } from './lib/studioRules.ts';

export type TabKey =
  | 'overview'
  | 'dev'
  | 'ideas'
  | 'github'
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
  target_word_range?: TargetWordRange;
  forbid_names?: string;
  banned_words?: string;
  pov_names?: string;
}

export interface ProjectSummary {
  dir: string;
  code: string;
  title: string;
}

export interface ProjectsResponse {
  ok: boolean;
  projects: ProjectSummary[];
  // 认不出当前项目时为 null（见 source 的 unresolved）
  current: ProjectSummary | null;
  // 当前项目是怎么定下来的：本机设置／盘上只有这一本书。
  // unresolved＝认不出（盘上不止一本书，而本机设置缺失、损坏或指向已删的书）：工作台不猜，等作者在顶栏选一本
  source: 'setting' | 'only-one' | 'unresolved';
  // 怎么定下来的、或为什么认不出
  note: string;
  nextCode: string;
}

export interface WorkspaceSummary {
  projectDir: string;
  projectTitle: string;
  projectCode: string;
  volumeName: string;
  genre: string;
  era: string;
  currentProjectNote: string;
  // 仓库相对路径：界面跳转与显示都用这几条，不在前端另拼
  volumePlanPath: string;
  worldPath: string;
  draftsDir: string;
  cardsDir: string;
  // 按拍点出初始化卡时要用的本书信息：服务端按当前项目备齐，界面原样转交
  cardContext: CardProjectContext;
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
  // 仓库相对路径
  path: string;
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
// 'web'＝网页写手（如网页 ChatGPT）：不经 API，流水线把提示词落成料包文件、等稿件文件；登记表见 lib/webWriter.ts
export type LlmProviderType = 'gemini' | 'openai-compatible' | 'anthropic' | 'web';
export type AllowedApiKeyEnvVar = string;

export interface LlmModelConfig {
  provider: LlmProviderType;
  presetId: string;
  modelId: string;
  baseUrl: string;
  apiKeyEnvVar: AllowedApiKeyEnvVar;
  // 仅作请求传输与兼容默认值：运行时温度/上限一律以写作方案的逐步骤值为准（resolveStepLlm 覆盖）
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

// 写作方案的步骤级指派：模型档案 + 手感参数。缺省字段 = 继承上一层级。
export interface StepModelAssign {
  profileId?: string;
  temperature?: number;
  maxTokens?: number;
  thinking?: PipelineThinkingLevel;
  // 空内容重试到第 3 次时是否允许把推理深度降为 LOW 换取可用输出。
  // 默认允许（旧配置无此字段＝允许，行为不变）；禁降级＝失败就停待复核，质量档的出卡/执笔应禁。
  allowThinkingFallback?: boolean;
}

export interface WritingProfileQa {
  targetWordRange: TargetWordRange;
  // 幕间闸门的执行方式（auto-calibrate / pause / skip）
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
  arcCheckpointPolicy: ArcCheckpointPolicy;
  backupBeforeOverwrite: boolean;
  targetWordRange: TargetWordRange;
  activeProfileId: string;
  // 「重出卡章号」：按卡写正文模式下，指定章无视已有卡强制重出；0 = 不重出
  recardChapter: number;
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
  | 'needs_review'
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
  // 按反省微调之前的初稿备份路径（开启覆盖前备份时才有）
  draftSnapshotPath?: string;
  // 对话审查（第 28 步）总评与可琢磨之处条数；只出线索，改不改由写后反省定
  dialogueReviewNote?: string;
  rethinkNote?: string;
  revised?: boolean;
  arcCalibrated?: boolean;
  snapshotPath?: string;
  diagnosticNotes?: string[];
  error?: string;
  startedAt?: string;
  finishedAt?: string;
}

// 网页写手步骤的等待信息：该步不调 API，料包已落盘、流水线停在「等待网页交稿」。
// 交稿方（本地代理席或作者手工）把稿件写到 responsePath，流水线检测到后自动续跑。
export interface WebWriterWait {
  chapter: string;
  stepId: string;
  stepTitle: string;
  writerName: string;
  // 仓库相对路径
  requestPath: string;
  responsePath: string;
  since: string;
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
  // 非空＝正停在某个网页写手步骤上等稿（运行状态仍是 running）
  webWait?: WebWriterWait | null;
}

export interface EnvVarKeyStatus {
  name: AllowedApiKeyEnvVar;
  configured: boolean;
}

export interface PipelineProgress {
  // 已有正文的章里连续完成到第几章（0＝本卷开篇）
  lastDoneChapter: number;
  // 当前该写的章＝第一个空缺章；执行台把过时的起始章自动改到这里
  suggestedStartChapter: number;
  doneChapters: number[];
}

export interface PipelineConfigResponse {
  config: PipelineRunnerConfig;
  providerConfigured: boolean;
  geminiConfigured: boolean;
  modelLabel: string;
  envStatuses: EnvVarKeyStatus[];
  runState: PipelineRunState;
  progress?: PipelineProgress;
}

