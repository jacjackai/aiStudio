import type {
  AllowedApiKeyEnvVar,
  ArcCheckpointPolicy,
  LlmModelConfig,
  LlmModelProfile,
  LlmProviderConfig,
  LlmProviderModel,
  LlmProviderType,
  ObjectLedgerItem,
  PipelineMode,
  PipelineRunnerConfig,
  PipelineStageKey,
  PipelineThinkingLevel,
  PipelineWorkMode,
  StageModelAssignments,
  StepModelAssign,
  TargetWordRange,
  WritingProfile,
  WritingProfileQa,
} from '../types';

export interface LlmPreset {
  id: string;
  label: string;
  provider: LlmProviderType;
  modelId: string;
  baseUrl: string;
  apiKeyEnvVar: AllowedApiKeyEnvVar;
  note: string;
}

export const API_KEY_ENV_VAR_PATTERN = /^[A-Z][A-Z0-9_]*_API_KEY(?:_[0-9]+)?$/;

export const isValidApiKeyEnvVar = (name: unknown): name is string =>
  typeof name === 'string' && API_KEY_ENV_VAR_PATTERN.test(name);

export const ALLOWED_API_KEY_ENV_VARS: AllowedApiKeyEnvVar[] = [
  'GEMINI_API_KEY',
  'OPENAI_API_KEY',
  'DEEPSEEK_API_KEY',
  'ANTHROPIC_API_KEY',
  'OPENROUTER_API_KEY',
  'BIGMODEL_API_KEY',
  'CUSTOM_LLM_API_KEY',
];

export const LLM_PRESETS: LlmPreset[] = [
  {
    id: 'gemini',
    label: 'Google Gemini（内置 SDK）',
    provider: 'gemini',
    modelId: 'gemini-4-hydrogen',
    baseUrl: 'https://generativelanguage.googleapis.com',
    apiKeyEnvVar: 'GEMINI_API_KEY',
    note: '原生支持推理深度（LOW–XHIGH）与结构化 JSON',
  },
  {
    id: 'deepseek',
    label: 'DeepSeek 深度求索',
    provider: 'openai-compatible',
    modelId: 'deepseek-chat',
    baseUrl: 'https://api.deepseek.com/v1',
    apiKeyEnvVar: 'DEEPSEEK_API_KEY',
    note: 'OpenAI 兼容协议，支持 deepseek-chat / deepseek-reasoner',
  },
  {
    id: 'openai',
    label: 'OpenAI (GPT 系列)',
    provider: 'openai-compatible',
    modelId: 'gpt-4o',
    baseUrl: 'https://api.openai.com/v1',
    apiKeyEnvVar: 'OPENAI_API_KEY',
    note: '标准 OpenAI Chat Completions 接口',
  },
  {
    id: 'anthropic',
    label: 'Anthropic Claude',
    provider: 'anthropic',
    modelId: 'claude-sonnet-4-5',
    baseUrl: 'https://api.anthropic.com/v1',
    apiKeyEnvVar: 'ANTHROPIC_API_KEY',
    note: 'Claude Messages API，长文本中文叙事细腻',
  },
  {
    id: 'openrouter',
    label: 'OpenRouter 聚合路由',
    provider: 'openai-compatible',
    modelId: 'anthropic/claude-sonnet-4.5',
    baseUrl: 'https://openrouter.ai/api/v1',
    apiKeyEnvVar: 'OPENROUTER_API_KEY',
    note: '单接口切换 Claude / GPT / DeepSeek / Qwen 等模型',
  },
  {
    id: 'bigmodel-coding',
    label: '智谱 BigModel (Coding Plan)',
    provider: 'openai-compatible',
    modelId: 'glm-4.7',
    baseUrl: 'https://open.bigmodel.cn/api/coding/paas/v4',
    apiKeyEnvVar: 'BIGMODEL_API_KEY',
    note: '智谱 Coding 套餐专属端点，支持 glm-4.7 / glm-4.6 / glm-4.5',
  },
  {
    id: 'bigmodel',
    label: '智谱 BigModel (标准按量)',
    provider: 'openai-compatible',
    modelId: 'glm-4-plus',
    baseUrl: 'https://open.bigmodel.cn/api/paas/v4',
    apiKeyEnvVar: 'BIGMODEL_API_KEY',
    note: '智谱开放平台标准按量接口，支持 glm-4-plus / glm-4.5 / glm-4-flash',
  },
  {
    id: 'moonshot',
    label: 'Moonshot Kimi',
    provider: 'openai-compatible',
    modelId: 'moonshot-v1-32k',
    baseUrl: 'https://api.moonshot.cn/v1',
    apiKeyEnvVar: 'CUSTOM_LLM_API_KEY',
    note: '月之暗面长上下文 OpenAI 兼容接口',
  },
  {
    id: 'qwen',
    label: '通义千问 (DashScope)',
    provider: 'openai-compatible',
    modelId: 'qwen-plus',
    baseUrl: 'https://dashscope.aliyuncs.com/compatible-mode/v1',
    apiKeyEnvVar: 'CUSTOM_LLM_API_KEY',
    note: '阿里云百炼 OpenAI 兼容接口',
  },
  {
    id: 'custom',
    label: '自定义 OpenAI 兼容模型',
    provider: 'openai-compatible',
    modelId: '',
    baseUrl: '',
    apiKeyEnvVar: 'CUSTOM_LLM_API_KEY',
    note: '填任意公网 HTTPS OpenAI 兼容端点与模型 ID',
  },
];

export const DEFAULT_LLM_CONFIG: LlmModelConfig = {
  provider: 'gemini',
  presetId: 'gemini',
  modelId: 'gemini-4-hydrogen',
  baseUrl: 'https://generativelanguage.googleapis.com',
  apiKeyEnvVar: 'GEMINI_API_KEY',
  temperature: 0.7,
  maxTokens: 8192,
};

export function buildDefaultProfileName(llm: LlmModelConfig): string {
  if (llm.presetId === 'bigmodel-coding') {
    return llm.modelId ? `智谱 Coding · ${llm.modelId}` : '智谱 Coding';
  }
  if (llm.presetId === 'bigmodel') {
    return llm.modelId ? `智谱标准 · ${llm.modelId}` : '智谱标准';
  }
  const preset = LLM_PRESETS.find((p) => p.id === llm.presetId);
  const base =
    preset && preset.id !== 'custom'
      ? preset.label.replace(/（.*?）|\(.*?\)/g, '').trim()
      : llm.provider === 'anthropic'
        ? 'Anthropic Claude'
        : llm.provider === 'gemini'
          ? 'Google Gemini'
          : 'OpenAI 兼容';
  return llm.modelId ? `${base} · ${llm.modelId}` : base;
}

export const DEFAULT_LLM_PROFILE: LlmModelProfile = {
  ...DEFAULT_LLM_CONFIG,
  id: 'default-writer',
  name: buildDefaultProfileName(DEFAULT_LLM_CONFIG),
  roleNote: '默认写手模型',
};

export const DEFAULT_RUNNER_CONFIG: PipelineRunnerConfig = {
  startChapter: 12,
  endChapter: 15,
  mode: 'full',
  workMode: 'collaborative',
  thinkingLevel: 'HIGH',
  arcCheckpointPolicy: 'auto-calibrate',
  enableCardSelfReview: true,
  enableRethinkRevise: true,
  enableStandaloneReaderReview: true,
  autoRetryOnVerifyFail: true,
  backupBeforeOverwrite: true,
  targetWordRange: '2800-3800',
  activeProfileId: DEFAULT_LLM_PROFILE.id,
  plannerProfileId: '',
  stageModels: {},
  writingProfiles: [],
  activeWritingProfileId: '',
  llmProfiles: [{ ...DEFAULT_LLM_PROFILE }],
  llm: { ...DEFAULT_LLM_CONFIG },
};

const VALID_MODES: PipelineMode[] = ['full', 'card-only', 'draft-only'];
const VALID_WORK_MODES: PipelineWorkMode[] = ['collaborative', 'standalone'];
const VALID_THINKING: PipelineThinkingLevel[] = [
  'LOW',
  'MEDIUM',
  'HIGH',
  'XHIGH',
];
const VALID_POLICIES: ArcCheckpointPolicy[] = [
  'auto-calibrate',
  'pause',
  'ignore',
];
const VALID_WORD_RANGES: TargetWordRange[] = [
  '2400-3600',
  '2800-3800',
  '3500-4800',
];
const VALID_PROVIDERS: LlmProviderType[] = [
  'gemini',
  'openai-compatible',
  'anthropic',
];

const IPV4_LITERAL_RE = /^\d{1,3}(?:\.\d{1,3}){3}$/;

export function validateLlmBaseUrl(
  rawUrl: string,
  provider: LlmProviderType,
): { ok: true; normalized: string } | { ok: false; error: string } {
  const trimmed = rawUrl.trim();
  if (!trimmed) {
    if (provider === 'gemini') {
      return { ok: true, normalized: DEFAULT_LLM_CONFIG.baseUrl };
    }
    if (provider === 'anthropic') {
      return { ok: true, normalized: 'https://api.anthropic.com/v1' };
    }
    return { ok: false, error: '请填写完整的公网 HTTPS 接口地址（Base URL）。' };
  }

  let parsed: URL;
  try {
    parsed = new URL(trimmed);
  } catch {
    return { ok: false, error: '接口地址格式无效，请输入有效的 https:// 地址。' };
  }

  if (parsed.protocol !== 'https:') {
    return { ok: false, error: '出于密钥传输安全要求，仅允许 https:// 接口地址。' };
  }
  if (parsed.username || parsed.password) {
    return { ok: false, error: '接口地址中不能包含用户名或密码。' };
  }

  const host = parsed.hostname.toLowerCase();
  if (
    !host ||
    host === 'localhost' ||
    host.endsWith('.localhost') ||
    host.endsWith('.local') ||
    host.endsWith('.internal') ||
    host.endsWith('.arpa') ||
    host === 'metadata' ||
    host === 'metadata.google.internal' ||
    host.includes(':') ||
    IPV4_LITERAL_RE.test(host) ||
    !host.includes('.')
  ) {
    return {
      ok: false,
      error: '接口地址必须为公网域名（禁止使用本地回环、内网地址或裸 IP）。',
    };
  }

  const normalizedPath = parsed.pathname.replace(/\/+$/, '');
  return {
    ok: true,
    normalized: `${parsed.origin}${normalizedPath}`,
  };
}

