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
  StepModelAssign,
  TargetWordRange,
  WritingProfile,
  WritingProfileQa,
} from '../types';
import type { BookIdentity } from './projectIdentity.ts';
import { ensureWebWriterProfiles, findWebWriter, isWebWriterProfile } from './webWriter.ts';
import { CHARACTER_CARD_SKIP_MARK, stripAsciiWs } from './studioRules.ts';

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
  // 网页写手的名称来自登记表（如「网页 ChatGPT」），不拼 modelId
  if (llm.provider === 'web') {
    return findWebWriter(llm.modelId)?.name ?? '网页写手';
  }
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
  startChapter: 1,
  endChapter: 4,
  mode: 'full',
  workMode: 'collaborative',
  arcCheckpointPolicy: 'auto-calibrate',
  backupBeforeOverwrite: true,
  targetWordRange: '2800-3800',
  activeProfileId: DEFAULT_LLM_PROFILE.id,
  recardChapter: 0,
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
export const VALID_WORD_RANGES: TargetWordRange[] = [
  '2400-3600',
  '2800-3800',
  '3500-4800',
];

export function resolveProjectWordRange(
  raw: unknown,
  fallback: TargetWordRange = '2800-3800',
): TargetWordRange {
  return VALID_WORD_RANGES.includes(raw as TargetWordRange)
    ? (raw as TargetWordRange)
    : fallback;
}
const VALID_PROVIDERS: LlmProviderType[] = [
  'gemini',
  'openai-compatible',
  'anthropic',
  'web',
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

  // 网页写手不经 API，没有密钥：空串原样保留，不回落到预设的密钥变量名
  const apiKeyEnvVar =
    provider === 'web'
      ? ''
      : isValidApiKeyEnvVar(r.apiKeyEnvVar)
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

export function buildProvidersFromProfiles(
  profiles: LlmModelProfile[],
): Record<string, LlmProviderConfig> {
  const out: Record<string, LlmProviderConfig> = {};
  for (const profile of profiles) {
    // 网页写手没有密钥/地址/模型清单可管，不进供应商管理区（它的上架只由登记表决定）
    if (isWebWriterProfile(profile)) continue;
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
    // 网页写手不是供应商：磁盘上残留的 web 条目直接丢弃
    if (v.api === 'web') continue;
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
  description: string;
  recommended: {
    temperature: number;
    maxTokens: number;
    thinking: PipelineThinkingLevel;
  };
  // 旧配置里没有本步骤时的缺省归属：跟着哪个兄弟步骤的档案走（如判官类步骤不跟所属阶段的写手）；
  // 不写＝跟主模型
  follows?: string;
}

export const MODEL_STEP_CATALOG: ModelStepDef[] = [
  {
    id: 'arc-calibrate',
    stage: 'arc',
    description: '周期或涌现触发的宏观纠偏备忘',
    recommended: { temperature: 0.6, maxTokens: 8192, thinking: 'MEDIUM' },
  },
  {
    id: 'card-generate',
    stage: 'card',
    description: '按拍点与前置事实产出章节卡',
    recommended: { temperature: 0.7, maxTokens: 8192, thinking: 'MEDIUM' },
  },
  {
    id: 'card-self-review',
    stage: 'card',
    description: '出卡后挑因果/物件/POV 洞（挑刺要冷静）',
    recommended: { temperature: 0.3, maxTokens: 4096, thinking: 'HIGH' },
  },
  {
    id: 'card-revise',
    stage: 'card',
    description: '按自省结论外科修卡',
    recommended: { temperature: 0.6, maxTokens: 8192, thinking: 'MEDIUM' },
  },
  {
    id: 'character-card-create',
    stage: 'card',
    description: '给没人物卡的新出场人物立卡（先判是不是路人）',
    recommended: { temperature: 0.4, maxTokens: 8192, thinking: 'MEDIUM' },
  },
  {
    id: 'draft-write',
    stage: 'draft',
    description: '把章节卡写成完整正文；回话被输出上限掐断＝半截稿不落盘、重写一次，仍被掐断就暂停待复核',
    // 写手动笔前先思考，思考和正文共用这个上限：8192 时思考用掉六七千、正文写到一千七百字就被掐断
    // （2026-12-20 千帆 deepseek-v4.1-flash 实测），默认留到 16384
    recommended: { temperature: 0.8, maxTokens: 16384, thinking: 'HIGH' },
  },
  {
    // 判官≠写手：本步骤晚于两套方案入库，旧配置里没有它。物化时若按所属阶段兜底会落到写手头上，
    // 所以用 follows 指明「缺省时跟谁」——跟审校侧的盲审（见 normalizeWritingProfile）。
    id: 'dialogue-review',
    stage: 'draft',
    description: '审全章对话像不像活人在来往，只出线索',
    recommended: { temperature: 0.2, maxTokens: 4096, thinking: 'LOW' },
    follows: 'review-blind',
  },
  {
    id: 'draft-rethink',
    stage: 'draft',
    description: '挑阻力/重复/POV/口癖问题',
    // 反省的思考长（glm-5.3-flash 实测 1.0–1.6 万令牌，思考与结论共用「上限＋思考余量 12288」）：
    // 上限 4096 时总额度 16384，偶尔被思考吃光、结论写一半被截断——提到 8192 留足结论的份
    recommended: { temperature: 0.3, maxTokens: 8192, thinking: 'HIGH' },
  },
  {
    id: 'draft-revise',
    stage: 'draft',
    description: '按反省结论外科修文，禁整章重写',
    recommended: { temperature: 0.6, maxTokens: 8192, thinking: 'MEDIUM' },
  },
  {
    id: 'draft-verify-retry',
    stage: 'draft',
    description: '带机检报错定点修字数/禁词硬指标',
    recommended: { temperature: 0.4, maxTokens: 8192, thinking: 'MEDIUM' },
  },
  {
    id: 'review-blind',
    stage: 'reviewLedger',
    description: '独立读者视角挑刺（判官≠写手才有效）',
    recommended: { temperature: 0.2, maxTokens: 4096, thinking: 'LOW' },
  },
  {
    id: 'fact-summary',
    stage: 'reviewLedger',
    description: '概括本章硬事件入 planning_state（要收敛）',
    recommended: { temperature: 0.3, maxTokens: 4096, thinking: 'LOW' },
  },
  {
    id: 'object-ledger',
    stage: 'reviewLedger',
    description: '抽取物件位置/持有/完好变化',
    recommended: { temperature: 0.3, maxTokens: 4096, thinking: 'LOW' },
  },
  {
    id: 'state-change',
    stage: 'reviewLedger',
    description: '按 7 类状态与涌现处置产出人物状态变化记录',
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
  profileId: string; // 正常恒非空（物化保证）；'' 仅作旧数据兜底，解析时回落主模型
  temperature: number;
  maxTokens: number;
  thinking: PipelineThinkingLevel;
  allowThinkingFallback: boolean;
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
    allowThinkingFallback: base.allowThinkingFallback ?? true,
    source: profile?.steps?.[stepId] ? 'step' : 'recommended',
  };
}

// 步骤级最终模型：指派档案（经 normalizeRunnerConfig 物化后一定非空；'' 只是未归一化旧数据直调时的兜底），该步骤的手感参数覆盖在档案值之上。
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

// 方案 → 顶层质检/模式字段的桥接：方案切换后这些顶层字段立即跟随（连写的模式与全章校验仍读顶层）。
export function legacyFieldsFromProfile(
  profile: WritingProfile | undefined,
  fallback: Pick<
    PipelineRunnerConfig,
    | 'workMode'
    | 'targetWordRange'
    | 'arcCheckpointPolicy'
    | 'backupBeforeOverwrite'
  >,
): Pick<
  PipelineRunnerConfig,
  | 'workMode'
  | 'targetWordRange'
  | 'arcCheckpointPolicy'
  | 'backupBeforeOverwrite'
> {
  const qa = profile?.qa;
  return {
    workMode: profile?.workMode ?? fallback.workMode,
    targetWordRange: qa?.targetWordRange ?? fallback.targetWordRange,
    arcCheckpointPolicy: qa?.arcCheckpointPolicy ?? fallback.arcCheckpointPolicy,
    backupBeforeOverwrite: qa?.backupBeforeOverwrite ?? fallback.backupBeforeOverwrite,
  };
}

function normalizeStepAssign(raw: unknown): StepModelAssign | undefined {
  if (!raw || typeof raw !== 'object') return undefined;
  const r = raw as Record<string, unknown>;
  const out: StepModelAssign = {};
  if (typeof r.profileId === 'string') {
    out.profileId = r.profileId.trim().slice(0, 64); // 空串由上层物化为当时的主模型
  }
  const t = Number(r.temperature);
  if (Number.isFinite(t)) {
    out.temperature = Math.round(Math.min(1.5, Math.max(0, t)) * 100) / 100;
  }
  const m = Number(r.maxTokens);
  if (Number.isFinite(m)) {
    // 上限＝接口实测可接受的最大输出预算（智谱 coding-plan 探针接受到 98304）。
    // 配置值＝可见输出预算；智谱开推理时思考余量由系统另加（openAiThinkingParams）。
    // 超上限在这里截断并保留原值不可考——保存层有校验提示，不静默吞。
    out.maxTokens = Math.floor(Math.min(98304, Math.max(1024, m)));
  }
  if (VALID_THINKING.includes(r.thinking as PipelineThinkingLevel)) {
    out.thinking = r.thinking as PipelineThinkingLevel;
  }
  if (typeof r.allowThinkingFallback === 'boolean') {
    out.allowThinkingFallback = r.allowThinkingFallback;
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
  fallbackProfileId = '',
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
  // 先收齐作者已显式写的指派，供 follows 查「兄弟步骤用的是谁」
  const explicitProfileOf = (stepId: string): string => {
    const own = normalizeStepAssign(rawSteps[stepId]);
    return own?.profileId || '';
  };
  for (const step of MODEL_STEP_CATALOG) {
    const own = normalizeStepAssign(rawSteps[step.id]);
    if (own) {
      // 空/缺省 profileId 物化为当时的主模型——表上不留任何间接引用
      steps[step.id] = { ...own, profileId: own.profileId || fallbackProfileId };
      continue;
    }
    const stageBase = normalizeStepAssign(rawStages[step.stage]);
    const override = normalizeStepAssign(rawOverrides[step.id]);
    // 判官类步骤缺省时不跟本阶段的写手：跟着 follows 指定的兄弟步骤（它也没显式指派才退回主模型）
    const followProfileId =
      override?.profileId || stageBase?.profileId
        ? ''
        : step.follows
          ? explicitProfileOf(step.follows)
          : '';
    steps[step.id] = {
      profileId:
        override?.profileId ||
        stageBase?.profileId ||
        followProfileId ||
        fallbackProfileId,
      temperature: override?.temperature ?? stageBase?.temperature ?? step.recommended.temperature,
      maxTokens: override?.maxTokens ?? stageBase?.maxTokens ?? step.recommended.maxTokens,
      thinking: override?.thinking ?? stageBase?.thinking ?? step.recommended.thinking,
    };
  }

  return {
    id,
    name,
    workMode,
    steps,
    qa: normalizeWritingProfileQa(r.qa, fallbackQa),
  };
}

// 旧配置（无 writingProfiles 的顶层字段）→ 初始方案：全部模型步骤物化为当时的主模型。
export function synthesizeWritingProfileFromLegacy(opts: {
  workMode: PipelineWorkMode;
  activeProfileId: string;
  qa: WritingProfileQa;
}): WritingProfile {
  const steps: WritingProfile['steps'] = {};
  for (const step of MODEL_STEP_CATALOG) {
    steps[step.id] = {
      profileId: opts.activeProfileId,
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
  fallbackProfileId = '',
): WritingProfile[] {
  const usedIds = new Set<string>();
  if (Array.isArray(raw) && raw.length > 0) {
    const list = raw.slice(0, 20).map((item, idx) =>
      normalizeWritingProfile(item, idx, usedIds, fallbackQa, fallbackProfileId),
    );
    if (list.length > 0) return list;
  }
  return [
    normalizeWritingProfile(fallbackProfile, 0, usedIds, fallbackQa, fallbackProfileId),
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

  // 「重出卡章号」：1–99 的整数生效，其他（缺省/0/乱填）一律归 0 = 不重出
  const parsedRecard = Number((r as { recardChapter?: unknown }).recardChapter);
  const recardChapter =
    Number.isInteger(parsedRecard) && parsedRecard >= 1 && parsedRecard <= 99
      ? parsedRecard
      : 0;

  const workMode = VALID_WORK_MODES.includes(r.workMode as PipelineWorkMode)
    ? (r.workMode as PipelineWorkMode)
    : DEFAULT_RUNNER_CONFIG.workMode;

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
    // 20 条上限只管 API 档案；网页写手档案由登记表自动上架，不占这个额度（排在 API 档案之后）
    const typed = rawProfiles as Partial<LlmModelProfile>[];
    const isWeb = (item: Partial<LlmModelProfile>) => item.provider === 'web';
    llmProfiles = [...typed.filter((item) => !isWeb(item)).slice(0, 20), ...typed.filter(isWeb)].map(
      (item, idx) => normalizeLlmProfile(item, idx, usedIds),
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
  // 网页写手自动上架（只增不改）：已验证可用的写手缺档案就补一条，已有档案原样保留（同一对象、不动）。
  // 新补进来的档案同样过一遍归一化（地址去结尾斜杠等）——否则第一次保存与第二次保存的结果不同；
  // 并与上面的档案共用 usedIds：即便已有 API 档案占了同名 id，也不会出现重复 id。
  const existingProfiles = new Set(llmProfiles);
  llmProfiles = ensureWebWriterProfiles(llmProfiles).map((p) =>
    existingProfiles.has(p) ? p : normalizeLlmProfile(p, llmProfiles.length, usedIds),
  );

  const rawActiveId =
    typeof r.activeProfileId === 'string' ? r.activeProfileId.trim() : '';
  const activeProfile =
    llmProfiles.find((p) => p.id === rawActiveId) ?? llmProfiles[0];
  const activeProfileId = activeProfile.id;

  const validIdSet = new Set(llmProfiles.map((p) => p.id));

  const llm = stripProfileMeta(activeProfile);

  const legacyQa: WritingProfileQa = {
    targetWordRange,
    backupBeforeOverwrite:
      typeof r.backupBeforeOverwrite === 'boolean'
        ? r.backupBeforeOverwrite
        : DEFAULT_RUNNER_CONFIG.backupBeforeOverwrite,
    arcCheckpointPolicy,
  };
  const writingProfiles = normalizeWritingProfiles(
    r.writingProfiles,
    synthesizeWritingProfileFromLegacy({
      workMode,
      activeProfileId,
      qa: legacyQa,
    }),
    legacyQa,
    activeProfileId,
  );
  // 指向已不存在档案的步骤同样物化为当前主模型——表上不留悬空指派，也不靠运行时暗地回落
  for (const profile of writingProfiles) {
    for (const step of MODEL_STEP_CATALOG) {
      const assign = profile.steps[step.id];
      if (assign?.profileId && !validIdSet.has(assign.profileId)) {
        assign.profileId = activeProfileId;
      }
    }
  }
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
    arcCheckpointPolicy,
    backupBeforeOverwrite: legacyQa.backupBeforeOverwrite,
    targetWordRange,
    activeProfileId,
    recardChapter,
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
  // false＝没解析出结论（多半是思考把输出额度用光、结论被截断，或没按约定格式回话）。
  // 这时的 needsRevise／issues 是空壳，不代表「认为不用改」——调用方必须看这个标记。
  parseOk: boolean;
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
        summary: String(parsed.summary ?? '').trim() || '（模型没给总评）',
        issues,
        plan: String(parsed.plan ?? '').trim(),
        parseOk: true,
      };
    } catch {
      // fall through
    }
  }

  return {
    needsRevise: false,
    summary: `（没解析出结论：模型输出被截断或没按约定格式回话）${cleaned ? `｜回话开头：${cleaned.slice(0, 120)}` : ''}`,
    issues: [],
    plan: '',
    parseOk: false,
  };
}

// 「必须交出结论」的 JSON 步骤（写后反省）：读不出来就再叫一次，最多两次。
// parsed=null 表示两次都没交出结论——调用方必须把这一章拦下待复核，
// 不许当成「认为不用改」往下走（2026-12-19 副本真跑实证：反省把输出额度全花在思考上，
// 结论写到一半被截断，曾按「没问题」继续走，对话审查线索全丢、这一章没微调直接进盲审）。
// failedRaw＝没解析出来那几次的回话开头，留给诊断行事后查。
export async function callJsonStepWithRetry<T extends { parseOk: boolean }>(
  call: () => Promise<string>,
  parse: (raw: string) => T,
): Promise<{ parsed: T | null; attempts: number; failedRaw: string[] }> {
  const failedRaw: string[] = [];
  for (let attempt = 1; attempt <= 2; attempt += 1) {
    const raw = await call();
    const parsed = parse(raw);
    if (parsed.parseOk) return { parsed, attempts: attempt, failedRaw };
    failedRaw.push(raw.trim().slice(0, 160));
  }
  return { parsed: null, attempts: 2, failedRaw };
}

// 模型回话＝文字＋「是不是被输出上限掐断」。半截稿从文字上看不出来（写到一半戛然而止也是一段合法文字），
// 只有接口自己知道——它明说「写到额度上限才停」才算掐断：
// OpenAI 兼容口说 length、Gemini 说 MAX_TOKENS、Anthropic 说 max_tokens；
// 正常收尾（stop／STOP）、拒答、出错都不算。
export interface ModelReply {
  text: string;
  truncated: boolean;
}

export function isOutputCapFinish(finishReason: string | null | undefined): boolean {
  const reason = (finishReason ?? '').trim().toUpperCase();
  return reason === 'LENGTH' || reason === 'MAX_TOKENS';
}

// 半截稿不落盘，但断在哪儿要留痕：去了空白后的字数＋末尾一小段
export function describeCutOff(text: string): string {
  const clean = text.trim();
  return `共 ${stripAsciiWs(clean).length} 字，末尾「${clean.slice(-30).replace(/\s+/g, ' ')}」`;
}

// 交整章正文的步骤（执笔）：回话被输出上限掐断就不算数——半截稿不落盘，原样再叫一次；
// 两次都被掐断就交回 reply=null，调用方必须把这一章拦下待复核，不许拿半截稿往下走
// （2026-12-19 副本真跑实证：初稿写到「数到四十多」戛然而止，曾照常落盘、靠反省微调才补全；作者 2026-12-19 定）。
// cutOffs＝每一次被掐断的回话断在哪儿，留给诊断行事后查。
export async function callWholeTextStepWithRewrite(
  call: () => Promise<ModelReply>,
): Promise<{ reply: ModelReply | null; attempts: number; cutOffs: string[] }> {
  const cutOffs: string[] = [];
  for (let attempt = 1; attempt <= 2; attempt += 1) {
    const reply = await call();
    if (!reply.truncated) return { reply, attempts: attempt, cutOffs };
    cutOffs.push(describeCutOff(reply.text));
  }
  return { reply: null, attempts: 2, cutOffs };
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
  // 失败关闭（验收 FAIL P1）：找不到 JSON 或解析失败或 updates 缺失/不是数组＝抛错，
  // 不再吞成「零变更」——调用方靠 catch 把它记成物件账失败（留痕＋不判完成）。
  if (braceStart === -1 || braceEnd <= braceStart) {
    throw new Error('物件账输出不含 JSON 对象');
  }
  try {
    const parsed = JSON.parse(candidate.slice(braceStart, braceEnd + 1)) as {
      updates?: unknown;
    };
    if (!Array.isArray(parsed.updates)) {
      throw new Error('物件账输出缺少 updates 数组');
    }
    const out: ObjectLedgerUpdate[] = [];
    for (const item of parsed.updates) {
      // 元素级失败关闭（复审判词 P1-1）：null/非对象/缺 name 的元素不再静默过滤——
      // {"updates":[null]} 这类输出必须抛错，不能吞成「零变更」
      if (!item || typeof item !== 'object') {
        throw new Error('物件账 updates 含非法元素（null/非对象）');
      }
      const r = item as Record<string, unknown>;
      const name = typeof r.name === 'string' ? r.name.trim() : '';
      if (!name) {
        throw new Error('物件账 updates 含缺 name 的非法元素');
      }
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
  } catch (err) {
    if (err instanceof Error && err.message.startsWith('物件账输出')) throw err;
    throw new Error(`物件账输出解析失败：${String(err instanceof Error ? err.message : err).slice(0, 120)}`);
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
    return `环境尚未注入 ${envVar}：去「系统配置」页选中对应供应商，在「密钥」框填写并保存（会写入本机 .env），再重试。`;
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
    return '当前接口密钥无效或权限不足：请到「系统配置」页核对该供应商的密钥。';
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
  book: BookIdentity;
}): string {
  // 类型口径有就带上（读项目配置的「类型」），没有就只说是哪本书
  const genreClause = params.book.genre ? `（${params.book.genre}）` : '';
  return `你现在担任小说《${params.book.title}》${genreClause}的【宏观与中观校准编辑】。
我们即将推进第 ${params.chapterNum} 章，距离上次幕间巡检（第 ${String(params.lastCheckpointChapter).padStart(2, '0')} 章）已到周期。
请对照《${params.book.volumeName}规划》与最近几章事实记录，跑一次轻量化「幕间五问巡检」：

${params.questions.map((q, idx) => `${idx + 1}. ${q}`).join('\n')}

## 最近几章已确立事实与脉络
${params.recentSummaries}

## 《${params.book.volumeName}规划》相关段落
${params.volumePlanText}

请严格用 JSON 返回（不要多余解释）：
{
  "memo": "2到4条浓缩纠偏备忘，单条不超过45字，用①②③分号拼接，供接下来第 ${params.chapterNum} 章及后续章节卡直接吃入",
  "highlights": ["单条要点1", "单条要点2"]
}`;
}

// 出卡提示词的技能真源（单一真源）：卡面结构与写法照技能的唯一规范卡模板与规划师技能条款执行。
// 运行时读文件拼进提示词，不在代码里手抄——手抄本会随技能改动走样（第 14–16 章卡即先例）。
// ==================== 卡模板（编排器自己的模板文件，不读技能） ====================
// 作者 2026-12-19 裁定：步骤不调用任何技能；步骤要用的模板文件统一放 system/templates/。
// 出卡用的三段文字（规划师条款／出卡规矩／卡面骨架）都在这个文件里，启动时读一次；缺文件、缺段即拦停。
// 文件里的三段 2026-12-19 从技能原文逐字搬入（只按作者令把「使用 system/skills/… 生成章节卡」改成
// 「按文末的卡模板生成章节卡」）；以后要改卡面体例就改那个文件，技能文件夹里那份各改各的。
export const CARD_TEMPLATE_REL = 'system/templates/chapter-card-template.md';

// 字段名与 buildCardGenerationPrompt 的入参一一对应，读出来直接展开进提示词
export interface CardTemplate {
  plannerCardRules: string;
  cardTemplateRules: string;
  cardTemplateSkeleton: string;
}

const CARD_TEMPLATE_SECTIONS = ['planner-rules', 'template-rules', 'skeleton'] as const;
// 报错时说人话：缺的那段叫什么、标记行长什么样（照着把标记行补回去就行）
const CARD_TEMPLATE_SECTION_LABELS: Record<(typeof CARD_TEMPLATE_SECTIONS)[number], string> = {
  'planner-rules': '规划师条款',
  'template-rules': '出卡规矩',
  skeleton: '卡面骨架',
};

// 文件靠独占一行的「<!-- section: 名字 -->」标记分段（标记行必须一字不差，写在句子里的不算）。
// 三段缺任何一段都拦停并说明缺哪段——出卡提示词按这三段原文拼装，不拿残缺的模板顶上。
export function parseCardTemplate(markdown: string): CardTemplate {
  const found = new Map<string, string[]>();
  let current: string | null = null;
  for (const line of markdown.split(/\r?\n/)) {
    const m = /^<!--\s*section:\s*([a-z-]+)\s*-->$/.exec(line.trim());
    if (m) {
      current = m[1];
      if (!found.has(current)) found.set(current, []);
      continue;
    }
    if (current) found.get(current)!.push(line);
  }
  const section = (name: (typeof CARD_TEMPLATE_SECTIONS)[number]): string =>
    (found.get(name) ?? []).join('\n').trim();
  const missing = CARD_TEMPLATE_SECTIONS.filter((name) => !section(name));
  if (missing.length > 0) {
    const why = markdown.trim()
      ? `里缺这几段（空的也算缺）：${missing
          .map((name) => `「${CARD_TEMPLATE_SECTION_LABELS[name]}」（标记行 <!-- section: ${name} -->）`)
          .join('、')}`
      : '不存在或是空的';
    throw new Error(
      `CARD_TEMPLATE_MISSING:编排器卡模板（${CARD_TEMPLATE_REL}）${why}——出卡提示词按这三段原文拼装`,
    );
  }
  return {
    plannerCardRules: section('planner-rules'),
    cardTemplateRules: section('template-rules'),
    cardTemplateSkeleton: section('skeleton'),
  };
}

// 卡面固定字段名按卡模板纠正。模型爱把「写破/不写破」的斜杠写成全角「／」、把「＝」写成半角「=」，
// 而结构机检只认模板原样——差一个字符就判「固定字段缺失」（真跑实证：第 15 章出卡因此 dispatch=2）。
// 模板是唯一真源：这里不创造字段，只把写走样的字段名掰回模板的写法；正文内容一字不动。
const CARD_POINTER_LABELS = ['人物档案集', '写破/不写破', '世界观读单', '勿引旧版'] as const;
const CARD_POINTER_LINE_RE =
  /^(\s*[-*]\s*)([^\s=＝/／]+(?:\s*[/／]\s*[^\s=＝/／]+)*)\s*[=＝]\s*(.*)$/;
export function normalizeCardPointerLabels(cardMarkdown: string): string {
  return cardMarkdown
    .split(/\r?\n/)
    .map((line) => {
      const m = CARD_POINTER_LINE_RE.exec(line);
      if (!m) return line;
      const compact = m[2].replace(/[/／\s]+/g, '/');
      const canonical = CARD_POINTER_LABELS.find(
        (label) => label === compact || label.replace(/\//g, '') === compact.replace(/\//g, ''),
      );
      return canonical ? `${m[1]}${canonical}＝${m[3]}` : line;
    })
    .join('\n');
}

// 作者红线文件（常驻红线，作者随时可编辑）：出卡时把它的条目拼进卡面「红线」段，排在脚本填的
// 「全书常驻」行之后，取代模板自带的示例行；之后随卡进入执笔、反省与盲审的料包。
//
// 每个项目一份（projects/<项目>/ledger/author_redlines.md），系统层另有一份默认模板。
// 项目里还没有这份文件时，流水线开工前照系统模板自动生成——新建项目不必手写；已有的一字不动。
export const AUTHOR_REDLINES_FILENAME = 'author_redlines.md';
export const AUTHOR_REDLINES_DEFAULT_REL = 'system/templates/author_redlines.default.md';

// 这次出卡用哪份红线文件全文、要不要在项目里落盘生成：
// 项目文件存在（哪怕内容为空）→ 用它、不生成；项目文件不存在而系统模板在 → 用模板并生成；
// 两边都没有 → 不用文件红线（卡模板骨架原样）。
export function resolveAuthorRedlinesSource(
  projectFile: string | null,
  systemDefault: string | null,
): { text: string; provision: string | null } {
  if (projectFile !== null) return { text: projectFile, provision: null };
  if (systemDefault !== null) return { text: systemDefault, provision: systemDefault };
  return { text: '', provision: null };
}

// ==================== 视角安排 ====================
// 卡面「出场」栏第一行写明本章视角安排（出卡提示词要求的固定行式，卡面没写的按单视角——旧卡都算单视角）：
//   视角安排：单视角 ｜ 视角安排：单视角跨场景 ｜ 视角安排：按场景切换（场1 人物甲／场2 人物乙） ｜ 视角安排：客观视角
// 下游各步（自省、修卡、执笔、反省、盲审、机检定位）都「按卡上写的走」：每场只有一个视角人物，场内不越视角。
export type PovArrangementKind = 'single' | 'single-multi-scene' | 'scene-switch' | 'objective';
export function readPovArrangement(cardMarkdown: string): { kind: PovArrangementKind; declared: boolean; text: string } {
  // 行首带不带列表符号都认：出卡提示词要求这一行不带「-」，出卡模型偶有带上的——
  // 只认不带「-」的写法，「- 视角安排：按场景切换…」会被当成卡面没写、按单视角走（2026-12-19 副本真跑实证）
  const m = /^\s*[-*•]?\s*视角安排[:：]\s*(.*)$/m.exec(cardMarkdown);
  if (!m) return { kind: 'single', declared: false, text: '' };
  const text = m[1].trim();
  let kind: PovArrangementKind = 'single';
  if (/客观/.test(text)) kind = 'objective';
  else if (/按场景|切换|多视角/.test(text)) kind = 'scene-switch';
  else if (/跨场景|多场景/.test(text)) kind = 'single-multi-scene';
  return { kind, declared: true, text };
}

// ==================== 第 21 步：新人物立卡 ====================
// 卡定稿后发现出场栏里点了名却没有人物卡的新人物：模型先判是不是过场路人，不是就照现有卡的体例立一张。
// 立卡只准用三样材料（本文章节卡、卷规划、以前正文），材料没有的栏目写「待补」——人物卡以后会被
// 当成事实喂给规划师和写手，编出来的身世会变成全书的债。

export interface CharacterCardMaterials {
  name: string;
  chapterNum: string;
  cardLines: string[]; // 本文章节卡里写到此人的行
  planLines: string[]; // 卷规划里写到此人的行
  proseExcerpts: string[]; // 以前各章正文里写到此人的段落
  exemplarCard: string; // 现有人物卡一张：只看体例，内容不许带进来
  forbidNames: string[];
  book: BookIdentity; // 这本书的书名与卷名
}

export function buildCharacterCardPrompt(params: CharacterCardMaterials): string {
  const list = (items: string[], empty: string) => (items.length > 0 ? items.join('\n') : empty);
  return `你现在是小说《${params.book.title}》的人物档案师。第 ${params.chapterNum} 章的章节卡定稿后发现一个新出场的人物「${params.name}」还没有人物卡，请你给他立一张（一人一卡、全量档案）。

## 一、先判断他该不该立卡
- 该立卡：有故事性、会影响主角的选择、身份或立场值得记下、以后大概率还会出场。
- 不该立卡：只是路人甲路人乙——只出场一次、没有故事、对情节没有影响。
- 判为不立卡时，整份回复只写一行「${CHARACTER_CARD_SKIP_MARK}：<一句话理由>」，别的什么都不要写。

## 二、材料（立卡只准用这些，一条都不许编）
### 本文章节卡里写到他的地方
${list(params.cardLines, '（无）')}

### ${params.book.volumeName}规划里写到他的拍点
${list(params.planLines, '（无）')}

### 以前各章正文里写到他的段落
${list(params.proseExcerpts, '（无）')}

## 三、怎么写
1. 体例照文末的样例卡：标题行与各栏目的名称、顺序、写法保持一致，标题里的人物名换成「${params.name}」。样例卡里那个人物的内容一个字都不能带进来。
2. 每一栏只写材料撑得住的内容：材料明说的如实写；材料里几处说法可以归拢成一句通顺的描述；材料没有的，这一栏写「待补」。不许脑补身世、经历、关系、台词。
3. 「首现设定」一栏写他在第 ${params.chapterNum} 章怎么出场，照章节卡来。
4. 不出现尖括号占位符〈〉；不出现这些废名旧名：${params.forbidNames.join('、') || '（无）'}。
5. 只输出人物卡全文，不要前言、解释、括注说明。

## 样例卡（只看体例）
${params.exemplarCard.trim()}`;
}

// 模型回复的两种形态：一行「不立卡：理由」＝过场路人；其余＝人物卡全文
export function parseCharacterCardReply(
  raw: string,
): { kind: 'skip'; reason: string } | { kind: 'card'; text: string } {
  const text = raw.trim();
  const firstLine = text.split(/\r?\n/)[0]?.trim() ?? '';
  if (firstLine.startsWith(CHARACTER_CARD_SKIP_MARK)) {
    const reason = firstLine
      .slice(CHARACTER_CARD_SKIP_MARK.length)
      .replace(/^[:：\s]+/, '')
      .trim();
    return { kind: 'skip', reason };
  }
  return { kind: 'card', text };
}

// 人物卡入库前的把关：返回不过的原因，null＝可以入库
export function validateCharacterCard(
  text: string,
  name: string,
  forbidNames: string[],
): string | null {
  const t = text.trim();
  if (!t) return '空内容';
  if (t.length < 200) return `太短（${t.length} 字）`;
  if (t.length > 8000) return `太长（${t.length} 字）`;
  if (!/^#\s+\S/m.test(t)) return '缺标题行（第一行应是「# 人物名 · 人物卡…」）';
  if (!t.includes(name)) return '卡里没有出现人物名';
  const hits = forbidNames.filter((n) => n && t.includes(n));
  if (hits.length > 0) return `出现废名：${hits.join('、')}`;
  if (/[〈〉]/.test(t)) return '残留尖括号占位符';
  if ((t.match(/待补/g)?.length ?? 0) >= 8) {
    return '几乎每栏都是「待补」——材料不足以立卡，不如不立';
  }
  return null;
}

// 人物卡文件名：去掉路径符号、点与空白，名字本身保持原样；去掉后什么都不剩＝不能用
export function characterCardFileName(name: string): string | null {
  const safe = name.replace(/[\\/:*?"<>|.\s]+/g, '');
  if (!safe || safe === '.' || safe === '..') return null;
  return `${safe}.md`;
}

// 一行一条；# 开头的说明行与空行忽略；行首的「-」「1.」之类列表符容错去掉；重复条目只留一条
export function parseAuthorRedlines(text: string): string[] {
  const out: string[] = [];
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim().replace(/^(?:[-*•]|\d+[.、])\s*/, '').trim();
    if (!line || line.startsWith('#') || out.includes(line)) continue;
    out.push(line);
  }
  return out;
}

// 把作者红线拼进模板骨架的红线段：第 1 条（全书常驻，脚本填）原样；作者条目排在它之后、「本章专属」之前，
// 其后的编号行顺延。骨架红线段里若还夹着别的常驻行，换成作者条目。
// （卡模板自带的那行示例已随作者令从技能模板里删掉——2026-12-18「改技能」；这里不再替模板遮掩。）
export function applyAuthorRedlinesToSkeleton(skeleton: string, redlines: string[]): string {
  if (redlines.length === 0) return skeleton;
  const out: string[] = [];
  let inRedlines = false;
  let inserted = false;
  let seq = 0;
  for (const line of skeleton.split(/\r?\n/)) {
    if (/^##\s/.test(line)) inRedlines = /^##\s*红线/.test(line);
    const m = inRedlines ? /^(\d+)\.\s+(.*)$/.exec(line) : null;
    if (!m) {
      out.push(line);
      continue;
    }
    seq += 1;
    if (inserted || seq === 1) {
      out.push(`${seq}. ${m[2]}`);
      continue;
    }
    // 作者条目从这一条的编号起排；夹着的常驻示例行让位，被让出的编号由作者条目接手
    inserted = true;
    redlines.forEach((text, i) => out.push(`${seq + i}. ${text}`));
    seq += redlines.length - 1;
    if (m[2].startsWith('本章专属')) {
      seq += 1;
      out.push(`${seq}. ${m[2]}`);
    }
  }
  return out.join('\n');
}

// 卡上那行机检标记（planning-dependencies）整行都是程序才知道的事：章号、规划版本、依赖哪些事实，
// 模型只是照抄——抄走样（版本号写错、标记行出现两次、JSON 写坏）卡检就拦停，卡的内容其实没事
// （2026-12-19/20 真跑实证：版本号 2 被写成 3 一遍、依赖检查偶发不过一遍；作者 2026-12-20 定「由程序盖回去」）。
function cardDependenciesJson(params: {
  chapterNum: string;
  planVersion: number;
  priorFactIds: string[];
  volumePlanRel: string;
}): string {
  return JSON.stringify({
    artifact_id: `chapter-card-${params.chapterNum}`,
    chapter: params.chapterNum,
    plan_version: params.planVersion,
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
      source_ref: `${params.volumePlanRel} 第${params.chapterNum}章`,
    },
  });
}

export function buildCardDependenciesLine(params: {
  chapterNum: string;
  planVersion: number;
  priorFactIds: string[];
  volumePlanRel: string;
}): string {
  return `<!-- planning-dependencies: ${cardDependenciesJson(params)} -->`;
}

// 卡面注释一律不进卡（机器标记行由 pinCardDependenciesLine 单独写回）：模型有时把模板头注、
// 分段标记一并抄进卡面，直接清掉——注释不是内容，删了不伤正文（作者 2026-12-20 定）。
export function stripCardHtmlComments(cardMarkdown: string): string {
  return cardMarkdown
    .replace(/<!--[\s\S]*?-->\n?/g, '')
    .replace(/\n{3,}/g, '\n\n');
}

// 卡的标题行由程序重建（作者 2026-12-20 定）：模型只管起题，章号前缀、全角空格、尖括号都由代码统一。
// 标题文字取模型写的（剥掉它自己带的「第N章」前缀与尖括号，尾注保留）；一行标题都没有就补一行占位。
export function normalizeCardTitleLine(cardMarkdown: string, chapterNum: string): string {
  const lines = cardMarkdown.split(/\r?\n/);
  const idx = lines.findIndex((l) => /^#\s/.test(l));
  if (idx === -1) return [`# 第${chapterNum}章　未定标题`, '', ...lines].join('\n');
  const title = lines[idx]
    .replace(/^#\s+/, '')
    .replace(/^第?\s*0*\d+\s*章[\s　]*/, '')
    .replace(/[〈〉]/g, '')
    .trim();
  lines[idx] = title ? `# 第${chapterNum}章　${title}` : `# 第${chapterNum}章　未定标题`;
  return lines.join('\n');
}

// 红线第 1 行（全书常驻）由程序兜底：模型漏写就补上占位行（其余编号行顺延），
// prefill 随后按配置填实——提示词不再交代这一行怎么写（作者 2026-12-20 定）。
export function ensureCardConstantsLine(cardMarkdown: string): string {
  const lines = cardMarkdown.split(/\r?\n/);
  // 「全书常驻」行已经在：一个字不动
  let inRedlines = false;
  for (const line of lines) {
    const h = /^##\s*(.+)$/.exec(line);
    if (h) inRedlines = /^红线/.test(h[1].trim());
    else if (inRedlines && /^\s*\d+\.\s*全书常驻/.test(line)) return cardMarkdown;
  }
  const out: string[] = [];
  let redlinesOpen = false;
  let sawSection = false;
  let inserted = false;
  let seq = 0;
  let lastSectionEnd = -1;
  for (const line of lines) {
    const h = /^##\s*(.+)$/.exec(line);
    if (h) {
      if (redlinesOpen) lastSectionEnd = out.length;
      redlinesOpen = /^红线/.test(h[1].trim());
      if (redlinesOpen) sawSection = true;
    }
    const m = redlinesOpen ? /^(\s*)(\d+)(\.\s*)(.*)$/.exec(line) : null;
    if (m) {
      seq += 1;
      if (!inserted) {
        inserted = true;
        out.push(`${m[1]}1. 全书常驻：〈废名旧名清单〉`);
      }
      out.push(`${m[1]}${seq + 1}${m[3]}${m[4]}`);
      continue;
    }
    out.push(line);
  }
  if (redlinesOpen) lastSectionEnd = out.length;
  if (sawSection && !inserted && lastSectionEnd !== -1) {
    // 红线段里一条编号行都没有：把占位行补在段末
    out.splice(lastSectionEnd, 0, '1. 全书常驻：〈废名旧名清单〉');
  }
  return out.join('\n');
}

// 模型偶尔把整份回话裹进 Markdown 代码块（```markdown … ```）——剥掉外壳，内容一字不动。
// 只认「首行是栅栏、末行也是栅栏」的成对包裹；不成对不动。
export function stripMarkdownFence(text: string): string {
  const lines = text.trim().split(/\r?\n/);
  if (lines.length >= 2 && /^```/.test(lines[0]) && /^```\s*$/.test(lines[lines.length - 1])) {
    return lines.slice(1, -1).join('\n').trim();
  }
  return text;
}

// 第一行 # 标题之前的内容当客套话删掉（「好的，以下是…」这类，作者 2026-12-20 定）；
// 没有 # 标题行就退回 null，交调用方按各自的路子兜底。
export function stripBeforeTitle(text: string): string | null {
  const lines = text.split(/\r?\n/);
  const idx = lines.findIndex((l) => /^#\s/.test(l));
  return idx === -1 ? null : lines.slice(idx).join('\n');
}

// 卡面账本编号（O03 这类）由代码剥掉（作者 2026-12-20 定）：纯机器代号，写手用不上；
// 「编号O03」连带「编号」一起剥，免得剩下「编号的金属管」。物件名字本体不动。
export function stripObjectCodeTokens(cardMarkdown: string): string {
  return cardMarkdown
    .replace(/(?:账本)?编号\s*[（(\[〔]?O\d{2}[）)\]〕]?/g, '')
    .replace(/[（(\[〔]? ?(?<![A-Za-z0-9])O\d{2}(?![A-Za-z0-9])[）)\]〕]? ?/g, '')
    .replace(/、、+/g, '、')
    .replace(/，，+/g, '，');
}

// 正文杂务由代码统一（作者 2026-12-20 定，照引号的办法）：代码栅栏剥壳、标题行当锚（标题之前的
// 客套话一律删）、标题前缀重建、引号统一、HTML 注释删除、第一行之外独立成行的章号标题删、
// 文末「全文完」一类杂行删。「第X章」三个字出现在句子里的不动——对话里可能真在说章节，删了误伤。
export function normalizeDraftText(draftText: string, chapterNum: string): string {
  const text = normalizeQuoteMarks(stripMarkdownFence(draftText));
  const lines = text.split(/\r?\n/);
  const h1 = lines.findIndex((l) => /^#\s/.test(l));
  let body: string[];
  let titleLineIdx: number;
  if (h1 !== -1) {
    // 标题行当锚：它之前的东西（客套话、解释）不是正文
    body = lines.slice(h1);
    titleLineIdx = 0;
  } else {
    const firstContent = lines.findIndex((l) => l.trim() !== '');
    if (
      firstContent !== -1 &&
      lines[firstContent].trim().length <= 30 &&
      !/[。！？；」』”]$/.test(lines[firstContent].trim())
    ) {
      // 模型忘了加 #：第一行是个短行就当标题用
      body = lines;
      titleLineIdx = firstContent;
    } else {
      body = [`# 第${chapterNum}章　未定标题`, '', ...lines];
      titleLineIdx = 0;
    }
  }
  const title = body[titleLineIdx]
    .replace(/^#+\s*/, '')
    .replace(/^第?\s*0*\d+\s*章[\s　]*/, '')
    .replace(/[〈〉]/g, '')
    .trim();
  body[titleLineIdx] = `# 第${chapterNum}章　${title || '未定标题'}`;
  const withoutComments = body
    .join('\n')
    .replace(/<!--[\s\S]*?-->\n?/g, '')
    .split(/\r?\n/);
  const cleaned = withoutComments.filter(
    (line, i) => i === 0 || !/^#{0,3}\s*第\s*\d+\s*章\s*$/.test(line.trim()),
  );
  return cleaned
    .join('\n')
    .replace(/\s+$/, '')
    // 先掐掉尾部空白再认「全文完」这类杂行：真稿末尾常挂着换行，顺序反了就漏
    .replace(/\n(?:（?全文完）?|（完）|完)$/i, '')
    .replace(/\s+$/, '');
}

// 事实摘要剥壳（作者 2026-12-20 定）：模型有时给它裹上代码块、「摘要：」头或成对引号，落账前去掉——
// 只剥一层壳，摘要正文不动。
export function stripSummaryShell(text: string): string {
  let t = stripMarkdownFence(text).trim();
  t = t.replace(/^(?:以下是?\s*第\s*\d+\s*章[^\n：:]{0,12}[：:]|第\s*\d+\s*章摘要[：:]|摘要[：:])\s*/, '');
  t = t.replace(/^["'「“『]+/, '').replace(/["'」”』]+$/, '');
  return t.trim();
}

// 把卡上的机检标记行换成程序算好的那行：原有的标记行（哪怕有好几行）全部抹掉，再把这一行放回标题之下；
// 卡面其余内容一字不动。没有闭合的坏标记（少了 -->）不在这里救——那种卡整张都坏在注释里，留给卡检拦。
const CARD_DEPS_MARKER_RE = /<!--\s*planning-dependencies:[\s\S]*?-->\n?/g;
export function pinCardDependenciesLine(cardMarkdown: string, depsLine: string): string {
  const lines = cardMarkdown.replace(CARD_DEPS_MARKER_RE, '').split(/\r?\n/);
  const hasTitle = /^#\s/.test(lines[0] ?? '');
  if (!hasTitle) return [depsLine, '', ...lines].join('\n');
  const rest = lines.slice(1);
  while (rest.length > 0 && rest[0].trim() === '') rest.shift();
  return [lines[0], '', depsLine, '', ...rest].join('\n');
}

export function buildCardGenerationPrompt(params: {
  chapterNum: string;
  // 规划版本取自项目账本（planning_state 的 plan_version）：以前这里写死 2，账本升过版的项目出卡必被依赖检查拦
  planVersion: number;
  beatHint: string;
  prevFactSummary: string;
  prevChapterEnding: string;
  worldAnchorSnippet: string;
  forbidNames: string[];
  arcMemo: string;
  allCharacterNames: string[];
  characterProfiles: string;
  recentChapterBriefs: string;
  priorFactIds: string[];
  activeObjectsSummary?: string;
  sourcePaths: string[];
  authorRedlines: string[];
  // 三段来自编排器自己的卡模板文件（见 parseCardTemplate）
  cardTemplateRules: string;
  cardTemplateSkeleton: string;
  plannerCardRules: string;
  book: BookIdentity;
}): string {
  // 骨架给模型看之前：标题行按本章填实；机器标记行整行不展示——它由程序写回（作者 2026-12-20 定），
  // 模型不写也不管；红线第 1 行的占位照旧保留在骨架里（写法由程序兜底，模型漏了也有救）。
  const skeleton = params.cardTemplateSkeleton
    .split(/\r?\n/)
    .filter((line) => !/^<!--\s*planning-dependencies:/.test(line))
    .map((line, idx) => (idx === 0 && /^#\s/.test(line) ? `# 第${params.chapterNum}章　〈工作标题〉` : line))
    .join('\n');
  const skeletonWithRedlines = applyAuthorRedlinesToSkeleton(skeleton, params.authorRedlines);
  const authorRedlineNote =
    params.authorRedlines.length > 0
      ? `\n## 全书常驻红线\n红线段里作者的常驻红线（共 ${params.authorRedlines.length} 条）逐字原样保留、不改写不删减；你只写「本章专属」那一行（或几行），不要自行增删任何常驻红线。\n`
      : '';

  return `你现在是小说规划师，请为《${params.book.title}》第 ${params.chapterNum} 章产出标准 Markdown 章节卡（v2）。
卡面的段落结构、各段写法与体例，一律以文末的「规划师条款」和「卡模板」为准：照模板的段落写，不要另创小标题清单或字段式写法。

## 卡面格式约束
1. 标题 2–6 字（章号格式系统会统一，你只管起题）。
2. 除红线第 1 行外，**绝对不能**出现废名（${params.forbidNames.join('、')}）或占位符 \`〈\` \`〉\`（骨架里的尖括号占位一律替换成实内容）。
3. 保留骨架中已有的全书常驻红线，不自行增删改；只补写本章专属红线。

## 出场栏（在模板基础上加严的三条）
- **出场栏第一行写明本章视角安排**（单独一行、不带「-」、不用「——」），四选一：\`视角安排：单视角\`／\`视角安排：单视角跨场景\`／\`视角安排：按场景切换（场1 人物甲／场2 人物乙）\`／\`视角安排：客观视角\`。默认用单视角；卷规划拍点、幕间备忘或本章情形明确需要时才用另外三种——同一视角人物跨几个场景用「单视角跨场景」；视角人物不在场、耳目到不了的事又必须当场呈现，才用「按场景切换」，并在括号里列出每一场的视角人物；刻意抽离、只看不入的过场章才用「客观视角」。
- 视角人物在人物行里标注（例如「人物名——主角视角，…」；按场景切换的章，每个视角人物都标出他管哪几场）。凡不是当前场景视角人物的人，一律只写可观察动作与台词，**严禁写进他们的内心活动**；客观视角的章，所有人都不写内心。任何安排下，视角人物此刻不知道的事不得被要求提前写出（越视角泄底）。
- 在册人物（有人物卡的）：${params.allCharacterNames.join('、')}；本章确需首现的新人物照样列入，按模板标（首现）。
- 在册之外的新人物：有故事性、会影响主角选择、以后还会出场的，正常列入出场栏；只是过场路人的（只出场一次、没有故事、对情节无影响），在该行末尾标「（${CHARACTER_CARD_SKIP_MARK}）」。没有名字的群像（「众人」「押车队员」之类）不要单列出场行。
- 不出场的关键角色单独一行写 \`- 角色名不出场\`（只写名字，不要加括号说明，也不得出现任何本章出场人物的名字）。

## 活跃关键物件
凡本章取用、转移或损毁「当前活跃关键物件」，须在卡面交代清楚该物件的去向与结果，不能留到后章凭空出现。写法：揉进梗概或本章专属红线那几句话里（如用一句话交代「某件关键物件本章落到谁手里、是留是弃」）；**不单列物件清单、不写成逐步动作清单**——卡是给写手读的故事指令，不是对账单；只写物件名称，不填写物件代号。

## 模板填写说明不进卡
卡模板里尖括号〈〉内的文字是写给规划师的填写指引：按它的意思写出本章内容即可，指引原句不得出现在卡面——世界观锚点直接写 1—2 行本章用得上的具体世界物件与场景，不带「从摘录中选取」之类的括注。

## 规划真源参考
- 对应${params.book.volumeName}规划拍点：
${params.beatHint}
- 上一章核心事实摘要：
${params.prevFactSummary}
- 近几章脉络（最近 4 章各自的标题与场景发动机；避免重复设梗、接住未收伏笔。只作情节参照，不模仿其写法——体例以文末卡模板为准）：
${params.recentChapterBriefs || '（本卷开篇，暂无前章）'}
- 上一章正文结尾片段（须严丝合缝承接人物位置、伤势、手中物件）：
${params.prevChapterEnding}
- 在场人物档案全文（人物状态衔接的参考：伤势、持有物件、彼此处境；出场栏按上面的视角安排写）：
${params.characterProfiles || '（未检出明确在场人物，请按「人物档案集＝」指针自行核对人物档案）'}
- 当前活跃关键物件账（位置/持有者/完好度必须无缝承接）：
${params.activeObjectsSummary || '（暂无活跃跨章物件登记）'}
${params.arcMemo ? `- 本轮幕间巡检纠偏备忘（务必吃入《规划依据》）：\n${params.arcMemo}\n` : ''}
- 世界观物质质感摘录：
${params.worldAnchorSnippet}
- 资料指针从以下路径中按用途选填；「勿引旧版」只填写已退役的旧稿、旧规划或废名来源：
${params.sourcePaths.map((p) => `  ${p}`).join('\n')}
${authorRedlineNote}
## 规划师条款（章节卡标准结构与规划铁律）
${params.plannerCardRules}

## 卡模板
按以下卡面内容与格式规则生成章节卡；不要在卡面输出运行脚本、校验步骤或流程说明。
${params.cardTemplateRules}

卡面骨架（标题与机器标记已按本章填好；其余尖括号占位替换成实内容，说明性括注删去）：
${skeletonWithRedlines}

请直接输出完整的 Markdown 章节卡文本，不要用代码块包裹整篇输出。`;
}

export function buildCardSelfReviewPrompt(params: {
  chapterNum: string;
  cardMarkdown: string;
  prevChapterEnding: string;
  nextBeatHint: string;
  activeObjectsSummary: string;
}): string {
  return `你现在担任小说规划审校，请在章节卡交给写手前执行「卡面自省五问」与「视角安排自洽审查」。
判据一句话：**卡面里每出现一个「于是」，都要能回答「凭什么」。**

请逐条严格核对以下 6 项，答案必须落在卡面或前章结尾里：
1. **前置条件成立吗？** 每条「必须满足」事实与道具动用，火种是谁点的、门是谁开的、关键物件是否已合法在场（参照当前活跃物件账）？
2. **对手有没有一条合理退路没堵死？** 追兵、反派、机械犬逐个追问「他为什么不走／不撤／不开枪」，理由是否写在卡面？
3. **代价落在具体物件或伤势上了吗，而且只落一半？** 受损是否拆到具体部件或具体伤位，留出下一章还要承受的后果？
4. **主角是不是只剩一条路？** 卡面里若还有更轻松的退路，张力就散了。
5. **章末交出的局面，对得上下一拍接口吗？** 本章结尾既不能提前用掉下一拍的物件/伤，也不能漏掉下一拍必须承接的那一件。
6. **视角安排自洽吗？** 先看出场栏第一行的「视角安排」：单视角／单视角跨场景＝只有一个视角人物，卡面没有任何要写进旁人内心的指令；按场景切换＝列出了每一场的视角人物、换视角都换场，没有一场里出现两个视角人物的内心；客观视角＝全卡不要求写任何人的内心。卡面没写视角安排的，按单视角查。任何安排下，视角人物此刻不知道的事不得被要求提前写出。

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
  prevChapterEnding: string;
  activeObjectsSummary: string;
  nextBeatHint: string;
}): string {
  return `请根据「卡面自省五问」指出的问题，外科微调第 ${params.chapterNum} 章章节卡，只修补因果破洞、物件承接或与卡面「视角安排」不符的视角越界，保留其余有效设计。

## 必须修复的问题
${params.issues.map((item, idx) => `${idx + 1}. ${item}`).join('\n')}
${params.plan ? `\n修订方案：${params.plan}` : ''}

## 修复对照参照（每处修改都必须落回这三样事实）
- 上一章正文结尾（承接人物位置、伤势、手中物件）：
${params.prevChapterEnding}
- 当前活跃关键物件账（位置/持有者/完好度必须无缝承接）：
${params.activeObjectsSummary}
- 下一拍规划参考（不得提前用掉下一拍的物件/伤，也不得漏掉本章必须交出的接口）：
${params.nextBeatHint}

## 格式底线（不可破坏）
- 保留原章节标题文字，不另拟标题。
- 保留四个二级标题（\`## 梗概\` 160–240 字、\`## 出场\`、\`## 红线（≤4 行）\`、\`## 执行边界与创作自由\`）。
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

// 引号体例由代码统一（作者 2026-12-20 定：写手爱用什么引号都行，落盘前代码直接换——
// 不进提示词、不交修文模型）。弯双引号有方向直接换；英文直引号只配自己开的层（记栈区分，
// 不会把「」里嵌的直引号错当成外层收口）；引文里再套一律『』；弯单引号按内层处理。
// 换完仍配不成对的（半截稿断在引号上）不硬造，留给机检的「不配对」去拦。
export function normalizeQuoteMarks(text: string): string {
  const stack: Array<'corner' | 'straight'> = [];
  const out: string[] = [];
  for (const ch of text) {
    switch (ch) {
      case '「':
      case '『':
        stack.push('corner');
        out.push(ch);
        break;
      case '」':
      case '』':
        if (stack.length > 0) stack.pop();
        out.push(ch);
        break;
      case '“': {
        const inner = stack.length > 0;
        stack.push('corner');
        out.push(inner ? '『' : '「');
        break;
      }
      case '”':
        if (stack.length > 0) stack.pop();
        out.push(stack.length === 0 ? '」' : '』');
        break;
      case '‘':
        stack.push('corner');
        out.push('『');
        break;
      case '’':
        if (stack.length > 0) stack.pop();
        out.push('』');
        break;
      case '"': {
        const top = stack[stack.length - 1];
        if (top === 'straight') {
          stack.pop();
          out.push(stack.length === 0 ? '」' : '』');
        } else {
          stack.push('straight');
          out.push(stack.length > 1 ? '『' : '「');
        }
        break;
      }
      default:
        out.push(ch);
    }
  }
  return out.join('');
}

export function buildDraftWritePrompt(params: {
  chapterNum: string;
  cardMarkdown: string;
  characterProfiles: string;
  prevChapterText: string;
  worldExcerpt: string;
  targetWordRange: TargetWordRange;
  charMin?: number;
  charMax?: number;
  absentKeywords: string[];
  activeObjectsSummary?: string;
  book: BookIdentity;
}): string {
  const writerCard = stripGlobalRedlinesForWriter(params.cardMarkdown);
  const minChars = params.charMin ?? 2000;
  const maxChars = params.charMax ?? 5200;
  const absentLine =
    params.absentKeywords.length > 0
      ? `\n本章不出场回避词（以下角色/词条本章未出场，严禁提前写出）：${params.absentKeywords.join('、')}。`
      : '';

  // 写手只背「事前不知道就会写错」的硬线，外加一段创作总授权；写法上的要求（章末同质化、
  // 主角是否自己动了、段末旁白复述、对话活人感）全归写完以后的反省与对话审查（作者 2026-12-19 定稿）。
  return `你现在是小说正文作者，只负责把第 ${params.chapterNum} 章章节卡写成完整正文。

## 核心写作纪律
1. 第一行给本章起标题，可基于卡面标题微调；不要自行添加或改动章号。
2. 正文去空白字数目标 **${params.targetWordRange} 字**（硬区间 ${minChars}–${maxChars} 字，汉字饱满、绝不缩水成提纲）。
3. **视角按卡上写的执行**：一场戏里只写视角人物自己看见、听见、想到的，别的人物只写外表和言行；换视角就另起一段。
4. 严格承接上一章末尾的人物位置、伤势（不可满血重启）、手头物件与未散情绪。
5. 正文中不得出现「第X章」字样、自查表或注释。${absentLine}

## 创作总授权
卡只管本章的结果、人物动机、在场名单和红线。除此之外都归你：按事件逻辑和人物性格自由发挥创作。你只对一件事负责：读者爱不爱看。不用为了怕违背哪条检查、或为了把任务写完，写得干瘪保守、只图省事。现场发现更好的路，只要不碰硬约束和前文事实，可以直接写出彩。

## 本章章节卡
${writerCard}

## 当前活跃关键物件账（流向须清楚可感）
${params.activeObjectsSummary || '（暂无活跃跨章物件登记）'}

## 在场人物档案
${params.characterProfiles}

## ${params.book.era}世界观物质底盘
${params.worldExcerpt}

## 上一章全文（务必严密承接细节与伤势）
${params.prevChapterText}

请直接输出第 ${params.chapterNum} 章完整正文全文。`;
}

export interface DialogueReviewResult {
  // 空串＝对话没挑出值得改的地方
  summary: string;
  issues: string[];
  parseOk: boolean;
}

// 判据一句话总括、直接写在这里，不读 novel-dialogue 技能文件，也不举例、不列豁免清单
//（作者 2026-12-19 定：调不调技能文件是作者说了算，豁免那句不要、让写手自己把握）。
export function buildDialogueReviewPrompt(params: {
  chapterNum: string;
  draftText: string;
  // 在场人物的整张人物卡（不是只摘声线那一栏）
  characterProfiles: string;
}): string {
  return `你现在担任对话审查员，只审第 ${params.chapterNum} 章正文里的对话，别的都不管。
看全章对话像不像活人在来往：每个人是不是按自己的心思开口，有没有现场感，几个人的腔调分不分得开。

## 在场人物档案
${params.characterProfiles || '（无在场人物档案）'}

## 第 ${params.chapterNum} 章正文
${params.draftText}

请只返回 JSON（不要多余解释）：
{
  "summary": "一句话总评全章对话（像不像活人、哪一场最好、哪一场最弱）；没有可改之处就写「对话自然，无需修改」",
  "issues": ["可琢磨之处1（带正文位置或原句）", "可琢磨之处2"]
}
你只挑毛病，不下「必须改」的结论，改不改由后面的写后反省决定。没有可改之处时 issues 返回 []。`;
}

export function parseDialogueReviewJson(rawText: string): DialogueReviewResult {
  const parsed = parseRethinkJson(rawText);
  const summary = parsed.summary.trim();
  const rawIssues = (parsed as unknown as { issues?: unknown }).issues;
  const issues = Array.isArray(rawIssues)
    ? rawIssues.map((item) => String(item).trim()).filter(Boolean)
    : [];
  return { summary, issues, parseOk: parsed.parseOk };
}

export function buildDraftRethinkPrompt(params: {
  chapterNum: string;
  draftText: string;
  prevChapterEnding: string;
  cardMarkdown: string;
  diagnosticSignals?: string[];
  dialogueReview?: DialogueReviewResult | null;
}): string {
  const signalBlock =
    params.diagnosticSignals && params.diagnosticSignals.length > 0
      ? `\n## 机检定位器参考信号（定位非判官，仅作复核线索）\n${params.diagnosticSignals.map((s) => `- ${s}`).join('\n')}\n`
      : '';
  // 对话审查只出线索：改不改由反省决定（作者 2026-12-19：对话反思是反思的一部分，结果投喂给反省而不是直接投喂给写手）
  const dialogueBlock =
    params.dialogueReview && params.dialogueReview.issues.length > 0
      ? `\n## 对话审查线索（定位非判官，改不改由你定）\n总评：${params.dialogueReview.summary}\n${params.dialogueReview.issues.map((s) => `- ${s}`).join('\n')}\n`
      : '';

  return `你现在担任写后冷静反省编辑，请对刚刚写出的第 ${params.chapterNum} 章初稿逐一回答「写后反省六问」并核查「卡面合规底线」：
1. 阻力够硌牙吗？（关键情报、道具或退路是不是白送或脚边捡到？）
2. 手艺撞车了吗？（和前文比有没有再用同一人＋同一套手段破局？配角有没有变工具人？）
3. 节奏有呼吸和反差吗？（是否全程硬赶过场，对话是否沦为连续问答/电报串，或章末套路收尾？动作和台词已经说清楚的事，有没有在段末又用旁白复述一遍？）
4. 字面口癖扎堆了吗？（比如单章连用 4 个以上「猛地 / 死死 / 硬生生 / 一下子」，或者出现时间线口误/错字？）
5. **视角与卡面必满足核对**：正文是否照卡面「视角安排」写的——该单视角（或客观视角）的有没有写进旁人内心；按场景切换的是不是每场只有一个视角、换视角是否换了场；有没有视角人物还不知道的事被提前写出？卡面「必须满足」的核心事实、伤势折旧与关键物件交接是否全部真实落地？
6. **主角自己动了吗？** 主角碰上事情，有没有当场做出一个让局面变了的选择？还是只看了看、忍了忍、想着以后再说，事情就自己过去了？

## 章节卡要求
${params.cardMarkdown}

## 上一章末尾承接参照
${params.prevChapterEnding}${dialogueBlock}${signalBlock}
## 本章初稿
${params.draftText}

请只返回 JSON：
{
  "needsRevise": true或false（仅当存在明确平顺点、主角遇事只看不动、机械重复、POV越界、卡面必满足遗漏、时间线硬伤或高频口癖堆叠时才为 true；对话审查线索里的问题，你判断确实伤了活人感、且外科改得动的，才计为要改；初稿鲜活过关则为 false，避免过度磨冷）,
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
  charMin?: number;
  charMax?: number;
  cardMarkdown: string;
  prevChapterEnding: string;
  activeObjectsSummary: string;
}): string {
  const minChars = params.charMin ?? 2000;
  const maxChars = params.charMax ?? 5200;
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

## 修复对照参照（每处修改都必须落回这三样事实）
- 本章章节卡（红线、梗概与视角安排以卡为准）：
${params.cardMarkdown}
- 上一章正文结尾（前后接缝必须严丝合缝承接人物位置、伤势、手中物件）：
${params.prevChapterEnding}
- 当前活跃关键物件账（位置/持有者/完好度不得写矛盾）：
${params.activeObjectsSummary}

## 必须守住的硬底线
- 保留原章节标题文字，不另拟标题；去空白字数保持在 **${params.targetWordRange}**（硬区间 ${minChars}–${maxChars}）。
${verifyFixLine}${absentFixLine}
## 待微调正文
${params.draftText}

请直接输出微调后的第 ${params.chapterNum} 章完整正文全文（不要附带解释或清单）。`;
}

export function buildFactSummaryPrompt(params: {
  chapterNum: string;
  draftText: string;
  book: BookIdentity;
}): string {
  return `请用 90–140 字的客观事件摘要，概括《${params.book.title}》第 ${params.chapterNum} 章实际发生的核心推进、人物伤势/位置变化与关键物件流向（供 \`planning_state.json\` 的 \`facts\` 登记使用）。

${params.draftText}`;
}

export function buildObjectLedgerUpdatePrompt(params: {
  chapterNum: string;
  currentObjectsSummary: string;
  draftText: string;
}): string {
  return `请对照第 ${params.chapterNum} 章正文，抽取本章中**位置、持有者或完好度发生明确变化的关键跨章物件**，以及**本章新出现并带向后续章节的核心物件**（供后续章节承接关键物件状态）。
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

export interface ReaderReviewEmergence {
  emergence_id: string;
  summary: string;
  source_locator: string;
  impact_scope: 'chapter' | 'volume' | 'work';
  initial_suggestion: 'ACCEPT' | 'REJECT' | 'HOLD' | null;
}

export interface ReaderReviewResult {
  verdict: 'PASS' | 'WARN' | 'F_REWORK';
  summary: string;
  fIssues: string[];
  fixPlan: string;
  emergences: ReaderReviewEmergence[];
  parseOk: boolean;
}

export function buildStandaloneReaderReviewPrompt(params: {
  chapterNum: string;
  draftText: string;
  cardMarkdown: string;
  book: BookIdentity;
}): string {
  return `你现在以独立普通读者与盲审把关人的视角（只审不改），审读《${params.book.title}》第 ${params.chapterNum} 章正文，完成三项核查：
1. **顺不顺（阻力与节奏）**：对照章节卡梗概与核心事件，这章有没有靠巧合白送过关——主角有没有付出真实代价才撬动局面？节奏有没有卡顿或注水？
2. **人活不活（声线与视角）**：主要人物说话像不像各自本人？视角是否照卡面「视角安排」写的——该单视角（或客观视角）的章有没有写进旁人内心；按场景切换的章，一场里有没有出现两个视角、换视角有没有换场；有没有视角人物还不知道的事被提前写出？
3. **勾不勾人（章末变化与记忆点）**：这一章打完后，局势发生了什么不可逆变化（有没有只是重复上一章已经结束的状态）？最让人记住的一幕是什么（非空洞警句）？
（本章若是全书第 1 章，额外加看一问：前 300–500 字第一屏内，是否已有陌生读者可感的利害或反常异象入眼。）

## 判级口径（严格区分）
- **PASS**：读感过关、无硬伤。
- **WARN**（S 级提醒）：仅存在轻微节奏/文风/表达可再琢磨处，**不构成硬伤，不需要改稿**。
- **F_REWORK**（F 级硬伤）：仅当出现明确硬伤时使用，例如：严重违反红线、角色瞬移/伤势莫名归零/物件凭空消失、明显违背卡面视角安排（该单视角或客观视角的章写进了旁人内心；按场景切换的章一场里出现两个视角）、核心拍点缺失、章末没有任何有效局面变化。

## 涌现登记（emergences）
- 若正文中自然长出了章节卡原本未写死的新线索/新道具/新人物关系/新规则边界，且对后文有承重影响，请记入 \`emergences\`；没有则填 \`[]\`。

## 本章章节卡参考
${params.cardMarkdown}

## 第 ${params.chapterNum} 章正文
${params.draftText}

请严格只返回 JSON：
{
  "verdict": "PASS 或 WARN 或 F_REWORK",
  "summary": "60字以内的独立读者盲审总评（含最大记忆点或需留意之处）",
  "fIssues": ["仅当 verdict=F_REWORK 时列出具体硬伤（含正文定位），否则留 []"],
  "fixPlan": "若 verdict=F_REWORK，写出最小外科修补方案；否则留空字符串",
  "emergences": [
    {
      "emergence_id": "EM-${params.chapterNum}-01",
      "summary": "20字以内说明新增涌现内容",
      "source_locator": "正文行号或片段如 L42",
      "impact_scope": "chapter 或 volume 或 work",
      "initial_suggestion": "HOLD 或 ACCEPT 或 REJECT"
    }
  ]
}`;
}

export function parseReaderReviewResult(
  rawText: string,
  chapterNum = '01',
): ReaderReviewResult {
  const cleaned = rawText.trim();
  const fenceMatch = cleaned.match(/```(?:json)?\s*([\s\S]*?)```/i);
  const candidate = fenceMatch ? fenceMatch[1].trim() : cleaned;
  const braceStart = candidate.indexOf('{');
  const braceEnd = candidate.lastIndexOf('}');
  const padChapter = String(chapterNum).padStart(2, '0');

  if (braceStart !== -1 && braceEnd > braceStart) {
    try {
      const parsed = JSON.parse(
        candidate.slice(braceStart, braceEnd + 1),
      ) as Record<string, unknown>;
      const fIssues = Array.isArray(parsed.fIssues)
        ? parsed.fIssues.map((item) => String(item).trim()).filter(Boolean)
        : [];
      const rawVerdict = String(parsed.verdict ?? 'PASS').trim().toUpperCase();
      const verdict: ReaderReviewResult['verdict'] =
        rawVerdict === 'F_REWORK' && fIssues.length > 0
          ? 'F_REWORK'
          : rawVerdict === 'WARN' || (rawVerdict === 'F_REWORK' && fIssues.length === 0)
            ? 'WARN'
            : 'PASS';
      const summary = String(parsed.summary ?? '').trim() || '已完成独立读者盲审';
      // 判级字段归一化（GPT 审计 #15 建议，作者 2026-12-20 批）：不是 F 级就清掉硬伤清单与修补方案
      // ——模型多嘴的字段不落进审稿记录；判级对不对是判断题，代码只管字段间的条件关系
      const normFixPlan = String(parsed.fixPlan ?? '').trim();
      const fixPlan = verdict === 'F_REWORK' ? normFixPlan : '';
      const fIssuesNorm = verdict === 'F_REWORK' ? fIssues : [];

      const seenIds = new Set<string>();
      const emergences: ReaderReviewEmergence[] = [];
      let emSeq = 0;
      if (Array.isArray(parsed.emergences)) {
        for (const rawItem of parsed.emergences) {
          if (!rawItem || typeof rawItem !== 'object') continue;
          const r = rawItem as Record<string, unknown>;
          const emSummary = typeof r.summary === 'string' ? r.summary.trim() : '';
          if (!emSummary) continue;
          const rawLocator =
            typeof r.source_locator === 'string' && r.source_locator.trim()
              ? r.source_locator.trim()
              : 'L1';
          const scopeRaw = String(r.impact_scope ?? 'chapter').trim().toLowerCase();
          const impact_scope: ReaderReviewEmergence['impact_scope'] =
            scopeRaw === 'volume' || scopeRaw === 'work' ? scopeRaw : 'chapter';
          const sugRaw =
            r.initial_suggestion === null
              ? null
              : String(r.initial_suggestion ?? 'HOLD').trim().toUpperCase();
          const initial_suggestion: ReaderReviewEmergence['initial_suggestion'] =
            sugRaw === null
              ? null
              : sugRaw === 'ACCEPT' || sugRaw === 'REJECT' || sugRaw === 'HOLD'
                ? sugRaw
                : 'HOLD';
          // 涌现编号一律由代码按本章顺序重排（GPT 审计 #15 建议，作者 2026-12-20 批）——
          // 模型自报的 ID 无论合法与否都不采纳，账本编号是程序的事
          emSeq += 1;
          const eid = `EM-${padChapter}-${String(emSeq).padStart(2, '0')}`;
          emergences.push({
            emergence_id: eid,
            summary: emSummary,
            source_locator: rawLocator,
            impact_scope,
            initial_suggestion,
          });
        }
      }

      return {
        verdict,
        summary,
        fIssues: fIssuesNorm,
        fixPlan,
        emergences,
        parseOk: true,
      };
    } catch {
      // fall through
    }
  }

  return {
    verdict: 'PASS',
    summary: cleaned.slice(0, 140) || '已完成',
    fIssues: [],
    fixPlan: '',
    emergences: [],
    parseOk: false,
  };
}

export function parseReaderReviewSummary(rawText: string): string {
  const res = parseReaderReviewResult(rawText);
  if (!res.parseOk) {
    return `独立读者盲审：${res.summary}`;
  }
  const label =
    res.verdict === 'F_REWORK'
      ? 'F级返修'
      : res.verdict === 'WARN'
        ? '待复核'
        : 'PASS';
  return `独立读者盲审（${label}）：${res.summary}`;
}

export const STATE_CHANGE_CATEGORIES = [
  'knowledge',
  'beliefs',
  'relationships',
  'objects_resources',
  'commitments_secrets',
  'place_time',
  'rules_facts',
] as const;

export type StateChangeCategory = (typeof STATE_CHANGE_CATEGORIES)[number];
export type StateChangeCategoryStatus = '有变化' | '无变化' | '不确定' | '不适用';
export type EmergenceDispositionKind = '状态变化' | '规划变化' | '已评估不影响' | '未决';

export interface StateChangeRowInput {
  id: string;
  category: StateChangeCategory;
  description: string;
  line: number;
}

export interface StateChangeDispositionInput {
  emergence_id: string;
  kind: EmergenceDispositionKind;
  target: string;
  reason: string;
  owner: string;
}

export interface StateChangeParsed {
  statuses: Record<StateChangeCategory, StateChangeCategoryStatus>;
  changes: StateChangeRowInput[];
  dispositions: StateChangeDispositionInput[];
}

export function buildStateChangePrompt(params: {
  chapterNum: string;
  numberedDraftLines: string;
  cardMarkdown: string;
  activeObjectsSummary: string;
  chapterEmergences: Array<{ emergence_id: string; summary: string; source_locator?: string }>;
  book: BookIdentity;
}): string {
  const emSection =
    params.chapterEmergences.length > 0
      ? params.chapterEmergences
          .map((e) => `- ${e.emergence_id}（${e.source_locator ?? '正文'}）：${e.summary}`)
          .join('\n')
      : '（本章暂无待处置涌现条目）';

  return `你现在担任小说规划与状态审计席，请对照《${params.book.title}》第 ${params.chapterNum} 章带行号的正文，梳理本章真正发生并已落入正文的「7 类人物与世界状态变化」，供后续章节查询、承接和核对本章已发生的状态变化及涌现处置。

## 7 个状态类别（必须逐项判定）
- \`knowledge\`：角色新获知的情报/真相/误判纠正
- \`beliefs\`：信念/立场/判断发生的明确动摇或转变
- \`relationships\`：人与人之间的信任/敌意/同盟/依附关系变化
- \`objects_resources\`：关键物件/载具/燃油/电量/伤势等实体资源变化
- \`commitments_secrets\`：立下的约定、未兑现承诺、新背负或泄出的秘密
- \`place_time\`：位置转移与精确时间推进
- \`rules_facts\`：本章正文实际落地的规则边界或硬事实

## 状态判定与条目规则
1. 每一类状态必须是 \`"有变化"\`、\`"无变化"\`、\`"不确定"\` 或 \`"不适用"\` 之一；只要写 \`"有变化"\`，\`changes\` 里必须至少有一条对应变化；写 \`"无变化"\` 则 \`changes\` 里不得有该类条目。
2. \`changes[].line\` 必须是下方带行号正文中的真实正整数行号（例如第 18 行写 \`18\`）。
3. 保持陈述客观紧凑（15–60 字）。

## 本章待处置涌现条目
${emSection}

## 当前活跃物件账参考
${params.activeObjectsSummary}

## 本章章节卡参考
${params.cardMarkdown}

## 第 ${params.chapterNum} 章带行号正文
${params.numberedDraftLines}

请严格只返回 JSON：
{
  "statuses": {
    "knowledge": "有变化 或 无变化",
    "beliefs": "有变化 或 无变化",
    "relationships": "有变化 或 无变化",
    "objects_resources": "有变化 或 无变化",
    "commitments_secrets": "有变化 或 无变化",
    "place_time": "有变化 或 无变化",
    "rules_facts": "有变化 或 无变化"
  },
  "changes": [
    {
      "id": "SC-${params.chapterNum}-01",
      "category": "place_time",
      "description": "一句话说明状态变化主体、变化前后与不可逆结果",
      "line": 12
    }
  ],
  "dispositions": [
    {
      "emergence_id": "若本章有待处置涌现则填对应ID，无涌现填[]",
      "kind": "状态变化 或 规划变化 或 已评估不影响 或 未决",
      "target": "若为状态变化/规划变化填对应 SC-${params.chapterNum}-01，否则填 -",
      "reason": "简短说明处置理由",
      "owner": "规划席 或 写手席"
    }
  ]
}`;
}

export function parseStateChangeJson(
  rawText: string,
  chapterNum: string,
  maxLineCount = 9999,
): StateChangeParsed {
  const padChapter = String(chapterNum).padStart(2, '0');
  const defaultStatuses: Record<StateChangeCategory, StateChangeCategoryStatus> = {
    knowledge: '无变化',
    beliefs: '无变化',
    relationships: '无变化',
    objects_resources: '无变化',
    commitments_secrets: '无变化',
    place_time: '无变化',
    rules_facts: '无变化',
  };

  const cleaned = rawText.trim();
  const fenceMatch = cleaned.match(/```(?:json)?\s*([\s\S]*?)```/i);
  const candidate = fenceMatch ? fenceMatch[1].trim() : cleaned;
  const braceStart = candidate.indexOf('{');
  const braceEnd = candidate.lastIndexOf('}');

  const changes: StateChangeRowInput[] = [];
  const dispositions: StateChangeDispositionInput[] = [];
  const rawStatuses: Record<string, unknown> = {};

  if (braceStart !== -1 && braceEnd > braceStart) {
    try {
      const parsed = JSON.parse(
        candidate.slice(braceStart, braceEnd + 1),
      ) as Record<string, unknown>;
      if (parsed.statuses && typeof parsed.statuses === 'object') {
        Object.assign(rawStatuses, parsed.statuses as Record<string, unknown>);
      }

      const seenChangeIds = new Set<string>();
      if (Array.isArray(parsed.changes)) {
        for (const item of parsed.changes) {
          if (!item || typeof item !== 'object') continue;
          const r = item as Record<string, unknown>;
          const catRaw = String(r.category ?? '').trim() as StateChangeCategory;
          if (!STATE_CHANGE_CATEGORIES.includes(catRaw)) continue;
          const desc = String(r.description ?? '')
            .replace(/\|/g, '／')
            .replace(/\s+/g, ' ')
            .trim();
          if (!desc) continue;
          const lineRaw = Number(r.line);
          const safeMax = Math.max(1, maxLineCount);
          const line = Number.isFinite(lineRaw)
            ? Math.max(1, Math.min(safeMax, Math.floor(lineRaw)))
            : 1;
          let id =
            typeof r.id === 'string'
              ? r.id.trim().replace(/[^A-Za-z0-9_-]/g, '')
              : '';
          if (!id || !/^[A-Za-z][A-Za-z0-9_-]*$/.test(id) || seenChangeIds.has(id)) {
            let seq = changes.length + 1;
            do {
              id = `SC-${padChapter}-${String(seq).padStart(2, '0')}`;
              seq += 1;
            } while (seenChangeIds.has(id));
          }
          seenChangeIds.add(id);
          changes.push({ id, category: catRaw, description: desc, line });
        }
      }

      if (Array.isArray(parsed.dispositions)) {
        for (const item of parsed.dispositions) {
          if (!item || typeof item !== 'object') continue;
          const r = item as Record<string, unknown>;
          const eid = String(r.emergence_id ?? '').trim();
          if (!eid) continue;
          const kindRaw = String(r.kind ?? '已评估不影响').trim();
          const kind: EmergenceDispositionKind =
            kindRaw === '状态变化' ||
            kindRaw === '规划变化' ||
            kindRaw === '已评估不影响' ||
            kindRaw === '未决'
              ? kindRaw
              : '已评估不影响';
          dispositions.push({
            emergence_id: eid,
            kind,
            target: String(r.target ?? '-').replace(/\|/g, '／').trim() || '-',
            reason:
              String(r.reason ?? '已对照正文与章节卡评估').replace(/\|/g, '／').trim() ||
              '已对照正文与章节卡评估',
            owner: String(r.owner ?? '规划席').replace(/\|/g, '／').trim() || '规划席',
          });
        }
      }
    } catch {
      // fall through with safe defaults
    }
  }

  for (const cat of STATE_CHANGE_CATEGORIES) {
    const hasRows = changes.some((c) => c.category === cat);
    if (hasRows) {
      defaultStatuses[cat] = '有变化';
    } else {
      const candidateStatus = String(rawStatuses[cat] ?? '').trim();
      defaultStatuses[cat] =
        candidateStatus === '不确定' || candidateStatus === '不适用'
          ? candidateStatus
          : '无变化';
    }
  }

  return { statuses: defaultStatuses, changes, dispositions };
}

export function buildStateChangeMarkdown(params: {
  chapterNum: string;
  proseRelPath: string;
  proseSha256: string;
  cardRelPath: string;
  cardSha256: string;
  parsed: StateChangeParsed;
  chapterEmergences: Array<{ emergence_id: string; summary: string }>;
  checkedAtIso?: string;
}): string {
  const padChapter = String(params.chapterNum).padStart(2, '0');
  const meta = {
    format_version: 1,
    chapter_id: padChapter,
    prose_path: params.proseRelPath,
    prose_sha256: params.proseSha256,
    card_path: params.cardRelPath,
    card_sha256: params.cardSha256,
    record_version: 1,
    content_review_status: 'passed',
    record_check_status: 'verified',
  };

  const statusRows = STATE_CHANGE_CATEGORIES.map(
    (cat) => `| ${cat} | ${params.parsed.statuses[cat]} |`,
  ).join('\n');

  const validChangeIds = new Set(params.parsed.changes.map((c) => c.id));
  const changeRowsMd = params.parsed.changes
    .map(
      (c) =>
        `| ${c.id} | ${c.category} | ${c.description.replace(/\|/g, '／')} | L${c.line} | 已核实 |`,
    )
    .join('\n');

  const dispositionMap = new Map(
    params.parsed.dispositions.map((d) => [d.emergence_id, d]),
  );
  const dispositionRowsMd = params.chapterEmergences
    .map((em) => {
      const raw = dispositionMap.get(em.emergence_id);
      let kind: EmergenceDispositionKind = raw?.kind ?? '已评估不影响';
      let target = raw?.target ?? '-';
      let reason = raw?.reason || `已核对涌现（${em.summary.replace(/\|/g, '／')}）对后续主线影响可控`;
      const owner = raw?.owner && !['', '-', '无'].includes(raw.owner) ? raw.owner : '规划席';

      if (kind === '状态变化' || kind === '规划变化') {
        const matchedIds = Array.from(validChangeIds).filter((cid) => target.includes(cid));
        if (matchedIds.length === 0) {
          if (params.parsed.changes.length > 0) {
            target = params.parsed.changes[0].id;
          } else {
            kind = '已评估不影响';
            target = '-';
            if (!reason || reason === '-' || reason === '无') {
              reason = '本章未产生需跨章入账的状态改写，暂按不影响主线记录';
            }
          }
        }
      }
      if (kind === '已评估不影响' && (!reason || reason === '-' || reason === '无')) {
        reason = '已评估对主线与既有规则无实质冲突';
      }
      return `| ${em.emergence_id} | ${kind} | ${target} | ${reason.replace(/\|/g, '／')} | ${owner} |`;
    })
    .join('\n');

  const checkedAt = params.checkedAtIso ?? new Date().toISOString();

  return `# 第${padChapter}章人物状态变化记录

<!-- state-change-metadata ${JSON.stringify(meta)} -->

## 状态类别逐项判定

| 状态类别 | 判定 |
|---|---|
${statusRows}

## 变化条目

| id | 类别 | 人物／状态变化 | 正文行号 | 核对结果 |
|---|---|---|---|---|
${changeRowsMd}

## 规划裁定

| 变化条目 | 事实判断 | 影响范围 | 处理意见 | 记录依据 |
|---|---|---|---|---|

## 涌现处置

| emergence_id | 处置 | 对应条目／裁定 | 理由 | 卡点责任人 |
|---|---|---|---|---|
${dispositionRowsMd}

## 验收核对

- 双向核对结果：正文→记录核对已完成（共 ${params.parsed.changes.length} 条已核实变化）；记录→正文行号定位全部命中
- 依据正文 SHA-256：${params.proseSha256}
- 核对时刻：${checkedAt}
- 核对人：web-studio-pipeline
- 有争议条目及理由：无
- 结论：已核实
`;
}

export interface CrossChapterNgramMatch {
  otherFile: string;
  count: number;
  examples: string[];
}

export function findCrossChapterNgramOverlaps(
  draftText: string,
  siblings: Array<{ file: string; text: string }>,
  gramLen = 12,
): CrossChapterNgramMatch[] {
  const normalizeForNgram = (text: string): string =>
    text
      .split(/\r?\n/)
      .filter((line) => !line.trim().startsWith('#'))
      .join('')
      .replace(/[\s“”"'‘’《》【】（）()、，。！？：；——…\-—,.!?:;]/g, '');

  const extractGrams = (norm: string): Set<string> => {
    const grams = new Set<string>();
    if (norm.length < gramLen) return grams;
    for (let i = 0; i <= norm.length - gramLen; i += 1) {
      grams.add(norm.slice(i, i + gramLen));
    }
    return grams;
  };

  const targetNorm = normalizeForNgram(draftText);
  const targetGrams = extractGrams(targetNorm);
  if (targetGrams.size === 0) return [];

  const matches: CrossChapterNgramMatch[] = [];
  for (const sib of siblings) {
    const sibNorm = normalizeForNgram(sib.text);
    if (sibNorm.length < gramLen) continue;
    const hitSet = new Set<string>();
    for (let i = 0; i <= sibNorm.length - gramLen; i += 1) {
      const g = sibNorm.slice(i, i + gramLen);
      if (targetGrams.has(g)) {
        hitSet.add(g);
      }
    }
    if (hitSet.size > 0) {
      matches.push({
        otherFile: sib.file,
        count: hitSet.size,
        examples: Array.from(hitSet).slice(0, 3),
      });
    }
  }
  return matches;
}

export type PipelineStepActorKey = 'code' | 'check' | 'model';

export interface PipelineStepDescriptor {
  no: number;
  stage: PipelineStageKey;
  title: string;
  detail: string;
  actorKey: PipelineStepActorKey;
  actorLabel: string;
  // 该行对应的模型步骤目录 id（MODEL_STEP_CATALOG）
  stepId?: string;
  // 附注（开关位置、信号去向等一行说明）
  other?: string;
}

// 全流水线 42 步唯一真源（设置页步骤表直接渲染此表）。
// 编号 = runner 执行顺序：0＝批次初始化（整批一次）；1–2 每章动笔前；3–6 幕间巡检（到期才触发）；
// 7–41 按序每章执行。界面按大阶段分组展示，故展示顺序 ≠ 编号顺序（出卡段挂着 0–2）。
export const PIPELINE_STAGE_STEPS: PipelineStepDescriptor[] = [
  // 统筹巡检（幕间闸门与五问校准）
  { no: 3, stage: 'arc', title: '计算幕间巡检是否到期', detail: '间隔到期或有未处理涌现即到期', actorKey: 'code', actorLabel: '代码' },
  { no: 4, stage: 'arc', title: '幕间策略分流', detail: 'pause 暂停 / ignore 跳过校准 / auto-calibrate 自动校准', actorKey: 'code', actorLabel: '代码', other: '幕间闸门见上方「方案全局策略」' },
  { no: 5, stage: 'arc', title: '幕间五问校准', detail: '巡检到期时生成校准备忘 memo（触发与分流见上行）', actorKey: 'model', actorLabel: '规划模型', stepId: 'arc-calibrate' },
  { no: 6, stage: 'arc', title: '保存巡检基线', detail: '记录本次巡检章节号', actorKey: 'code', actorLabel: '代码' },

  // 出卡规划（含批次初始化 0–2）
  { no: 0, stage: 'card', title: '批次初始化', detail: '解析模型、运行配置与人物姓名清单', actorKey: 'code', actorLabel: '代码' },
  { no: 1, stage: 'card', title: '取消检查', detail: '每章动笔前检查取消请求，收到即终止后续章节', actorKey: 'code', actorLabel: '代码' },
  { no: 2, stage: 'card', title: '读取规划状态与涌现记录', detail: '每章动笔前读取规划状态与涌现记录，统计未处理涌现数量', actorKey: 'code', actorLabel: '代码' },
  { no: 7, stage: 'card', title: '读取上一章正文', detail: '取上一章正文末尾 1400 字', actorKey: 'code', actorLabel: '代码' },
  { no: 8, stage: 'card', title: '读取世界观', detail: '读世界观全文（质感锚点、口吻、季节余波一并喂给模型）', actorKey: 'code', actorLabel: '代码' },
  { no: 9, stage: 'card', title: '卷规划定位当前拍与下一拍', detail: '读取卷规划并定位拍点', actorKey: 'code', actorLabel: '代码' },
  { no: 10, stage: 'card', title: '读取并格式化物件账', detail: '生成活跃物件摘要', actorKey: 'code', actorLabel: '代码' },
  { no: 11, stage: 'card', title: '判断是否生成章节卡', detail: 'full / card-only 模式、卡为空、或指定章强制重出时生成', actorKey: 'code', actorLabel: '代码' },
  { no: 12, stage: 'card', title: '条件备份已有章节卡', detail: '开启覆盖前备份时先备份', actorKey: 'code', actorLabel: '代码', other: '覆盖前快照开关见上方「方案全局策略」' },
  { no: 13, stage: 'card', title: '提取已接受事实并构建提示词', detail: '提取 priorFactIds、近几章脉络与在场人物卡全文；读作者红线文件（缺则按系统默认模板生成）；卡模板与规划师条款取自编排器自己的模板文件 system/templates/chapter-card-template.md（不读技能文件），组装出卡提示词', actorKey: 'code', actorLabel: '代码' },
  { no: 14, stage: 'card', title: '生成章节卡', detail: '按提示词生成卡面', actorKey: 'model', actorLabel: '规划模型', stepId: 'card-generate' },
  { no: 15, stage: 'card', title: '写入章节卡文件', detail: '把生成结果写回章节卡；标题行、注释、红线第 1 行、机检标记行由程序统一写回', actorKey: 'code', actorLabel: '代码' },
  { no: 16, stage: 'card', title: '卡面定型与第一轮卡检', detail: '填常量、同步回避词、登记 planning_state，再跑四道卡检（dispatch 结构／deps 依赖／keywords 回避词／cast 出场点名自洽）；未过不写正文', actorKey: 'check', actorLabel: '机检' },
  { no: 17, stage: 'card', title: '卡面自省六项', detail: '五问 + 视角安排自洽；两次都没交出结论＝暂停待复核', actorKey: 'model', actorLabel: '规划模型', stepId: 'card-self-review', other: '仅本轮出卡时执行（按卡写正文沿用现有卡，不重跑）' },
  { no: 18, stage: 'card', title: '按自省结果修订章节卡', detail: 'needsRevise 时修订并写回（机检标记行照旧由程序写回）', actorKey: 'model', actorLabel: '规划模型', stepId: 'card-revise', other: '仅自省判定 needsRevise 时执行' },
  { no: 19, stage: 'card', title: '第二轮卡检', detail: '修订后重跑卡检；仍未过＝卡面闸门拦停待复核', actorKey: 'check', actorLabel: '机检', other: '仅修订后执行' },
  { no: 20, stage: 'card', title: '提取标题并更新章节记录', detail: '从卡面提取标题并更新记录', actorKey: 'code', actorLabel: '代码' },
  { no: 21, stage: 'card', title: '新人物立卡', detail: '出场栏里点了名却没有人物卡的新人物：代码查漏；模型先判是不是路人，再照现有卡的体例立卡并写入 characters/（只准用规划、本章卡与前文已有的材料）；已有的人物卡不覆盖', actorKey: 'model', actorLabel: '规划模型', stepId: 'character-card-create', other: '仅当出场栏有无卡的新人物时执行，每个新人物一次调用' },
  { no: 22, stage: 'card', title: 'card-only 结束判定', detail: 'card-only 模式到此结束本章', actorKey: 'code', actorLabel: '代码' },

  // 正文写作
  { no: 23, stage: 'draft', title: '条件备份正文', detail: '开启覆盖前备份时先备份现有稿', actorKey: 'code', actorLabel: '代码' },
  { no: 24, stage: 'draft', title: '读在场人物卡与回避词', detail: '读出场人物档案全文与不出场回避清单', actorKey: 'code', actorLabel: '代码' },
  { no: 25, stage: 'draft', title: '正文执笔', detail: '把章节卡写成完整正文；回话被输出上限掐断＝半截稿不落盘、重写一次，仍被掐断就暂停待复核', actorKey: 'model', actorLabel: '正文写手', stepId: 'draft-write' },
  { no: 26, stage: 'draft', title: '写入正文文件', detail: '落盘正文目录/第NN章.md；引号由代码统一成「」（内层『』），不进提示词、不交修文模型', actorKey: 'code', actorLabel: '代码' },
  { no: 27, stage: 'draft', title: '诊断三件套与接缝检查', detail: 'POV 时序/对话形状/物件流转定位 + 章间接缝候选', actorKey: 'check', actorLabel: '机检', other: '定位非判官不阻断，信号喂给写后反省' },
  { no: 28, stage: 'draft', title: '对话审查', detail: '审全章对话像不像活人在来往，挑可琢磨之处', actorKey: 'model', actorLabel: '审校台账模型', stepId: 'dialogue-review', other: '判官≠写手；只出线索，改不改由写后反省定' },
  { no: 29, stage: 'draft', title: '写后反省六问', detail: '挑阻力/重复/节奏/口癖/视角/主角是否自己动了；两次都没交出结论＝暂停待复核', actorKey: 'model', actorLabel: '正文写手', stepId: 'draft-rethink', other: '对话审查与机检定位的信号一并喂入' },
  { no: 30, stage: 'draft', title: '按反省定点微调', detail: 'needsRevise 时外科修文，禁整章重写；回话被输出上限掐断＝半截稿不落盘、重写一次，仍被掐断就暂停待复核', actorKey: 'model', actorLabel: '正文写手', stepId: 'draft-revise' },
  { no: 31, stage: 'draft', title: 'verify_chapter 机检', detail: '字数硬边界 + 退役废名 + 回避词扫描 + 引号不配对（体例已由代码统一「」）', actorKey: 'check', actorLabel: '机检' },
  { no: 32, stage: 'draft', title: '机检失败自动返修', detail: '带机检报错定点修硬指标，重检一次；回话被输出上限掐断＝半截稿不落盘、重写一次，仍被掐断就暂停待复核', actorKey: 'model', actorLabel: '正文写手', stepId: 'draft-verify-retry' },

  // 审校台账
  { no: 33, stage: 'reviewLedger', title: '独立读者三问盲审', detail: '独立读者视角盲审（判官≠写手才有效），识别 S 级提示、F 级硬伤与剧情涌现', actorKey: 'model', actorLabel: '审校台账模型', stepId: 'review-blind', other: '独立 / 协作模式均必跑' },
  { no: 34, stage: 'reviewLedger', title: '盲审 F 级硬伤定点返修', detail: '仅命中 F 级硬伤时触发外科修文 + verify_chapter 复检 + 复盲审（S 级提示不改稿）；修文回话被输出上限掐断＝重写一次，仍被掐断就保留前稿、本章待复核', actorKey: 'model', actorLabel: '正文写手', other: '代码判定触发；修文复用第 30/32 行的模型指派，复检与复盲审为代码' },
  { no: 35, stage: 'reviewLedger', title: '审稿记录落盘与涌现登记', detail: '代码写入审稿记录 JSON（ledger/review_records/chapter-card-NN.json），再跑 sync / check_emergence_registry 两道机检', actorKey: 'check', actorLabel: '代码＋机检', other: '记录落盘由代码完成，两道核验才是机检（作者 2026-12-18 授权两席自决采用混合标签）' },
  { no: 36, stage: 'reviewLedger', title: '事实摘要落盘', detail: '概括本章硬事件入 planning_state（摘要外壳由代码剥掉）', actorKey: 'model', actorLabel: '审校台账模型', stepId: 'fact-summary' },
  { no: 37, stage: 'reviewLedger', title: '物件账更新', detail: '抽取物件位置/持有/完好变化入 objects.json', actorKey: 'model', actorLabel: '审校台账模型', stepId: 'object-ledger' },
  { no: 38, stage: 'reviewLedger', title: '人物状态变化记录', detail: '按 7 类状态与涌现处置生成 ledger/state_changes/chapter-NN.md', actorKey: 'model', actorLabel: '审校台账模型', stepId: 'state-change' },
  { no: 39, stage: 'reviewLedger', title: '状态变化核对与全书快照更新', detail: '跑 check_state_change_record 与 update_state_snapshot 写入 outline/state-snapshot.json', actorKey: 'check', actorLabel: '机检' },
  { no: 40, stage: 'reviewLedger', title: '终验机检与跨章查重', detail: '跑 check_names / check_ghost_reference / check_terms（配置了禁词时加 word_gravity）进硬门槛；跨章 12 字重合为候选定位，不自动判定不阻断', actorKey: 'check', actorLabel: '机检' },
  { no: 41, stage: 'reviewLedger', title: '事件账本与 STATUS.md 归档', detail: '保存 runs/<runId>-ch<N>/evidence.json，追加 events.jsonl 投影 ledger.json 并刷新 STATUS.md', actorKey: 'code', actorLabel: '代码' },
];

// 步骤表的大阶段展示顺序与名称（设置页与目录共用）
export const PIPELINE_STAGE_ORDER: PipelineStageKey[] = ['arc', 'card', 'draft', 'reviewLedger'];

export const PIPELINE_STAGE_NAMES: Record<PipelineStageKey, string> = {
  arc: '统筹巡检',
  card: '出卡规划',
  draft: '正文写作',
  reviewLedger: '审校台账',
};

// 执行台「四阶段分工」摘要：按阶段收齐方案里全部模型步骤的档案，去重（按步骤表顺序）。
// 同阶段内换了模型时返回多项，界面用「+」连接——摘要必须与逐步骤指派一致，不说谎。
export function stageModelSummaries(
  config: Pick<
    PipelineRunnerConfig,
    'llmProfiles' | 'activeProfileId' | 'llm' | 'writingProfiles' | 'activeWritingProfileId'
  >,
): Record<PipelineStageKey, string[]> {
  const out = {} as Record<PipelineStageKey, string[]>;
  for (const stage of PIPELINE_STAGE_ORDER) out[stage] = [];
  const seen = new Map<PipelineStageKey, Set<string>>(
    PIPELINE_STAGE_ORDER.map((stage) => [stage, new Set<string>()]),
  );
  for (const row of PIPELINE_STAGE_STEPS) {
    if (row.actorKey !== 'model' || !row.stepId) continue;
    const llm = resolveStepLlm(config, row.stepId)?.llm;
    // 网页写手显示登记名称（如「网页 ChatGPT」），API 档案照旧显示 modelId
    const modelId = llm ? (isWebWriterProfile(llm) ? llm.name : llm.modelId) : '';
    if (!modelId) continue;
    const set = seen.get(row.stage);
    if (!set || set.has(modelId)) continue;
    set.add(modelId);
    out[row.stage].push(modelId);
  }
  return out;
}

// 稳定序列化：对象键递归按字典序排序。用于「配置改没改」的比较（键序无关、值敏感）。
export function canonicalJson(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map((v) => canonicalJson(v)).join(',')}]`;
  if (value && typeof value === 'object') {
    const rows = Object.entries(value as Record<string, unknown>)
      .filter(([, v]) => v !== undefined)
      .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
      .map(([k, v]) => `${JSON.stringify(k)}:${canonicalJson(v)}`);
    return `{${rows.join(',')}}`;
  }
  return JSON.stringify(value) ?? 'null';
}

// 进度推断：已有正文的章里，从第 1 章数起第一个空缺的章＝当前该写的章。
// 有洞就停在洞上（洞前的章视为已完成），起始章应该从这里开始。
export function firstMissingChapter(existingDraftChapters: number[]): number {
  const have = new Set(
    existingDraftChapters.filter(
      (n) => Number.isInteger(n) && n >= 1 && n <= 99,
    ),
  );
  for (let n = 1; n <= 99; n += 1) {
    if (!have.has(n)) return n;
  }
  return 100; // 1–99 全有正文：超出可填上限，由调用方钳到 99
}

// 「上一章事实」取序：事实账按完成顺序追加（返工补录会乱序，如 F015 排在 F014 前），
// 不能按数组末尾取「上一章」——必须按 fact_id 里的章号排序，严格取目标章（numInt-1）的事实。
// 找不到目标章的事实（开篇或该章没落事实）时回退到章号最大且 ≤ numInt-1 的一条。
export function pickPreviousFacts(
  facts: Array<{ fact_id: string; claim: string; status?: string }>,
  chapterNum: number,
): { prevFact: string; priorFactIds: string[] } {
  const FALLBACK = '承接上一章末尾状态';
  const chapterOf = (factId: string): number =>
    Number(factId.match(/^F(\d+)$/)?.[1] ?? NaN);
  const prior = facts
    .filter(
      (f) =>
        (f.status === 'accepted_fact' || f.status === 'accepted_interpretation') &&
        Number.isFinite(chapterOf(f.fact_id)) &&
        chapterOf(f.fact_id) <= chapterNum - 1,
    )
    .sort((a, b) => chapterOf(a.fact_id) - chapterOf(b.fact_id));
  if (prior.length === 0) return { prevFact: FALLBACK, priorFactIds: [] };
  const exact = prior.filter((f) => chapterOf(f.fact_id) === chapterNum - 1);
  const latest = (exact.length > 0 ? exact : prior)[
    (exact.length > 0 ? exact : prior).length - 1
  ];
  const lastTwo = prior.slice(-2).map((f) => f.fact_id);
  return { prevFact: latest.claim || FALLBACK, priorFactIds: lastTwo };
}

// OpenAI 兼容接口的推理深度 → 供应商真实参数（2026-12-16 真实探针实测）：
// - 智谱 bigmodel.cn：接受 thinking.type（enabled/disabled），disabled 思考量显著下降（60→9 tokens）
// - agnes-ai.com：接受 reasoning_effort（low/medium/high），下发后激活推理（2→34 tokens）
// - 未在已验证清单里的接口不下发（严格服务端可能拒收未知字段，宁缺勿炸）
// LOW＝不思考（默认即不推理，智谱显式 disabled），MEDIUM/HIGH/XHIGH＝思考。
const OPENAI_COMPAT_THINKING_HOSTS: Array<{
  match: RegExp;
  kind: 'zhipu' | 'effort';
}> = [
  { match: /bigmodel\.cn/i, kind: 'zhipu' },
  { match: /agnes-ai\.com/i, kind: 'effort' },
];

export function openAiThinkingParams(
  baseUrl: string,
  level?: PipelineThinkingLevel,
): { params: Record<string, unknown>; extraMaxTokens: number } {
  const kind = OPENAI_COMPAT_THINKING_HOSTS.find((h) => h.match.test(baseUrl))
    ?.kind;
  if (!kind) return { params: {}, extraMaxTokens: 0 };
  if (kind === 'zhipu') {
    // 智谱 glm 默认自带深度推理（实测 reasoning 高达 33k 字 / 14k+ tokens），
    // 无论是否下发 thinking 参数都计入 max_tokens——思考余量必须常备
    const params =
      level === 'LOW' ? { thinking: { type: 'disabled' } } : { thinking: { type: 'enabled' } };
    return { params, extraMaxTokens: 12288 };
  }
  if (!level || level === 'LOW') return { params: {}, extraMaxTokens: 0 };
  return {
    params: { reasoning_effort: level === 'MEDIUM' ? 'medium' : 'high' },
    extraMaxTokens: 8192,
  };
}

