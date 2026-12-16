import { GoogleGenAI, ThinkingLevel } from '@google/genai';
import { execFile } from 'node:child_process';
import crypto from 'node:crypto';
import dns from 'node:dns/promises';
import fs from 'node:fs/promises';
import net from 'node:net';
import path from 'node:path';
import { promisify } from 'node:util';
import type {
  ChapterRunRecord,
  EnvVarKeyStatus,
  LlmModelConfig,
  LlmProviderType,
  PipelineRunState,
  PipelineRunnerConfig,
  PipelineThinkingLevel,
} from '../types';
import {
  ALLOWED_API_KEY_ENV_VARS,
  applyObjectLedgerUpdates,
  buildArcCalibrationPrompt,
  buildCardGenerationPrompt,
  buildCardRevisePrompt,
  buildCardSelfReviewPrompt,
  buildChapterRange,
  buildDraftRethinkPrompt,
  buildDraftRevisePrompt,
  buildDraftWritePrompt,
  buildFactSummaryPrompt,
  buildObjectLedgerUpdatePrompt,
  buildStandaloneReaderReviewPrompt,
  buildStateChangeMarkdown,
  buildStateChangePrompt,
  DEFAULT_RUNNER_CONFIG,
  findCrossChapterNgramOverlaps,
  firstMissingChapter,
  formatLlmErrorMessage,
  formatObjectLedgerForPrompt,
  isValidApiKeyEnvVar,
  LLM_PRESETS,
  MODEL_STEP_CATALOG,
  normalizeLlmConfig,
  normalizeObjectLedger,
  normalizeRunnerConfig,
  openAiThinkingParams,
  parseArcMemoJson,
  parseObjectLedgerUpdatesJson,
  parseReaderReviewResult,
  parseRethinkJson,
  parseStateChangeJson,
  resolveProfileById,
  resolveProjectWordRange,
  resolveStepLlm,
  validateLlmBaseUrl,
} from './pipelineLogic.ts';
import {
  ARC_CHECKPOINT_QUESTIONS,
  evaluateArcCheckpoint,
  extractPresentCharacters,
  parseVolumeOneBeats,
  stripAsciiWs,
} from './studioRules.ts';

const execFileAsync = promisify(execFile);

const PROJECT_REL = 'projects/001_空心纪元';
const CONFIG_REL = `${PROJECT_REL}/ledger/pipeline_config.json`;
const RUNNER_CONFIG_REL = `${PROJECT_REL}/ledger/studio_runner_config.json`;
const PLANNING_STATE_REL = `${PROJECT_REL}/ledger/planning_state.json`;
const OBJECT_LEDGER_REL = `${PROJECT_REL}/ledger/objects.json`;
const EMERGENCE_REL = `${PROJECT_REL}/ledger/emergence_registry.json`;
const REVIEW_RECORDS_REL = `${PROJECT_REL}/ledger/review_records`;
const STATE_CHANGES_REL = `${PROJECT_REL}/ledger/state_changes`;
const EVENTS_REL = `${PROJECT_REL}/ledger/events.jsonl`;
const LEDGER_JSON_REL = `${PROJECT_REL}/ledger/ledger.json`;
const RUNS_REL = `${PROJECT_REL}/ledger/runs`;
const STATUS_REL = `${PROJECT_REL}/STATUS.md`;
const HISTORY_REL = `${PROJECT_REL}/.history`;
const CARDS_REL = `${PROJECT_REL}/outline/章节卡`;
const KEYWORDS_REL = `${PROJECT_REL}/outline/keywords`;
const DRAFTS_REL = `${PROJECT_REL}/manuscript/第一卷`;
const PLAN_REL = `${PROJECT_REL}/outline/第一卷规划.md`;
const WORLD_REL = `${PROJECT_REL}/worldbuilding/世界观.md`;
const CHARS_REL = `${PROJECT_REL}/characters`;

function mapThinkingLevel(level: PipelineThinkingLevel): ThinkingLevel {
  switch (level) {
    case 'LOW':
      return ThinkingLevel.LOW;
    case 'MEDIUM':
      return ThinkingLevel.MEDIUM;
    case 'XHIGH':
      return ThinkingLevel.XHIGH;
    case 'HIGH':
    default:
      return ThinkingLevel.HIGH;
  }
}

function isDisallowedIpAddress(ip: string): boolean {
  if (ip.startsWith('::ffff:')) {
    const mapped = ip.slice('::ffff:'.length);
    if (net.isIPv4(mapped)) return isDisallowedIpAddress(mapped);
  }
  if (net.isIPv4(ip)) {
    const parts = ip.split('.').map(Number);
    if (parts.length !== 4 || parts.some((n) => Number.isNaN(n))) return true;
    const [a, b] = parts;
    if (a === 0 || a === 10 || a === 127) return true;
    if (a === 169 && b === 254) return true;
    if (a === 172 && b >= 16 && b <= 31) return true;
    if (a === 192 && b === 168) return true;
    if (a === 100 && b >= 64 && b <= 127) return true;
    if (a >= 224) return true;
    return false;
  }
  if (net.isIPv6(ip)) {
    const norm = ip.toLowerCase();
    if (
      norm === '::' ||
      norm === '::1' ||
      norm.startsWith('fc') ||
      norm.startsWith('fd') ||
      norm.startsWith('fe8') ||
      norm.startsWith('fe9') ||
      norm.startsWith('fea') ||
      norm.startsWith('feb') ||
      norm.startsWith('ff')
    ) {
      return true;
    }
    return false;
  }
  return true;
}

async function assertPublicHttpsEndpoint(
  rawUrl: string,
  provider: LlmProviderType,
): Promise<string> {
  const checked = validateLlmBaseUrl(rawUrl, provider);
  if (!checked.ok) {
    throw new Error(`INVALID_BASE_URL:${checked.error}`);
  }
  const hostname = new URL(checked.normalized).hostname;
  try {
    const records = await dns.lookup(hostname, { all: true });
    if (!records || records.length === 0) {
      throw new Error(`INVALID_BASE_URL:无法解析接口域名 ${hostname}`);
    }
    for (const rec of records) {
      if (isDisallowedIpAddress(rec.address)) {
        throw new Error(
          `INVALID_BASE_URL:出于安全策略限制，禁止访问解析至内网或保留地址的接口 (${hostname})。`,
        );
      }
    }
  } catch (err) {
    if (err instanceof Error && err.message.startsWith('INVALID_BASE_URL:')) {
      throw err;
    }
    throw new Error(`INVALID_BASE_URL:接口域名不可达或解析失败 (${hostname})。`);
  }
  return checked.normalized;
}

export class ServerPipelineManager {
  private repoRoot: string;
  private cancelRequested = false;
  private activePromise: Promise<void> | null = null;
  private runState: PipelineRunState = {
    runId: null,
    status: 'idle',
    currentChapter: null,
    currentStage: '',
    chapters: [],
  };

  constructor(repoRoot: string) {
    this.repoRoot = repoRoot;
  }

  public getEnvStatuses(): EnvVarKeyStatus[] {
    const names = [...ALLOWED_API_KEY_ENV_VARS];
    const extras = Object.keys(process.env)
      .filter((k) => isValidApiKeyEnvVar(k) && !names.includes(k) && Boolean(process.env[k]?.trim()))
      .sort();
    return [...names, ...extras].map((name) => ({
      name,
      configured: Boolean(process.env[name]?.trim()),
    }));
  }

  public isGeminiConfigured(): boolean {
    return Boolean(process.env.GEMINI_API_KEY?.trim());
  }

  public isProviderConfigured(llm: LlmModelConfig): boolean {
    if (!isValidApiKeyEnvVar(llm.apiKeyEnvVar)) {
      return false;
    }
    return Boolean(process.env[llm.apiKeyEnvVar]?.trim());
  }

  public getModelLabel(llm?: LlmModelConfig): string {
    if (!llm) return 'Gemini · gemini-4-hydrogen';
    const preset = LLM_PRESETS.find((p) => p.id === llm.presetId);
    const prefix =
      preset && preset.id !== 'custom'
        ? preset.label.replace(/（.*?）|\(.*?\)/g, '').trim()
        : llm.provider === 'anthropic'
          ? 'Anthropic Claude'
          : llm.provider === 'gemini'
            ? 'Google Gemini'
            : 'OpenAI 兼容接口';
    return `${prefix} · ${llm.modelId}`;
  }

  public getRunState(): PipelineRunState {
    return structuredClone(this.runState);
  }

  // 项目进度：从第 1 章起数已有正文的章（正文在＝这一章写完了），第一个空缺章＝当前该写的章。
  // 执行台用它把过时的起始章自动改到该写的那章，作者不用记「上次写到几」。
  public async getProgress(): Promise<{
    lastDoneChapter: number;
    suggestedStartChapter: number;
    doneChapters: number[];
  }> {
    const doneChapters: number[] = [];
    for (let n = 1; n <= 99; n += 1) {
      const rel = `${DRAFTS_REL}/第${String(n).padStart(2, '0')}章.md`;
      const text = await this.readOptional(rel);
      if (!text?.trim()) break;
      doneChapters.push(n);
    }
    return {
      lastDoneChapter: doneChapters.length,
      suggestedStartChapter: firstMissingChapter(doneChapters),
      doneChapters,
    };
  }

  private getApiKeyForConfig(llm: Pick<LlmModelConfig, 'apiKeyEnvVar'>): string {
    if (!isValidApiKeyEnvVar(llm.apiKeyEnvVar)) {
      throw new Error(`MISSING_API_KEY:CUSTOM_LLM_API_KEY`);
    }
    const apiKey = process.env[llm.apiKeyEnvVar]?.trim();
    if (!apiKey) {
      throw new Error(`MISSING_API_KEY:${llm.apiKeyEnvVar}`);
    }
    return apiKey;
  }

  private async invokeGemini(
    llm: LlmModelConfig,
    apiKey: string,
    prompt: string,
    thinkingLevel: PipelineThinkingLevel,
    jsonMode: boolean,
  ): Promise<string> {
    const ai = new GoogleGenAI({
      apiKey,
      httpOptions: {
        headers: {
          'User-Agent': 'aistudio-build',
        },
      },
    });
    const supportsThinking = /^gemini-(2\.5|3|4)/i.test(llm.modelId);
    const res = await ai.models.generateContent({
      model: llm.modelId,
      contents: prompt,
      config: {
        temperature: llm.temperature,
        maxOutputTokens: llm.maxTokens,
        ...(supportsThinking
          ? { thinkingConfig: { thinkingLevel: mapThinkingLevel(thinkingLevel) } }
          : {}),
        ...(jsonMode ? { responseMimeType: 'application/json' } : {}),
      },
    });
    return (res.text ?? '').trim();
  }