export function normalizeLlmConfig(
  raw: Partial<LlmModelConfig> | Record<string, unknown> | null | undefined,
): LlmModelConfig {
  const r = raw ?? {};
  const provider = VALID_PROVIDERS.includes(r.provider as LlmProviderType)
    ? (r.provider as LlmProviderType)
    : DEFAULT_LLM_CONFIG.provider;

  const presetId =
    typeof r.presetId === 'string' && r.presetId.trim()
      ? r.presetId.trim().slice(0, 32)
      : provider === 'gemini'
        ? 'gemini'
        : provider === 'anthropic'
          ? 'anthropic'
          : 'custom';

  const presetMatch = LLM_PRESETS.find((p) => p.id === presetId);
  const rawModel = typeof r.modelId === 'string' ? r.modelId.trim().slice(0, 120) : '';
  const modelId =
    rawModel ||
    presetMatch?.modelId ||
    (provider === 'gemini'
      ? DEFAULT_LLM_CONFIG.modelId
      : provider === 'anthropic'
        ? 'claude-sonnet-4-5'
        : 'gpt-4o');

  const rawBaseUrl = typeof r.baseUrl === 'string' ? r.baseUrl.trim() : '';
  const fallbackBaseUrl =
    presetMatch?.baseUrl ||
    (provider === 'gemini'
      ? DEFAULT_LLM_CONFIG.baseUrl
      : provider === 'anthropic'
        ? 'https://api.anthropic.com/v1'
        : '');
  const baseUrlCandidate = rawBaseUrl || fallbackBaseUrl;
  const validatedUrl = validateLlmBaseUrl(baseUrlCandidate, provider);
  const baseUrl = validatedUrl.ok
    ? validatedUrl.normalized
    : baseUrlCandidate.slice(0, 300);

  const apiKeyEnvVar = isValidApiKeyEnvVar(r.apiKeyEnvVar)
    ? r.apiKeyEnvVar
    : presetMatch?.apiKeyEnvVar ?? DEFAULT_LLM_CONFIG.apiKeyEnvVar;

  const parsedTemp = Number(r.temperature);
  const temperature =
    Number.isFinite(parsedTemp) && parsedTemp >= 0 && parsedTemp <= 1.5
      ? Math.round(parsedTemp * 100) / 100
      : DEFAULT_LLM_CONFIG.temperature;

  const parsedMaxTokens = Number(r.maxTokens);
  const maxTokens =
    Number.isInteger(parsedMaxTokens) &&
    parsedMaxTokens >= 1024 &&
    parsedMaxTokens <= 32768
      ? parsedMaxTokens
      : DEFAULT_LLM_CONFIG.maxTokens;

  return {
    provider,
    presetId,
    modelId,
    baseUrl,
    apiKeyEnvVar,
    temperature,
    maxTokens,
  };
}

export function stripProfileMeta(profile: LlmModelProfile): LlmModelConfig {
  return {
    provider: profile.provider,
    presetId: profile.presetId,
    modelId: profile.modelId,
    baseUrl: profile.baseUrl,
    apiKeyEnvVar: profile.apiKeyEnvVar,
    temperature: profile.temperature,
    maxTokens: profile.maxTokens,
  };
}

export function normalizeLlmProfile(
  raw: Partial<LlmModelProfile> | Record<string, unknown> | null | undefined,
  index = 0,
  usedIds = new Set<string>(),
): LlmModelProfile {
  const r = raw ?? {};
  const llm = normalizeLlmConfig(r);
  const rawId = typeof r.id === 'string' ? r.id.trim().replace(/[^a-zA-Z0-9_-]/g, '') : '';
  let id = rawId.slice(0, 48) || `model-${index + 1}`;
  while (usedIds.has(id)) {
    id = `${id}-${usedIds.size + 1}`.slice(0, 48);
  }
  usedIds.add(id);

  const rawName = typeof r.name === 'string' ? r.name.trim().slice(0, 60) : '';
  const name = rawName || buildDefaultProfileName(llm);
  const rawNote = typeof r.roleNote === 'string' ? r.roleNote.trim().slice(0, 80) : '';

  return {
    ...llm,
    id,
    name,
    ...(rawNote ? { roleNote: rawNote } : {}),
  };
}

// 由供应商块批量生成写手档案（供应商是唯一配置源的配套纯函数）。
export function createProfilesFromProvider(
  providerId: string,
  provider: LlmProviderConfig,
  existingProfiles: LlmModelProfile[],
): LlmModelProfile[] {
  const usedIds = new Set(existingProfiles.map((p) => p.id));
  const created: LlmModelProfile[] = [];
  for (const model of provider.models) {
    const baseId = `${providerId}-${model.id}`
      .replace(/[^a-zA-Z0-9_-]/g, '-')
      .slice(0, 48);
    let id = baseId;
    let seq = 1;
    while (usedIds.has(id)) {
      seq += 1;
      id = `${baseId}-${seq}`.slice(0, 48);
    }
    usedIds.add(id);
    const maxTokens =
      model.maxTokens && model.maxTokens >= 1024
        ? Math.min(model.maxTokens, 32768)
        : 8192;
    const llm: LlmModelConfig = {
      provider: provider.api,
      presetId: providerId,
      modelId: model.id,
      baseUrl: provider.baseURL,
      apiKeyEnvVar: provider.apiKeyEnv,
      temperature: 0.7,
      maxTokens,
    };
    created.push({
      ...llm,
      id,
      name: `${provider.displayName} · ${model.name || model.id}`,
    });
  }
  return created;
}

export function createProfileFromPreset(
  presetId: string,
  existingProfiles: LlmModelProfile[],
  overrides?: Partial<LlmModelProfile>,
): LlmModelProfile {
  const preset = LLM_PRESETS.find((p) => p.id === presetId) ?? LLM_PRESETS[0];
  const usedIds = new Set(existingProfiles.map((p) => p.id));
  let seq = existingProfiles.length + 1;
  let candidateId = `${preset.id}-${seq}`;
  while (usedIds.has(candidateId)) {
    seq += 1;
    candidateId = `${preset.id}-${seq}`;
  }

  const baseLlm: LlmModelConfig = {
    provider: preset.provider,
    presetId: preset.id,
    modelId: preset.modelId || 'gpt-4o',
    baseUrl: preset.baseUrl || 'https://api.openai.com/v1',
    apiKeyEnvVar: preset.apiKeyEnvVar,
    temperature: 0.7,
    maxTokens: 8192,
  };
  const samePresetCount = existingProfiles.filter((p) => p.presetId === preset.id).length;
  const defaultName =
    samePresetCount > 0
      ? `${buildDefaultProfileName(baseLlm)} #${samePresetCount + 1}`
      : buildDefaultProfileName(baseLlm);

  return normalizeLlmProfile(
    {
      ...baseLlm,
      id: candidateId,
      name: defaultName,
      roleNote: preset.note.slice(0, 48),
      ...overrides,
    },
    existingProfiles.length,
    usedIds,
  );
}

export function resolveProfileById(
  config: Pick<PipelineRunnerConfig, 'llmProfiles' | 'activeProfileId' | 'llm'>,
  profileId?: string,
): LlmModelProfile {
  const profiles = config.llmProfiles ?? [];
  if (profileId) {
    const target = profiles.find((p) => p.id === profileId);
    if (target) return target;
  }
  const active = profiles.find((p) => p.id === config.activeProfileId) ?? profiles[0];
  if (active) return active;
  return {
    ...config.llm,
    id: config.activeProfileId || 'default-writer',
    name: buildDefaultProfileName(config.llm),
  };
}

export function resolveStageProfile(
  config: Pick<
    PipelineRunnerConfig,
    'llmProfiles' | 'activeProfileId' | 'plannerProfileId' | 'stageModels' | 'llm'
  >,
  stage: PipelineStageKey,
): LlmModelProfile {
  const profiles = config.llmProfiles ?? [];
  if (profiles.length <= 1) {
    return resolveProfileById(config, config.activeProfileId);
  }
  const sm = config.stageModels ?? {};
  let candidateId = '';
  switch (stage) {
    case 'arc':
      candidateId = sm.arc || sm.card || config.plannerProfileId || '';
      break;
    case 'card':
      candidateId = sm.card || config.plannerProfileId || '';
      break;
    case 'draft':
      candidateId = sm.draft || '';
      break;
    case 'reviewLedger':
      candidateId = sm.reviewLedger || '';
      break;
  }
  return resolveProfileById(config, candidateId || config.activeProfileId);
}

export function buildProvidersFromProfiles(
  profiles: LlmModelProfile[],
): Record<string, LlmProviderConfig> {
  const out: Record<string, LlmProviderConfig> = {};
  for (const profile of profiles) {
    const key =
      profile.presetId && profile.presetId !== 'custom'
        ? profile.presetId
        : `${profile.provider}-${profile.apiKeyEnvVar.toLowerCase()}`;
    const preset = LLM_PRESETS.find((p) => p.id === profile.presetId);
    const displayName =
      preset && preset.id !== 'custom'
        ? preset.label.replace(/（.*?）|\(.*?\)/g, '').trim()
        : profile.name;
    const modelEntry: LlmProviderModel = {
      id: profile.modelId,
      maxTokens: profile.maxTokens,
    };
    const existing = out[key];
    if (existing) {
      if (!existing.models.some((m) => m.id === profile.modelId)) {
        existing.models.push(modelEntry);
      }
    } else {
      out[key] = {
        api: profile.provider,
        apiKeyEnv: profile.apiKeyEnvVar,
        baseURL: profile.baseUrl,
        displayName,
        models: [modelEntry],
      };
    }
  }
  return out;
}

// 供应商条目归一化：保留调用方传入的块（displayName 可改）。
// 没有传入时返回 undefined，由调用方回退到「从写手档案反推」。
function normalizeProviderEntries(
  raw: unknown,
): Record<string, LlmProviderConfig> | undefined {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return undefined;
  const out: Record<string, LlmProviderConfig> = {};
  for (const [rawId, value] of Object.entries(raw as Record<string, unknown>)) {
    if (!value || typeof value !== 'object') continue;
    const v = value as Record<string, unknown>;
    const id = String(rawId)
      .trim()
      .replace(/[^a-zA-Z0-9_-]/g, '')
      .slice(0, 48);
    if (!id) continue;
    const api = VALID_PROVIDERS.includes(v.api as LlmProviderType)
      ? (v.api as LlmProviderType)
      : 'openai-compatible';
    const apiKeyEnv = isValidApiKeyEnvVar(v.apiKeyEnv)
      ? v.apiKeyEnv
      : 'CUSTOM_LLM_API_KEY';
    const baseURL = typeof v.baseURL === 'string' ? v.baseURL.trim().slice(0, 300) : '';
    const displayName =
      typeof v.displayName === 'string' && v.displayName.trim()
        ? v.displayName.trim().slice(0, 60)
        : id;
    const models: LlmProviderModel[] = [];
    if (Array.isArray(v.models)) {
      for (const item of v.models.slice(0, 30)) {
        if (!item || typeof item !== 'object') continue;
        const mid =
          typeof (item as Record<string, unknown>).id === 'string'
            ? ((item as Record<string, unknown>).id as string).trim().slice(0, 120)
            : '';
        if (!mid || models.some((m) => m.id === mid)) continue;
        models.push({ id: mid });
      }
    }
    if (models.length === 0) continue;
    out[id] = { api, apiKeyEnv, baseURL, displayName, models };
  }
  return Object.keys(out).length > 0 ? out : undefined;
}

// ==================== 写作方案：步骤目录与解析 ====================
// 方案 = 一次批量写作的完整阵容与策略。配置粒度是「模型可调用步骤」而非大阶段；
// 解析链：步骤覆盖 → 大阶段默认 → 系统推荐值。代码步骤不进目录。

export interface ModelStepDef {
  id: string;
  stage: PipelineStageKey; // 所属大阶段（也是继承父级）
  title: string;
  description: string;
  recommended: {
    temperature: number;
    maxTokens: number;
    thinking: PipelineThinkingLevel;
  };
}

export const MODEL_STEP_CATALOG: ModelStepDef[] = [
  {
    id: 'arc-calibrate',
    stage: 'arc',
    title: '幕间五问校准',
    description: '周期或涌现触发的宏观纠偏备忘',
    recommended: { temperature: 0.6, maxTokens: 8192, thinking: 'MEDIUM' },
  },
  {
    id: 'card-generate',
    stage: 'card',
    title: '生成章节卡',
    description: '按拍点与前置事实产出章节卡',
    recommended: { temperature: 0.7, maxTokens: 8192, thinking: 'MEDIUM' },
  },
  {
    id: 'card-self-review',
    stage: 'card',
    title: '卡面自省六项',
    description: '出卡后挑因果/物件/POV 洞（挑刺要冷静）',
    recommended: { temperature: 0.3, maxTokens: 4096, thinking: 'HIGH' },
  },
  {
    id: 'card-revise',
    stage: 'card',
    title: '卡面修订',
    description: '按自省结论外科修卡',
    recommended: { temperature: 0.6, maxTokens: 8192, thinking: 'MEDIUM' },
  },
  {
    id: 'draft-write',
    stage: 'draft',
    title: '正文执笔',
    description: '把章节卡写成完整正文',
    recommended: { temperature: 0.8, maxTokens: 8192, thinking: 'HIGH' },
  },
  {
    id: 'draft-rethink',
    stage: 'draft',
    title: '写后反省四问',
    description: '挑阻力/重复/POV/口癖问题',
    recommended: { temperature: 0.3, maxTokens: 4096, thinking: 'HIGH' },
  },
  {
    id: 'draft-revise',
    stage: 'draft',
    title: '写后定点微调',
    description: '按反省结论外科修文，禁整章重写',
    recommended: { temperature: 0.6, maxTokens: 8192, thinking: 'MEDIUM' },
  },
  {
    id: 'draft-verify-retry',
    stage: 'draft',
    title: '机检失败返修',
    description: '带机检报错定点修字数/禁词硬指标',
    recommended: { temperature: 0.4, maxTokens: 8192, thinking: 'MEDIUM' },
  },
  {
    id: 'review-blind',
    stage: 'reviewLedger',
    title: '读者三问盲审',
    description: '独立读者视角挑刺（判官≠写手才有效）',
    recommended: { temperature: 0.2, maxTokens: 4096, thinking: 'LOW' },
  },
  {
    id: 'fact-summary',
    stage: 'reviewLedger',
    title: '事实摘要',
    description: '概括本章硬事件入 planning_state（要收敛）',
    recommended: { temperature: 0.3, maxTokens: 4096, thinking: 'LOW' },
  },
  {
    id: 'object-ledger',
    stage: 'reviewLedger',
    title: '物件账更新',
    description: '抽取物件位置/持有/完好变化',
    recommended: { temperature: 0.3, maxTokens: 4096, thinking: 'LOW' },
  },
];

const MODEL_STEP_IDS = new Set(MODEL_STEP_CATALOG.map((s) => s.id));

export function getModelStep(stepId: string): ModelStepDef | undefined {
  return MODEL_STEP_CATALOG.find((s) => s.id === stepId);
}

export type { WritingProfile, WritingProfileQa, StepModelAssign } from '../types';

export interface ResolvedStepAssign {
  def: ModelStepDef;
  profileId: string; // '' = 跟随默认主模型
  temperature: number;
  maxTokens: number;
  thinking: PipelineThinkingLevel;
  enabled: boolean;
  source: 'step' | 'stage' | 'recommended';
}

// 解析链：步骤覆盖 → 大阶段默认 → 系统推荐。字段级合并（只覆盖真改过的字段）。
export function resolveStepAssign(
  profile: WritingProfile | undefined,
  stepId: string,
): ResolvedStepAssign | null {
  const def = getModelStep(stepId);
  if (!def) return null;
  const base: StepModelAssign = profile?.steps?.[stepId] ?? {};
  return {
    def,
    profileId: base.profileId ?? '',
    temperature: base.temperature ?? def.recommended.temperature,
    maxTokens: base.maxTokens ?? def.recommended.maxTokens,
    thinking: base.thinking ?? def.recommended.thinking,
    enabled: base.enabled ?? true,
    source: profile?.steps?.[stepId] ? 'step' : 'recommended',
  };
}

// 每个大阶段的主步骤（桥接旧 stageModels 单模型字段时用它的指派）。
export const STAGE_PRIMARY_STEP: Record<PipelineStageKey, string> = {
  arc: 'arc-calibrate',
  card: 'card-generate',
  draft: 'draft-write',
  reviewLedger: 'review-blind',
};

// 大阶段批量套用：把 patch 应用到该阶段全部步骤（undefined 字段跳过），返回新 steps。
export function withStageBulk(
  profile: WritingProfile,
  stage: PipelineStageKey,
  patch: StepModelAssign,
): WritingProfile['steps'] {
  const steps = { ...(profile.steps ?? {}) };
  for (const step of MODEL_STEP_CATALOG) {
    if (step.stage !== stage) continue;
    const cur = steps[step.id] ?? {};
    const next: StepModelAssign = { ...cur };
    if (patch.profileId !== undefined) next.profileId = patch.profileId;
    if (patch.temperature !== undefined) next.temperature = patch.temperature;
    if (patch.maxTokens !== undefined) next.maxTokens = patch.maxTokens;
    if (patch.thinking !== undefined) next.thinking = patch.thinking;
    steps[step.id] = next;
  }
  return steps;
}

// 步骤级最终模型：指派档案（空 = 跟主），该步骤的手感参数覆盖在档案值之上。
// 步骤参数是唯一真源——模型档案库的温度/上限在这里被步骤值压掉。
export function resolveStepLlm(
  config: Pick<
    PipelineRunnerConfig,
    | 'llmProfiles'
    | 'activeProfileId'
    | 'llm'
    | 'writingProfiles'
    | 'activeWritingProfileId'
  >,
  stepId: string,
): (ResolvedStepAssign & { llm: LlmModelProfile }) | null {
  const assign = resolveStepAssign(
    config.writingProfiles?.find((p) => p.id === config.activeWritingProfileId),
    stepId,
  );
  if (!assign) return null;
  const llm = resolveProfileById(config, assign.profileId || config.activeProfileId);
  return {
    ...assign,
    llm: {
      ...llm,
      temperature: assign.temperature,
      maxTokens: assign.maxTokens,
    },
  };
}

// 方案 → 旧顶层字段的桥接：让尚未改造的消费方（runner/执行台旧逻辑）
// 在方案切换后立即按新方案执行。stepOverrides 不参与桥接（后端改造后直读方案）。
export function legacyFieldsFromProfile(
  profile: WritingProfile | undefined,
  fallback: Pick<
    PipelineRunnerConfig,
    | 'workMode'
    | 'targetWordRange'
    | 'arcCheckpointPolicy'
    | 'enableCardSelfReview'
    | 'enableRethinkRevise'
    | 'enableStandaloneReaderReview'
    | 'autoRetryOnVerifyFail'
    | 'backupBeforeOverwrite'
  >,
): Pick<
  PipelineRunnerConfig,
  | 'workMode'
  | 'stageModels'
  | 'plannerProfileId'
  | 'targetWordRange'
  | 'arcCheckpointPolicy'
  | 'enableCardSelfReview'
  | 'enableRethinkRevise'
  | 'enableStandaloneReaderReview'
  | 'autoRetryOnVerifyFail'
  | 'backupBeforeOverwrite'
> {
  const st = profile?.steps ?? {};
  const qa = profile?.qa;
  const enabled = (stepId: string) => st[stepId]?.enabled !== false;
  return {
    workMode: profile?.workMode ?? fallback.workMode,
    stageModels: {
      arc: st[STAGE_PRIMARY_STEP.arc]?.profileId,
      card: st[STAGE_PRIMARY_STEP.card]?.profileId,
      draft: st[STAGE_PRIMARY_STEP.draft]?.profileId,
      reviewLedger: st[STAGE_PRIMARY_STEP.reviewLedger]?.profileId,
    },
    plannerProfileId: st[STAGE_PRIMARY_STEP.card]?.profileId ?? '',
    targetWordRange: qa?.targetWordRange ?? fallback.targetWordRange,
    arcCheckpointPolicy: qa?.arcCheckpointPolicy ?? fallback.arcCheckpointPolicy,
    enableCardSelfReview: enabled('card-self-review'),
    enableRethinkRevise: enabled('draft-rethink'),
    enableStandaloneReaderReview: enabled('review-blind'),
    autoRetryOnVerifyFail: enabled('draft-verify-retry'),
    backupBeforeOverwrite: qa?.backupBeforeOverwrite ?? fallback.backupBeforeOverwrite,
  };
}