  private async invokeOpenAiCompatible(
    llm: LlmModelConfig,
    apiKey: string,
    prompt: string,
    jsonMode: boolean,
    thinkingLevel?: PipelineThinkingLevel,
    attempt = 0,
  ): Promise<string> {
    const safeBaseUrl = await assertPublicHttpsEndpoint(llm.baseUrl, 'openai-compatible');
    const endpoint = safeBaseUrl.endsWith('/chat/completions')
      ? safeBaseUrl
      : `${safeBaseUrl}/chat/completions`;

    // 推理深度按供应商真实下发（探针实测清单见 openAiThinkingParams）
    // 空内容重试时逐级降级：attempt 1 撤 JSON 模式，attempt 2 强制降到 LOW
    // （智谱＝显式关思考，agnes＝不下发 effort——最后一级必须快而稳）
    const degradedJsonMode = attempt >= 1 ? false : jsonMode;
    const { params: thinkingParams, extraMaxTokens } = openAiThinkingParams(
      llm.baseUrl,
      attempt >= 2 ? 'LOW' : thinkingLevel,
    );
    // 思考令牌计入 max_tokens（实测 glm-5.3-flash 默认推理即 14k+ tokens / 33k 字）：
    // 请求预算 = 配置的正文预算 + 思考余量，防止思考吃光预算导致正文为空
    const requestMaxTokens = llm.maxTokens + extraMaxTokens;
    // 推理调用耗时显著变长（实测 glm-5.3-flash 默认推理即 275–280s+）：
    // 90/240 秒都会误杀——放宽为有余量 360 秒、无余量 90 秒
    const requestTimeoutMs = extraMaxTokens > 0 ? 360_000 : 90_000;

    const doRequest = async (useJsonFormat: boolean) => {
      const res = await fetch(endpoint, {
        method: 'POST',
        redirect: 'error',
        signal: AbortSignal.timeout(requestTimeoutMs),
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${apiKey}`,
        },
        body: JSON.stringify({
          model: llm.modelId,
          messages: [
            {
              role: 'system',
              content: '你是专业长篇中文小说编辑与写作引擎，严格遵守用户给定的格式、字数与红线约束。',
            },
            { role: 'user', content: prompt },
          ],
          temperature: llm.temperature,
          max_tokens: requestMaxTokens,
          ...thinkingParams,
          ...(useJsonFormat ? { response_format: { type: 'json_object' } } : {}),
        }),
      });
      return res;
    };

    let res = await doRequest(degradedJsonMode);
    if (res.status === 400 && degradedJsonMode) {
      res = await doRequest(false);
    }

    if (!res.ok) {
      const errBody = await res.text().catch(() => '');
      throw new Error(`HTTP ${res.status} ${errBody.slice(0, 260)}`);
    }

    const data = (await res.json()) as {
      choices?: Array<{
        message?: {
          content?: string | Array<{ text?: string }>;
        };
      }>;
    };
    const rawContent = data.choices?.[0]?.message?.content;
    if (typeof rawContent === 'string') {
      return rawContent.trim();
    }
    if (Array.isArray(rawContent)) {
      return rawContent
        .map((chunk) => (typeof chunk?.text === 'string' ? chunk.text : ''))
        .join('')
        .trim();
    }
    return '';
  }

  private async invokeAnthropic(
    llm: LlmModelConfig,
    apiKey: string,
    prompt: string,
  ): Promise<string> {
    const safeBaseUrl = await assertPublicHttpsEndpoint(llm.baseUrl, 'anthropic');
    const endpoint = safeBaseUrl.endsWith('/messages')
      ? safeBaseUrl
      : `${safeBaseUrl}/messages`;

    const res = await fetch(endpoint, {
      method: 'POST',
      redirect: 'error',
      signal: AbortSignal.timeout(90_000),
      headers: {
        'Content-Type': 'application/json',
        'x-api-key': apiKey,
        'anthropic-version': '2023-06-01',
      },
      body: JSON.stringify({
        model: llm.modelId,
        max_tokens: llm.maxTokens,
        temperature: llm.temperature,
        messages: [{ role: 'user', content: prompt }],
      }),
    });

    if (!res.ok) {
      const errBody = await res.text().catch(() => '');
      throw new Error(`HTTP ${res.status} ${errBody.slice(0, 260)}`);
    }

    const data = (await res.json()) as {
      content?: Array<{ type?: string; text?: string }>;
    };
    return (data.content ?? [])
      .filter((block) => block.type === 'text' && typeof block.text === 'string')
      .map((block) => block.text ?? '')
      .join('\n')
      .trim();
  }

  private async callModel(
    llm: LlmModelConfig,
    prompt: string,
    thinkingLevel: PipelineThinkingLevel,
    jsonMode = false,
  ): Promise<string> {
    const apiKey = this.getApiKeyForConfig(llm);
    let lastErr: unknown;
    for (let attempt = 0; attempt < 3; attempt += 1) {
      try {
        let text = '';
        if (llm.provider === 'gemini') {
          text = await this.invokeGemini(llm, apiKey, prompt, thinkingLevel, jsonMode);
        } else if (llm.provider === 'anthropic') {
          text = await this.invokeAnthropic(llm, apiKey, prompt);
        } else {
          text = await this.invokeOpenAiCompatible(
            llm,
            apiKey,
            prompt,
            jsonMode,
            thinkingLevel,
            attempt,
          );
        }
        if (!text) {
          throw new Error('模型返回空内容');
        }
        return text;
      } catch (err) {
        lastErr = err;
        const msg = err instanceof Error ? err.message : String(err ?? '');
        const nonRetryable =
          msg.startsWith('MISSING_API_KEY:') ||
          msg.startsWith('INVALID_BASE_URL:') ||
          msg.includes('API_KEY_INVALID') ||
          msg.includes('PERMISSION_DENIED') ||
          msg.includes('NOT_FOUND') ||
          msg.includes('RESOURCE_EXHAUSTED') ||
          msg.includes('400') ||
          msg.includes('401') ||
          msg.includes('403') ||
          msg.includes('404');
        if (nonRetryable || attempt === 2) {
          throw err;
        }
        await new Promise((r) => setTimeout(r, 800 * (attempt + 1)));
      }
    }
    throw lastErr;
  }

  public async testConnection(
    overrideConfig?: Partial<PipelineRunnerConfig> & { profileId?: string },
    secret?: { apiKey?: string },
  ): Promise<{
    ok: true;
    modelLabel: string;
    latencyMs: number;
    replyPreview: string;
  }> {
    const baseConfig = await this.loadConfig();
    let llm: LlmModelConfig;
    if (overrideConfig?.profileId) {
      llm = resolveProfileById(baseConfig, overrideConfig.profileId);
    } else if (overrideConfig?.llm && !Array.isArray(overrideConfig.llmProfiles)) {
      llm = normalizeLlmConfig(overrideConfig.llm);
    } else {
      const merged = normalizeRunnerConfig(
        overrideConfig ? { ...baseConfig, ...overrideConfig } : baseConfig,
      );
      llm = resolveProfileById(merged, merged.activeProfileId);
    }
    if (llm.provider !== 'gemini') {
      await assertPublicHttpsEndpoint(llm.baseUrl, llm.provider);
    }
    const typedKey = secret?.apiKey?.trim() ?? '';
    const apiKey = typedKey || this.getApiKeyForConfig(llm);
    const started = Date.now();
    const reply =
      llm.provider === 'gemini'
        ? await this.invokeGemini(llm, apiKey, '请仅回复：OK', 'LOW', false)
        : llm.provider === 'anthropic'
          ? await this.invokeAnthropic(llm, apiKey, '请仅回复：OK')
          : await this.invokeOpenAiCompatible(llm, apiKey, '请仅回复：OK', false);
    if (!reply) {
      throw new Error('接口连接成功但模型返回空内容');
    }
    return {
      ok: true,
      modelLabel: this.getModelLabel(llm),
      latencyMs: Date.now() - started,
      replyPreview: reply.slice(0, 60),
    };
  }

  public async listProviderModels(params: {
    provider: LlmProviderType;
    baseUrl: string;
    apiKeyEnvVar: LlmModelConfig['apiKeyEnvVar'];
  }): Promise<string[]> {
    const apiKey = this.getApiKeyForConfig({ apiKeyEnvVar: params.apiKeyEnvVar });
    const base =
      params.provider === 'gemini'
        ? 'https://generativelanguage.googleapis.com'
        : await assertPublicHttpsEndpoint(params.baseUrl, params.provider);

    let url = '';
    const headers: Record<string, string> = {};
    if (params.provider === 'gemini') {
      url = `${base.replace(/\/+$/, '')}/v1beta/models?key=${encodeURIComponent(apiKey)}`;
      await assertPublicHttpsEndpoint('https://generativelanguage.googleapis.com', 'gemini');
    } else if (params.provider === 'anthropic') {
      const clean = base.replace(/\/+$/, '');
      url = /\/models$/.test(clean) ? clean : `${clean}/models`;
      headers['x-api-key'] = apiKey;
      headers['anthropic-version'] = '2023-06-01';
    } else {
      const clean = base.replace(/\/+$/, '');
      url = /\/models$/.test(clean) ? clean : `${clean}/models`;
      headers.Authorization = `Bearer ${apiKey}`;
    }

    const res = await fetch(url, {
      headers,
      redirect: 'error',
      signal: AbortSignal.timeout(25_000),
    });
    if (!res.ok) {
      const detail = (await res.text().catch(() => '')).slice(0, 200);
      throw new Error(
        `获取模型清单失败（HTTP ${res.status}）${detail ? `：${detail}` : ''}`,
      );
    }

    const raw = (await res.json().catch(() => null)) as
      | { models?: unknown; data?: unknown }
      | null;
    const ids: string[] = [];
    const pushId = (value: unknown) => {
      if (typeof value !== 'string') return;
      const id = value.replace(/^models\//, '').trim();
      if (!id || /embedding|aqa/i.test(id) || ids.includes(id)) return;
      ids.push(id);
    };
    if (Array.isArray(raw?.models)) {
      for (const item of raw.models) {
        const entry = item as Record<string, unknown>;
        pushId(entry.id ?? entry.name);
      }
    } else if (Array.isArray(raw?.data)) {
      for (const item of raw.data) {
        const entry = item as Record<string, unknown>;
        pushId(entry.id ?? entry.name);
      }
    }
    if (ids.length === 0) {
      throw new Error('接口未返回任何可用模型 ID');
    }
    return ids.slice(0, 200);
  }

  private abs(rel: string): string {
    return path.join(this.repoRoot, rel);
  }

  private async readOptional(rel: string): Promise<string> {
    try {
      return await fs.readFile(this.abs(rel), 'utf-8');
    } catch {
      return '';
    }
  }

  private async runPython(args: string[]) {
    try {
      const { stdout, stderr } = await execFileAsync('python3', args, {
        cwd: this.repoRoot,
        timeout: 20000,
        maxBuffer: 1024 * 1024,
      });
      return { exitCode: 0, output: (stdout || stderr).trim() };
    } catch (err: unknown) {
      const e = err as { code?: number; stdout?: string; stderr?: string; message?: string };
      return {
        exitCode: typeof e.code === 'number' ? e.code : 1,
        output: (e.stdout || e.stderr || e.message || '').trim(),
      };
    }
  }

  public async loadConfig(): Promise<PipelineRunnerConfig> {
    const raw = await this.readOptional(RUNNER_CONFIG_REL);
    const draftFiles = await fs.readdir(this.abs(DRAFTS_REL)).catch(() => []);
    const nums = draftFiles
      .map((f) => f.match(/^第(\d{2})章\.md$/)?.[1])
      .filter((n): n is string => Boolean(n))
      .map((n) => Number(n));
    const nextChapter = nums.length > 0 ? Math.min(99, Math.max(...nums) + 1) : 12;

    if (!raw) {
      return normalizeRunnerConfig(
        { ...DEFAULT_RUNNER_CONFIG, startChapter: nextChapter, endChapter: Math.min(99, nextChapter + 3) },
        nextChapter,
      );
    }
    try {
      const parsed = JSON.parse(raw) as Partial<PipelineRunnerConfig>;
      return normalizeRunnerConfig(parsed, nextChapter);
    } catch {
      return normalizeRunnerConfig(DEFAULT_RUNNER_CONFIG, nextChapter);
    }
  }

  public async saveConfig(raw: Partial<PipelineRunnerConfig>): Promise<PipelineRunnerConfig> {
    const current = await this.loadConfig();
    const hasProfilesOverride = Array.isArray(raw.llmProfiles) && raw.llmProfiles.length > 0;

    const rawInput: Partial<PipelineRunnerConfig> = {
      ...current,
      ...raw,
      llmProfiles: hasProfilesOverride ? raw.llmProfiles : current.llmProfiles,
      activeProfileId: raw.activeProfileId ?? current.activeProfileId,
    };
    if (raw.llm && !hasProfilesOverride && !raw.activeProfileId) {
      rawInput.llmProfiles = current.llmProfiles.map((p) =>
        p.id === current.activeProfileId ? { ...p, ...raw.llm } : p,
      );
    }

    const merged = normalizeRunnerConfig(rawInput, current.startChapter);
    for (const profile of merged.llmProfiles) {
      if (!profile.name.trim()) {
        throw new Error('请为每个模型写手档案填写名称。');
      }
      if (!profile.modelId.trim()) {
        throw new Error(`模型「${profile.name}」未填写模型 ID（如 glm-5.4 / deepseek-chat / gpt-4o）。`);
      }
      if (profile.provider !== 'gemini') {
        const urlCheck = validateLlmBaseUrl(profile.baseUrl, profile.provider);
        if (!urlCheck.ok) {
          throw new Error(`模型「${profile.name}」接口地址无效：${urlCheck.error}`);
        }
        profile.baseUrl = urlCheck.normalized;
      }
    }
    const syncedActive = resolveProfileById(merged, merged.activeProfileId);
    merged.llm = {
      provider: syncedActive.provider,
      presetId: syncedActive.presetId,
      modelId: syncedActive.modelId,
      baseUrl: syncedActive.baseUrl,
      apiKeyEnvVar: syncedActive.apiKeyEnvVar,
      temperature: syncedActive.temperature,
      maxTokens: syncedActive.maxTokens,
    };

    await fs.mkdir(path.dirname(this.abs(RUNNER_CONFIG_REL)), { recursive: true });
    await fs.writeFile(
      this.abs(RUNNER_CONFIG_REL),
      `${JSON.stringify(merged, null, 2)}\n`,
      'utf-8',
    );
    return merged;
  }

  public cancelRun(): PipelineRunState {
    if (this.runState.status === 'running') {
      this.cancelRequested = true;
      this.runState.currentStage = '正在当前步骤结束后停止…';
    }
    return this.getRunState();
  }

  public async startRun(overrideConfig?: Partial<PipelineRunnerConfig>): Promise<PipelineRunState> {
    if (this.runState.status === 'running') {
      throw new Error('流水线任务正在运行中，请等待当前章节完成或先停止任务。');
    }

    const config = overrideConfig
      ? await this.saveConfig(overrideConfig)
      : await this.loadConfig();

    // 启动前逐个模型步骤做密钥与端点预检（12 步各自可能用不同供应商）
    const checkedUrls = new Set<string>();
    for (const step of MODEL_STEP_CATALOG) {
      const resolved = resolveStepLlm(config, step.id);
      if (!resolved) throw new Error(`未知模型步骤：${step.id}`);
      const prof = resolved.llm;
      if (!this.isProviderConfigured(prof)) {
        throw new Error(
          formatLlmErrorMessage(new Error(`MISSING_API_KEY:${prof.apiKeyEnvVar}`)),
        );
      }
      if (prof.provider !== 'gemini' && !checkedUrls.has(prof.baseUrl)) {
        await assertPublicHttpsEndpoint(prof.baseUrl, prof.provider);
        checkedUrls.add(prof.baseUrl);
      }
    }

    // 「重出卡章号」是一次性指令：预检通过、本批确定启动即消费，清掉存量——
    // 免得返工重启或下一批静默重出，把人工修好的卡覆盖掉
    if (config.recardChapter !== 0) {
      await this.saveConfig({ recardChapter: 0 });
    }

    const chapterNums = buildChapterRange(config.startChapter, config.endChapter);
    this.cancelRequested = false;
    this.runState = {
      runId: `run-${Date.now()}`,
      status: 'running',
      currentChapter: chapterNums[0] ?? null,
      currentStage: '准备启动单章隔离流水线',
      startedAt: new Date().toISOString(),
      chapters: chapterNums.map((num) => ({
        chapterNum: num,
        title: `第 ${num} 章`,
        status: 'pending',
        stage: '排队等待',
      })),
    };

    this.activePromise = this.executeBatch(config).catch((err) => {
      this.runState.status = 'failed';
      this.runState.error = formatLlmErrorMessage(err);
      this.runState.finishedAt = new Date().toISOString();
    });

    return this.getRunState();
  }

  private updateChapterRecord(chapterNum: string, patch: Partial<ChapterRunRecord>) {
    const idx = this.runState.chapters.findIndex((c) => c.chapterNum === chapterNum);
    if (idx !== -1) {
      this.runState.chapters[idx] = { ...this.runState.chapters[idx], ...patch };
    }
  }

  private async backupExistingFile(
    rel: string,
    modelId: string,
  ): Promise<string | undefined> {
    const existing = await this.readOptional(rel);
    if (!existing.trim()) return undefined;
    const baseName = path.basename(rel, '.md').replace(/[^\w\u4e00-\u9fff-]+/g, '_');
    const kind = rel.includes('章节卡') ? 'card' : 'draft';
    const safeModel = modelId.replace(/[^a-zA-Z0-9._-]+/g, '_').slice(0, 40) || 'model';
    const stamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19);
    const snapRel = `${HISTORY_REL}/${kind}_${baseName}.${safeModel}.${stamp}.md`;
    await fs.mkdir(this.abs(HISTORY_REL), { recursive: true });
    await fs.writeFile(this.abs(snapRel), existing, 'utf-8');
    return snapRel;
  }

  private extractPovFromCard(
    cardMarkdown: string,
    allCharacterNames: string[],
  ): string {
    const lines = cardMarkdown.split(/\r?\n/);
    for (const line of lines) {
      if ((line.includes('视角') || /pov/i.test(line)) && line.includes('——')) {
        const candidate = line.replace(/^[-\s*]+/, '').split('——')[0]?.trim();
        if (candidate) return candidate;
      }
    }
    return allCharacterNames.includes('孙可可')
      ? '孙可可'
      : (allCharacterNames[0] ?? '孙可可');
  }

  private async syncCardArtifactToPlanningState(
    cardMarkdown: string,
    stateObj: {
      plan_version?: number;
      facts?: Array<{ fact_id: string; claim: string; source_ref?: string; status?: string }>;
      artifacts?: Array<Record<string, unknown>>;
    },
    num: string,
    numInt: number,
  ): Promise<void> {
    const artId = `chapter-card-${num}`;
    const artifacts = Array.isArray(stateObj.artifacts) ? stateObj.artifacts : [];
    const marker = cardMarkdown.match(/<!--\s*planning-dependencies:\s*([\s\S]*?)\s*-->/);
    let artEntry: Record<string, unknown> = {
      artifact_id: artId,
      chapter: num,
      plan_version: stateObj.plan_version ?? 2,
      status: 'active',
      dependencies_complete: true,
      fact_dependencies:
        numInt > 1
          ? [{ fact_id: `F${String(numInt - 1).padStart(3, '0')}`, relation: 'requires' }]
          : [],
      dependency_audit: {
        start_state: true,
        core_events: true,
        redlines: true,
        end_state: true,
        reviewed_by: 'novel-chapter-planner',
        source_ref: `outline/第一卷规划.md 拍 ${numInt}`,
      },
    };
    if (marker?.[1]) {
      try {
        const meta = JSON.parse(marker[1]) as Record<string, unknown>;
        artEntry = {
          artifact_id: String(meta.artifact_id || artId),
          chapter: String(meta.chapter || num),
          plan_version:
            typeof meta.plan_version === 'number'
              ? meta.plan_version
              : (stateObj.plan_version ?? 2),
          status: 'active',
          dependencies_complete: meta.dependencies_complete === true,
          fact_dependencies: Array.isArray(meta.fact_dependencies)
            ? meta.fact_dependencies
            : [],
          dependency_audit:
            meta.dependency_audit && typeof meta.dependency_audit === 'object'
              ? meta.dependency_audit
              : artEntry.dependency_audit,
        };
      } catch {
        // fallback to default entry
      }
    }
    const existingArtIdx = artifacts.findIndex(
      (a) => a.artifact_id === artEntry.artifact_id,
    );
    if (existingArtIdx !== -1) {
      artifacts[existingArtIdx] = artEntry;
    } else {
      artifacts.push(artEntry);
    }
    stateObj.artifacts = artifacts;
    await fs.writeFile(
      this.abs(PLANNING_STATE_REL),
      `${JSON.stringify(stateObj, null, 2)}\n`,
      'utf-8',
    );
  }

  private async runFourCardChecks(params: {
    cardRel: string;
    kwRel: string;
    num: string;
    forbidNames: string[];
    allCharacterNames: string[];
    stateObj: {
      plan_version?: number;
      facts?: Array<{ fact_id: string; claim: string; source_ref?: string; status?: string }>;
      artifacts?: Array<Record<string, unknown>>;
    };
    numInt: number;
  }): Promise<{ rc: number; cardMarkdown: string; summaryNote: string }> {
    const { cardRel, kwRel, num, forbidNames, allCharacterNames, stateObj, numInt } =
      params;

    await this.runPython([
      'system/review/prefill_card_constants.py',
      cardRel,
      '--config',
      CONFIG_REL,
    ]);
    const cardMarkdown = await fs.readFile(this.abs(cardRel), 'utf-8');

    // Sync absent keywords file from ## 出场
    const absentMatches: string[] = [];
    const absentLine = cardMarkdown
      .split(/\r?\n/)
      .find((l) => l.includes('不出场'));
    if (absentLine) {
      for (const name of allCharacterNames) {
        if (absentLine.includes(name)) absentMatches.push(name);
      }
    }
    await fs.mkdir(path.dirname(this.abs(kwRel)), { recursive: true });
    await fs.writeFile(
      this.abs(kwRel),
      absentMatches.length > 0 ? `${absentMatches.join('\n')}\n` : '',
      'utf-8',
    );

    await this.syncCardArtifactToPlanningState(cardMarkdown, stateObj, num, numInt);

    const dispatchRes = await this.runPython([
      'system/review/check_dispatch.py',
      '--config',
      CONFIG_REL,
      '--retired',
      forbidNames.join(','),
      cardRel,
    ]);
    const depsRes = await this.runPython([
      'system/review/check_planning_dependencies.py',
      '--state',
      PLANNING_STATE_REL,
      '--card',
      cardRel,
      '--chapter',
      num,
    ]);
    const kwRes = await this.runPython([
      'system/review/check_keywords_vs_card.py',
      cardRel,
      kwRel,
    ]);

    const worstRc = Math.max(dispatchRes.exitCode, depsRes.exitCode, kwRes.exitCode);
    const note = `四道卡检：dispatch=${dispatchRes.exitCode}, deps=${depsRes.exitCode}, keywords=${kwRes.exitCode}`;
    return { rc: worstRc, cardMarkdown, summaryNote: note };
  }

  private async runDraftDiagnostics(params: {
    draftRel: string;
    prevDraftRel?: string;
    presentNames: string[];
    povName: string;
    allCharacterNames: string[];
    hasObjects: boolean;
  }): Promise<string[]> {
    const notes: string[] = [];
    const { draftRel, prevDraftRel, presentNames, povName, allCharacterNames, hasObjects } =
      params;

    const namesArg = (
      presentNames.length > 0 ? presentNames : allCharacterNames.slice(0, 5)
    ).join(',');
    const priorArg = allCharacterNames.filter((n) => n !== povName).join(',');
    const povRes = await this.runPython([
      'system/review/check_pov_order.py',
      draftRel,
      '--names',
      namesArg,
      '--pov',
      povName,
      ...(priorArg ? ['--prior-introduced', priorArg] : []),
      '--json',
    ]);
    try {
      const parsed = JSON.parse(povRes.output) as Record<
        string,
        { hits?: Array<{ name?: string; line?: number }> }
      >;
      const firstKey = Object.keys(parsed)[0];
      const hits = firstKey ? (parsed[firstKey]?.hits ?? []) : [];
      notes.push(
        hits.length > 0
          ? `POV命名时序：${hits.length} 处早于自报候选（${hits.map((h) => `${h.name}@L${h.line}`).slice(0, 3).join('、')}）`
          : 'POV命名时序：无抢名候选',
      );
    } catch {
      notes.push(`POV命名时序：已复核 (rc=${povRes.exitCode})`);
    }

    const dlgRes = await this.runPython([
      'system/review/check_dialogue_shape.py',
      draftRel,
      '--json',
    ]);
    try {
      const parsed = JSON.parse(dlgRes.output) as Array<{
        rounds?: number;
        lube_count?: number;
        polite_count?: number;
        candidate?: boolean;
        telegram_runs?: unknown[];
        echo?: unknown[];
      }>;
      const item = parsed[0];
      if (item && typeof item.rounds === 'number') {
        const extra: string[] = [];
        if (item.telegram_runs?.length) extra.push(`电报串${item.telegram_runs.length}段`);
        if (item.echo?.length) extra.push(`回声${item.echo.length}处`);
        if (item.candidate) extra.push('0润滑0礼貌候选（需人工判是否豁免）');
        notes.push(
          `对话形状：${item.rounds}轮｜润滑${item.lube_count ?? 0}｜礼貌${item.polite_count ?? 0}${extra.length ? `（${extra.join('；')}）` : ''}`,
        );
      }
    } catch {
      notes.push(`对话形状：rc=${dlgRes.exitCode}`);
    }

    if (hasObjects) {
      const objRes = await this.runPython([
        'system/review/check_object_state.py',
        draftRel,
        '--ledger',
        OBJECT_LEDGER_REL,
        '--json',
      ]);
      try {
        const parsed = JSON.parse(objRes.output) as {
          total?: number;
          report?: Array<{
            hits?: Array<{ object?: string; line?: number; verbs?: string[] }>;
          }>;
        };
        const hits = parsed.report?.[0]?.hits ?? [];
        notes.push(
          hits.length > 0
            ? `物件流转候选：${hits.length} 处（${hits.map((h) => `${h.object}@L${h.line}`).slice(0, 4).join('、')}）`
            : '物件流转候选：本章未触发状态转移动词',
        );
      } catch {
        notes.push(`物件流转定位：rc=${objRes.exitCode}`);
      }
    }

    if (prevDraftRel) {
      const seamRes = await this.runPython([
        'system/review/check_chapter_seam.py',
        prevDraftRel,
        draftRel,
        '--roster',
        allCharacterNames.join(','),
        '--json',
      ]);
      try {
        const parsed = JSON.parse(seamRes.output) as {
          replay?: {
            shared_gram_count?: number;
            head_coverage?: number;
            candidate?: boolean;
            examples?: string[];
          };
          offstage?: Array<{ name?: string }>;
          time_anchors?: { prev_tail?: string[]; current_head?: string[] };
        };
        const parts: string[] = [];
        const r = parsed.replay;
        if (r && typeof r.shared_gram_count === 'number') {
          parts.push(
            r.candidate
              ? `重演候选：共享${r.shared_gram_count}个4字串（覆盖${((r.head_coverage ?? 0) * 100).toFixed(1)}%${r.examples?.length ? `，如${r.examples.slice(0, 4).join('、')}` : ''}，人工判收）`
              : `重演候选：共享${r.shared_gram_count}个4字串（低于阈值）`,
          );
        }
        if (parsed.offstage && parsed.offstage.length > 0) {
          parts.push(
            `画外人物候选：${parsed.offstage.map((h) => h.name ?? '?').join('、')}（上章结尾清点未出现，人工判收）`,
          );
        }
        const anchors = parsed.time_anchors;
        if (anchors) {
          parts.push(
            `时间锚：上章[${(anchors.prev_tail ?? []).join('/') || '—'}]本章[${(anchors.current_head ?? []).join('/') || '—'}]`,
          );
        }
        if (parts.length > 0) {
          notes.push(`章间接缝：${parts.join('｜')}`);
        }
      } catch {
        notes.push(`章间接缝：已复核 (rc=${seamRes.exitCode})`);
      }
    }

    return notes;
  }

  private async updateStatusDocument(
    num: string,
    chapterTitle: string,
    passed: boolean,
  ): Promise<void> {
    const raw = await this.readOptional(STATUS_REL);
    if (!raw.trim()) return;
    const today = new Date().toISOString().slice(0, 10);
    const cleanTitle = chapterTitle.replace(/^第\d+章[\s　]*/, '').trim() || chapterTitle;
    let updated = raw.replace(
      /^> 最后更新：.*$/m,
      `> 最后更新：${today}（自动流水线已完成第 ${num} 章《${cleanTitle}》${passed ? '并通过全套机检' : '，机检待人工复核'}。）`,
    );
    updated = updated.replace(
      /^- \*\*已完成\*\*：.*$/m,
      `- **已完成**：第 ${num} 章《${cleanTitle}》出卡、卡面自省、正文热写、写后反省及联动机检（状态：${passed ? 'PASS' : '待复核'}）。`,
    );
    if (updated !== raw) {
      await fs.writeFile(this.abs(STATUS_REL), updated, 'utf-8');
    }
  }

  private async executeBatch(config: PipelineRunnerConfig): Promise<void> {
    // 逐步骤真源：每个模型步骤按写作方案里自己那行执行（模型/温度/上限/深度）
    const stepCall = (stepId: string) => {
      const resolved = resolveStepLlm(config, stepId);
      if (!resolved) throw new Error(`未知模型步骤：${stepId}`);
      return { llm: resolved.llm, thinking: resolved.thinking };
    };
    const arcCall = stepCall('arc-calibrate');
    const cardGenCall = stepCall('card-generate');
    const cardSelfCall = stepCall('card-self-review');
    const cardFixCall = stepCall('card-revise');
    const writeCall = stepCall('draft-write');
    const rethinkCall = stepCall('draft-rethink');
    const reviseCall = stepCall('draft-revise');
    const retryCall = stepCall('draft-verify-retry');
    const blindCall = stepCall('review-blind');
    const factsCall = stepCall('fact-summary');
    const objectsCall = stepCall('object-ledger');
    const stateChangeCall = stepCall('state-change');

    const cfgRaw = await this.readOptional(CONFIG_REL);
    const pipelineCfg = cfgRaw ? (JSON.parse(cfgRaw) as Record<string, unknown>) : {};
    const forbidNames = String(pipelineCfg.forbid_names ?? '')
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);
    const charMin = typeof pipelineCfg.char_min === 'number' ? pipelineCfg.char_min : 2000;
    const charMax = typeof pipelineCfg.char_max === 'number' ? pipelineCfg.char_max : 5200;
    const effectiveTargetWordRange = resolveProjectWordRange(
      pipelineCfg.target_word_range,
      config.targetWordRange,
    );

    const charFiles = (await fs.readdir(this.abs(CHARS_REL)).catch(() => []))
      .filter((f) => f.endsWith('.md') && f !== 'README.md')
      .sort();
    const allCharacterNames = charFiles.map((f) => f.replace(/\.md$/, ''));

    let cachedArcMemo = '';

    for (const num of buildChapterRange(config.startChapter, config.endChapter)) {
      if (this.cancelRequested) {
        this.runState.status = 'cancelled';
        this.runState.currentStage = '已按请求停止后续章节';
        this.runState.finishedAt = new Date().toISOString();
        return;
      }

      const numInt = Number(num);
      this.runState.currentChapter = num;
      this.updateChapterRecord(num, {
        status: 'running',
        startedAt: new Date().toISOString(),
        stage: '检查幕间巡检节点',
      });

      const stateRaw = await this.readOptional(PLANNING_STATE_REL);
      const stateObj = (stateRaw ? JSON.parse(stateRaw) : {}) as {
        last_arc_checkpoint_chapter?: number;
        arc_checkpoint_interval?: number;
        last_arc_memo?: string;
        facts?: Array<{ fact_id: string; claim: string; source_ref?: string; status?: string }>;
        artifacts?: Array<Record<string, unknown>>;
      };
      if (!cachedArcMemo && typeof stateObj.last_arc_memo === 'string' && stateObj.last_arc_memo.trim()) {
        cachedArcMemo = stateObj.last_arc_memo.trim();
      }
      const diagnosticNotes: string[] = [];

      const emRaw = await this.readOptional(EMERGENCE_REL);
      const emEntries = emRaw
        ? ((JSON.parse(emRaw) as { entries?: Array<Record<string, unknown>> }).entries ?? [])
        : [];
      const pendingEm = emEntries.filter(
        (e) => !['accepted', 'rejected', 'resolved', 'closed'].includes(String(e.status ?? 'pending').toLowerCase()),
      ).length;

      const cpCheck = evaluateArcCheckpoint({
        latestChapter: numInt,
        lastCheckpointChapter: stateObj.last_arc_checkpoint_chapter ?? 0,
        interval: stateObj.arc_checkpoint_interval ?? 4,
        pendingEmergences: pendingEm,
      });

      let calibratedThisChapter = false;
      const effectiveArcPolicy =
        config.workMode === 'standalone' && config.arcCheckpointPolicy === 'pause'
          ? 'auto-calibrate'
          : config.arcCheckpointPolicy;
      if (cpCheck.due && effectiveArcPolicy !== 'ignore') {
        if (effectiveArcPolicy === 'pause') {
          this.updateChapterRecord(num, {
            status: 'paused',
            stage: '到达幕间巡检节点，等待确认',
          });
          this.runState.status = 'paused';
          this.runState.pauseReason = `第 ${num} 章前触发「幕间五问巡检」（${cpCheck.message}），请完成人工校准并推进基线后继续。`;
          this.runState.finishedAt = new Date().toISOString();
          return;
        }

        // Stage 1: 幕间校准（arc-calibrate，按方案该步骤的模型/参数执行）
        this.runState.currentStage = `第 ${num} 章前自动执行幕间五问巡检（${arcCall.llm.modelId}）`;
        this.updateChapterRecord(num, { stage: '自动跑幕间五问巡检' });
        const planText = await this.readOptional(PLAN_REL);
        const recentFacts = (stateObj.facts ?? [])
          .slice(-5)
          .map((f) => `- ${f.fact_id}: ${f.claim}`)
          .join('\n');
        const arcPrompt = buildArcCalibrationPrompt({
          chapterNum: num,
          questions: ARC_CHECKPOINT_QUESTIONS,
          recentSummaries: recentFacts || '（暂无历史事实记录）',
          volumePlanText: planText.slice(0, 4500),
          lastCheckpointChapter: cpCheck.lastCheckpointChapter,
        });
        const arcResText = await this.callModel(arcCall.llm, arcPrompt, arcCall.thinking, true);
        const parsedArc = parseArcMemoJson(arcResText);
        if (parsedArc.memo) {
          cachedArcMemo = parsedArc.memo;
          stateObj.last_arc_memo = cachedArcMemo;
        }
        diagnosticNotes.push(parsedArc.note);
        stateObj.last_arc_checkpoint_chapter = Math.max(0, numInt - 1);
        await fs.writeFile(
          this.abs(PLANNING_STATE_REL),
          `${JSON.stringify(stateObj, null, 2)}\n`,
          'utf-8',
        );
        calibratedThisChapter = true;
      }

      const prevNumStr = String(Math.max(1, numInt - 1)).padStart(2, '0');
      const prevDraftRel = numInt > 1 ? `${DRAFTS_REL}/第${prevNumStr}章.md` : undefined;
      const prevDraft = prevDraftRel ? await this.readOptional(prevDraftRel) : '';
      const worldAnchorText = await this.readOptional(WORLD_REL);
      const planText = await this.readOptional(PLAN_REL);
      const beats = parseVolumeOneBeats(planText);
      const targetBeat = beats.find((b) => b.beat === numInt);
      const beatHint = targetBeat
        ? `拍 ${targetBeat.beat}（${targetBeat.title}）：${targetBeat.summary}｜发动机：${targetBeat.engine}｜承重拍点：${targetBeat.weightPoint}`
        : `第 ${num} 章（请紧扣《第一卷规划》上下拍点自然延展）`;
      const nextBeat = beats.find((b) => b.beat === numInt + 1);
      const nextBeatHint = nextBeat
        ? `下一拍 ${nextBeat.beat}（${nextBeat.title}）：${nextBeat.summary}｜承重拍点：${nextBeat.weightPoint}`
        : '（暂无明确下一拍摘要）';

      const objectsRaw = await this.readOptional(OBJECT_LEDGER_REL);
      let activeObjects = normalizeObjectLedger(
        objectsRaw ? JSON.parse(objectsRaw) : [],
      );
      const activeObjectsSummary = formatObjectLedgerForPrompt(activeObjects);

      const cardRel = `${CARDS_REL}/第${num}章.md`;
      const kwRel = `${KEYWORDS_REL}/第${num}章.txt`;
      const draftRel = `${DRAFTS_REL}/第${num}章.md`;

      // Stage 2: 出卡 + 卡检 + 卡面自省（card-generate / card-self-review / card-revise 各按方案执行）
      let cardMarkdown = await this.readOptional(cardRel);
      let cardCheckRc: number | undefined;
      let cardSelfReviewed = false;
      let cardRevised = false;
      let snapshotPath: string | undefined;

      // 「重出卡章号」：按卡写正文模式下，指定章无视已有卡强制重出
      const forceRecard = config.recardChapter === numInt;
      if (config.mode === 'full' || config.mode === 'card-only' || !cardMarkdown.trim() || forceRecard) {
        if (config.backupBeforeOverwrite) {
          snapshotPath = (await this.backupExistingFile(cardRel, cardGenCall.llm.modelId)) ?? snapshotPath;
        }
        this.runState.currentStage = `第 ${num} 章：生成章节卡（${cardGenCall.llm.modelId}）`;
        this.updateChapterRecord(num, { stage: '生成章节卡' });
        const recentFacts = (stateObj.facts ?? []).filter(
          (f) => f.status === 'accepted_fact' || f.status === 'accepted_interpretation',
        );
        const prevFact = recentFacts[recentFacts.length - 1]?.claim ?? '承接上一章末尾状态';
        const priorFactIds = recentFacts.slice(-2).map((f) => f.fact_id);
        // 出卡时卡还没生成：在场人物从上一章正文与本章拍点推（与写正文同款提取器），推不出则喂全量人物卡
        const cardTimePresent = extractPresentCharacters(
          `${prevDraft}\n${beatHint}`,
          allCharacterNames,
        );
        const cardProfileBlocks = await Promise.all(
          (cardTimePresent.length > 0 ? cardTimePresent : allCharacterNames).map(
            async (name) => {
              const p = await this.readOptional(`${CHARS_REL}/${name}.md`);
              return p ? p.trim() : '';
            },
          ),
        );
        // 近几章脉络：读前 4 章已有卡的开头（标题＋场景发动机），让规划师看得见最近几步棋
        const recentBriefs: string[] = [];
        for (let back = Math.min(4, numInt - 1); back >= 1; back--) {
          const n = numInt - back;
          const brief = await this.readOptional(
            `${CARDS_REL}/第${String(n).padStart(2, '0')}章.md`,
          );
          if (!brief?.trim()) continue;
          const lines = brief.split(/\r?\n/);
          const titleLine =
            lines.find((l) => l.startsWith('# '))?.replace(/^#\s*/, '').trim() ??
            `第${n}章`;
          const engineRaw =
            lines.find((l) => l.includes('场景发动机'))?.replace(/^>\s*/, '').trim() ?? '';
          const engine = engineRaw.length > 80 ? `${engineRaw.slice(0, 80)}…` : engineRaw;
          recentBriefs.push(`- ${titleLine}${engine ? `｜${engine}` : ''}`);
        }
        const cardPrompt = buildCardGenerationPrompt({
          chapterNum: num,
          beatHint,
          prevFactSummary: prevFact,
          prevChapterEnding: prevDraft.slice(-1400) || '（无前章内容）',
          worldAnchorSnippet: worldAnchorText,
          forbidNames,
          arcMemo: cachedArcMemo,
          allCharacterNames,
          characterProfiles: cardProfileBlocks.filter(Boolean).join('\n\n'),
          recentChapterBriefs: recentBriefs.join('\n'),
          priorFactIds,
          activeObjectsSummary,
        });
        cardMarkdown = await this.callModel(cardGenCall.llm, cardPrompt, cardGenCall.thinking);
        await fs.mkdir(path.dirname(this.abs(cardRel)), { recursive: true });
        await fs.writeFile(this.abs(cardRel), `${cardMarkdown.trim()}\n`, 'utf-8');

        const firstCheck = await this.runFourCardChecks({
          cardRel,
          kwRel,
          num,
          forbidNames,
          allCharacterNames,
          stateObj,
          numInt,
        });
        cardMarkdown = firstCheck.cardMarkdown;
        cardCheckRc = firstCheck.rc;
        diagnosticNotes.push(firstCheck.summaryNote);

        // 卡面自省六项（永远执行）
        this.runState.currentStage = `第 ${num} 章：卡面自省五问（${cardSelfCall.llm.modelId}）`;
        this.updateChapterRecord(num, { stage: '卡面自省五问' });
        const selfRevRaw = await this.callModel(
          cardSelfCall.llm,
          buildCardSelfReviewPrompt({
            chapterNum: num,
            cardMarkdown,
            prevChapterEnding: prevDraft.slice(-1400) || '（无前章内容）',
            nextBeatHint,
            activeObjectsSummary,
          }),
          cardSelfCall.thinking,
          true,
        );
        const parsedCardRev = parseRethinkJson(selfRevRaw);
        cardSelfReviewed = true;
        diagnosticNotes.push(`卡面自省：${parsedCardRev.summary}`);

        if (parsedCardRev.needsRevise) {
          this.runState.currentStage = `第 ${num} 章：按自省修补章节卡`;
          this.updateChapterRecord(num, { stage: '修补章节卡并复检' });
          cardMarkdown = await this.callModel(
            cardFixCall.llm,
            buildCardRevisePrompt({
              chapterNum: num,
              cardMarkdown,
              issues: parsedCardRev.issues,
              plan: parsedCardRev.plan,
              forbidNames,
              prevChapterEnding: prevDraft.slice(-1400) || '（无前章内容）',
              activeObjectsSummary,
              nextBeatHint,
            }),
            cardFixCall.thinking,
          );
          await fs.writeFile(this.abs(cardRel), `${cardMarkdown.trim()}\n`, 'utf-8');
          const secondCheck = await this.runFourCardChecks({
            cardRel,
            kwRel,
            num,
            forbidNames,
            allCharacterNames,
            stateObj,
            numInt,
          });
          cardMarkdown = secondCheck.cardMarkdown;
          cardCheckRc = secondCheck.rc;
          cardRevised = true;
          const checkIdx = diagnosticNotes.findIndex((d) => d.startsWith('四道卡检：'));
          if (checkIdx !== -1) {
            diagnosticNotes[checkIdx] = secondCheck.summaryNote;
          }
        }
      } else if (config.mode === 'draft-only') {
        // 用卡前先验卡：按卡写正文不重新出卡，但闸门照样要过——修正过的卡必须真过了卡检才拿去写
        this.runState.currentStage = `第 ${num} 章：按卡写正文前复核卡检`;
        this.updateChapterRecord(num, { stage: '复核已有章节卡' });
        const preCheck = await this.runFourCardChecks({
          cardRel,
          kwRel,
          num,
          forbidNames,
          allCharacterNames,
          stateObj,
          numInt,
        });
        cardMarkdown = preCheck.cardMarkdown;
        cardCheckRc = preCheck.rc;
        diagnosticNotes.push(preCheck.summaryNote);
      }

      // 卡面闸门：卡检未过＝把问题拦住，不带着坏卡写正文（新出的卡与已有的卡一视同仁）
      if (cardCheckRc !== undefined && cardCheckRc !== 0 && config.mode !== 'card-only') {
        const checkNote =
          diagnosticNotes.find((d) => d.startsWith('四道卡检：'))?.replace('四道卡检：', '') ?? '';
        const rework = config.mode === 'draft-only'
          ? '请先修正卡面，再点启动＝重新验卡后继续写；或切到「全闭环」让模型重新出卡返工。'
          : '复核修正卡面后：执行模式切到「按卡写正文」再点启动＝重新验卡通过后继续写；保持全闭环重新启动＝让模型重新出卡返工。';
        this.runState.currentStage = `第 ${num} 章：卡检未过，已暂停待复核`;
        this.updateChapterRecord(num, {
          status: 'paused',
          stage: `卡检未过 (rc=${cardCheckRc})，已暂停待复核`,
          cardCheckRc,
          cardSelfReviewed,
          cardRevised,
          diagnosticNotes: [...diagnosticNotes],
          finishedAt: new Date().toISOString(),
        });
        this.runState.status = 'paused';
        this.runState.pauseReason = `第 ${num} 章卡检未过（${checkNote}），已拦下不写正文。${rework}`;
        this.runState.finishedAt = new Date().toISOString();
        return;
      }

      const titleMatch = cardMarkdown.match(/^#\s+(.+)$/m);
      const chapterTitle = titleMatch ? titleMatch[1].trim() : `第${num}章`;
      this.updateChapterRecord(num, {
        title: chapterTitle,
        cardCheckRc,
        cardSelfReviewed,
        cardRevised,
        arcCalibrated: calibratedThisChapter,
        snapshotPath,
        diagnosticNotes: [...diagnosticNotes],
      });

      if (config.mode === 'card-only') {
        const cardPassed = cardCheckRc === 0 || cardCheckRc === undefined;
        this.updateChapterRecord(num, {
          status: cardPassed ? 'done' : 'failed',
          stage: cardPassed
            ? `章节卡已生成并通过卡检${
                cardSelfReviewed
                  ? cardRevised
                    ? '、卡面自省与修订复检'
                    : '与卡面自省'
                  : '（未启用卡面自省）'
              }`
            : `章节卡已生成，卡检未过 (rc=${cardCheckRc})，待人工复核`,
          finishedAt: new Date().toISOString(),
        });
        continue;
      }

      // Stage 3: 正文执笔 + 反省 + 微调 + 硬机检（draft-write / draft-rethink / draft-revise / draft-verify-retry 各按方案执行）
      if (config.backupBeforeOverwrite) {
        snapshotPath = (await this.backupExistingFile(draftRel, writeCall.llm.modelId)) ?? snapshotPath;
      }
      this.runState.currentStage = `第 ${num} 章：独立热写正文（${writeCall.llm.modelId}）`;
      this.updateChapterRecord(num, { stage: '独立热写正文', snapshotPath });

      const presentNames = extractPresentCharacters(cardMarkdown, allCharacterNames);
      const povName = this.extractPovFromCard(cardMarkdown, allCharacterNames);
      const profileBlocks = await Promise.all(
        (presentNames.length > 0 ? presentNames : allCharacterNames.slice(0, 4)).map(
          async (name) => {
            const p = await this.readOptional(`${CHARS_REL}/${name}.md`);
            return p ? p.trim() : '';
          },
        ),
      );
      const kwText = await this.readOptional(kwRel);
      const absentKeywords = kwText
        .split(/\r?\n/)
        .map((s) => s.trim())
        .filter(Boolean);

      const writePrompt = buildDraftWritePrompt({
        chapterNum: num,
        cardMarkdown,
        characterProfiles: profileBlocks.filter(Boolean).join('\n\n'),
        prevChapterText: prevDraft || '（本卷开篇或无前章）',
        worldExcerpt: worldAnchorText,
        targetWordRange: effectiveTargetWordRange,
        charMin,
        charMax,
        absentKeywords,
        activeObjectsSummary,
      });

      let draftText = await this.callModel(writeCall.llm, writePrompt, writeCall.thinking);
      await fs.mkdir(path.dirname(this.abs(draftRel)), { recursive: true });
      await fs.writeFile(this.abs(draftRel), `${draftText.trim()}\n`, 'utf-8');

      // Pre-rethink locator signals (定位非判官，直接喂给反省四问作线索)
      const preDiagnostics = await this.runDraftDiagnostics({
        draftRel,
        prevDraftRel,
        presentNames,
        povName,
        allCharacterNames,
        hasObjects: activeObjects.length > 0,
      });

      let rethinkNote = '';
      let revised = false;
      // 写后反省四问与 POV 核对（永远执行）
      this.runState.currentStage = `第 ${num} 章：写后反省四问与POV核对（${rethinkCall.llm.modelId}）`;
      this.updateChapterRecord(num, { stage: '写后反省四问与POV核对' });
      const rethinkRaw = await this.callModel(
        rethinkCall.llm,
        buildDraftRethinkPrompt({
          chapterNum: num,
          draftText,
          prevChapterEnding: prevDraft.slice(-1200) || '（无前章内容）',
          cardMarkdown,
          diagnosticSignals: preDiagnostics,
        }),
        rethinkCall.thinking,
        true,
      );
      const parsedRethink = parseRethinkJson(rethinkRaw);
      rethinkNote = parsedRethink.summary;

      if (parsedRethink.needsRevise) {
        this.runState.currentStage = `第 ${num} 章：按反省定点微调`;
        this.updateChapterRecord(num, { stage: '按反省定点微调' });
        draftText = await this.callModel(
          reviseCall.llm,
          buildDraftRevisePrompt({
            chapterNum: num,
            draftText,
            rethinkIssues: parsedRethink.issues,
            rethinkPlan: parsedRethink.plan,
            forbidNames,
            absentKeywords,
            targetWordRange: effectiveTargetWordRange,
            charMin,
            charMax,
            cardMarkdown,
            prevChapterEnding: prevDraft.slice(-1400) || '（无前章内容）',
            activeObjectsSummary,
          }),
          reviseCall.thinking,
        );
        await fs.writeFile(this.abs(draftRel), `${draftText.trim()}\n`, 'utf-8');
        revised = true;
      }

      // Hard Verify + Optional Auto-Retry + Full 4-Locator Suite
      this.runState.currentStage = `第 ${num} 章：运行全套正文机检`;
      this.updateChapterRecord(num, { stage: '运行全套正文机检' });
      const verifyArgs = [
        'system/review/verify_chapter.py',
        draftRel,
        '--min',
        String(charMin),
        '--max',
        String(charMax),
        '--keywords',
        forbidNames.join(','),
        ...(absentKeywords.length > 0 ? ['--keywords-file', kwRel] : []),
      ];
      let verifyRes = await this.runPython(verifyArgs);

      // 机检未过 → 自动定点返修一次后重检（永远开启）
      if (verifyRes.exitCode !== 0) {
        this.runState.currentStage = `第 ${num} 章：机检未过，自动定点返修`;
        this.updateChapterRecord(num, { stage: '机检未过自动返修' });
        draftText = await this.callModel(
          retryCall.llm,
          buildDraftRevisePrompt({
            chapterNum: num,
            draftText,
            rethinkIssues: ['请严格修复下方机械校验报告指出的字数或禁词问题'],
            rethinkPlan: '保留剧情与活人感对话，仅修正硬指标边界',
            verifyErrorOutput: verifyRes.output,
            forbidNames,
            absentKeywords,
            targetWordRange: effectiveTargetWordRange,
            charMin,
            charMax,
            cardMarkdown,
            prevChapterEnding: prevDraft.slice(-1400) || '（无前章内容）',
            activeObjectsSummary,
          }),
          retryCall.thinking,
        );
        await fs.writeFile(this.abs(draftRel), `${draftText.trim()}\n`, 'utf-8');
        revised = true;
        verifyRes = await this.runPython(verifyArgs);
      }

      const finalDiagnostics = revised
        ? await this.runDraftDiagnostics({
            draftRel,
            prevDraftRel,
            presentNames,
            povName,
            allCharacterNames,
            hasObjects: activeObjects.length > 0,
          })
        : preDiagnostics;
      const mergedDiagnostics = [...diagnosticNotes, ...finalDiagnostics];

      // Stage 4: 审校台账全流程（Steps 31–39，独立/协作模式均执行）
      // Step 31: 独立读者三问盲审 + 涌现识别
      this.runState.currentStage = `第 ${num} 章：独立读者三问盲审（${blindCall.llm.modelId}）`;
      this.updateChapterRecord(num, { stage: '独立读者三问盲审' });
      let blindResult = {
        verdict: 'PASS' as 'PASS' | 'WARN' | 'F_REWORK',
        summary: '已完成独立读者盲审',
        fIssues: [] as string[],
        fixPlan: '',
        emergences: [] as Array<{
          emergence_id: string;
          summary: string;
          source_locator: string;
          impact_scope: 'chapter' | 'volume' | 'work';
          initial_suggestion: 'ACCEPT' | 'REJECT' | 'HOLD' | null;
        }>,
        parseOk: false,
      };
      try {
        const reviewRaw = await this.callModel(
          blindCall.llm,
          buildStandaloneReaderReviewPrompt({
            chapterNum: num,
            draftText,
            cardMarkdown,
          }),
          blindCall.thinking,
          true,
        );
        blindResult = parseReaderReviewResult(reviewRaw, num);
        const blindLabel =
          blindResult.verdict === 'F_REWORK'
            ? 'F级返修'
            : blindResult.verdict === 'WARN'
              ? '待复核'
              : 'PASS';
        mergedDiagnostics.push(
          `独立读者盲审（${blindLabel}）：${blindResult.summary}${
            blindResult.emergences.length > 0
              ? `｜涌现 ${blindResult.emergences.length} 项`
              : ''
          }`,
        );
      } catch {
        mergedDiagnostics.push('独立读者盲审：调用异常已跳过（不阻断落盘）');
      }

      // Step 32: 盲审 F 级硬伤定点返修（S 级 WARN 绝不改稿）
      if (blindResult.verdict === 'F_REWORK' && blindResult.fIssues.length > 0) {
        this.runState.currentStage = `第 ${num} 章：盲审 F 级硬伤定点返修`;
        this.updateChapterRecord(num, { stage: '盲审 F 级硬伤定点返修' });
        try {
          draftText = await this.callModel(
            reviseCall.llm,
            buildDraftRevisePrompt({
              chapterNum: num,
              draftText,
              rethinkIssues: blindResult.fIssues,
              rethinkPlan:
                blindResult.fixPlan ||
                '仅针对盲审指出的 F 级硬伤做最小外科修补，保留已写活的对话与段落',
              forbidNames,
              absentKeywords,
              targetWordRange: effectiveTargetWordRange,
              charMin,
              charMax,
              cardMarkdown,
              prevChapterEnding: prevDraft.slice(-1400) || '（无前章内容）',
              activeObjectsSummary,
            }),
            reviseCall.thinking,
          );
          await fs.writeFile(this.abs(draftRel), `${draftText.trim()}\n`, 'utf-8');
          revised = true;
          verifyRes = await this.runPython(verifyArgs);
          if (verifyRes.exitCode !== 0) {
            draftText = await this.callModel(
              retryCall.llm,
              buildDraftRevisePrompt({
                chapterNum: num,
                draftText,
                rethinkIssues: ['请严格修复下方机械校验报告指出的字数或禁词问题'],
                rethinkPlan: '仅修正硬指标边界',
                verifyErrorOutput: verifyRes.output,
                forbidNames,
                absentKeywords,
                targetWordRange: effectiveTargetWordRange,
                charMin,
                charMax,
                cardMarkdown,
                prevChapterEnding: prevDraft.slice(-1400) || '（无前章内容）',
                activeObjectsSummary,
              }),
              retryCall.thinking,
            );
            await fs.writeFile(this.abs(draftRel), `${draftText.trim()}\n`, 'utf-8');
            verifyRes = await this.runPython(verifyArgs);
          }
          const postBlindDiag = await this.runDraftDiagnostics({
            draftRel,
            prevDraftRel,
            presentNames,
            povName,
            allCharacterNames,
            hasObjects: activeObjects.length > 0,
          });
          mergedDiagnostics.push(
            `盲审 F 级返修完成：已定点修补 ${blindResult.fIssues.length} 处硬伤并重跑 verify_chapter (rc=${verifyRes.exitCode})`,
            ...postBlindDiag,
          );
        } catch {
          mergedDiagnostics.push('盲审 F 级返修：模型修文异常，保留前稿');
        }
      }

      // 读回磁盘最终正文与卡片字节哈希（确保与后续所有 Python SHA-256 校验严丝合缝）
      draftText = await fs.readFile(this.abs(draftRel), 'utf-8');
      const proseSha256 = await this.sha256File(draftRel);
      const cardSha256 = await this.sha256File(cardRel);

      // Step 33: 审稿记录落盘与涌现登记
      this.runState.currentStage = `第 ${num} 章：审稿记录落盘与涌现登记`;
      this.updateChapterRecord(num, { stage: '审稿记录落盘与涌现登记' });
      const artifactId = this.extractArtifactIdFromCard(cardMarkdown, num);
      const reviewRecordRel = `${REVIEW_RECORDS_REL}/${artifactId}.json`;
      await fs.mkdir(this.abs(REVIEW_RECORDS_REL), { recursive: true });
      const reviewRecordDoc = {
        format_version: 1,
        review_scope: 'manuscript_review',
        source: 'web-studio',
        chapter: num,
        artifact_id: artifactId,
        prose_path: `manuscript/第一卷/第${num}章.md`,
        body_state: 'present',
        body_sha256: proseSha256,
        card_path: `outline/章节卡/第${num}章.md`,
        card_sha256: cardSha256,
        review_id: `review-${this.runState.runId}-ch${num}`,
        reviewer: blindCall.llm.modelId,
        verdict: blindResult.verdict,
        summary: blindResult.summary,
        f_issues: blindResult.fIssues,
        emergences: blindResult.emergences,
        created_at: new Date().toISOString(),
      };
      await fs.writeFile(
        this.abs(reviewRecordRel),
        `${JSON.stringify(reviewRecordDoc, null, 2)}\n`,
        'utf-8',
      );
      const syncEmRes = await this.runPython([
        'system/review/sync_emergence_registry.py',
        '--record',
        reviewRecordRel,
        '--registry',
        EMERGENCE_REL,
        '--project-root',
        PROJECT_REL,
        '--prose',
        draftRel,
        '--chapter',
        num,
      ]);
      const checkEmRes = await this.runPython([
        'system/review/check_emergence_registry.py',
        '--registry',
        EMERGENCE_REL,
        '--project-root',
        PROJECT_REL,
      ]);
      mergedDiagnostics.push(
        `审稿记录与涌现索引：${blindResult.emergences.length} 项涌现｜sync rc=${syncEmRes.exitCode}｜check rc=${checkEmRes.exitCode}`,
      );

      // Step 34: 事实摘要落盘
      this.runState.currentStage = `第 ${num} 章：沉淀事实摘要（${factsCall.llm.modelId}）`;
      this.updateChapterRecord(num, { stage: '沉淀事实摘要' });
      const factSummary = await this.callModel(
        factsCall.llm,
        buildFactSummaryPrompt({ chapterNum: num, draftText }),
        factsCall.thinking,
      );
      const factId = `F${String(numInt).padStart(3, '0')}`;
      const facts = Array.isArray(stateObj.facts) ? stateObj.facts : [];
      const existingFactIdx = facts.findIndex((f) => f.fact_id === factId);
      const factEntry = {
        fact_id: factId,
        claim_type: 'event',
        status: 'accepted_fact',
        claim: factSummary.trim(),
        source_ref: cardRel,
      };
      if (existingFactIdx !== -1) {
        facts[existingFactIdx] = factEntry;
      } else {
        facts.push(factEntry);
      }
      stateObj.facts = facts;

      await this.syncCardArtifactToPlanningState(cardMarkdown, stateObj, num, numInt);

      // Step 35: 物件账更新
      this.runState.currentStage = `第 ${num} 章：更新物件台账（${objectsCall.llm.modelId}）`;
      this.updateChapterRecord(num, { stage: '更新物件台账' });
      try {
        const objRawText = await this.callModel(
          objectsCall.llm,
          buildObjectLedgerUpdatePrompt({
            chapterNum: num,
            currentObjectsSummary: activeObjectsSummary,
            draftText,
          }),
          objectsCall.thinking,
          true,
        );
        const objUpdates = parseObjectLedgerUpdatesJson(objRawText);
        if (objUpdates.length > 0) {
          activeObjects = applyObjectLedgerUpdates(activeObjects, objUpdates, numInt);
          await fs.writeFile(
            this.abs(OBJECT_LEDGER_REL),
            `${JSON.stringify(activeObjects, null, 2)}\n`,
            'utf-8',
          );
          mergedDiagnostics.push(`物件账更新：${objUpdates.length} 项变更已入账`);
        }
      } catch {
        // Non-fatal: keep existing objects.json intact
      }
      const updatedObjectsSummary = formatObjectLedgerForPrompt(activeObjects);

      // Step 36: 人物状态变化记录
      this.runState.currentStage = `第 ${num} 章：生成人物状态变化记录（${stateChangeCall.llm.modelId}）`;
      this.updateChapterRecord(num, { stage: '生成人物状态变化记录' });
      const latestEmRaw = await this.readOptional(EMERGENCE_REL);
      const latestEmEntries = latestEmRaw
        ? ((JSON.parse(latestEmRaw) as { entries?: Array<Record<string, unknown>> }).entries ?? [])
        : [];
      const chapterEmergences = latestEmEntries
        .filter((e) => String(e.chapter_id ?? '').padStart(2, '0') === num && typeof e.emergence_id === 'string')
        .map((e) => ({
          emergence_id: String(e.emergence_id),
          summary: String(e.summary ?? ''),
          source_locator: String(e.source_locator ?? '正文'),
        }));

      const draftLines = draftText.split(/\r?\n/);
      const numberedDraftLines = draftLines.map((line, idx) => `${idx + 1}: ${line}`).join('\n');
      let stateChangeRaw = '{}';
      try {
        stateChangeRaw = await this.callModel(
          stateChangeCall.llm,
          buildStateChangePrompt({
            chapterNum: num,
            numberedDraftLines,
            cardMarkdown,
            activeObjectsSummary: updatedObjectsSummary,
            chapterEmergences,
          }),
          stateChangeCall.thinking,
          true,
        );
      } catch {
        // Fallback produces a valid empty/disposition-complete record rather than breaking the run
      }
      const parsedStateChange = parseStateChangeJson(stateChangeRaw, num, draftLines.length);
      const stateChangeRel = `${STATE_CHANGES_REL}/chapter-${num}.md`;
      await fs.mkdir(this.abs(STATE_CHANGES_REL), { recursive: true });
      const stateChangeMd = buildStateChangeMarkdown({
        chapterNum: num,
        proseRelPath: `manuscript/第一卷/第${num}章.md`,
        proseSha256,
        cardRelPath: `outline/章节卡/第${num}章.md`,
        cardSha256,
        parsed: parsedStateChange,
        chapterEmergences,
      });
      await fs.writeFile(this.abs(stateChangeRel), stateChangeMd, 'utf-8');

      // Step 37: 状态变化核对与全书快照更新
      this.runState.currentStage = `第 ${num} 章：核对状态变化并更新全书快照`;
      this.updateChapterRecord(num, { stage: '核对状态变化并更新全书快照' });
      const scCheckRes = await this.runPython([
        'system/review/check_state_change_record.py',
        '--project-root',
        PROJECT_REL,
        '--record',
        stateChangeRel,
        '--body',
        draftRel,
        '--card',
        cardRel,
        '--registry',
        EMERGENCE_REL,
        '--chapter',
        num,
      ]);
      let snapshotRc = -1;
      if (scCheckRes.exitCode === 0) {
        const snapRes = await this.runPython([
          'system/review/update_state_snapshot.py',
          '--project-root',
          PROJECT_REL,
          '--record',
          stateChangeRel,
          '--body',
          draftRel,
          '--card',
          cardRel,
          '--registry',
          EMERGENCE_REL,
          '--chapter',
          num,
        ]);
        snapshotRc = snapRes.exitCode;
      }
      mergedDiagnostics.push(
        `状态变化与快照：${parsedStateChange.changes.length} 条变化｜record rc=${scCheckRes.exitCode}｜snapshot rc=${snapshotRc}`,
      );

      // Step 38: 终验机检与跨章查重
      this.runState.currentStage = `第 ${num} 章：终验机检与跨章查重`;
      this.updateChapterRecord(num, { stage: '终验机检与跨章查重' });
      const namesRes = await this.runPython([
        'system/review/check_names.py',
        draftRel,
        '--forbid',
        forbidNames.join(','),
        '--json',
      ]);
      const ghostRes = await this.runPython([
        'system/review/check_ghost_reference.py',
        draftRel,
        '--json',
      ]);
      const termsRes = await this.runPython(['system/review/check_terms.py', draftRel]);
      const bannedWordsRaw = String(pipelineCfg.banned_words ?? '')
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean);
      let gravityRc = 0;
      if (bannedWordsRaw.length > 0) {
        const gravRes = await this.runPython([
          'system/review/check_word_gravity.py',
          draftRel,
          '--banned',
          bannedWordsRaw.join(','),
          '--json',
        ]);
        gravityRc = gravRes.exitCode;
      }

      let ghostCount = 0;
      try {
        const parsedGhost = JSON.parse(ghostRes.output) as Array<{ hits?: unknown[] }>;
        ghostCount = parsedGhost[0]?.hits?.length ?? 0;
      } catch {
        // ignore parse failure
      }

      const draftDirFiles = (await fs.readdir(this.abs(DRAFTS_REL)).catch(() => []))
        .filter((f) => /^第\d+章\.md$/.test(f) && f !== `第${num}章.md`)
        .sort();
      const siblingDrafts = await Promise.all(
        draftDirFiles.map(async (f) => ({
          file: f,
          text: await this.readOptional(`${DRAFTS_REL}/${f}`),
        })),
      );
      const ngramOverlaps = findCrossChapterNgramOverlaps(draftText, siblingDrafts, 12);
      const totalNgramHits = ngramOverlaps.reduce((acc, m) => acc + m.count, 0);
      mergedDiagnostics.push(
        `终验扫描：废名 rc=${namesRes.exitCode}｜幽灵回指 ${ghostCount} 处｜术语漂移 rc=${termsRes.exitCode}｜跨章12字重合 ${totalNgramHits} 处`,
      );

      // Step 39: 事件账本、运行证据包与 STATUS.md 归档
      this.runState.currentStage = `第 ${num} 章：保存证据并更新台账与 STATUS.md`;
      this.updateChapterRecord(num, { stage: '归档事件账本与 STATUS.md' });
      const hardPassed =
        verifyRes.exitCode === 0 &&
        namesRes.exitCode === 0 &&
        syncEmRes.exitCode === 0 &&
        checkEmRes.exitCode === 0 &&
        scCheckRes.exitCode === 0 &&
        (snapshotRc === 0 || snapshotRc === -1 ? scCheckRes.exitCode === 0 && snapshotRc === 0 : false);

      const chapterRunId = `${this.runState.runId}-ch${num}`;
      const evidenceDirRel = `${RUNS_REL}/${chapterRunId}`;
      const evidenceRel = `${evidenceDirRel}/evidence.json`;
      await fs.mkdir(this.abs(evidenceDirRel), { recursive: true });
      const evidencePayload = {
        run_id: chapterRunId,
        batch_run_id: this.runState.runId,
        chapter: num,
        ts: new Date().toISOString(),
        source: 'web-studio',
        verdict: hardPassed ? 'PASS' : 'WARN',
        prose_path: draftRel,
        prose_sha256: proseSha256,
        card_path: cardRel,
        card_sha256: cardSha256,
        review_record_path: reviewRecordRel,
        state_change_path: stateChangeRel,
        checks: {
          verify_chapter_rc: verifyRes.exitCode,
          blind_review_verdict: blindResult.verdict,
          emergence_sync_rc: syncEmRes.exitCode,
          emergence_check_rc: checkEmRes.exitCode,
          state_change_check_rc: scCheckRes.exitCode,
          state_snapshot_rc: snapshotRc,
          names_rc: namesRes.exitCode,
          ghost_reference_hits: ghostCount,
          terms_rc: termsRes.exitCode,
          word_gravity_rc: gravityRc,
          cross_chapter_12gram_hits: totalNgramHits,
        },
        diagnostics: mergedDiagnostics,
      };
      await fs.writeFile(
        this.abs(evidenceRel),
        `${JSON.stringify(evidencePayload, null, 2)}\n`,
        'utf-8',
      );

      await this.appendEventsAndProjectLedger(num, [
        {
          chapter: num,
          event: 'acceptance_check',
          run_id: chapterRunId,
          verdict: hardPassed ? 'PASS' : 'FAIL',
          detail: {
            source: 'web-studio',
            run_id: chapterRunId,
            body_sha256: proseSha256,
            evidence_path: evidenceRel,
          },
        },
        ...(hardPassed
          ? [
              {
                chapter: num,
                event: 'gate_pass',
                detail: {
                  source: 'web-studio',
                  run_id: chapterRunId,
                  body_sha256: proseSha256,
                  evidence_path: evidenceRel,
                },
              },
            ]
          : []),
      ]);

      await this.updateStatusDocument(num, chapterTitle, hardPassed);

      this.updateChapterRecord(num, {
        status: verifyRes.exitCode === 0 ? 'done' : 'failed',
        stage:
          hardPassed
            ? '已完成审校、状态快照、终验与台账归档'
            : verifyRes.exitCode === 0
              ? '正文通过，部分台账核验待复核'
              : `机检待处理 (rc=${verifyRes.exitCode})`,
        draftChars: stripAsciiWs(draftText).length,
        draftCheckRc: verifyRes.exitCode,
        rethinkNote,
        revised,
        cardSelfReviewed,
        cardRevised,
        arcCalibrated: calibratedThisChapter,
        snapshotPath,
        diagnosticNotes: mergedDiagnostics,
        finishedAt: new Date().toISOString(),
        ...(verifyRes.exitCode !== 0 ? { error: verifyRes.output.slice(-300) } : {}),
      });
    }

    this.runState.status = 'completed';
    this.runState.currentChapter = null;
    this.runState.currentStage = '本批章节流水线执行完成';
    this.runState.finishedAt = new Date().toISOString();
  }

  private async sha256File(rel: string): Promise<string> {
    const buf = await fs.readFile(this.abs(rel));
    return crypto.createHash('sha256').update(buf).digest('hex');
  }

  private extractArtifactIdFromCard(cardMarkdown: string, num: string): string {
    const fallback = `chapter-card-${num}`;
    const m = cardMarkdown.match(/<!--\s*planning-dependencies:\s*([\s\S]*?)\s*-->/);
    if (!m?.[1]) return fallback;
    try {
      const parsed = JSON.parse(m[1]) as { artifact_id?: unknown };
      const aid = typeof parsed.artifact_id === 'string' ? parsed.artifact_id.trim() : '';
      if (aid && /^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$/.test(aid) && !aid.includes('..')) {
        return aid;
      }
    } catch {
      // ignore
    }
    return fallback;
  }

  private async appendEventsAndProjectLedger(
    _chapterNum: string,
    events: Array<{
      chapter: string;
      event: string;
      run_id?: string;
      verdict?: string;
      detail?: Record<string, unknown>;
    }>,
  ): Promise<void> {
    const ledgerDirAbs = path.dirname(this.abs(EVENTS_REL));
    await fs.mkdir(ledgerDirAbs, { recursive: true });
    const now = new Date().toISOString();
    const linesToAppend = events
      .map((ev) =>
        JSON.stringify({
          ts: now,
          chapter: ev.chapter,
          event: ev.event,
          ...(ev.run_id ? { run_id: ev.run_id } : {}),
          ...(ev.verdict ? { verdict: ev.verdict } : {}),
          detail: ev.detail ?? {},
        }),
      )
      .join('\n');
    if (linesToAppend) {
      await fs.appendFile(this.abs(EVENTS_REL), `${linesToAppend}\n`, 'utf-8');
    }

    const rawEvents = await this.readOptional(EVENTS_REL);
    const projected: Record<string, Record<string, unknown>> = {};
    for (const line of rawEvents.split(/\r?\n/)) {
      const trimmed = line.trim();
      if (!trimmed) continue;
      try {
        const e = JSON.parse(trimmed) as {
          chapter?: string;
          event?: string;
          run_id?: string;
          verdict?: string;
          detail?: Record<string, unknown>;
        };
        const ch = e.chapter;
        if (!ch || !e.event) continue;
        projected[ch] = projected[ch] ?? {};
        const d = projected[ch];
        const det = e.detail ?? {};
        if (e.event === 'start') {
          if (!('stage' in d)) d.stage = 'WAIT_DISPATCH';
          if (det.body_blob) d.body_blob = det.body_blob;
        } else if (e.event === 'dispatch_confirmed') {
          d.stage = 'EXTRACT';
          const dc = det.delivery_comment ?? det.comment;
          d.delivery_comment = dc;
          d.dispatch_comment = dc;
        } else if (e.event === 'extracted') {
          d.stage = 'WAIT_REVIEW';
          if (det.body_blob) d.body_blob = det.body_blob;
        } else if (e.event === 'body_changed') {
          d.body_blob = det.new;
          d.stage = 'EXTRACT';
          d.gate = null;
          delete d.gate_signed_by;
          delete d.gate_run_id;
          delete d.last_run_id;
          delete d.last_verdict;
          delete d.commit;
        } else if (e.event === 'hands_on_done') {
          d.stage = 'WAIT_REVIEW';
        } else if (e.event === 'reverify') {
          d.stage = 'WAIT_REVIEW';
          for (const k of ['gate', 'gate_run_id', 'gate_signed_by', 'commit', 'last_run_id', 'last_verdict']) {
            delete d[k];
          }
        } else if (e.event === 'acceptance_check') {
          d.last_run_id = e.run_id ?? det.run_id;
          d.last_verdict = e.verdict;
          if (det.body_blob) d.body_blob = det.body_blob;
          if (det.body_sha256) d.body_sha256 = det.body_sha256;
          if (det.evidence_path) d.evidence_path = det.evidence_path;
          if (e.verdict !== 'PASS') {
            d.stage = 'WAIT_REVIEW';
            for (const k of ['gate', 'gate_run_id', 'gate_signed_by', 'commit']) {
              delete d[k];
            }
          }
        } else if (e.event === 'gate_pass') {
          d.stage = 'WAIT_VERDICT';
          d.gate = 'PASS';
          d.gate_run_id = det.run_id;
          if (det.body_sha256) d.body_sha256 = det.body_sha256;
          if (det.evidence_path) d.evidence_path = det.evidence_path;
        } else if (e.event === 'gate_signed') {
          d.gate_signed_by = det.by;
          d.stage = 'GATE_PASS';
        } else if (e.event === 'committed') {
          d.stage = 'COMMITTED';
          d.commit = det.head;
        }
      } catch {
        // skip malformed line if any
      }
    }

    const tmpPath = `${this.abs(LEDGER_JSON_REL)}.tmp`;
    await fs.writeFile(tmpPath, `${JSON.stringify(projected, null, 2)}\n`, 'utf-8');
    await fs.rename(tmpPath, this.abs(LEDGER_JSON_REL));
  }
}