function normalizeStepAssign(raw: unknown): StepModelAssign | undefined {
  if (!raw || typeof raw !== 'object') return undefined;
  const r = raw as Record<string, unknown>;
  const out: StepModelAssign = {};
  if (typeof r.profileId === 'string') {
    out.profileId = r.profileId.trim().slice(0, 64); // 空串 = 跟随默认主模型，显式保留
  }
  const t = Number(r.temperature);
  if (Number.isFinite(t)) {
    out.temperature = Math.round(Math.min(1.5, Math.max(0, t)) * 100) / 100;
  }
  const m = Number(r.maxTokens);
  if (Number.isFinite(m)) {
    out.maxTokens = Math.floor(Math.min(32768, Math.max(1024, m)));
  }
  if (VALID_THINKING.includes(r.thinking as PipelineThinkingLevel)) {
    out.thinking = r.thinking as PipelineThinkingLevel;
  }
  if (typeof r.enabled === 'boolean') {
    out.enabled = r.enabled;
  }
  return Object.keys(out).length > 0 ? out : undefined;
}

function normalizeWritingProfileQa(
  raw: unknown,
  fallback: WritingProfileQa,
): WritingProfileQa {
  const r = (raw && typeof raw === 'object' ? raw : {}) as Record<string, unknown>;
  const bool = (key: string, fb: boolean): boolean =>
    typeof r[key] === 'boolean' ? (r[key] as boolean) : fb;
  return {
    targetWordRange: VALID_WORD_RANGES.includes(
      r.targetWordRange as TargetWordRange,
    )
      ? (r.targetWordRange as TargetWordRange)
      : fallback.targetWordRange,
    arcCheckpointPolicy: VALID_POLICIES.includes(
      r.arcCheckpointPolicy as ArcCheckpointPolicy,
    )
      ? (r.arcCheckpointPolicy as ArcCheckpointPolicy)
      : fallback.arcCheckpointPolicy,
    backupBeforeOverwrite: bool('backupBeforeOverwrite', fallback.backupBeforeOverwrite),
  };
}

export function normalizeWritingProfile(
  raw: unknown,
  index: number,
  usedIds: Set<string>,
  fallbackQa: WritingProfileQa,
  legacyFlags?: Record<string, boolean>,
): WritingProfile {
  const r = (raw && typeof raw === 'object' ? raw : {}) as Record<string, unknown>;
  const rawId = typeof r.id === 'string' ? r.id.trim().replace(/[^a-zA-Z0-9_-]/g, '') : '';
  let id = rawId.slice(0, 48) || `profile-${index + 1}`;
  while (usedIds.has(id)) {
    id = `${id}-${usedIds.size + 1}`.slice(0, 48);
  }
  usedIds.add(id);
  const name =
    typeof r.name === 'string' && r.name.trim()
      ? r.name.trim().slice(0, 60)
      : `写作方案 ${index + 1}`;
  const workMode: PipelineWorkMode = r.workMode === 'standalone' ? 'standalone' : 'collaborative';

  const rawSteps = (r.steps && typeof r.steps === 'object'
    ? r.steps
    : {}) as Record<string, unknown>;

  // 旧形态（stageDefaults/stepOverrides 继承式）一次性物化为具体值
  const rawStages = (r.stageDefaults && typeof r.stageDefaults === 'object'
    ? r.stageDefaults
    : {}) as Record<string, unknown>;
  const rawOverrides = (r.stepOverrides && typeof r.stepOverrides === 'object'
    ? r.stepOverrides
    : {}) as Record<string, unknown>;

  const steps: WritingProfile['steps'] = {};
  for (const step of MODEL_STEP_CATALOG) {
    const own = normalizeStepAssign(rawSteps[step.id]);
    if (own) {
      steps[step.id] = { ...own, enabled: own.enabled ?? true };
      continue;
    }
    const stageBase = normalizeStepAssign(rawStages[step.stage]);
    const override = normalizeStepAssign(rawOverrides[step.id]);
    // 物化路径直接构造（空 profileId = 跟随默认主模型，显式保留）
    steps[step.id] = {
      profileId: override?.profileId ?? stageBase?.profileId ?? '',
      temperature: override?.temperature ?? stageBase?.temperature ?? step.recommended.temperature,
      maxTokens: override?.maxTokens ?? stageBase?.maxTokens ?? step.recommended.maxTokens,
      thinking: override?.thinking ?? stageBase?.thinking ?? step.recommended.thinking,
      enabled: override?.enabled ?? true,
    };
  }

  // 旧顶层开关显式迁移：四个可开关步骤的 enabled 以旗标为准
  if (legacyFlags) {
    for (const [stepId, flag] of Object.entries(legacyFlags)) {
      const step = getModelStep(stepId);
      if (!step) continue;
      const cur = steps[stepId];
      steps[stepId] = {
        profileId: cur?.profileId ?? '',
        temperature: cur?.temperature ?? step.recommended.temperature,
        maxTokens: cur?.maxTokens ?? step.recommended.maxTokens,
        thinking: cur?.thinking ?? step.recommended.thinking,
        enabled: flag,
      };
    }
  }

  return {
    id,
    name,
    workMode,
    steps,
    qa: normalizeWritingProfileQa(r.qa, fallbackQa),
  };
}

// 旧配置（stageModels + plannerProfileId + 顶层质检开关）→ 初始方案，迁移零损失。
export function synthesizeWritingProfileFromLegacy(
  opts: {
    workMode: PipelineWorkMode;
    stageModels: StageModelAssignments;
    activeProfileId: string;
    qa: WritingProfileQa;
  },
): WritingProfile {
  const steps: WritingProfile['steps'] = {};
  for (const step of MODEL_STEP_CATALOG) {
    const pid = opts.stageModels[step.stage];
    steps[step.id] = {
      profileId: pid ?? '',
      temperature: step.recommended.temperature,
      maxTokens: step.recommended.maxTokens,
      thinking: step.recommended.thinking,
    };
  }
  return {
    id: 'default-migrated',
    name: '默认方案（当前配置迁移）',
    workMode: opts.workMode,
    steps,
    qa: opts.qa,
  };
}

function normalizeWritingProfiles(
  raw: unknown,
  fallbackProfile: WritingProfile,
  fallbackQa: WritingProfileQa,
  legacyFlags?: Record<string, boolean>,
): WritingProfile[] {
  const usedIds = new Set<string>();
  if (Array.isArray(raw) && raw.length > 0) {
    const list = raw.slice(0, 20).map((item, idx) =>
      normalizeWritingProfile(item, idx, usedIds, fallbackQa),
    );
    if (list.length > 0) return list;
  }
  return [
    normalizeWritingProfile(fallbackProfile, 0, usedIds, fallbackQa, legacyFlags),
  ];
}

export function normalizeRunnerConfig(
  raw: Partial<PipelineRunnerConfig> | Record<string, unknown> | null | undefined,
  fallbackNextChapter = 12,
): PipelineRunnerConfig {
  const r = raw ?? {};
  const fallbackStart = Math.min(99, Math.max(1, Math.floor(fallbackNextChapter)));

  const parsedStart = Number(r.startChapter);
  const startChapter =
    Number.isInteger(parsedStart) && parsedStart >= 1 && parsedStart <= 99
      ? parsedStart
      : fallbackStart;

  const parsedEnd = Number(r.endChapter);
  let endChapter =
    Number.isInteger(parsedEnd) && parsedEnd >= 1 && parsedEnd <= 99
      ? parsedEnd
      : startChapter;
  if (endChapter < startChapter) {
    endChapter = startChapter;
  }
  if (endChapter - startChapter > 9) {
    endChapter = startChapter + 9;
  }

  const mode = VALID_MODES.includes(r.mode as PipelineMode)
    ? (r.mode as PipelineMode)
    : DEFAULT_RUNNER_CONFIG.mode;

  const workMode = VALID_WORK_MODES.includes(r.workMode as PipelineWorkMode)
    ? (r.workMode as PipelineWorkMode)
    : DEFAULT_RUNNER_CONFIG.workMode;

  const thinkingLevel = VALID_THINKING.includes(
    r.thinkingLevel as PipelineThinkingLevel,
  )
    ? (r.thinkingLevel as PipelineThinkingLevel)
    : DEFAULT_RUNNER_CONFIG.thinkingLevel;

  const arcCheckpointPolicy = VALID_POLICIES.includes(
    r.arcCheckpointPolicy as ArcCheckpointPolicy,
  )
    ? (r.arcCheckpointPolicy as ArcCheckpointPolicy)
    : DEFAULT_RUNNER_CONFIG.arcCheckpointPolicy;

  const targetWordRange = VALID_WORD_RANGES.includes(
    r.targetWordRange as TargetWordRange,
  )
    ? (r.targetWordRange as TargetWordRange)
    : DEFAULT_RUNNER_CONFIG.targetWordRange;

  const usedIds = new Set<string>();
  const rawProfiles = (r as { llmProfiles?: unknown }).llmProfiles;
  let llmProfiles: LlmModelProfile[];
  if (Array.isArray(rawProfiles) && rawProfiles.length > 0) {
    llmProfiles = rawProfiles
      .slice(0, 20)
      .map((item, idx) =>
        normalizeLlmProfile(item as Partial<LlmModelProfile>, idx, usedIds),
      );
  } else {
    const legacyLlm = normalizeLlmConfig(
      (r as { llm?: Partial<LlmModelConfig> }).llm,
    );
    llmProfiles = [
      normalizeLlmProfile(
        {
          ...legacyLlm,
          id: 'default-writer',
          name: buildDefaultProfileName(legacyLlm),
        },
        0,
        usedIds,
      ),
    ];
  }

  const rawActiveId =
    typeof r.activeProfileId === 'string' ? r.activeProfileId.trim() : '';
  const activeProfile =
    llmProfiles.find((p) => p.id === rawActiveId) ?? llmProfiles[0];
  const activeProfileId = activeProfile.id;

  const validIdSet = new Set(llmProfiles.map((p) => p.id));
  const pickStageId = (val: unknown): string => {
    const id = typeof val === 'string' ? val.trim() : '';
    return id && validIdSet.has(id) ? id : '';
  };

  const rawPlannerId = pickStageId(r.plannerProfileId);
  const rawStageModels =
    r.stageModels && typeof r.stageModels === 'object'
      ? (r.stageModels as Record<string, unknown>)
      : {};

  const stageModels: StageModelAssignments = {};
  const arcId = pickStageId(rawStageModels.arc);
  const cardId = pickStageId(rawStageModels.card) || rawPlannerId;
  const draftId = pickStageId(rawStageModels.draft);
  const reviewLedgerId = pickStageId(rawStageModels.reviewLedger);
  if (arcId) stageModels.arc = arcId;
  if (cardId) stageModels.card = cardId;
  if (draftId) stageModels.draft = draftId;
  if (reviewLedgerId) stageModels.reviewLedger = reviewLedgerId;

  const plannerProfileId = cardId || '';
  const llm = stripProfileMeta(activeProfile);

  const legacyQa: WritingProfileQa = {
    targetWordRange,
    backupBeforeOverwrite:
      typeof r.backupBeforeOverwrite === 'boolean'
        ? r.backupBeforeOverwrite
        : DEFAULT_RUNNER_CONFIG.backupBeforeOverwrite,
    arcCheckpointPolicy,
  };
  const rrec = r as Record<string, unknown>;
  const flagOf = (key: string): boolean =>
    typeof rrec[key] === 'boolean'
      ? (rrec[key] as boolean)
      : (DEFAULT_RUNNER_CONFIG[key as 'enableCardSelfReview'] as boolean);
  const legacyFlags =
    Array.isArray(r.writingProfiles) && r.writingProfiles.length > 0
      ? undefined
      : {
          'card-self-review': flagOf('enableCardSelfReview'),
          'draft-rethink': flagOf('enableRethinkRevise'),
          'review-blind': flagOf('enableStandaloneReaderReview'),
          'draft-verify-retry': flagOf('autoRetryOnVerifyFail'),
        };
  const writingProfiles = normalizeWritingProfiles(
    r.writingProfiles,
    synthesizeWritingProfileFromLegacy({
      workMode,
      stageModels,
      activeProfileId,
      qa: legacyQa,
    }),
    legacyQa,
    legacyFlags,
  );
  const activeWritingProfileId = writingProfiles.some(
    (p) => p.id === r.activeWritingProfileId,
  )
    ? (r.activeWritingProfileId as string)
    : (writingProfiles[0]?.id ?? '');

  return {
    startChapter,
    endChapter,
    mode,
    workMode,
    thinkingLevel,
    arcCheckpointPolicy,
    enableCardSelfReview:
      typeof r.enableCardSelfReview === 'boolean'
        ? r.enableCardSelfReview
        : DEFAULT_RUNNER_CONFIG.enableCardSelfReview,
    enableRethinkRevise:
      typeof r.enableRethinkRevise === 'boolean'
        ? r.enableRethinkRevise
        : DEFAULT_RUNNER_CONFIG.enableRethinkRevise,
    enableStandaloneReaderReview:
      typeof r.enableStandaloneReaderReview === 'boolean'
        ? r.enableStandaloneReaderReview
        : DEFAULT_RUNNER_CONFIG.enableStandaloneReaderReview,
    autoRetryOnVerifyFail:
      typeof r.autoRetryOnVerifyFail === 'boolean'
        ? r.autoRetryOnVerifyFail
        : DEFAULT_RUNNER_CONFIG.autoRetryOnVerifyFail,
    backupBeforeOverwrite: legacyQa.backupBeforeOverwrite,
    targetWordRange,
    activeProfileId,
    plannerProfileId,
    stageModels,
    writingProfiles,
    activeWritingProfileId,
    llmProfiles,
    providers:
      normalizeProviderEntries(r.providers) ??
      buildProvidersFromProfiles(llmProfiles),
    llm,
  };
}

export function buildChapterRange(
  startChapter: number,
  endChapter: number,
): string[] {
  const start = Math.max(1, Math.min(99, Math.floor(startChapter)));
  const end = Math.max(start, Math.min(99, Math.floor(endChapter)));
  const out: string[] = [];
  for (let n = start; n <= end; n += 1) {
    out.push(String(n).padStart(2, '0'));
  }
  return out;
}

export interface RethinkResult {
  needsRevise: boolean;
  summary: string;
  issues: string[];
  plan: string;
}

export function parseRethinkJson(rawText: string): RethinkResult {
  const cleaned = rawText.trim();
  const fenceMatch = cleaned.match(/```(?:json)?\s*([\s\S]*?)```/i);
  const candidate = fenceMatch ? fenceMatch[1].trim() : cleaned;
  const braceStart = candidate.indexOf('{');
  const braceEnd = candidate.lastIndexOf('}');

  if (braceStart !== -1 && braceEnd > braceStart) {
    try {
      const parsed = JSON.parse(
        candidate.slice(braceStart, braceEnd + 1),
      ) as Record<string, unknown>;
      const issues = Array.isArray(parsed.issues)
        ? parsed.issues.map((item) => String(item).trim()).filter(Boolean)
        : [];
      return {
        needsRevise: Boolean(parsed.needsRevise) && issues.length > 0,
        summary: String(parsed.summary ?? '').trim() || '已完成写后四问核查。',
        issues,
        plan: String(parsed.plan ?? '').trim(),
      };
    } catch {
      // fall through
    }
  }

  return {
    needsRevise: false,
    summary: cleaned.slice(0, 180) || '写后四问完成，未解析出需修清单。',
    issues: [],
    plan: '',
  };
}

export interface ArcMemoParseResult {
  memo: string;
  note: string;
}

export function parseArcMemoJson(rawText: string): ArcMemoParseResult {
  const cleaned = rawText.trim();
  const fenceMatch = cleaned.match(/```(?:json)?\s*([\s\S]*?)```/i);
  const candidate = fenceMatch ? fenceMatch[1].trim() : cleaned;
  const braceStart = candidate.indexOf('{');
  const braceEnd = candidate.lastIndexOf('}');

  let memo = '';
  if (braceStart !== -1 && braceEnd > braceStart) {
    try {
      const parsed = JSON.parse(candidate.slice(braceStart, braceEnd + 1)) as {
        memo?: unknown;
      };
      if (typeof parsed.memo === 'string' && parsed.memo.trim()) {
        memo = parsed.memo.trim();
      }
    } catch {
      // fallback to raw slice
    }
  }

  const fallback = !memo;
  if (fallback) {
    memo = cleaned.slice(0, 260);
  }

  const items = memo
    .split(/[；;]/)
    .map((s) => s.replace(/^[①②③④⑤]\s*/, '').trim())
    .filter(Boolean);
  const overlong = items.filter((s) => [...s].length > 45).length;
  const notes: string[] = [];
  if (fallback) notes.push('JSON 解析失败，memo 取自模型原文前 260 字');
  if (items.length >= 1 && (items.length < 2 || items.length > 4)) {
    notes.push(`拆出 ${items.length} 条（目标 2–4 条）`);
  }
  if (overlong > 0) notes.push(`${overlong} 条超 45 字`);

  return {
    memo,
    note:
      notes.length > 0
        ? `幕间巡检备忘待复核：${notes.join('；')}`
        : '幕间巡检备忘：格式合格',
  };
}

export interface ObjectLedgerUpdate {
  id?: string;
  name: string;
  aliases?: string[];
  location: string;
  holder: string;
  condition: string;
  action?: 'upsert' | 'remove';
}

export function normalizeObjectLedger(raw: unknown): ObjectLedgerItem[] {
  if (!Array.isArray(raw)) return [];
  const items: ObjectLedgerItem[] = [];
  for (const entry of raw) {
    if (!entry || typeof entry !== 'object') continue;
    const obj = entry as Record<string, unknown>;
    const name = typeof obj.name === 'string' ? obj.name.trim() : '';
    if (!name) continue;
    const id =
      typeof obj.id === 'string' && obj.id.trim()
        ? obj.id.trim()
        : `O${String(items.length + 1).padStart(2, '0')}`;
    const aliases = Array.isArray(obj.aliases)
      ? obj.aliases.map((a) => String(a).trim()).filter(Boolean)
      : [];
    const sinceChapterNum = Number(obj.since_chapter);
    const sinceLineNum = Number(obj.since_line);
    items.push({
      id,
      name,
      aliases,
      location:
        typeof obj.location === 'string' && obj.location.trim()
          ? obj.location.trim()
          : '未注明',
      holder:
        typeof obj.holder === 'string' && obj.holder.trim()
          ? obj.holder.trim()
          : '无人',
      condition:
        typeof obj.condition === 'string' && obj.condition.trim()
          ? obj.condition.trim()
          : '完好',
      since_chapter:
        Number.isInteger(sinceChapterNum) && sinceChapterNum > 0
          ? sinceChapterNum
          : 1,
      ...(Number.isInteger(sinceLineNum) && sinceLineNum > 0
        ? { since_line: sinceLineNum }
        : {}),
    });
  }
  return items;
}

export function formatObjectLedgerForPrompt(objects: ObjectLedgerItem[]): string {
  if (!objects.length) return '（暂无活跃跨章物件登记）';
  return objects
    .map((o) => {
      const aliasText = o.aliases.length > 0 ? `（别名：${o.aliases.join(' / ')}）` : '';
      return `- [${o.id}] ${o.name}${aliasText}｜位置=${o.location}｜持有者=${o.holder}｜完好度=${o.condition}（自第${o.since_chapter}章）`;
    })
    .join('\n');
}

export function parseObjectLedgerUpdatesJson(
  rawText: string,
): ObjectLedgerUpdate[] {
  const cleaned = rawText.trim();
  const fenceMatch = cleaned.match(/```(?:json)?\s*([\s\S]*?)```/i);
  const candidate = fenceMatch ? fenceMatch[1].trim() : cleaned;
  const braceStart = candidate.indexOf('{');
  const braceEnd = candidate.lastIndexOf('}');
  if (braceStart === -1 || braceEnd <= braceStart) return [];
  try {
    const parsed = JSON.parse(candidate.slice(braceStart, braceEnd + 1)) as {
      updates?: unknown;
    };
    if (!Array.isArray(parsed.updates)) return [];
    const out: ObjectLedgerUpdate[] = [];
    for (const item of parsed.updates) {
      if (!item || typeof item !== 'object') continue;
      const r = item as Record<string, unknown>;
      const name = typeof r.name === 'string' ? r.name.trim() : '';
      if (!name) continue;
      out.push({
        ...(typeof r.id === 'string' && r.id.trim() ? { id: r.id.trim() } : {}),
        name,
        ...(Array.isArray(r.aliases)
          ? { aliases: r.aliases.map((a) => String(a).trim()).filter(Boolean) }
          : {}),
        location: typeof r.location === 'string' ? r.location.trim() : '未注明',
        holder: typeof r.holder === 'string' ? r.holder.trim() : '无人',
        condition: typeof r.condition === 'string' ? r.condition.trim() : '完好',
        action: r.action === 'remove' ? 'remove' : 'upsert',
      });
    }
    return out;
  } catch {
    return [];
  }
}

export function applyObjectLedgerUpdates(
  current: ObjectLedgerItem[],
  updates: ObjectLedgerUpdate[],
  chapterNum: number,
): ObjectLedgerItem[] {
  const next = current.map((item) => ({ ...item, aliases: [...item.aliases] }));
  let maxSeq = next.reduce((acc, item) => {
    const m = item.id.match(/^O(\d+)$/i);
    return m ? Math.max(acc, Number(m[1])) : acc;
  }, next.length);

  for (const upd of updates) {
    const idx = next.findIndex(
      (item) =>
        (upd.id && item.id === upd.id) ||
        item.name === upd.name ||
        item.aliases.includes(upd.name),
    );
    if (upd.action === 'remove') {
      if (idx !== -1) {
        next.splice(idx, 1);
      }
      continue;
    }
    if (idx !== -1) {
      const target = next[idx];
      next[idx] = {
        ...target,
        location: upd.location || target.location,
        holder: upd.holder || target.holder,
        condition: upd.condition || target.condition,
        aliases: Array.from(
          new Set([...target.aliases, ...(upd.aliases ?? [])]),
        ).filter((a) => a !== target.name),
        since_chapter: chapterNum,
      };
    } else {
      maxSeq += 1;
      next.push({
        id: upd.id || `O${String(maxSeq).padStart(2, '0')}`,
        name: upd.name,
        aliases: (upd.aliases ?? []).filter((a) => a !== upd.name),
        location: upd.location || '未注明',
        holder: upd.holder || '无人',
        condition: upd.condition || '完好',
        since_chapter: chapterNum,
      });
    }
  }
  return next;
}

export function formatLlmErrorMessage(err: unknown): string {
  const msg = err instanceof Error ? err.message : String(err ?? '');
  if (!msg || msg.startsWith('MISSING_API_KEY:') || msg.includes('MISSING_GEMINI_API_KEY')) {
    const envVar = msg.startsWith('MISSING_API_KEY:')
      ? msg.slice('MISSING_API_KEY:'.length).trim() || 'GEMINI_API_KEY'
      : 'GEMINI_API_KEY';
    return `环境尚未注入 ${envVar}，请在 AI Studio 右上角「Settings > Secrets」添加该环境变量后重试。`;
  }
  if (msg.startsWith('INVALID_BASE_URL:')) {
    return msg.slice('INVALID_BASE_URL:'.length).trim();
  }
  if (
    msg.includes('insufficient_user_quota') ||
    msg.includes('Insufficient user quota') ||
    msg.includes('insufficient_quota')
  ) {
    return '接口账户额度不足（供应商返回余额为 0）：密钥本身有效，请到该供应商控制台充值或领取额度后重试。';
  }
  if (
    msg.includes('API_KEY_INVALID') ||
    msg.includes('PERMISSION_DENIED') ||
    msg.includes('Incorrect API key') ||
    msg.includes('invalid_api_key') ||
    msg.includes('401') ||
    msg.includes('403')
  ) {
    return '当前接口密钥无效或权限不足，请检查「Settings > Secrets」中对应的密钥配置。';
  }
  if (msg.includes('RESOURCE_EXHAUSTED') || msg.includes('429')) {
    return '模型接口请求达到配额上限 (429)，请稍后重试或切换其他模型/密钥。';
  }
  if (msg.includes('NOT_FOUND') || msg.includes('404')) {
    return '目标模型或接口路径不可用 (404)，请检查「模型 ID」与「接口地址」配置。';
  }
  return `模型流水线调用失败：${msg}`;
}

export const formatGeminiErrorMessage = formatLlmErrorMessage;

export function buildArcCalibrationPrompt(params: {
  chapterNum: string;
  questions: string[];
  recentSummaries: string;
  volumePlanText: string;
  lastCheckpointChapter: number;
}): string {
  return `你现在担任长篇科幻悬疑小说《空心纪元》的【宏观与中观校准编辑（novel-spine-architect）】。
我们即将推进第 ${params.chapterNum} 章，距离上次幕间巡检（第 ${String(params.lastCheckpointChapter).padStart(2, '0')} 章）已到周期。
请对照《第一卷规划》与最近几章事实记录，跑一次轻量化「幕间五问巡检」：

${params.questions.map((q, idx) => `${idx + 1}. ${q}`).join('\n')}

## 最近几章已确立事实与脉络
${params.recentSummaries}

## 《第一卷规划》相关段落
${params.volumePlanText}

请严格用 JSON 返回（不要多余解释）：
{
  "memo": "2到4条浓缩纠偏备忘，单条不超过45字，用①②③分号拼接，供接下来第 ${params.chapterNum} 章及后续章节卡直接吃入",
  "highlights": ["单条要点1", "单条要点2"]
}`;
}

export function buildCardGenerationPrompt(params: {
  chapterNum: string;
  beatHint: string;
  prevFactSummary: string;
  prevChapterEnding: string;
  worldAnchorSnippet: string;
  forbidNames: string[];
  arcMemo: string;
  allCharacterNames: string[];
  priorFactIds: string[];
  activeObjectsSummary?: string;
}): string {
  const depsJson = JSON.stringify({
    artifact_id: `chapter-card-${params.chapterNum}`,
    chapter: params.chapterNum,
    plan_version: 2,
    dependencies_complete: true,
    fact_dependencies: params.priorFactIds.map((id) => ({
      fact_id: id,
      relation: 'requires',
    })),
    dependency_audit: {
      start_state: true,
      core_events: true,
      redlines: true,
      end_state: true,
      reviewed_by: 'novel-chapter-planner',
      source_ref: `outline/第一卷规划.md 第${params.chapterNum}章`,
    },
  });

  return `你现在是小说规划师（novel-chapter-planner），请为《空心纪元》第 ${params.chapterNum} 章产出标准 Markdown 章节卡（v2）。

## 硬性格式与脚本要求（必须 100% 满足）
1. 第一行标题格式：\`# 第${params.chapterNum}章　<工作标题>\`（注意全角空格，标题 2–6 字，不要尖括号）。
2. 第二行必须原样包含以下规划依赖注释块（不要修改字段）：
\`<!-- planning-dependencies: ${depsJson} -->\`
3. 紧接着写两行引用：
\`> 规划依据：...\`（一两句讲清承接前章、对应拍点、叙事档位及避免同质收尾）
\`> 场景发动机：...\`（主视角目标、阻力、主动选择、即时代价、章末不可逆改变）
4. 必须依次包含四个二级标题，且不得缺失或重名：
   - \`## 梗概\`：严格控制在 **160—240 字**（不含空白），叙述骨头事件与生活现场感，不写死台词。
   - \`## 出场\`：每行以 \`- 人物名——身份与本章状态\` 列出；**必须明确标注唯一 POV 主视角（例如「孙可可——主角视角，…」），其余人物一律只写可观察动作与台词，严禁写进非 POV 角色的内心活动**；可选人物范围：${params.allCharacterNames.join('、')}（若有必须不出场的关键角色，单独一行写 \`- 角色名不出场\`）。
   - \`## 红线（≤4 行）\`：第 1 行**原样保留占位符** \`1. 全书常驻：〈废名旧名清单〉\`（检查脚本会按配置自动填入废名防线；严禁自行把它替换成具体名字，否则卡检必失败），第 2–4 行**只写本章专属硬红线**（如防泄底、防抢跑下章事件、伤势/载具底线；单章单一 POV 等全书通用规则无需占此处名额）。
   - \`## 执行边界与创作自由\`：包含「必须满足 / 只规定结果 / 背景参考」三类边界声明，以及 \`**世界观锚点**\`、\`**资料指针**\`（\`人物档案集=\`、\`写破/不写破=\`、\`世界观读单=\`、\`勿引旧版=\`）。
5. 除红线第 1 行外，**绝对不能**出现废名（${params.forbidNames.join('、')}）或占位符 \`〈\` \`〉\`。
6. 凡涉及「当前活跃关键物件」的取用、转移或损毁，必须在卡面给出清晰的前置承接与可观察动作结果，不能留到后章凭空出现。

## 规划真源参考
- 对应第一卷规划拍点：
${params.beatHint}
- 上一章核心事实摘要：
${params.prevFactSummary}
- 上一章正文结尾片段（须严丝合缝承接人物位置、伤势、手中物件）：
${params.prevChapterEnding}
- 当前活跃关键物件账（位置/持有者/完好度必须无缝承接）：
${params.activeObjectsSummary || '（暂无活跃跨章物件登记）'}
${params.arcMemo ? `- 本轮幕间巡检纠偏备忘（务必吃入《规划依据》）：\n${params.arcMemo}\n` : ''}
- 世界观物质质感摘录：
${params.worldAnchorSnippet}

请直接输出完整的 Markdown 章节卡文本，不要用代码块包裹整篇输出。`;
}

export function buildCardSelfReviewPrompt(params: {
  chapterNum: string;
  cardMarkdown: string;
  prevChapterEnding: string;
  nextBeatHint: string;
  activeObjectsSummary: string;
}): string {
  return `你现在担任小说规划审校（novel-chapter-planner §3.5），请在章节卡交给写手前执行「卡面自省五问」与「单章单 POV 审查」。
判据一句话：**卡面里每出现一个「于是」，都要能回答「凭什么」。**

请逐条严格核对以下 6 项，答案必须落在卡面或前章结尾里：
1. **前置条件成立吗？** 每条「必须满足」事实与道具动用，火种是谁点的、门是谁开的、关键物件是否已合法在场（参照当前活跃物件账）？
2. **对手有没有一条合理退路没堵死？** 追兵、反派、机械犬逐个追问「他为什么不走／不撤／不开枪」，理由是否写在卡面？
3. **代价落在具体物件或伤势上了吗，而且只落一半？** 受损是否拆到具体部件或具体伤位，留出下一章还要承受的后果？
4. **主角是不是只剩一条路？** 卡面里若还有更轻松的退路，张力就散了。
5. **章末交出的局面，对得上下一拍接口吗？** 本章结尾既不能提前用掉下一拍的物件/伤，也不能漏掉下一拍必须承接的那一件。
6. **单章单 POV 严守吗？** 出场栏是否只指定了一个 POV 主视角，且没有任何非 POV 角色「内心感受/私下心理」越界指令（非 POV 人物只能写可观察动作）？

## 上一章正文结尾
${params.prevChapterEnding}

## 当前活跃关键物件账
${params.activeObjectsSummary}

## 下一拍规划参考（防提前耗尽或漏接接口）
${params.nextBeatHint}

## 待自省的第 ${params.chapterNum} 章章节卡
${params.cardMarkdown}

请严格只返回 JSON：
{
  "needsRevise": true或false（仅当存在因果断链、物件位置矛盾、POV 越界或下一拍接口断裂时为 true）,
  "summary": "一句话总结卡面自省结论",
  "issues": ["具体因果/物件/POV问题1", "具体问题2"],
  "plan": "若 needsRevise=true，写出精简修改方案；否则留空"
}`;
}

export function buildCardRevisePrompt(params: {
  chapterNum: string;
  cardMarkdown: string;
  issues: string[];
  plan: string;
  forbidNames: string[];
}): string {
  return `请根据「卡面自省五问」指出的问题，外科微调第 ${params.chapterNum} 章章节卡，只修补因果破洞、物件承接或非 POV 视角越界，保留其余有效设计。

## 必须修复的问题
${params.issues.map((item, idx) => `${idx + 1}. ${item}`).join('\n')}
${params.plan ? `\n修订方案：${params.plan}` : ''}

## 格式底线（不可破坏）
- 保留首行 \`# 第${params.chapterNum}章　标题\` 与第二行完整 \`<!-- planning-dependencies: ... -->\` 注释块。
- 保留四个二级标题（\`## 梗概\` 160–240 字、\`## 出场\`、\`## 红线（≤4 行）\`、\`## 执行边界与创作自由\`）。
- 红线段第 1 行「全书常驻：…」整行按原文保留，不要改写它，也不要把它替换成具体名字。
- 除红线第 1 行外不得出现废名（${params.forbidNames.join('、')}）或占位符 \`〈\` \`〉\`。

## 原章节卡
${params.cardMarkdown}

请直接输出修正后的完整 Markdown 章节卡（不要用代码块包裹）。`;
}

export function stripGlobalRedlinesForWriter(cardMarkdown: string): string {
  const lines = cardMarkdown.split(/\r?\n/);
  const out: string[] = [];
  let inRedlineSection = false;
  let redlineSeq = 0;
  let strippedGlobal = false;

  for (const line of lines) {
    const trimmed = line.trim();
    if (/^##\s+/.test(trimmed)) {
      if (inRedlineSection && strippedGlobal && redlineSeq === 0) {
        out.push('（本章无额外剧情红线；全书通用禁忌交由写后机检自动兜底）');
      }
      inRedlineSection = /^##\s+红线/.test(trimmed);
      redlineSeq = 0;
      strippedGlobal = false;
      out.push(line);
      continue;
    }

    if (inRedlineSection && /^\s*(?:\d+[.、]|[-*])\s*全书常驻\s*[：:]/.test(line)) {
      strippedGlobal = true;
      continue;
    }

    if (inRedlineSection && /^\s*\d+[.、]\s+/.test(line)) {
      redlineSeq += 1;
      out.push(line.replace(/^\s*\d+[.、]\s+/, `${redlineSeq}. `));
      continue;
    }

    out.push(line);
  }

  if (inRedlineSection && strippedGlobal && redlineSeq === 0) {
    out.push('（本章无额外剧情红线；全书通用禁忌交由写后机检自动兜底）');
  }

  return out
    .join('\n')
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

export function buildDraftWritePrompt(params: {
  chapterNum: string;
  cardMarkdown: string;
  characterProfiles: string;
  prevChapterText: string;
  worldExcerpt: string;
  targetWordRange: TargetWordRange;
  absentKeywords: string[];
  activeObjectsSummary?: string;
}): string {
  const writerCard = stripGlobalRedlinesForWriter(params.cardMarkdown);
  const absentLine =
    params.absentKeywords.length > 0
      ? `\n7. **本章不出场回避词**（以下角色/词条本章未出场，严禁提前写出）：${params.absentKeywords.join('、')}`
      : '';

  return `你现在是小说正文作者（novel-chapter-writer），只负责把第 ${params.chapterNum} 章章节卡写成鲜活、紧凑、人物像真人的完整正文。

## 核心写作纪律
1. 第一行标题为 \`# 第${params.chapterNum}章　<本章标题>\`（全角空格，可基于卡面标题微调）。
2. 正文去空白字数目标 **${params.targetWordRange} 字**（硬区间 2000–5200 字，汉字饱满、绝不缩水成提纲）。
3. **单章单 POV 严守**：全程只贴紧卡面指定的单一主视角感官与认知，其余在场角色只写可观察的动作、神态与台词，绝不切进旁人内心。
4. **人物声线落到句法上**：不靠「冷峻/暴躁」等抽象标签，而是用各人不同的称呼习惯、句长节奏、先给结论还是先铺条件、回避或打断方式体现差异；熟人之间允许行动互动与口语试探，避免全员同一腔调、避免问答推进对话。
5. 严格承接上一章末尾的人物位置、伤势（不可满血重启）、手头物件与未散情绪；行动与危机戏短句快切，演完不再讲旁白总结。
6. 全部使用中文全角引号「」与『』；正文中不得出现「第X章」字样、自查表或注释。${absentLine}

## 本章章节卡
${writerCard}

## 当前活跃关键物件账（流向须清楚可感）
${params.activeObjectsSummary || '（暂无活跃跨章物件登记）'}

## 在场人物档案
${params.characterProfiles}

## 2526 年世界观物质底盘
${params.worldExcerpt}

## 上一章全文（务必严密承接细节与伤势）
${params.prevChapterText}

请直接输出第 ${params.chapterNum} 章完整正文全文。`;
}

export function buildDraftRethinkPrompt(params: {
  chapterNum: string;
  draftText: string;
  prevChapterEnding: string;
  cardMarkdown: string;
  diagnosticSignals?: string[];
}): string {
  const signalBlock =
    params.diagnosticSignals && params.diagnosticSignals.length > 0
      ? `\n## 机检定位器参考信号（定位非判官，仅作复核线索）\n${params.diagnosticSignals.map((s) => `- ${s}`).join('\n')}\n`
      : '';

  return `你现在担任写后冷静反省编辑，请对刚刚写出的第 ${params.chapterNum} 章初稿逐一回答「写后反省四问」并核查「卡面合规底线」：
1. 阻力够硌牙吗？（关键情报、道具或退路是不是白送或脚边捡到？）
2. 手艺撞车了吗？（和前文比有没有再用同一人＋同套读屏仪破局？配角有没有变工具人？）
3. 节奏有呼吸和反差吗？（是否全程硬赶过场，对话是否沦为连续问答/电报串，或章末套路收尾？）
4. 字面口癖扎堆了吗？（比如单章连用 4 个以上「猛地 / 死死 / 硬生生 / 一下子」，或者出现时间线口误/错字？）
5. **单 POV 与卡面必满足核对**：是否全程守住单一 POV 没写进旁人内心？卡面「必须满足」的核心事实、伤势折旧与关键物件交接是否全部真实落地？

## 章节卡要求
${params.cardMarkdown}

## 上一章末尾承接参照
${params.prevChapterEnding}
${signalBlock}
## 本章初稿
${params.draftText}

请只返回 JSON：
{
  "needsRevise": true或false（仅当存在明确平顺点、机械重复、POV越界、卡面必满足遗漏、时间线硬伤或高频口癖堆叠时才为 true；初稿鲜活过关则为 false，避免过度磨冷）,
  "summary": "一句话总结初稿质量",
  "issues": ["具体问题1（带原文片段定位）", "具体问题2"],
  "plan": "若 needsRevise=true，写出具体外科微调方案；否则留空"
}`;
}

export function buildDraftRevisePrompt(params: {
  chapterNum: string;
  draftText: string;
  rethinkIssues: string[];
  rethinkPlan: string;
  verifyErrorOutput?: string;
  forbidNames: string[];
  absentKeywords: string[];
  targetWordRange: TargetWordRange;
}): string {
  const verifyFixLine = params.verifyErrorOutput
    ? `- 彻底清除上方机检指出的废名/禁词命中（全书废名：${params.forbidNames.join('、')}）。\n`
    : '';
  const absentFixLine =
    params.absentKeywords.length > 0
      ? `- 不得出场回避词：${params.absentKeywords.join('、')}。\n`
      : '';

  return `你现在执行第 ${params.chapterNum} 章的【条件外科微调（revise）】，只修复下列明确指出的问题点与前后接缝，**严禁重写整章、严禁磨掉已经写活的对话与好戏**。

## 本次须精准修复的问题
${params.rethinkIssues.length > 0 ? params.rethinkIssues.map((s, i) => `${i + 1}. ${s}`).join('\n') : '无内容问题'}
${params.rethinkPlan ? `\n微调方案：${params.rethinkPlan}` : ''}
${params.verifyErrorOutput ? `\n## 机械校验报错（必须彻底消除）\n${params.verifyErrorOutput}` : ''}

## 必须守住的硬底线
- 保持首行 \`# 第${params.chapterNum}章　标题\`，中文全角引号「」；去空白字数保持在 **${params.targetWordRange}**（硬区间 2000–5200）。
${verifyFixLine}${absentFixLine}
## 待微调正文
${params.draftText}

请直接输出微调后的第 ${params.chapterNum} 章完整正文全文（不要附带解释或清单）。`;
}

export function buildFactSummaryPrompt(params: {
  chapterNum: string;
  draftText: string;
}): string {
  return `请用 90–140 字的客观事件摘要，概括《空心纪元》第 ${params.chapterNum} 章实际发生的核心推进、人物伤势/位置变化与关键物件流向（供 \`planning_state.json\` 的 \`facts\` 登记使用）。只输出这一段摘要文字本身，不要标题或引号包裹。

${params.draftText}`;
}

export function buildObjectLedgerUpdatePrompt(params: {
  chapterNum: string;
  currentObjectsSummary: string;
  draftText: string;
}): string {
  return `请对照第 ${params.chapterNum} 章正文，抽取本章中**位置、持有者或完好度发生明确变化的关键跨章物件**，以及**本章新出现并带向后续章节的核心物件**（供 \`ledger/objects.json\` 跨章连续性检查使用）。
只记录有明确文本依据的物件变化；没发生变化的原有物件不要重复输出；若某物件已明确遗留/毁灭且不再跟随队伍（如随塌方建筑留在原地），将 \`action\` 设为 \`"remove"\`。

## 本章前活跃物件账
${params.currentObjectsSummary}

## 第 ${params.chapterNum} 章正文
${params.draftText}

请严格只返回 JSON：
{
  "updates": [
    {
      "id": "若更新已有物件可填原id如O03，新物件留空",
      "name": "物件标准名称",
      "aliases": ["别名1"],
      "location": "章末所在位置",
      "holder": "章末持有者或无人",
      "condition": "章末完好度与关键状态",
      "action": "upsert或remove"
    }
  ]
}`;
}

export function buildStandaloneReaderReviewPrompt(params: {
  chapterNum: string;
  draftText: string;
  cardMarkdown: string;
}): string {
  return `你现在以独立普通读者的视角（不改稿，只做读感盲审），审读《空心纪元》第 ${params.chapterNum} 章正文，回答「读者三问」：
1. **顺不顺（阻力与节奏）**：这章推进有没有靠巧合白送过关？节奏有没有卡顿或注水？
2. **人活不活（声线与 POV）**：主要人物说话像不像各自本人？是否出现越过主视角写旁人心理的问题？
3. **勾不勾人（章末变化与记忆点）**：这一章打完后，局势发生了什么不可逆变化？最让人记住的一幕是什么？

## 本章章节卡参考
${params.cardMarkdown}

## 第 ${params.chapterNum} 章正文
${params.draftText}

请严格只返回 JSON：
{
  "verdict": "PASS或WARN",
  "summary": "60字以内的独立读者盲审总评（含最大记忆点或需人工留意之处）"
}`;
}

export function parseReaderReviewSummary(rawText: string): string {
  const cleaned = rawText.trim();
  const fenceMatch = cleaned.match(/```(?:json)?\s*([\s\S]*?)```/i);
  const candidate = fenceMatch ? fenceMatch[1].trim() : cleaned;
  const braceStart = candidate.indexOf('{');
  const braceEnd = candidate.lastIndexOf('}');
  if (braceStart !== -1 && braceEnd > braceStart) {
    try {
      const parsed = JSON.parse(candidate.slice(braceStart, braceEnd + 1)) as {
        verdict?: unknown;
        summary?: unknown;
      };
      const verdict =
        String(parsed.verdict ?? 'PASS').toUpperCase() === 'WARN' ? '待复核' : 'PASS';
      const summary = String(parsed.summary ?? '').trim();
      if (summary) return `独立读者盲审（${verdict}）：${summary}`;
    } catch {
      // fall through
    }
  }
  return `独立读者盲审：${cleaned.slice(0, 140) || '已完成'}`;
}

export type PipelineStepActor = 'code' | 'check' | 'stage-model';

export interface PipelineStepDescriptor {
  no: number;
  stage: PipelineStageKey;
  title: string;
  detail: string;
  actor: PipelineStepActor;
  actorLabel: string;
  condition?: string;
}

export const PIPELINE_STAGE_STEPS: PipelineStepDescriptor[] = [
  // 阶段一：卷级统筹与幕间校准（0–6）
  {
    no: 0,
    stage: 'arc',
    title: '批次初始化',
    detail: '解析四阶段模型配置、正文禁词与人物姓名清单',
    actor: 'code',
    actorLabel: '代码',
  },
  {
    no: 1,
    stage: 'arc',
    title: '取消检查',
    detail: '收到取消请求则终止后续章节推进',
    actor: 'code',
    actorLabel: '代码',
  },
  {
    no: 2,
    stage: 'arc',
    title: '读取规划状态与涌现记录',
    detail: '读取已确认事实并统计未处理涌现数量',
    actor: 'code',
    actorLabel: '代码',
  },
  {
    no: 3,
    stage: 'arc',
    title: '计算幕间巡检是否到期',
    detail: '间隔到期或存在未处理涌现即触发校准节点',
    actor: 'code',
    actorLabel: '代码',
  },
  {
    no: 4,
    stage: 'arc',
    title: '幕间策略分流',
    detail: '按协同/独立模式分流：暂停等待、跳过校准或自动校准',
    actor: 'code',
    actorLabel: '代码',
    condition: '受「幕间闸门」与工作模式控制',
  },
  {
    no: 5,
    stage: 'arc',
    title: '幕间五问校准',
    detail: '结合近期事实与全卷规划生成跨章纠偏备忘 memo',
    actor: 'stage-model',
    actorLabel: '阶段一模型',
    condition: '到达巡检节点时调用',
  },
  {
    no: 6,
    stage: 'arc',
    title: '保存巡检基线',
    detail: '更新 last_arc_checkpoint_chapter 与校准备忘',
    actor: 'code',
    actorLabel: '代码',
  },

  // 阶段二：章节规划与卡面审修（7–21）
  {
    no: 7,
    stage: 'card',
    title: '读取上一章正文',
    detail: '取上一章正文末尾 1400 字作接缝语境',
    actor: 'code',
    actorLabel: '代码',
  },
  {
    no: 8,
    stage: 'card',
    title: '读取世界观摘录',
    detail: '取世界观设定前 2600 字物质底盘锚点',
    actor: 'code',
    actorLabel: '代码',
  },
  {
    no: 9,
    stage: 'card',
    title: '第一卷规划定位当前拍与下一拍',
    detail: '读取第一卷规划并解析承重拍点提示',
    actor: 'code',
    actorLabel: '代码',
  },
  {
    no: 10,
    stage: 'card',
    title: '读取并格式化物件账',
    detail: '读取 objects.json 生成当前活跃物件摘要',
    actor: 'code',
    actorLabel: '代码',
  },
  {
    no: 11,
    stage: 'card',
    title: '判断是否生成章节卡',
    detail: 'full / card-only 模式，或章节卡为空时触发出卡',
    actor: 'code',
    actorLabel: '代码',
  },
  {
    no: 12,
    stage: 'card',
    title: '条件备份已有章节卡',
    detail: '开启覆盖前备份时先写入 .history 快照',
    actor: 'code',
    actorLabel: '代码',
    condition: '受「覆盖前保留快照」控制',
  },
  {
    no: 13,
    stage: 'card',
    title: '提取已接受事实并构建提示词',
    detail: '提取 priorFactIds 等依赖事实并组装出卡提示词',
    actor: 'code',
    actorLabel: '代码',
  },
  {
    no: 14,
    stage: 'card',
    title: '生成章节卡',
    detail: '按提示词生成标准四节结构与红线占位符章节卡',
    actor: 'stage-model',
    actorLabel: '阶段二模型',
  },
  {
    no: 15,
    stage: 'card',
    title: '写入章节卡文件',
    detail: '把生成结果写回 outline/章节卡/第NN章.md',
    actor: 'code',
    actorLabel: '代码',
  },
  {
    no: 16,
    stage: 'card',
    title: '第一轮四道卡检套件',
    detail: '结构、规划依赖、废名常量同步与 artifact 登记；失败记入诊断不阻断',
    actor: 'check',
    actorLabel: '代码机检',
  },
  {
    no: 17,
    stage: 'card',
    title: '卡面自省六项',
    detail: '自省五问 + 单章单 POV 核查，返回修订意见',
    actor: 'stage-model',
    actorLabel: '阶段二模型',
    condition: '受「启用卡面自省」控制',
  },
  {
    no: 18,
    stage: 'card',
    title: '按自省结果修订章节卡',
    detail: 'needsRevise 时修补卡面并强制保留废名红线行',
    actor: 'stage-model',
    actorLabel: '阶段二模型',
    condition: '受「启用卡面自省」控制',
  },
  {
    no: 19,
    stage: 'card',
    title: '第二轮四道卡检套件',
    detail: '修订写回后重跑四道卡检；失败记入诊断不阻断',
    actor: 'check',
    actorLabel: '代码机检',
  },
  {
    no: 20,
    stage: 'card',
    title: '提取标题并更新章节记录',
    detail: '从卡面提取标题并更新本批执行状态',
    actor: 'code',
    actorLabel: '代码',
  },
  {
    no: 21,
    stage: 'card',
    title: 'card-only 结束判定',
    detail: '仅批量出卡模式到此结束本章，不进入正文阶段',
    actor: 'code',
    actorLabel: '代码',
    condition: '仅 card-only 模式触发',
  },

  // 阶段三：正文热写与微调返修（22–29）
  {
    no: 22,
    stage: 'draft',
    title: '条件备份已有正文',
    detail: '开启覆盖前备份时保存旧正文到 .history 快照',
    actor: 'code',
    actorLabel: '代码',
    condition: '受「覆盖前保留快照」控制',
  },
  {
    no: 23,
    stage: 'draft',
    title: '装载在场人卡与缺席关键词',
    detail: '提取出场角色档案、单 POV 与不出场回避词单',
    actor: 'code',
    actorLabel: '代码',
  },
  {
    no: 24,
    stage: 'draft',
    title: '独立热写正文',
    detail: '组装全量语境并一次性生成单章正文初稿',
    actor: 'stage-model',
    actorLabel: '阶段三模型',
  },
  {
    no: 25,
    stage: 'draft',
    title: '写入正文并跑写前定位线索',
    detail: '生成字数、跨章接缝、对话形态、POV 序与物件线索',
    actor: 'check',
    actorLabel: '代码机检',
  },
  {
    no: 26,
    stage: 'draft',
    title: '写后反省四问与 POV 核对',
    detail: '结合定位线索审查阻力、声线差异、节奏与单 POV 边界',
    actor: 'stage-model',
    actorLabel: '阶段三模型',
    condition: '受「写后反省四问」控制',
  },
  {
    no: 27,
    stage: 'draft',
    title: '按反省定点微调',
    detail: 'needsRevise 时局部外科微调并写回正文（严禁整章重写）',
    actor: 'stage-model',
    actorLabel: '阶段三模型',
    condition: '受「写后反省四问」控制',
  },
  {
    no: 28,
    stage: 'draft',
    title: '全套正文硬闸门机检',
    detail: '调用 verify_chapter.py 校验去空白字数、废名与回避词',
    actor: 'check',
    actorLabel: '代码机检',
  },
  {
    no: 29,
    stage: 'draft',
    title: '机检未过自动返修与终检定位',
    detail: '未过硬闸门时带报错自动返修一次并刷新终检定位报告',
    actor: 'stage-model',
    actorLabel: '阶段三模型',
    condition: '受「机检未过自动返修」控制',
  },

  // 阶段四：读审与台账沉淀（30–33）
  {
    no: 30,
    stage: 'reviewLedger',
    title: '独立读者三问盲审',
    detail: '脱离作者视角审查顺滑度、人物活人感与章末钩子',
    actor: 'stage-model',
    actorLabel: '阶段四模型',
    condition: '仅「独立模式」且开启盲审时执行',
  },
  {
    no: 31,
    stage: 'reviewLedger',
    title: '沉淀章末事实与规划状态',
    detail: '提炼 Fxxx 事件摘要写入 planning_state.json 与 artifacts',
    actor: 'stage-model',
    actorLabel: '阶段四模型',
  },
  {
    no: 32,
    stage: 'reviewLedger',
    title: '更新物件流转台账',
    detail: '抽取位置/持有者/损耗变更更新 ledger/objects.json',
    actor: 'stage-model',
    actorLabel: '阶段四模型',
  },
  {
    no: 33,
    stage: 'reviewLedger',
    title: '同步项目状态文档',
    detail: '更新 STATUS.md 当前章进度并标记本章完成',
    actor: 'code',
    actorLabel: '代码',
  },
];

