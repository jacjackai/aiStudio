import { GoogleGenAI, ThinkingLevel } from '@google/genai';
import { execFile } from 'node:child_process';
import crypto from 'node:crypto';
import dns from 'node:dns/promises';
import fs from 'node:fs/promises';
import net from 'node:net';
import os from 'node:os';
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
  WebWriterWait,
} from '../types';
import {
  ALLOWED_API_KEY_ENV_VARS,
  applyObjectLedgerUpdates,
  AUTHOR_REDLINES_DEFAULT_REL,
  buildArcCalibrationPrompt,
  buildCardGenerationPrompt,
  buildCardRevisePrompt,
  buildCardSelfReviewPrompt,
  buildChapterRange,
  buildCharacterCardPrompt,
  characterCardFileName,
  buildDialogueReviewPrompt,
  buildCardDependenciesLine,
  pinCardDependenciesLine,
  buildDraftRethinkPrompt,
  buildDraftRevisePrompt,
  buildDraftWritePrompt,
  buildFactSummaryPrompt,
  callJsonStepWithRetry,
  callWholeTextStepWithRewrite,
  isOutputCapFinish,
  type ModelReply,
  buildObjectLedgerUpdatePrompt,
  buildStandaloneReaderReviewPrompt,
  buildStateChangeMarkdown,
  buildStateChangePrompt,
  CARD_TEMPLATE_REL,
  DEFAULT_RUNNER_CONFIG,
  findCrossChapterNgramOverlaps,
  firstMissingChapter,
  formatLlmErrorMessage,
  formatObjectLedgerForPrompt,
  isValidApiKeyEnvVar,
  LLM_PRESETS,
  MODEL_STEP_CATALOG,
  normalizeLlmConfig,
  normalizeCardPointerLabels,
  normalizeCardTitleLine,
  normalizeDraftText,
  normalizeObjectLedger,
  normalizeRunnerConfig,
  ensureCardConstantsLine,
  stripBeforeTitle,
  stripCardHtmlComments,
  stripMarkdownFence,
  stripObjectCodeTokens,
  stripSummaryShell,
  openAiThinkingParams,
  parseArcMemoJson,
  parseAuthorRedlines,
  parseCardTemplate,
  parseDialogueReviewJson,
  parseObjectLedgerUpdatesJson,
  parseReaderReviewResult,
  parseRethinkJson,
  parseStateChangeJson,
  pickPreviousFacts,
  PIPELINE_STAGE_STEPS,
  type CardTemplate,
  resolveProfileById,
  resolveProjectWordRange,
  readPovArrangement,
  resolveAuthorRedlinesSource,
  resolveStepLlm,
  validateLlmBaseUrl,
  parseCharacterCardReply,
  validateCharacterCard,
} from './pipelineLogic.ts';
import {
  ARC_CHECKPOINT_QUESTIONS,
  evaluateArcCheckpoint,
  extractAbsentCharacters,
  extractPlannerCast,
  extractPresentCharacters,
  extractUncardedCast,
  parseVolumeOneBeats,
  stripAsciiWs,
  summarizeCardCast,
  summarizeCheckFailure,
} from './studioRules.ts';
import {
  findWebWriter,
  isWebWriterProfile,
  stripWebWrapper,
  webWriterThinkingOn,
} from './webWriter.ts';
import { loadActiveProjectPaths } from './activeProject.ts';
import {
  resolveBookIdentity,
  type BookIdentity,
  type ProjectPaths,
} from './projectIdentity.ts';

const execFileAsync = promisify(execFile);

// 等待网页交稿时被停止：这不是执行失败，startRun 的收尾按「取消」分流。
class WebWaitCancelledError extends Error {
  constructor() {
    super('WEB_WAIT_CANCELLED');
    this.name = 'WebWaitCancelledError';
  }
}

// 整章改写两次都被输出上限掐断：盲审 F 级返修那一段本来就有「修文不成＝保留前稿」的收口，
// 用这个错误走到那条收口去（不是执行失败）。
class WholeTextCutOffError extends Error {
  constructor(stepLabel: string) {
    super(stepLabel);
    this.name = 'WholeTextCutOffError';
  }
}

// 步骤名取 41 步表（单一真源），用于界面文案
const stepTitleOf = (stepId: string): string =>
  PIPELINE_STAGE_STEPS.find((row) => row.stepId === stepId)?.title ?? stepId;

// 「等待网页交稿时被停止」必须一路传到 startRun（按取消收尾）。步骤级的「失败关闭」catch
// 只处理模型故障——不许把这个信号降级成「未审／返修失败／账本失败」之后继续往下跑。
function rethrowIfWebWaitCancelled(err: unknown): void {
  if (err instanceof WebWaitCancelledError) throw err;
}

// 交稿／取料包的定位参数：runId 与步骤原样比对，章号补足两位（界面传 '16'，外部传 16 也认）
function normalizeWebWriterTarget(input: { runId?: unknown; chapter?: unknown; stepId?: unknown }): {
  runId: string;
  chapter: string;
  stepId: string;
} {
  const rawChapter = String(input.chapter ?? '').trim();
  return {
    runId: String(input.runId ?? '').trim(),
    chapter: /^\d{1,2}$/.test(rawChapter) ? rawChapter.padStart(2, '0') : rawChapter,
    stepId: String(input.stepId ?? '').trim(),
  };
}

// 流水线读写的路径不写死在模块里：全部由「当前项目」派生，见 ServerPipelineManager.useCurrentProject。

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
  // 等待网页交稿时被停止后置位：此后任何模型步骤一经调用立即重新抛出停止信号（双保险，
  // 即使某个步骤级 catch 漏了转抛，批次也不可能再发出模型调用）
  private webWaitCancelled = false;
  private activePromise: Promise<void> | null = null;
  // 调用层降级标记（撤 JSON/降推理档）暂存区：invokeOpenAiCompatible 写入，
  // executeBatch 的 callStep 包装器在每次调用后收割进本章 diagnosticNotes——降级必须可查，不许静默。
  private pendingDiagnostics: string[] = [];
  // 当前项目：流水线读写的全部路径都由它派生（项目目录＋项目自己的管线配置）。
  // 启动中、批次在跑或暂停期间固定为开跑时认定的那一套——顶栏这时切不了项目，手改本机设置也不会把半批活儿挪到别的书上。
  private activeProject: { paths: ProjectPaths; book: BookIdentity; povNames: string[] } | null = null;
  // 启动闸：startRun 一进门就落闩，启动成功转由 running 状态接管，预检被拦下则在 finally 里抬闩
  private starting = false;
  // 切换闸：切换当前项目（含新建后的自动切换）一进门就落闩、本机设置落盘后抬闩。
  // 「有没有批次在跑」只是一次查询，查完到设置落盘之间还有异步等待——那段时间里来的启动会认在旧书上，界面却显示新书。
  // 启动与切换共用这两道闸：谁先落闩，另一个就被拒
  private switching = false;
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

  private get paths(): ProjectPaths {
    if (!this.activeProject) {
      throw new Error('流水线还没认定当前项目：入口方法要先调用 useCurrentProject()');
    }
    return this.activeProject.paths;
  }

  // 提示词里提这本书时用的书目信息（书名、卷名、类型、年代、卷规划路径）
  private get book(): BookIdentity {
    if (!this.activeProject) {
      throw new Error('流水线还没认定当前项目：入口方法要先调用 useCurrentProject()');
    }
    return this.activeProject.book;
  }

  // 认定当前项目：空闲时每次入口调用都重新认（顶栏切换后流水线跟着换项目）；
  // 启动中、批次在跑或暂停时沿用已经认定的那一套（还没认定过就认一次）
  private async useCurrentProject(): Promise<void> {
    if (this.activeProject && this.busyReason()) {
      return;
    }
    const { pipelineCfg, paths } = await loadActiveProjectPaths(this.repoRoot);
    this.activeProject = {
      paths,
      book: resolveBookIdentity(paths.projectDir, pipelineCfg),
      povNames: String(pipelineCfg.pov_names ?? '')
        .split(',')
        .map((name) => name.trim())
        .filter(Boolean),
    };
  }

  // 去掉 projects/<项目>/ 前缀的路径：给脚本参数与登记记录用
  private projectPath(repoRel: string): string {
    const prefix = `${this.paths.projectRel}/`;
    return repoRel.startsWith(prefix) ? repoRel.slice(prefix.length) : repoRel;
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
    // 网页写手不经 API：没有密钥可查，只看它是否在登记表里且已验证可用
    if (llm.provider === 'web') return findWebWriter(llm.modelId)?.ready === true;
    if (!isValidApiKeyEnvVar(llm.apiKeyEnvVar)) {
      return false;
    }
    return Boolean(process.env[llm.apiKeyEnvVar]?.trim());
  }

  public getModelLabel(llm?: LlmModelConfig): string {
    if (!llm) return 'Gemini · gemini-4-hydrogen';
    if (llm.provider === 'web') return findWebWriter(llm.modelId)?.name ?? llm.modelId;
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
    await this.useCurrentProject();
    const doneChapters: number[] = [];
    for (let n = 1; n <= 99; n += 1) {
      const rel = `${this.paths.draftsRel}/第${String(n).padStart(2, '0')}章.md`;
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
  ): Promise<ModelReply> {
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
    const truncated = isOutputCapFinish(res.candidates?.[0]?.finishReason);
    if (truncated) {
      this.pendingDiagnostics.push('回话被输出上限掐断');
    }
    return { text: (res.text ?? '').trim(), truncated };
  }

  private async invokeOpenAiCompatible(
    llm: LlmModelConfig,
    apiKey: string,
    prompt: string,
    jsonMode: boolean,
    thinkingLevel?: PipelineThinkingLevel,
    attempt = 0,
    allowThinkingFallback = true,
  ): Promise<ModelReply> {
    const safeBaseUrl = await assertPublicHttpsEndpoint(llm.baseUrl, 'openai-compatible');
    const endpoint = safeBaseUrl.endsWith('/chat/completions')
      ? safeBaseUrl
      : `${safeBaseUrl}/chat/completions`;

    // 推理深度按供应商真实下发（探针清单见 openAiThinkingParams）
    // 空内容重试时逐级降级：attempt 1 撤 JSON 模式；attempt 2 降到 LOW——
    // 但「禁降级」的步骤（allowThinkingFallback=false，如质量档出卡/执笔）不降推理档，
    // 失败就停，宁可待复核也不让「关推理的稿」冒充「开推理的稿」。
    // 每次实际发生的降级都记进 pendingDiagnostics，随章诊断落盘可查。
    const degradedJsonMode = attempt >= 1 ? false : jsonMode;
    if (attempt >= 1 && jsonMode) {
      this.pendingDiagnostics.push('模型调用重试：已撤 JSON 模式（第 2 次尝试）');
    }
    const effectiveThinking =
      attempt >= 2 && !allowThinkingFallback ? thinkingLevel : attempt >= 2 ? 'LOW' : thinkingLevel;
    if (attempt >= 2) {
      this.pendingDiagnostics.push(
        allowThinkingFallback
          ? '模型调用重试：已降级为关推理（第 3 次尝试，步骤允许降级）'
          : '模型调用重试：步骤禁降级，保持原推理档（第 3 次尝试）',
      );
    }
    const { params: thinkingParams, extraMaxTokens } = openAiThinkingParams(
      llm.baseUrl,
      effectiveThinking,
    );
    // 思考令牌计入 max_tokens（实测 glm-5.3-flash 默认推理即 14k+ tokens / 33k 字）：
    // 请求预算 = 配置的可见输出预算 + 思考余量，防止思考吃光预算导致正文为空
    const requestMaxTokens = llm.maxTokens + extraMaxTokens;
    // 推理调用耗时显著变长（glm-5.4 开推理出卡实测最长 517s）：
    // 有思考余量（推理激活）时放宽到 900 秒；无余量 90 秒
    const requestTimeoutMs = extraMaxTokens > 0 ? 900_000 : 90_000;
    const startedAt = Date.now();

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
      // 首轮就撞 400＝接口不认 response_format，撤 JSON 重发——这也是一次实际降级，必须留痕
      this.pendingDiagnostics.push('模型调用重试：接口拒收 JSON 模式（HTTP 400），已撤 JSON 重发');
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
        finish_reason?: string | null;
      }>;
      usage?: {
        prompt_tokens?: number;
        completion_tokens?: number;
        completion_tokens_details?: { reasoning_tokens?: number };
      };
    };
    // 每步耗时与令牌实测（受控验证要求：额度可查）。挂进 pendingDiagnostics，随章诊断落证据包。
    {
      const latencyS = ((Date.now() - startedAt) / 1000).toFixed(1);
      const usage = data.usage;
      const reasoning = usage?.completion_tokens_details?.reasoning_tokens;
      this.pendingDiagnostics.push(
        `调用实测：耗时 ${latencyS}s｜输入令牌 ${usage?.prompt_tokens ?? '?'}｜输出令牌 ${usage?.completion_tokens ?? '?'}${
          typeof reasoning === 'number' ? `（其中推理 ${reasoning}）` : ''
        }`,
      );
    }
    // 回话被输出上限掐断只有这里知道（文字上看不出半截稿）：先留痕，再交给步骤去处置
    const truncated = isOutputCapFinish(data.choices?.[0]?.finish_reason);
    if (truncated) {
      this.pendingDiagnostics.push(
        `回话被输出上限掐断（输出令牌 ${data.usage?.completion_tokens ?? '?'}／请求上限 ${requestMaxTokens}）`,
      );
    }
    const rawContent = data.choices?.[0]?.message?.content;
    if (typeof rawContent === 'string') {
      return { text: rawContent.trim(), truncated };
    }
    if (Array.isArray(rawContent)) {
      return {
        text: rawContent
          .map((chunk) => (typeof chunk?.text === 'string' ? chunk.text : ''))
          .join('')
          .trim(),
        truncated,
      };
    }
    return { text: '', truncated };
  }

  private async invokeAnthropic(
    llm: LlmModelConfig,
    apiKey: string,
    prompt: string,
  ): Promise<ModelReply> {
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
      stop_reason?: string | null;
    };
    const truncated = isOutputCapFinish(data.stop_reason);
    if (truncated) {
      this.pendingDiagnostics.push('回话被输出上限掐断');
    }
    return {
      text: (data.content ?? [])
        .filter((block) => block.type === 'text' && typeof block.text === 'string')
        .map((block) => block.text ?? '')
        .join('\n')
        .trim(),
      truncated,
    };
  }

  private async callModel(
    llm: LlmModelConfig,
    prompt: string,
    thinkingLevel: PipelineThinkingLevel,
    jsonMode = false,
    allowThinkingFallback = true,
  ): Promise<ModelReply> {
    // 失败关闭：网页写手只能走 runWebWriterStep 的落盘等稿，绝不落到 API 调用上
    if (llm.provider === 'web') {
      throw new Error('网页写手不能经 API 调用');
    }
    const apiKey = this.getApiKeyForConfig(llm);
    let lastErr: unknown;
    for (let attempt = 0; attempt < 3; attempt += 1) {
      try {
        let reply: ModelReply = { text: '', truncated: false };
        if (llm.provider === 'gemini') {
          reply = await this.invokeGemini(llm, apiKey, prompt, thinkingLevel, jsonMode);
        } else if (llm.provider === 'anthropic') {
          reply = await this.invokeAnthropic(llm, apiKey, prompt);
        } else {
          reply = await this.invokeOpenAiCompatible(
            llm,
            apiKey,
            prompt,
            jsonMode,
            thinkingLevel,
            attempt,
            allowThinkingFallback,
          );
        }
        if (!reply.text) {
          // 空回话且接口明说被上限掐断＝思考把额度全吃光了。话说清楚，作者才知道该调大输出上限
          // （报错文案里不放数字：下面的重试判定按「400／401…」认接口错误）
          throw new Error(
            reply.truncated ? '模型返回空内容（回话被输出上限掐断：思考把额度用光了）' : '模型返回空内容',
          );
        }
        return reply;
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
    if (llm.provider === 'web') {
      throw new Error('网页写手不需要测试连通性：它不经 API 调用。');
    }
    if (llm.provider !== 'gemini') {
      await assertPublicHttpsEndpoint(llm.baseUrl, llm.provider);
    }
    const typedKey = secret?.apiKey?.trim() ?? '';
    const apiKey = typedKey || this.getApiKeyForConfig(llm);
    const started = Date.now();
    const reply = (
      llm.provider === 'gemini'
        ? await this.invokeGemini(llm, apiKey, '请仅回复：OK', 'LOW', false)
        : llm.provider === 'anthropic'
          ? await this.invokeAnthropic(llm, apiKey, '请仅回复：OK')
          : await this.invokeOpenAiCompatible(llm, apiKey, '请仅回复：OK', false)
    ).text;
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
    if (params.provider === 'web') {
      throw new Error('网页写手不需要拉取模型清单：它不经 API 调用。');
    }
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

  // 「文件不存在」与「文件是空的」要分清：红线文件为空是作者的选择（一条红线也不加），不能当成缺文件去生成
  private async readOrNull(rel: string): Promise<string | null> {
    try {
      return await fs.readFile(this.abs(rel), 'utf-8');
    } catch {
      return null;
    }
  }

  // 出卡用的卡模板：编排器自己的文件（system/templates/chapter-card-template.md），不读技能（作者 2026-12-19 裁定）。
  // 只在启动预检与批次开头读；文件不在或三段缺一段就拦停并说明缺哪段，不拿残缺模板出卡。本方法只读不写。
  private async loadCardTemplate(): Promise<CardTemplate> {
    return parseCardTemplate(await this.readOptional(CARD_TEMPLATE_REL));
  }

  // 作者红线：项目里那份优先，项目里没有就用系统默认模板；两处都没有时，卡模板骨架红线段原样。
  // 本方法只读不写。
  private async loadAuthorRedlines(): Promise<{ authorRedlines: string[] }> {
    const [projectRedlines, defaultRedlines] = await Promise.all([
      this.readOrNull(this.paths.authorRedlinesRel),
      this.readOrNull(AUTHOR_REDLINES_DEFAULT_REL),
    ]);
    return {
      authorRedlines: parseAuthorRedlines(
        resolveAuthorRedlinesSource(projectRedlines, defaultRedlines).text,
      ),
    };
  }

  // 作者红线文件每个项目一份：项目里没有就照系统默认模板生成一份（新建项目不必手写），已有的一字不动。
  // 只在预检全部通过、本批确定启动之后调用——被拦下的启动不留任何文件改动。
  private async ensureAuthorRedlinesFile(): Promise<boolean> {
    const [projectFile, defaultFile] = await Promise.all([
      this.readOrNull(this.paths.authorRedlinesRel),
      this.readOrNull(AUTHOR_REDLINES_DEFAULT_REL),
    ]);
    const { provision } = resolveAuthorRedlinesSource(projectFile, defaultFile);
    if (provision === null) return false;
    await fs.mkdir(path.dirname(this.abs(this.paths.authorRedlinesRel)), { recursive: true });
    await fs.writeFile(this.abs(this.paths.authorRedlinesRel), provision, 'utf-8');
    return true;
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
    await this.useCurrentProject();
    const raw = await this.readOptional(this.paths.runnerConfigRel);
    const draftFiles = await fs.readdir(this.abs(this.paths.draftsRel)).catch(() => []);
    const nums = draftFiles
      .map((f) => f.match(/^第(\d{2})章\.md$/)?.[1])
      .filter((n): n is string => Boolean(n))
      .map((n) => Number(n));
    // 还没有正文的新项目从第 1 章写起
    const nextChapter = nums.length > 0 ? Math.min(99, Math.max(...nums) + 1) : 1;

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

    // 步骤预算可见校验（双席审计 #5：归一化截断不静默）。口径：配置值＝正文可见输出预算，
    // 智谱开推理时思考余量 +12288 由系统另加；智谱接口总预算探针实测上限 98304。
    const ZHIPU_TOTAL_LIMIT = 98304;
    for (const wp of merged.writingProfiles) {
      for (const [stepId, assign] of Object.entries(wp.steps ?? {})) {
        const maxTokens = assign?.maxTokens;
        if (!maxTokens) continue;
        const owner = merged.llmProfiles.find(
          (p) => p.id === (assign.profileId || merged.activeProfileId),
        );
        if (!owner || !/bigmodel\.cn/i.test(owner.baseUrl)) continue;
        if (maxTokens + 12288 > ZHIPU_TOTAL_LIMIT) {
          throw new Error(
            `方案「${wp.name}」的步骤「${stepId}」输出上限 ${maxTokens} 过大：智谱接口总预算（可见输出 ${maxTokens} ＋思考余量 12288）不得超过 ${ZHIPU_TOTAL_LIMIT}。请把该步输出上限降到 ${ZHIPU_TOTAL_LIMIT - 12288} 及以下。`,
          );
        }
      }
    }

    await fs.mkdir(path.dirname(this.abs(this.paths.runnerConfigRel)), { recursive: true });
    await fs.writeFile(
      this.abs(this.paths.runnerConfigRel),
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

  // 原子写文件：先写 .tmp 再 rename——外部（交稿方、看门狗）不会读到写了一半的文件
  private async writeAtomic(rel: string, content: string): Promise<void> {
    const target = this.abs(rel);
    await fs.mkdir(path.dirname(target), { recursive: true });
    const tmp = `${target}.tmp`;
    await fs.writeFile(tmp, content, 'utf-8');
    await fs.rename(tmp, target);
  }

  // 等待网页交稿时的停止收口：等待循环开头与读稿前各查一次，收口逻辑只此一份。
  // 这一章此前已经写过正文（停在执笔之后的网页步骤上：反省／微调／盲审／台账）＝写完了但没审完，标「待复核」；
  // 还没写到正文（停在执笔步或更早）＝这一章没产出，标「已跳过」。按步骤目录的先后判——
  // 不看章节记录里的字数，那个要到收尾才写。
  private throwIfWebWaitCancelled(chapterNum: string, stepId: string): void {
    if (!this.cancelRequested) return;
    this.runState.webWait = null;
    this.webWaitCancelled = true;
    const stepOrder = MODEL_STEP_CATALOG.map((s) => s.id);
    const drafted = stepOrder.indexOf(stepId) > stepOrder.indexOf('draft-write');
    this.updateChapterRecord(chapterNum, {
      status: drafted ? 'needs_review' : 'skipped',
      stage: drafted
        ? '等待网页交稿时已按请求停止（正文已写，审校与台账未完成）'
        : '等待网页交稿时已按请求停止',
      finishedAt: new Date().toISOString(),
    });
    throw new WebWaitCancelledError();
  }

  // 网页写手步骤：把该步原本要发给模型的提示词原样落成料包文件，停在「等待网页交稿」；
  // 稿件文件到了，就以它作为该步的模型输出。服务端不碰浏览器——交稿由外部完成
  // （本地代理席经 deliverWebWriterResponse，或作者在执行台等待卡上手工贴入）。
  private async runWebWriterStep(
    call: { stepId: string; llm: LlmModelConfig; thinking: PipelineThinkingLevel },
    prompt: string,
    jsonMode: boolean,
    chapterNum: string,
  ): Promise<string> {
    const runId = this.runState.runId ?? 'run-unknown';
    const dirRel = `${this.paths.runsRel}/${runId}-ch${chapterNum}/web`;
    const requestPath = `${dirRel}/${call.stepId}.request.md`;
    const responsePath = `${dirRel}/${call.stepId}.response.md`;
    const entry = findWebWriter(call.llm.modelId);
    const writer = entry
      ? { id: entry.id, name: entry.name, site: entry.site }
      : { id: call.llm.modelId, name: call.llm.modelId, site: call.llm.baseUrl };
    const stepTitle = stepTitleOf(call.stepId);
    const meta = {
      runId,
      chapter: chapterNum,
      stepId: call.stepId,
      stepTitle,
      writer,
      thinking: call.thinking,
      // 交稿方据此决定网页上「思考」开关的开/关
      thinkingOn: webWriterThinkingOn(call.thinking),
      jsonMode,
      createdAt: new Date().toISOString(),
      responseFile: `${call.stepId}.response.md`,
      // 交稿协议：稿件文件必须「一次性出现」——经交稿接口（内部走 .tmp＋rename），
      // 或自行写 <stepId>.response.md.tmp 后原子改名。直接往目标文件里慢慢写不属于协议内行为。
      responseProtocol: 'atomic',
    };
    // 先写元数据再写料包：外部看到料包时元数据一定已就位
    await this.writeAtomic(`${dirRel}/${call.stepId}.request.json`, `${JSON.stringify(meta, null, 2)}\n`);
    await this.writeAtomic(requestPath, prompt);

    const since = new Date().toISOString();
    const stageText = `等待网页交稿：第 ${chapterNum} 章 · ${stepTitle}`;
    this.runState.webWait = {
      chapter: chapterNum,
      stepId: call.stepId,
      stepTitle,
      writerName: writer.name,
      requestPath,
      responsePath,
      since,
    };
    this.runState.currentStage = stageText;
    this.updateChapterRecord(chapterNum, { stage: stageText });

    // 等稿件文件。协议要求稿件原子出现（见 meta.responseProtocol）；下面的「连续两次轮询大小相同」
    // 只是协议外的兜底，不是通用的「写完」证明。无超时。
    let lastSize = -1;
    for (;;) {
      this.throwIfWebWaitCancelled(chapterNum, call.stepId);
      const stat = await fs.stat(this.abs(responsePath)).catch(() => null);
      const size = stat?.isFile() ? stat.size : -1;
      if (size > 0 && size === lastSize) break;
      lastSize = size;
      await new Promise((r) => setTimeout(r, 2000));
    }
    // 稳定判定之后、读稿之前再查一次停止：停止请求可能恰好落在上一轮取消检查之后、stat 返回之前。
    // 这是「停止优先于交稿」的最后一道闸——一旦开始读取稿件，本步骤就按已交稿处理，此后才到的停止
    // 按既有规矩办：本章跑完、下一章不再开始（与 API 路径同粒度）。
    this.throwIfWebWaitCancelled(chapterNum, call.stepId);

    const raw = await fs.readFile(this.abs(responsePath), 'utf-8');
    // 交稿方可附一份元数据（页面显示的模型名、交稿途径）；读不到不影响收稿
    const deliveredRaw = await this.readOptional(`${dirRel}/${call.stepId}.response.json`);
    let delivered: { model?: string; via?: string } | null = null;
    if (deliveredRaw.trim()) {
      try {
        delivered = JSON.parse(deliveredRaw) as { model?: string; via?: string };
      } catch {
        delivered = null;
        this.pendingDiagnostics.push(`网页写手步骤 ${call.stepId}：交稿元数据不是合法 JSON，已忽略`);
      }
    }
    const text = stripWebWrapper(raw);
    const waitedMs = Date.now() - Date.parse(since);
    this.runState.webWait = null;
    this.pendingDiagnostics.push(
      `网页写手步骤 ${call.stepId}：写手＝${writer.name}，等待 ${waitedMs} 毫秒，稿件 ${text.length} 字，交付模型＝${delivered?.model?.trim() || '未提供'}`,
    );
    if (!text) {
      this.updateChapterRecord(chapterNum, {
        status: 'failed',
        stage: '网页交稿为空，已中断',
        error: '网页写手返回空内容',
        finishedAt: new Date().toISOString(),
      });
      throw new Error('网页写手返回空内容');
    }
    return text;
  }

  // 取料包全文：只在与当前等待完全匹配时返回（runId／章号／步骤任一不符即 404）
  public async readWebWriterRequest(input: {
    runId?: unknown;
    chapter?: unknown;
    stepId?: unknown;
  }): Promise<{ ok: true; meta: WebWriterWait; text: string } | { ok: false; status: 404; error: string }> {
    const wait = this.runState.webWait;
    const { runId, chapter, stepId } = normalizeWebWriterTarget(input);
    if (
      this.runState.status !== 'running' ||
      !wait ||
      runId !== this.runState.runId ||
      chapter !== wait.chapter ||
      stepId !== wait.stepId
    ) {
      return { ok: false, status: 404, error: '当前没有在等待网页交稿的步骤，或指定的运行／章号／步骤对不上' };
    }
    const text = await this.readOptional(wait.requestPath);
    if (!text) return { ok: false, status: 404, error: '料包文件不存在或为空' };
    return { ok: true, meta: wait, text };
  }

  // 交稿：只接受与当前等待完全匹配的 runId／章号／步骤；不匹配或正文为空一律拒绝，且不写任何文件。
  public async deliverWebWriterResponse(input: {
    runId?: unknown;
    chapter?: unknown;
    stepId?: unknown;
    text?: unknown;
    model?: unknown;
    via?: unknown;
  }): Promise<
    | { ok: true; waitedMs: number }
    | { ok: false; status: 400 | 404 | 409; error: string }
  > {
    const wait = this.runState.webWait;
    if (this.runState.status !== 'running' || !wait) {
      return { ok: false, status: 404, error: '当前没有在等待网页交稿的步骤' };
    }
    const { runId, chapter, stepId } = normalizeWebWriterTarget(input);
    if (runId !== this.runState.runId || chapter !== wait.chapter || stepId !== wait.stepId) {
      return {
        ok: false,
        status: 409,
        error: `交稿目标与当前等待不一致：现在等的是 ${this.runState.runId} 第 ${wait.chapter} 章「${wait.stepTitle}」（${wait.stepId}）`,
      };
    }
    const text = typeof input.text === 'string' ? input.text : '';
    // 按「剥壳后」判空：只有一行「以下是正文：」之类的稿，剥完什么都不剩
    if (!stripWebWrapper(text)) {
      return { ok: false, status: 400, error: '稿件正文为空（去掉引导语后没有内容）' };
    }
    const model = typeof input.model === 'string' ? input.model.trim().slice(0, 80) : '';
    const via = typeof input.via === 'string' ? input.via.trim().slice(0, 20) : '';
    // 校验全部通过后才开始写文件；先写元数据再写稿件
    if (model || via) {
      await this.writeAtomic(
        `${path.dirname(wait.requestPath)}/${wait.stepId}.response.json`,
        `${JSON.stringify({ ...(model ? { model } : {}), ...(via ? { via } : {}), deliveredAt: new Date().toISOString() })}\n`,
      );
    }
    await this.writeAtomic(wait.responsePath, text);
    return { ok: true, waitedMs: Date.now() - Date.parse(wait.since) };
  }

  // 流水线正占着当前项目的原因：切换中、启动中（预检还没做完）、在跑、暂停；空闲时为 null。
  // 切换项目、新建后的自动切换、启动流水线都以它为准——哪一种状态下都不能让批次写到别的书上去。
  public busyReason(): 'switching' | 'starting' | 'running' | 'paused' | null {
    if (this.switching) return 'switching';
    if (this.starting) return 'starting';
    const status = this.runState.status;
    return status === 'running' || status === 'paused' ? status : null;
  }

  // 切换当前项目的闸：要在第一个异步等待之前调用，占到了才允许往下改本机设置；改完（或改失败）调 endProjectSwitch 抬闩。
  // 占不到＝有批次启动中／在跑／暂停，或者另一次切换还没落盘——调用方按 busyReason() 说明原因
  public beginProjectSwitch(): boolean {
    if (this.busyReason()) return false;
    this.switching = true;
    return true;
  }

  public endProjectSwitch(): void {
    this.switching = false;
  }

  public async startRun(overrideConfig?: Partial<PipelineRunnerConfig>): Promise<PipelineRunState> {
    // 检查与落闩之间没有异步等待：两个启动请求几乎同时到时，只有先到的那个进得来；切换还没落盘时启动也进不来。
    // 批次暂停待复核后再点启动是允许的（那是恢复，不是另起一批）
    if (this.switching) {
      throw new Error('正在切换项目，等切换完成再启动');
    }
    if (this.starting || this.runState.status === 'running') {
      throw new Error(
        this.starting
          ? '流水线任务正在启动，等预检做完再试'
          : '流水线任务正在运行中，请等待当前章节完成或先停止任务。',
      );
    }
    // 启动闸：一进门（第一个异步等待之前）就落闩。启动预检要等网络与文件，这段时间里切项目、
    // 新建后自动切换一律拒绝，已认定的当前项目也不再重认——否则批次会在「页面已经切走」之后写回原来那本书
    this.starting = true;
    // 启动时重新认一次当前项目：空闲期间顶栏切过项目、而流水线还没被调用过的话，身上留的是旧认定
    this.activeProject = null;
    try {
      return await this.startPinned(overrideConfig);
    } finally {
      this.starting = false;
    }
  }

  private async startPinned(overrideConfig?: Partial<PipelineRunnerConfig>): Promise<PipelineRunState> {
    const config = overrideConfig
      ? await this.saveConfig(overrideConfig)
      : await this.loadConfig();

    // 启动前逐个模型步骤做密钥与端点预检（13 步各自可能用不同供应商）
    const checkedUrls = new Set<string>();
    let writerIdentity = '';
    let blindIdentity = '';
    for (const step of MODEL_STEP_CATALOG) {
      const resolved = resolveStepLlm(config, step.id);
      if (!resolved) throw new Error(`未知模型步骤：${step.id}`);
      const prof = resolved.llm;
      if (step.id === 'draft-write') {
        writerIdentity = `${prof.provider}|${prof.baseUrl}|${prof.modelId}`;
      }
      if (step.id === 'review-blind') {
        blindIdentity = `${prof.provider}|${prof.baseUrl}|${prof.modelId}`;
      }
      if (prof.provider === 'web') {
        // 网页写手不走 API：不查密钥与端点，只核对它在登记表里且已验证可用
        const entry = findWebWriter(prof.modelId);
        if (!entry?.ready) {
          throw new Error(
            `网页写手「${prof.name || prof.modelId}」尚未验证可用，不能指派给「${stepTitleOf(step.id)}」。请在写作方案里给这一步换回 API 模型档案。`,
          );
        }
        continue;
      }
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
    // 出卡提示词照编排器自己的卡模板拼装：模板文件不在或三段缺一段就不启动（宁可不开跑，不拿残缺模板出卡）
    await this.loadCardTemplate();
    // 判官≠写手是硬约束（双席审计 A5）：两者指到同一份模型时启动即拦——
    // 同一个模型自己写自己审，盲审会跟着写手走眼，文案上「独立读者」就成了谎话。
    if (writerIdentity && writerIdentity === blindIdentity) {
      throw new Error(
        '独立盲审与正文执笔指向了同一个模型——判官会跟着写手走眼。请在写作方案里给「独立读者三问盲审」换一份不同供应商或不同模型的档案（如出卡执笔用 glm-5.4 时，盲审用 agnes）。',
      );
    }
    // 作者红线文件每个项目一份：项目里没有就照系统默认模板生成。放在预检全部通过之后——
    // 被拦下的启动不留任何文件改动；生成这件事记进首章诊断，作者在工作台上看得见
    if (await this.ensureAuthorRedlinesFile()) {
      this.pendingDiagnostics.push(
        `作者红线文件：项目里没有，已按系统默认模板生成（${this.paths.authorRedlinesRel}）`,
      );
    }

    // 「重出卡章号」是一次性指令：预检通过、本批确定启动即消费，清掉存量——
    // 免得返工重启或下一批静默重出，把人工修好的卡覆盖掉
    if (config.recardChapter !== 0) {
      await this.saveConfig({ recardChapter: 0 });
    }

    const chapterNums = buildChapterRange(config.startChapter, config.endChapter);
    this.cancelRequested = false;
    this.webWaitCancelled = false;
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
      webWait: null,
    };

    this.activePromise = this.executeBatch(config).catch((err) => {
      if (err instanceof WebWaitCancelledError) {
        // 等待网页交稿时被停止：按取消收尾，不算执行失败
        this.runState.status = 'cancelled';
        this.runState.currentStage = '已按请求停止（等待网页交稿时停止）';
        this.runState.finishedAt = new Date().toISOString();
        return;
      }
      this.runState.status = 'failed';
      this.runState.error = formatLlmErrorMessage(err);
      this.runState.finishedAt = new Date().toISOString();
      // 出错时正在跑的那一章别停在「运行中」：标成出错并带上原因，与批次状态对得上
      const failedChapter = this.runState.currentChapter;
      if (failedChapter) {
        this.updateChapterRecord(failedChapter, {
          status: 'failed',
          stage: '批次出错中止',
          error: this.runState.error,
          finishedAt: this.runState.finishedAt,
        });
      }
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
    const snapRel = `${this.paths.historyRel}/${kind}_${baseName}.${safeModel}.${stamp}.md`;
    await fs.mkdir(this.abs(this.paths.historyRel), { recursive: true });
    await fs.writeFile(this.abs(snapRel), existing, 'utf-8');
    return snapRel;
  }

  // 第 21 步「新人物立卡」：卡定稿后，出场栏里点了名却没有人物卡的新人物，一人一次调用立卡。
  // 代码查漏（零模型调用）→ 模型先判是不是过场路人 → 入库前把关（不过重写一次）→ 写入 characters/。
  // 已有的人物卡一律不覆盖；立成的新卡当场入册，第 24 步给写手备料时就带得上。
  private async createCardsForNewCast(args: {
    chapterNum: string;
    cardMarkdown: string;
    allCharacterNames: string[];
    call: {
      stepId: string;
      llm: LlmModelConfig;
      thinking: PipelineThinkingLevel;
      allowThinkingFallback: boolean;
    };
    callStep: (
      call: {
        stepId: string;
        llm: LlmModelConfig;
        thinking: PipelineThinkingLevel;
        allowThinkingFallback: boolean;
      },
      prompt: string,
      jsonMode?: boolean,
    ) => Promise<string>;
    forbidNames: string[];
    diagnosticNotes: string[];
  }): Promise<void> {
    const { chapterNum, cardMarkdown, allCharacterNames, call, callStep, forbidNames, diagnosticNotes } =
      args;
    const candidates = extractUncardedCast(cardMarkdown, allCharacterNames);
    if (candidates.length === 0) return;

    // 样例卡：本章主视角的那张；不在册就取在册第一张；一张都没有＝没有体例可照，不立
    const povName = this.extractPovFromCard(cardMarkdown, allCharacterNames);
    const exemplarName = allCharacterNames.includes(povName) ? povName : allCharacterNames[0];
    const exemplarCard = exemplarName
      ? await this.readOptional(`${this.paths.charsRel}/${exemplarName}.md`)
      : '';
    if (!exemplarCard.trim()) {
      diagnosticNotes.push(
        `新人物立卡：${candidates.map((c) => c.name).join('、')} 没有人物卡，但人物卡目录里没有样例卡可照体例，未立卡`,
      );
      return;
    }

    const planLinesAll = (await this.readOptional(this.paths.planRel)).split(/\r?\n/);
    const chapterIndex = Number(chapterNum);
    const proseByChapter: string[] = [];
    for (let n = 1; n < chapterIndex && n <= 99; n++) {
      const t = await this.readOptional(`${this.paths.draftsRel}/第${String(n).padStart(2, '0')}章.md`);
      if (t.trim()) proseByChapter.push(t);
    }
    const cardLinesAll = cardMarkdown.split(/\r?\n/);

    for (const c of candidates) {
      const cardLines = cardLinesAll.filter((l) => l.includes(c.name)).slice(0, 12);
      const planLines = planLinesAll
        .filter((l) => l.includes(c.name))
        .slice(0, 10)
        .map((l) => l.slice(0, 600));
      const proseExcerpts: string[] = [];
      let budget = 2500;
      for (const text of proseByChapter) {
        for (const para of text.split(/\n\s*\n/)) {
          if (!para.includes(c.name)) continue;
          const piece = para.trim().slice(0, 400);
          if (piece.length > budget) break;
          proseExcerpts.push(piece);
          budget -= piece.length;
          if (proseExcerpts.length >= 6) break;
        }
        if (proseExcerpts.length >= 6 || budget <= 0) break;
      }
      const fileName = characterCardFileName(c.name);
      if (!fileName) {
        diagnosticNotes.push(`新人物立卡：${c.name} 的名字做不成文件名，未立卡`);
        continue;
      }
      const targetRel = `${this.paths.charsRel}/${fileName}`;
      const prompt = buildCharacterCardPrompt({
        book: this.book,
        name: c.name,
        chapterNum,
        cardLines,
        planLines,
        proseExcerpts,
        exemplarCard,
        forbidNames,
      });

      this.runState.currentStage = `第 ${chapterNum} 章：新人物立卡（${c.name}·${call.llm.modelId}）`;
      this.updateChapterRecord(chapterNum, { stage: '新人物立卡' });

      let parsed = parseCharacterCardReply(await callStep(call, prompt));
      if (parsed.kind === 'skip') {
        diagnosticNotes.push(
          `新人物立卡：${c.name} 判为过场路人，不立卡（${parsed.reason || '未给理由'}）`,
        );
        continue;
      }
      let problem = validateCharacterCard(parsed.text, c.name, forbidNames);
      if (problem !== null) {
        // 没过关重写一次：把没过的原因原样带回去
        parsed = parseCharacterCardReply(
          await callStep(
            call,
            `${prompt}\n\n——上一稿没过：${problem}。请按上面的要求重写，只输出人物卡全文。`,
          ),
        );
        if (parsed.kind === 'skip') {
          diagnosticNotes.push(
            `新人物立卡：${c.name} 判为过场路人，不立卡（${parsed.reason || '未给理由'}）`,
          );
          continue;
        }
        problem = validateCharacterCard(parsed.text, c.name, forbidNames);
        if (problem !== null) {
          diagnosticNotes.push(`新人物立卡：${c.name} 未入库（${problem}）——写手本次拿不到他的人物卡`);
          continue;
        }
      }
      if ((await this.readOrNull(targetRel)) !== null) {
        // 盘上已经有同名文件（别的会话刚建的）：以盘上那份为准，不覆盖
        if (!allCharacterNames.includes(c.name)) allCharacterNames.push(c.name);
        diagnosticNotes.push(`新人物立卡：${c.name} 已有人物卡文件，未覆盖`);
        continue;
      }
      // 前言客套话由代码剥掉（作者 2026-12-20 定）：人物卡从第一行 # 标题起算
      const cardText = (stripBeforeTitle(parsed.text) ?? parsed.text).trim();
      await fs.mkdir(this.abs(this.paths.charsRel), { recursive: true });
      await fs.writeFile(this.abs(targetRel), `${cardText}\n`, 'utf-8');
      allCharacterNames.push(c.name);
      diagnosticNotes.push(
        `新人物立卡：${c.name} → ${targetRel}（${cardText.length} 字，${call.llm.modelId}）`,
      );
    }
  }

  // 视角人物名单，按场的先后：出场栏第一行「视角安排」里点到名的在册人物（按场景切换的章括号里列着），
  // 加上人物行里标了「视角」的；卡面没写视角安排的按单视角（第一个标了视角的人物行）。一个都认不出时
  // 沿用旧兜底。机检定位与给写手备料都用这份名单——按场景切换的章，每个视角人物都算 POV。
  private extractPovNames(cardMarkdown: string, allCharacterNames: string[]): string[] {
    const out: string[] = [];
    const lines = cardMarkdown.split(/\r?\n/);
    const arrangement = readPovArrangement(cardMarkdown);
    if (arrangement.declared) {
      for (const name of allCharacterNames) {
        if (arrangement.text.includes(name) && !out.includes(name)) out.push(name);
      }
    }
    for (const line of lines) {
      if (/^\s*[-*]?\s*视角安排[:：]/.test(line)) continue;
      if ((line.includes('视角') || /pov/i.test(line)) && line.includes('——')) {
        const candidate = line.replace(/^[-\s*]+/, '').split('——')[0]?.trim();
        if (candidate && !out.includes(candidate)) out.push(candidate);
      }
    }
    if (out.length === 0) {
      // 兜底视角人物：项目配置「POV 人物表」的第一位（得在名册里），没配就取名册第一位；两样都没有就不兜底
      const configured = this.activeProject?.povNames[0];
      const fallback =
        configured && allCharacterNames.includes(configured) ? configured : allCharacterNames[0];
      if (fallback) out.push(fallback);
    }
    return out;
  }

  private extractPovFromCard(
    cardMarkdown: string,
    allCharacterNames: string[],
  ): string {
    return this.extractPovNames(cardMarkdown, allCharacterNames)[0];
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
        source_ref: `${this.book.volumePlanRel} 拍 ${numInt}`,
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
      this.abs(this.paths.planningStateRel),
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
    diagnosticNotes: string[];
  }): Promise<{ rc: number; cardMarkdown: string; summaryNote: string }> {
    const { cardRel, kwRel, num, forbidNames, allCharacterNames, stateObj, numInt, diagnosticNotes } =
      params;

    // 红线第 1 行由程序写死（作者 2026-12-20 定）：带上覆盖旗子，模型手填的内容被覆盖时留痕
    const prefillRes = await this.runPython([
      'system/review/prefill_card_constants.py',
      cardRel,
      '--config',
      this.paths.configRel,
      '--overwrite-unknown',
    ]);
    if (prefillRes.output.includes('丢弃无法识别的原内容')) {
      diagnosticNotes.push(`卡面红线第 1 行已由系统按配置写死（${prefillRes.output.split('\n').find((l) => l.includes('丢弃无法识别的原内容'))?.trim() ?? ''}）`);
    }
    if (prefillRes.exitCode !== 0) {
      diagnosticNotes.push(`卡面常量预填未完成：${summarizeCheckFailure(prefillRes.output) || '脚本没说明原因'}`);
    }
    const cardMarkdown = await fs.readFile(this.abs(cardRel), 'utf-8');

    // 第四道（纯代码）先算：出场点名自洽——声明不出场的人被同时提取为在场＝卡面自相矛盾。
    // 冲突时在此拦下返回：kw 文件与 planning_state 登记都不发生（拒绝路径零副作用，#7 验收 P1）。
    // prefill_card_constants 是卡面定型的本步动作、先于全部卡检执行，不算落账。
    const cast = summarizeCardCast(cardMarkdown, allCharacterNames);
    if (cast.conflicts.length > 0) {
      const note = `卡检（常量预填＋四道）：dispatch=未执行, deps=未执行, keywords=未执行, cast=2（出场点名冲突：${cast.conflicts.join('、')}（既列在场行又声明不出场））`;
      return { rc: 2, cardMarkdown, summaryNote: note };
    }
    const castNote =
      cast.present.length === 0
        ? '出场段未点名任何在册人物（写手档案将走兜底，只记不拦）'
        : `在场 ${cast.present.length} 人／回避 ${cast.absent.length} 人`;

    // Sync absent keywords file from ## 出场（扫全部「不出场」点名行——此前只认第一行，多行声明会漏禁）
    const absentMatches = extractAbsentCharacters(cardMarkdown, allCharacterNames);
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
      this.paths.configRel,
      '--retired',
      forbidNames.join(','),
      cardRel,
    ]);
    const depsRes = await this.runPython([
      'system/review/check_planning_dependencies.py',
      '--state',
      this.paths.planningStateRel,
      '--card',
      cardRel,
      '--chapter',
      num,
    ]);
    // kw 机检补名册输入（#7 二审附注）：不传 --roster 时，非名册的「不出场」声明（如职能指代）
    // 会产生漏禁 WARN，而 TS 侧回避词同步按名册过滤——两侧名册口径对齐
    const rosterTmp = path.join(os.tmpdir(), `kx-roster-ch${numInt}-${Date.now()}.txt`);
    await fs.writeFile(rosterTmp, `${allCharacterNames.join('\n')}\n`, 'utf-8');
    const kwRes = await this.runPython([
      'system/review/check_keywords_vs_card.py',
      cardRel,
      kwRel,
      '--roster',
      rosterTmp,
    ]);
    await fs.rm(rosterTmp, { force: true });

    // 第四道已在最前算过（冲突＝提前返回）；此处只汇总其余三道＋出cast 结论。
    // 哪道没过就把脚本原话带上：只留一个数字，人工复核时无从下手
    const why = (res: { exitCode: number; output: string }): string =>
      res.exitCode === 0 ? '' : `（${summarizeCheckFailure(res.output) || '脚本没说明原因'}）`;
    const worstRc = Math.max(dispatchRes.exitCode, depsRes.exitCode, kwRes.exitCode);
    const note = `卡检（常量预填＋四道）：dispatch=${dispatchRes.exitCode}${why(dispatchRes)}, deps=${depsRes.exitCode}${why(depsRes)}, keywords=${kwRes.exitCode}${why(kwRes)}, cast=0（${castNote}）`;
    return { rc: worstRc, cardMarkdown, summaryNote: note };
  }

  private async runDraftDiagnostics(params: {
    draftRel: string;
    prevDraftRel?: string;
    presentNames: string[];
    povNames: string[];
    allCharacterNames: string[];
    hasObjects: boolean;
  }): Promise<string[]> {
    const notes: string[] = [];
    const { draftRel, prevDraftRel, presentNames, povNames, allCharacterNames, hasObjects } =
      params;

    const namesArg = (
      presentNames.length > 0 ? presentNames : allCharacterNames.slice(0, 5)
    ).join(',');
    const priorArg = allCharacterNames.filter((n) => !povNames.includes(n)).join(',');
    const povRes = await this.runPython([
      'system/review/check_pov_order.py',
      draftRel,
      '--names',
      namesArg,
      '--pov',
      povNames.join(','),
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
        this.paths.objectLedgerRel,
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
    const raw = await this.readOptional(this.paths.statusRel);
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
      await fs.writeFile(this.abs(this.paths.statusRel), updated, 'utf-8');
    }
  }

  private async executeBatch(config: PipelineRunnerConfig): Promise<void> {
    // 出卡用的卡模板整批只读这一次（预检已验过它在、三段齐）
    const cardTemplate = await this.loadCardTemplate();
    // 逐步骤真源：每个模型步骤按写作方案里自己那行执行（模型/温度/上限/深度/降级策略）
    const stepCall = (stepId: string) => {
      const resolved = resolveStepLlm(config, stepId);
      if (!resolved) throw new Error(`未知模型步骤：${stepId}`);
      return {
        stepId,
        llm: resolved.llm,
        thinking: resolved.thinking,
        allowThinkingFallback: resolved.allowThinkingFallback,
      };
    };
    const arcCall = stepCall('arc-calibrate');
    const cardGenCall = stepCall('card-generate');
    const cardSelfCall = stepCall('card-self-review');
    const cardFixCall = stepCall('card-revise');
    const characterCardCall = stepCall('character-card-create');
    const writeCall = stepCall('draft-write');
    const dialogueCall = stepCall('dialogue-review');
    const rethinkCall = stepCall('draft-rethink');
    const reviseCall = stepCall('draft-revise');
    const retryCall = stepCall('draft-verify-retry');
    const blindCall = stepCall('review-blind');
    const factsCall = stepCall('fact-summary');
    const objectsCall = stepCall('object-ledger');
    const stateChangeCall = stepCall('state-change');

    const cfgRaw = await this.readOptional(this.paths.configRel);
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

    const charFiles = (await fs.readdir(this.abs(this.paths.charsRel)).catch(() => []))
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

      // 统一模型调用入口：带步骤自己的降级策略，并把调用层的降级标记收割进本章诊断。
      // 降级必须可查——「关推理的稿冒充开推理的稿」是质量档的大忌（双席审计 A 项）。
      // callStepReply 连「回话是不是被输出上限掐断」一起给（交整章正文的步骤要听这个）；callStep 只要文字。
      const callStepReply = async (
        call: {
          stepId: string;
          llm: LlmModelConfig;
          thinking: PipelineThinkingLevel;
          allowThinkingFallback: boolean;
        },
        prompt: string,
        jsonMode = false,
      ): Promise<ModelReply> => {
        try {
          if (this.webWaitCancelled) throw new WebWaitCancelledError();
          // 网页写手步骤：不调 API，落料包、等稿件文件（外部交稿），到了就当该步的模型输出
          if (call.llm.provider === 'web') {
            return {
              text: await this.runWebWriterStep(call, prompt, jsonMode, num),
              truncated: false,
            };
          }
          return await this.callModel(
            call.llm,
            prompt,
            call.thinking,
            jsonMode,
            call.allowThinkingFallback,
          );
        } finally {
          // 成功与失败都要收割：降级标记不许滞留到下一章的诊断里
          if (this.pendingDiagnostics.length > 0) {
            diagnosticNotes.push(...this.pendingDiagnostics.splice(0));
            // 顺手刷到章记录上：批次中途出错中止时，出错那一步的实测也留在页面上查得到
            // （原先章记录停在中止前的样子，只看得到一句「调用失败」）
            this.updateChapterRecord(num, { diagnosticNotes: [...diagnosticNotes] });
          }
        }
      };
      const callStep = async (
        ...args: Parameters<typeof callStepReply>
      ): Promise<string> => (await callStepReply(...args)).text;

      const stateRaw = await this.readOptional(this.paths.planningStateRel);
      const stateObj = (stateRaw ? JSON.parse(stateRaw) : {}) as {
        plan_version?: number;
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

      const emRaw = await this.readOptional(this.paths.emergenceRel);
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
        const planText = await this.readOptional(this.paths.planRel);
        const recentFacts = (stateObj.facts ?? [])
          .slice(-5)
          .map((f) => `- ${f.fact_id}: ${f.claim}`)
          .join('\n');
        const arcPrompt = buildArcCalibrationPrompt({
          book: this.book,
          chapterNum: num,
          questions: ARC_CHECKPOINT_QUESTIONS,
          recentSummaries: recentFacts || '（暂无历史事实记录）',
          volumePlanText: planText.slice(0, 4500),
          lastCheckpointChapter: cpCheck.lastCheckpointChapter,
        });
        const arcResText = await callStep(arcCall, arcPrompt, true);
        const parsedArc = parseArcMemoJson(arcResText);
        if (parsedArc.memo) {
          cachedArcMemo = parsedArc.memo;
          stateObj.last_arc_memo = cachedArcMemo;
        }
        diagnosticNotes.push(parsedArc.note);
        stateObj.last_arc_checkpoint_chapter = Math.max(0, numInt - 1);
        await fs.writeFile(
          this.abs(this.paths.planningStateRel),
          `${JSON.stringify(stateObj, null, 2)}\n`,
          'utf-8',
        );
        calibratedThisChapter = true;
      }

      const prevNumStr = String(Math.max(1, numInt - 1)).padStart(2, '0');
      const prevDraftRel = numInt > 1 ? `${this.paths.draftsRel}/第${prevNumStr}章.md` : undefined;
      const prevDraft = prevDraftRel ? await this.readOptional(prevDraftRel) : '';
      const worldAnchorText = await this.readOptional(this.paths.worldRel);
      const planText = await this.readOptional(this.paths.planRel);
      const beats = parseVolumeOneBeats(planText);
      const targetBeat = beats.find((b) => b.beat === numInt);
      const beatHint = targetBeat
        ? `拍 ${targetBeat.beat}（${targetBeat.title}）：${targetBeat.summary}｜发动机：${targetBeat.engine}｜承重拍点：${targetBeat.weightPoint}`
        : `第 ${num} 章（请紧扣《${this.book.volumeName}规划》上下拍点自然延展）`;
      const nextBeat = beats.find((b) => b.beat === numInt + 1);
      const nextBeatHint = nextBeat
        ? `下一拍 ${nextBeat.beat}（${nextBeat.title}）：${nextBeat.summary}｜承重拍点：${nextBeat.weightPoint}`
        : '（暂无明确下一拍摘要）';

      const objectsRaw = await this.readOptional(this.paths.objectLedgerRel);
      let activeObjects = normalizeObjectLedger(
        objectsRaw ? JSON.parse(objectsRaw) : [],
      );
      const activeObjectsSummary = formatObjectLedgerForPrompt(activeObjects);

      const cardRel = `${this.paths.cardsRel}/第${num}章.md`;
      const kwRel = `${this.paths.keywordsRel}/第${num}章.txt`;
      const draftRel = `${this.paths.draftsRel}/第${num}章.md`;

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
        // 「上一章事实」按 fact_id 章号取（账本按完成顺序追加，返工补录会乱序——按数组末尾取
        // 会把补录章当成上一章）。priorFactIds＝章号最近的最多两条。
        const { prevFact, priorFactIds } = pickPreviousFacts(stateObj.facts ?? [], numInt);
        // 出卡时卡还没生成：在场人物取「上一章卡的出场栏 ∪ 本章拍点里点到名的人」，推不出则喂全量人物卡。
        // 不喂上一章正文——正文不是卡，提取器认不出人（曾因此回退成全量人物卡都喂）
        const prevCardForCast = await this.readOptional(
          `${this.paths.cardsRel}/第${String(numInt - 1).padStart(2, '0')}章.md`,
        );
        const cardTimePresent = extractPlannerCast(
          prevCardForCast ?? '',
          beatHint,
          allCharacterNames,
        );
        const cardProfileBlocks = await Promise.all(
          (cardTimePresent.length > 0 ? cardTimePresent : allCharacterNames).map(
            async (name) => {
              const p = await this.readOptional(`${this.paths.charsRel}/${name}.md`);
              return p ? p.trim() : '';
            },
          ),
        );
        // 近几章脉络：读前 4 章已有卡的开头（标题＋场景发动机），让规划师看得见最近几步棋
        const recentBriefs: string[] = [];
        for (let back = Math.min(4, numInt - 1); back >= 1; back--) {
          const n = numInt - back;
          const brief = await this.readOptional(
            `${this.paths.cardsRel}/第${String(n).padStart(2, '0')}章.md`,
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
        const { authorRedlines } = await this.loadAuthorRedlines();
        // 规划版本取账本现值（以前提示词里写死 2，账本升过版的项目出卡必被依赖检查拦）
        const planVersion = typeof stateObj.plan_version === 'number' ? stateObj.plan_version : 2;
        const cardPrompt = buildCardGenerationPrompt({
          book: this.book,
          chapterNum: num,
          planVersion,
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
          sourcePaths: [
            `人物卡目录＝${this.paths.charsRel}/`,
            `世界观＝${this.paths.worldRel}`,
            `分卷规划＝${this.paths.planRel}`,
            `章节卡目录＝${this.paths.cardsRel}/`,
          ],
          authorRedlines,
          ...cardTemplate,
        });
        // 机检标记行由程序写回（作者 2026-12-20 定）：整行都是程序才算得准的事，模型照抄偶尔走样
        // （版本号写错、标记行出现两次、JSON 写坏），一走样卡检就拦停、卡的内容其实没事
        const depsLine = buildCardDependenciesLine({
          chapterNum: num,
          planVersion,
          priorFactIds,
          volumePlanRel: this.book.volumePlanRel,
        });
        cardMarkdown = await callStep(cardGenCall, cardPrompt);
        // 卡面杂务由代码统一（作者 2026-12-20 定）：剥代码栅栏→删客套前言→固定字段名纠偏→
        // 剥账本代号→注释清光→标题行重建→红线第 1 行兜底→机检标记行写回。模型只管内容。
        cardMarkdown = stripMarkdownFence(cardMarkdown);
        cardMarkdown = stripBeforeTitle(cardMarkdown) ?? cardMarkdown;
        cardMarkdown = normalizeCardPointerLabels(cardMarkdown);
        cardMarkdown = stripObjectCodeTokens(cardMarkdown);
        cardMarkdown = stripCardHtmlComments(cardMarkdown);
        cardMarkdown = normalizeCardTitleLine(cardMarkdown, num);
        cardMarkdown = ensureCardConstantsLine(cardMarkdown);
        cardMarkdown = pinCardDependenciesLine(cardMarkdown, depsLine);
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
          diagnosticNotes,
        });
        cardMarkdown = firstCheck.cardMarkdown;
        cardCheckRc = firstCheck.rc;
        diagnosticNotes.push(firstCheck.summaryNote);

        // 卡面自省六项（永远执行）。结论读不出来就再叫一次，最多两次；两次都没交出结论＝把这一章拦下待复核，
        // 不许当成「不用改」往下走（同写后反省；作者 2026-12-20 定）。
        this.runState.currentStage = `第 ${num} 章：卡面自省六项（${cardSelfCall.llm.modelId}）`;
        this.updateChapterRecord(num, { stage: '卡面自省六项' });
        const selfReviewOutcome = await callJsonStepWithRetry(
          () =>
            callStep(
              cardSelfCall,
              buildCardSelfReviewPrompt({
                chapterNum: num,
                cardMarkdown,
                prevChapterEnding: prevDraft.slice(-1400) || '（无前章内容）',
                nextBeatHint,
                activeObjectsSummary,
              }),
              true,
            ),
          parseRethinkJson,
        );
        for (const raw of selfReviewOutcome.failedRaw) {
          diagnosticNotes.push(`卡面自省回话没解析出结论：${raw || '（空）'}`);
        }
        if (selfReviewOutcome.parsed === null) {
          this.runState.currentStage = `第 ${num} 章：卡面自省没交出结论，已暂停待复核`;
          this.updateChapterRecord(num, {
            status: 'paused',
            stage: '卡面自省两次都没交出结论，已暂停待复核',
            cardCheckRc,
            diagnosticNotes: [...diagnosticNotes],
            finishedAt: new Date().toISOString(),
          });
          this.runState.status = 'paused';
          this.runState.pauseReason = `第 ${num} 章卡面自省两次都没交出结论（多半是思考把输出额度用光、结论被截断），已拦下：这张卡没经过自省，不往下写。把步骤表第 17 步「卡面自省六项」的输出上限调大后再启动；保持全闭环会重出卡，想留住这张卡就先切到「按卡写正文」。`;
          this.runState.finishedAt = new Date().toISOString();
          return;
        }
        cardSelfReviewed = true;
        if (selfReviewOutcome.attempts > 1) {
          diagnosticNotes.push('卡面自省第一次没交出结论，重试后拿到了结论');
        }
        const parsedCardRev = selfReviewOutcome.parsed;
        diagnosticNotes.push(`卡面自省：${parsedCardRev.summary}`);

        if (parsedCardRev.needsRevise) {
          this.runState.currentStage = `第 ${num} 章：按自省修补章节卡`;
          this.updateChapterRecord(num, { stage: '修补章节卡并复检' });
          cardMarkdown = await callStep(cardFixCall, buildCardRevisePrompt({
              chapterNum: num,
              cardMarkdown,
              issues: parsedCardRev.issues,
              plan: parsedCardRev.plan,
              forbidNames,
              prevChapterEnding: prevDraft.slice(-1400) || '（无前章内容）',
              activeObjectsSummary,
              nextBeatHint,
            }),
          );
          cardMarkdown = normalizeCardPointerLabels(cardMarkdown);
          // 修卡回合同样过一遍代码统一（栅栏／前言／字段名／账本代号／注释／标题／红线第 1 行／机检标记行）
          cardMarkdown = stripMarkdownFence(cardMarkdown);
          cardMarkdown = stripBeforeTitle(cardMarkdown) ?? cardMarkdown;
          cardMarkdown = normalizeCardPointerLabels(cardMarkdown);
          cardMarkdown = stripObjectCodeTokens(cardMarkdown);
          cardMarkdown = stripCardHtmlComments(cardMarkdown);
          cardMarkdown = normalizeCardTitleLine(cardMarkdown, num);
          cardMarkdown = ensureCardConstantsLine(cardMarkdown);
          cardMarkdown = pinCardDependenciesLine(cardMarkdown, depsLine);
          await fs.writeFile(this.abs(cardRel), `${cardMarkdown.trim()}\n`, 'utf-8');
          const secondCheck = await this.runFourCardChecks({
            cardRel,
            kwRel,
            num,
            forbidNames,
            allCharacterNames,
            stateObj,
            numInt,
            diagnosticNotes,
          });
          cardMarkdown = secondCheck.cardMarkdown;
          cardCheckRc = secondCheck.rc;
          cardRevised = true;
          const checkIdx = diagnosticNotes.findIndex((d) => d.startsWith('卡检（常量预填＋四道）：'));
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
          diagnosticNotes,
        });
        cardMarkdown = preCheck.cardMarkdown;
        cardCheckRc = preCheck.rc;
        diagnosticNotes.push(preCheck.summaryNote);
      }

      // 卡面闸门：卡检未过＝把问题拦住，不带着坏卡写正文（新出的卡与已有的卡一视同仁）
      if (cardCheckRc !== undefined && cardCheckRc !== 0 && config.mode !== 'card-only') {
        const checkNote =
          diagnosticNotes.find((d) => d.startsWith('卡检（常量预填＋四道）：'))?.replace('卡检（常量预填＋四道）：', '') ?? '';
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

      // 第 21 步：新人物立卡——出场栏里点了名却没有人物卡的新人物（代码查漏、模型执笔）。
      // 只在卡检通过后做；立不成只记诊断、不拦流程，正文照写。
      if (cardCheckRc === 0 || cardCheckRc === undefined) {
        await this.createCardsForNewCast({
          chapterNum: num,
          cardMarkdown,
          allCharacterNames,
          call: characterCardCall,
          callStep,
          forbidNames,
          diagnosticNotes,
        });
        if (diagnosticNotes.some((d) => d.startsWith('新人物立卡：'))) {
          this.updateChapterRecord(num, { diagnosticNotes: [...diagnosticNotes] });
        }
      }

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
      const povNames = this.extractPovNames(cardMarkdown, allCharacterNames);
      const profileBlocks = await Promise.all(
        (presentNames.length > 0 ? presentNames : allCharacterNames.slice(0, 4)).map(
          async (name) => {
            const p = await this.readOptional(`${this.paths.charsRel}/${name}.md`);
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
        book: this.book,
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

      // 第 25 步：执笔。整章正文是从接口整段拿回来的——回话被输出上限掐断时文字上看不出来，
      // 得听接口的。半截稿不落盘、重写一次；两次都被掐断就拦下待复核（作者 2026-12-19 定）。
      const writeOutcome = await callWholeTextStepWithRewrite(() =>
        callStepReply(writeCall, writePrompt),
      );
      for (const cut of writeOutcome.cutOffs) {
        diagnosticNotes.push(`执笔回话被输出上限掐断：${cut}——半截稿没落盘`);
      }
      if (writeOutcome.reply === null) {
        this.runState.currentStage = `第 ${num} 章：执笔两次都被输出上限掐断，已暂停待复核`;
        this.updateChapterRecord(num, {
          status: 'paused',
          stage: '执笔两次都被输出上限掐断，已暂停待复核',
          diagnosticNotes: [...diagnosticNotes],
          finishedAt: new Date().toISOString(),
        });
        this.runState.status = 'paused';
        this.runState.pauseReason = `第 ${num} 章执笔两次都被输出上限掐断（写手没在额度内写完整章），已拦下：半截稿不落盘、不往下写。把步骤表第 25 步「正文执笔」的输出上限调大后再启动；保持全闭环会重出卡，想留住这张卡就先切到「按卡写正文」。`;
        this.runState.finishedAt = new Date().toISOString();
        return;
      }
      if (writeOutcome.attempts > 1) {
        diagnosticNotes.push('执笔重写一次后拿到了完整的一稿');
      }
      // 正文杂务由代码统一（作者 2026-12-20 定）：引号、标题前缀、注释、文末杂行——
      // 每一处整章改写的回话都过这一道，模型只管内容。
      let draftText = normalizeDraftText(writeOutcome.reply.text, num);
      await fs.mkdir(path.dirname(this.abs(draftRel)), { recursive: true });
      await fs.writeFile(this.abs(draftRel), `${draftText.trim()}\n`, 'utf-8');

      // 交整章正文的三处改写（按反省定点微调／机检失败自动返修／盲审 F 级返修）与执笔同一个规矩：
      // 回话被输出上限掐断就不算数——半截稿不落盘，原样再叫一次；两次都被掐断交回 text=null，
      // 由调用方把这一章拦下，盘上原来的整章稿不动（作者 2026-12-20 定）。
      const rewriteWholeChapter = async (
        stepLabel: string,
        call: Parameters<typeof callStepReply>[0],
        prompt: string,
      ): Promise<{ text: string | null; attempts: number }> => {
        const outcome = await callWholeTextStepWithRewrite(() => callStepReply(call, prompt));
        for (const cut of outcome.cutOffs) {
          diagnosticNotes.push(`${stepLabel}回话被输出上限掐断：${cut}——半截稿没落盘`);
        }
        if (outcome.reply !== null && outcome.attempts > 1) {
          diagnosticNotes.push(`${stepLabel}重写一次后拿到了完整的一稿`);
        }
        return { text: outcome.reply?.text ?? null, attempts: outcome.attempts };
      };
      // 两次都被掐断：这一章停下来待复核。kept＝盘上留的是哪份稿、什么没做
      const pauseChapterForCutOff = (stepTitle: string, stepNo: number, kept: string): void => {
        this.runState.currentStage = `第 ${num} 章：${stepTitle}两次都被输出上限掐断，已暂停待复核`;
        this.updateChapterRecord(num, {
          status: 'paused',
          stage: `${stepTitle}两次都被输出上限掐断，已暂停待复核`,
          draftChars: stripAsciiWs(draftText).length,
          diagnosticNotes: [...diagnosticNotes],
          finishedAt: new Date().toISOString(),
        });
        this.runState.status = 'paused';
        this.runState.pauseReason = `第 ${num} 章${stepTitle}两次都被输出上限掐断，已拦下：${kept}。把步骤表第 ${stepNo} 步「${stepTitle}」的输出上限调大后再启动；保持全闭环会重出卡重写，想留住这张卡就先切到「按卡写正文」。`;
        this.runState.finishedAt = new Date().toISOString();
      };

      // Pre-rethink locator signals (定位非判官，直接喂给反省四问作线索)
      const preDiagnostics = await this.runDraftDiagnostics({
        draftRel,
        prevDraftRel,
        presentNames,
        povNames,
        allCharacterNames,
        hasObjects: activeObjects.length > 0,
      });

      // 第 28 步：对话审查——把全章对话当一个整体审，判据一句话直接写在提示词里。
      // 不读 novel-dialogue 技能文件（作者 2026-12-19 定）。
      // 只出线索：结果和机检定位信号一起喂给写后反省，改不改由反省定（判官≠写手，见步骤目录的 follows）。
      this.runState.currentStage = `第 ${num} 章：对话审查（${dialogueCall.llm.modelId}）`;
      this.updateChapterRecord(num, { stage: '对话审查' });
      const dialogueReview = parseDialogueReviewJson(
        await callStep(
          dialogueCall,
          buildDialogueReviewPrompt({
            chapterNum: num,
            draftText,
            characterProfiles: profileBlocks.filter(Boolean).join('\n\n'),
          }),
          true,
        ),
      );
      // 判官没按约定回话（截断／格式不对）＝本章照常往下走、按没有对话线索处理，但要留痕：
      // 线索是反省的输入，丢了得查得到（对话审查只出线索，不值得为它拦停整章）
      if (!dialogueReview.parseOk) {
        diagnosticNotes.push('对话审查回话没解析出来，本章按没有对话线索处理');
      }
      const dialogueNote =
        dialogueReview.issues.length > 0
          ? `对话审查：${dialogueReview.summary}｜可琢磨 ${dialogueReview.issues.length} 处（线索，改不改由反省定）`
          : `对话审查：${dialogueReview.summary}`;
      diagnosticNotes.push(dialogueNote);
      // 逐条原话也落盘：对话审查是对微调前的初稿挑的，初稿不留档——不记原话事后就查不到它挑了什么
      for (const issue of dialogueReview.issues) diagnosticNotes.push(`对话审查线索：${issue}`);
      this.updateChapterRecord(num, { dialogueReviewNote: dialogueNote });

      let rethinkNote = '';
      let revised = false;
      // 写后反省六问与 POV 核对（永远执行）
      this.runState.currentStage = `第 ${num} 章：写后反省六问与POV核对（${rethinkCall.llm.modelId}）`;
      this.updateChapterRecord(num, { stage: '写后反省六问与POV核对' });
      // 反省必须交出结论：读不出来就再叫一次；两次都没有＝这一章停下来待复核，
      // 不许当成「反省认为不用改」往下走（作者 2026-12-19 同意）
      const rethinkOutcome = await callJsonStepWithRetry(
        () =>
          callStep(
            rethinkCall,
            buildDraftRethinkPrompt({
              chapterNum: num,
              draftText,
              prevChapterEnding: prevDraft.slice(-1200) || '（无前章内容）',
              cardMarkdown,
              diagnosticSignals: preDiagnostics,
              dialogueReview,
            }),
            true,
          ),
        parseRethinkJson,
      );
      for (const raw of rethinkOutcome.failedRaw) {
        diagnosticNotes.push(`反省回话没解析出结论：${raw || '（空）'}`);
      }
      if (rethinkOutcome.parsed === null) {
        this.runState.currentStage = `第 ${num} 章：反省没交出结论，已暂停待复核`;
        this.updateChapterRecord(num, {
          status: 'paused',
          stage: '反省两次都没交出结论，已暂停待复核',
          draftChars: stripAsciiWs(draftText).length,
          diagnosticNotes: [...diagnosticNotes],
          finishedAt: new Date().toISOString(),
        });
        this.runState.status = 'paused';
        this.runState.pauseReason = `第 ${num} 章写后反省两次都没交出结论（多半是思考把输出额度用光、结论被截断），已拦下：正文没经反省，不往下写。把步骤表第 29 步「写后反省六问」的输出上限调大后再启动；保持全闭环会重出卡重写，想留住这张卡就先切到「按卡写正文」。`;
        this.runState.finishedAt = new Date().toISOString();
        return;
      }
      if (rethinkOutcome.attempts > 1) {
        diagnosticNotes.push('反省第一次没交出结论，重试后拿到了结论');
      }
      const parsedRethink = rethinkOutcome.parsed;
      rethinkNote = parsedRethink.summary;
      // 反省挑出的问题逐条落盘（同对话审查线索）：微调后的正文覆盖初稿，不记原话事后查不到它改了什么、为什么改
      for (const issue of parsedRethink.issues) diagnosticNotes.push(`反省问题：${issue}`);

      if (parsedRethink.needsRevise) {
        this.runState.currentStage = `第 ${num} 章：按反省定点微调`;
        this.updateChapterRecord(num, { stage: '按反省定点微调' });
        // 微调要覆盖初稿了：开着覆盖前备份就先把初稿留一份（对话审查与反省都是对着这份初稿挑的，
        // 不留就查不到「改之前长什么样」）；首写的章在执笔前无档可备，这是唯一能留住初稿的地方
        if (config.backupBeforeOverwrite) {
          const draftSnapshot = await this.backupExistingFile(draftRel, 'rethink-revise');
          if (draftSnapshot) {
            diagnosticNotes.push(`微调前初稿已备份：${draftSnapshot}`);
            this.updateChapterRecord(num, { draftSnapshotPath: draftSnapshot });
          }
        }
        const reviseOutcome = await rewriteWholeChapter('按反省定点微调', reviseCall, buildDraftRevisePrompt({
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
        );
        if (reviseOutcome.text === null) {
          pauseChapterForCutOff('按反省定点微调', 30, '反省挑出的问题没改，初稿原样留在盘上');
          return;
        }
        draftText = normalizeDraftText(reviseOutcome.text, num);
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
      // verify_chapter（字数/废名/回避词）＋文本完整性（乱码人名/被写坏的人名/异常拉丁串/引号体例）
      // 合成一道闸：任一不过＝机检未过，走同一条自动定点返修链，报错一并喂给修文模型。
      const runVerifyWithIntegrity = async (): Promise<{ exitCode: number; output: string }> => {
        const v = await this.runPython(verifyArgs);
        const integ = await this.runPython([
          'system/review/check_text_integrity.py',
          draftRel,
          '--names',
          allCharacterNames.join(','),
          '--config',
          this.paths.configRel,
        ]);
        const ok = v.exitCode === 0 && integ.exitCode === 0;
        const output =
          v.exitCode !== 0 && integ.exitCode !== 0
            ? `${v.output}\n${integ.output}`
            : v.exitCode !== 0
              ? v.output
              : integ.exitCode !== 0
                ? integ.output
                : v.output;
        return { exitCode: ok ? 0 : Math.max(v.exitCode || 1, integ.exitCode || 1), output };
      };
      let verifyRes = await runVerifyWithIntegrity();

      // 机检未过 → 自动定点返修一次后重检（永远开启）
      if (verifyRes.exitCode !== 0) {
        this.runState.currentStage = `第 ${num} 章：机检未过，自动定点返修`;
        this.updateChapterRecord(num, { stage: '机检未过自动返修' });
        // 为什么返修要留痕（2026-12-20 真跑实证：直引号稿被自动修回「」，诊断里却查不到为什么）
        diagnosticNotes.push(
          `机检未过，已自动定点返修：${summarizeCheckFailure(verifyRes.output) || '脚本没说明原因'}`,
        );
        const retryOutcome = await rewriteWholeChapter('机检失败自动返修', retryCall, buildDraftRevisePrompt({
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
        );
        if (retryOutcome.text === null) {
          pauseChapterForCutOff('机检失败自动返修', 32, '机检没过的那份稿原样留在盘上、没修');
          return;
        }
        draftText = normalizeDraftText(retryOutcome.text, num);
        await fs.writeFile(this.abs(draftRel), `${draftText.trim()}\n`, 'utf-8');
        revised = true;
        verifyRes = await runVerifyWithIntegrity();
      }

      const finalDiagnostics = revised
        ? await this.runDraftDiagnostics({
            draftRel,
            prevDraftRel,
            presentNames,
            povNames,
            allCharacterNames,
            hasObjects: activeObjects.length > 0,
          })
        : preDiagnostics;
      // 归档窗口切分点＝合并前的 diagnosticNotes 长度（复审判词 P1-3：mergedLen 误用合并后
      // 长度会把 finalDiagnostics 的条数算进切片基准，漏掉此后收割的降级标记）。
      const diagLenAtMerge = diagnosticNotes.length;
      const mergedDiagnostics = [...diagnosticNotes, ...finalDiagnostics];

      // Stage 4: 审校台账全流程（Steps 31–39，独立/协作模式均执行）
      // Step 31: 独立读者三问盲审 + 涌现识别
      // 失败关闭：调用异常或输出不可解析＝NOT_REVIEWED（非 PASS），不再伪装成「已通过」——
      // 盲审没跑成，本章不许以「完整通过」落账（双席审计 A9）。
      this.runState.currentStage = `第 ${num} 章：独立读者三问盲审（${blindCall.llm.modelId}）`;
      this.updateChapterRecord(num, { stage: '独立读者三问盲审' });
      type BlindVerdict = 'PASS' | 'WARN' | 'F_REWORK' | 'NOT_REVIEWED';
      let blindResult = {
        verdict: 'NOT_REVIEWED' as BlindVerdict,
        summary: '盲审尚未完成（调用异常或输出不可解析时保持未审状态）',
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
      const reviewBlindOnce = async (): Promise<void> => {
        try {
          const reviewRaw = await callStep(blindCall, buildStandaloneReaderReviewPrompt({
              book: this.book,
              chapterNum: num,
              draftText,
              cardMarkdown,
            }),
            true,
          );
          const parsed = parseReaderReviewResult(reviewRaw, num);
          if (!parsed.parseOk) {
            // 没解析出 JSON＝输出不可用：按未审处理，而不是吃下兜底 PASS
            blindResult = { ...parsed, verdict: 'NOT_REVIEWED', parseOk: false };
            mergedDiagnostics.push('独立读者盲审：输出不可解析，按「未审」处理（fail-closed）');
            return;
          }
          blindResult = parsed;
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
        } catch (err) {
          rethrowIfWebWaitCancelled(err);
          const msg = err instanceof Error ? err.message : String(err ?? '');
          blindResult = { ...blindResult, verdict: 'NOT_REVIEWED', parseOk: false };
          mergedDiagnostics.push(`独立读者盲审：调用异常，按「未审」处理（fail-closed）：${msg.slice(0, 120)}`);
        }
      };
      await reviewBlindOnce();

      // Step 32: 盲审 F 级硬伤定点返修（S 级 WARN 绝不改稿）→ 修文后复盲审一次：
      // 修完不再审＝改完没人看（双席审计 A9）；复盲审仍 F 或失败＝本章待复核。
      if (blindResult.verdict === 'F_REWORK' && blindResult.fIssues.length > 0) {
        this.runState.currentStage = `第 ${num} 章：盲审 F 级硬伤定点返修`;
        this.updateChapterRecord(num, { stage: '盲审 F 级硬伤定点返修' });
        let reworkOk = false;
        try {
          const reworkOutcome = await rewriteWholeChapter('盲审 F 级硬伤定点返修', reviseCall, buildDraftRevisePrompt({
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
          );
          if (reworkOutcome.text === null) throw new WholeTextCutOffError('盲审 F 级硬伤定点返修');
          draftText = normalizeDraftText(reworkOutcome.text, num);
          await fs.writeFile(this.abs(draftRel), `${draftText.trim()}\n`, 'utf-8');
          revised = true;
          verifyRes = await runVerifyWithIntegrity();
          if (verifyRes.exitCode !== 0) {
            const reworkRetry = await rewriteWholeChapter('盲审 F 级返修后的机检返修', retryCall, buildDraftRevisePrompt({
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
            );
            if (reworkRetry.text === null) throw new WholeTextCutOffError('盲审 F 级返修后的机检返修');
            draftText = normalizeDraftText(reworkRetry.text, num);
            await fs.writeFile(this.abs(draftRel), `${draftText.trim()}\n`, 'utf-8');
            verifyRes = await runVerifyWithIntegrity();
          }
          const postBlindDiag = await this.runDraftDiagnostics({
            draftRel,
            prevDraftRel,
            presentNames,
            povNames,
            allCharacterNames,
            hasObjects: activeObjects.length > 0,
          });
          mergedDiagnostics.push(
            `盲审 F 级返修完成：已定点修补 ${blindResult.fIssues.length} 处硬伤并重跑 verify_chapter (rc=${verifyRes.exitCode})`,
            ...postBlindDiag,
          );
          reworkOk = verifyRes.exitCode === 0;
        } catch (err) {
          rethrowIfWebWaitCancelled(err);
          if (err instanceof WholeTextCutOffError) {
            // 两次都被输出上限掐断：同「修文不成」，保留前稿、本章待复核，不拿半截稿盖掉整章
            mergedDiagnostics.push(`盲审 F 级返修：${err.message}两次都被输出上限掐断，保留前稿`);
          } else {
            const msg = err instanceof Error ? err.message : String(err ?? '');
            mergedDiagnostics.push(`盲审 F 级返修：模型修文异常，保留前稿：${msg.slice(0, 120)}`);
          }
        }
        if (reworkOk) {
          // 修文成功且机检复跑通过：对修后稿复盲审一次，最终 verdict 以复盲审为准
          this.runState.currentStage = `第 ${num} 章：盲审 F 级返修后复盲审`;
          this.updateChapterRecord(num, { stage: '盲审 F 级返修后复盲审' });
          mergedDiagnostics.push('盲审 F 级返修后复盲审（修后稿必须再看一次）');
          await reviewBlindOnce();
        } else {
          // 修文或复检失败：保持 F_REWORK，让本章落到「待复核」，不得静默放行
          mergedDiagnostics.push('盲审 F 级返修未完成（修文或机检复检失败），本章按待复核处理');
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
      const reviewRecordRel = `${this.paths.reviewRecordsRel}/${artifactId}.json`;
      await fs.mkdir(this.abs(this.paths.reviewRecordsRel), { recursive: true });
      const reviewRecordDoc = {
        format_version: 1,
        review_scope: 'manuscript_review',
        source: 'web-studio',
        chapter: num,
        artifact_id: artifactId,
        prose_path: this.projectPath(draftRel),
        body_state: 'present',
        body_sha256: proseSha256,
        card_path: this.projectPath(cardRel),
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
        this.paths.emergenceRel,
        '--project-root',
        this.paths.projectRel,
        '--prose',
        draftRel,
        '--chapter',
        num,
      ]);
      const checkEmRes = await this.runPython([
        'system/review/check_emergence_registry.py',
        '--registry',
        this.paths.emergenceRel,
        '--project-root',
        this.paths.projectRel,
      ]);
      mergedDiagnostics.push(
        `审稿记录与涌现索引：${blindResult.emergences.length} 项涌现｜sync rc=${syncEmRes.exitCode}｜check rc=${checkEmRes.exitCode}`,
      );

      // Step 34: 事实摘要落盘
      this.runState.currentStage = `第 ${num} 章：沉淀事实摘要（${factsCall.llm.modelId}）`;
      this.updateChapterRecord(num, { stage: '沉淀事实摘要' });
      const factSummary = await callStep(factsCall, buildFactSummaryPrompt({ chapterNum: num, draftText, book: this.book }),
      );
      const factId = `F${String(numInt).padStart(3, '0')}`;
      const facts = Array.isArray(stateObj.facts) ? stateObj.facts : [];
      const existingFactIdx = facts.findIndex((f) => f.fact_id === factId);
      const factEntry = {
        fact_id: factId,
        claim_type: 'event',
        status: 'accepted_fact',
        // 摘要外壳（「摘要：」头、成对引号）由代码剥掉，落账的是干净的正文（作者 2026-12-20 定）
        claim: stripSummaryShell(factSummary),
        source_ref: draftRel,
      };
      if (existingFactIdx !== -1) {
        facts[existingFactIdx] = factEntry;
      } else {
        facts.push(factEntry);
      }
      stateObj.facts = facts;

      await this.syncCardArtifactToPlanningState(cardMarkdown, stateObj, num, numInt);

      // Step 35: 物件账更新（失败不阻断本章，但必须留痕——静默沿用旧账是审计 A8/A15 点名的问题）
      this.runState.currentStage = `第 ${num} 章：更新物件台账（${objectsCall.llm.modelId}）`;
      this.updateChapterRecord(num, { stage: '更新物件台账' });
      let objectLedgerError: string | null = null;
      try {
        const objRawText = await callStep(objectsCall, buildObjectLedgerUpdatePrompt({
            chapterNum: num,
            currentObjectsSummary: activeObjectsSummary,
            draftText,
          }),
          true,
        );
        const objUpdates = parseObjectLedgerUpdatesJson(objRawText);
        if (objUpdates.length > 0) {
          activeObjects = applyObjectLedgerUpdates(activeObjects, objUpdates, numInt);
          await fs.writeFile(
            this.abs(this.paths.objectLedgerRel),
            `${JSON.stringify(activeObjects, null, 2)}\n`,
            'utf-8',
          );
          mergedDiagnostics.push(`物件账更新：${objUpdates.length} 项变更已入账`);
        }
      } catch (err) {
        rethrowIfWebWaitCancelled(err);
        objectLedgerError = err instanceof Error ? err.message : String(err ?? '');
        mergedDiagnostics.push(
          `物件账更新失败（账本沿用旧值，本章不得判完整通过，待复核）：${objectLedgerError.slice(0, 160)}`,
        );
      }
      const updatedObjectsSummary = formatObjectLedgerForPrompt(activeObjects);

      // Step 36: 人物状态变化记录
      this.runState.currentStage = `第 ${num} 章：生成人物状态变化记录（${stateChangeCall.llm.modelId}）`;
      this.updateChapterRecord(num, { stage: '生成人物状态变化记录' });
      const latestEmRaw = await this.readOptional(this.paths.emergenceRel);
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
      // 失败关闭（审计 A8）：调用异常或输出不可解析＝本章状态账没生成——
      // 不得落「全部无变化」的空记录冒充完成，核对与快照一并跳过，本章按待复核收口。
      let stateChangeFailed: string | null = null;
      let stateChangeRaw = '';
      try {
        stateChangeRaw = await callStep(stateChangeCall, buildStateChangePrompt({
          book: this.book,
            chapterNum: num,
            numberedDraftLines,
            cardMarkdown,
            activeObjectsSummary: updatedObjectsSummary,
            chapterEmergences,
          }),
          true,
        );
        try {
          JSON.parse(stateChangeRaw);
        } catch {
          stateChangeFailed = '模型输出不是合法 JSON（状态账无法采信）';
        }
      } catch (err) {
        rethrowIfWebWaitCancelled(err);
        stateChangeFailed = `模型调用失败：${(err instanceof Error ? err.message : String(err ?? '')).slice(0, 160)}`;
      }
      let scCheckRes = { exitCode: -1, output: '' };
      let snapshotRc = -1;
      let parsedStateChange: ReturnType<typeof parseStateChangeJson> | null = null;
      const stateChangeRel = `${this.paths.stateChangesRel}/chapter-${num}.md`;
      if (stateChangeFailed) {
        mergedDiagnostics.push(`状态变化生成失败（fail-closed，本章待复核）：${stateChangeFailed}`);
        this.runState.currentStage = `第 ${num} 章：状态变化生成失败，待复核`;
        this.updateChapterRecord(num, { stage: '状态变化生成失败，待复核' });
      } else {
        parsedStateChange = parseStateChangeJson(stateChangeRaw, num, draftLines.length);
        await fs.mkdir(this.abs(this.paths.stateChangesRel), { recursive: true });
        const stateChangeMd = buildStateChangeMarkdown({
          chapterNum: num,
          proseRelPath: this.projectPath(draftRel),
          proseSha256,
          cardRelPath: this.projectPath(cardRel),
          cardSha256,
          parsed: parsedStateChange,
          chapterEmergences,
        });
        await fs.writeFile(this.abs(stateChangeRel), stateChangeMd, 'utf-8');

        // Step 37: 状态变化核对与全书快照更新
        this.runState.currentStage = `第 ${num} 章：核对状态变化并更新全书快照`;
        this.updateChapterRecord(num, { stage: '核对状态变化并更新全书快照' });
        scCheckRes = await this.runPython([
          'system/review/check_state_change_record.py',
          '--project-root',
          this.paths.projectRel,
          '--record',
          stateChangeRel,
          '--body',
          draftRel,
          '--card',
          cardRel,
          '--registry',
          this.paths.emergenceRel,
          '--chapter',
          num,
        ]);
        if (scCheckRes.exitCode === 0) {
          const snapRes = await this.runPython([
            'system/review/update_state_snapshot.py',
            '--project-root',
            this.paths.projectRel,
            '--record',
            stateChangeRel,
            '--body',
            draftRel,
            '--card',
            cardRel,
            '--registry',
            this.paths.emergenceRel,
            '--chapter',
            num,
          ]);
          snapshotRc = snapRes.exitCode;
        }
        mergedDiagnostics.push(
          `状态变化与快照：${parsedStateChange.changes.length} 条变化｜record rc=${scCheckRes.exitCode}｜snapshot rc=${snapshotRc}`,
        );
      }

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
      let ghostParsed = false; // 解析失败或结构不对按「未过」处理（fail-closed），不当作 0 命中
      try {
        const parsedGhost = JSON.parse(ghostRes.output) as Array<{
          file?: unknown;
          hits?: unknown;
          error?: unknown;
        }>;
        const entry = Array.isArray(parsedGhost) ? parsedGhost[0] : undefined;
        // 结构校验（复审判词 P1-2）：只认「单元素数组＋file 字符串＋hits 数组＋无 error 键」，
        // 读文件失败的 {file,error} 形状不再被当成零命中放行
        if (
          parsedGhost.length === 1 &&
          entry &&
          typeof entry.file === 'string' &&
          Array.isArray(entry.hits) &&
          entry.error === undefined
        ) {
          ghostCount = entry.hits.length;
          ghostParsed = true;
        }
      } catch {
        // 输出不可解析＝终验的幽灵回指项不可采信
      }

      const draftDirFiles = (await fs.readdir(this.abs(this.paths.draftsRel)).catch(() => []))
        .filter((f) => /^第\d+章\.md$/.test(f) && f !== `第${num}章.md`)
        .sort();
      const siblingDrafts = await Promise.all(
        draftDirFiles.map(async (f) => ({
          file: f,
          text: await this.readOptional(`${this.paths.draftsRel}/${f}`),
        })),
      );
      const ngramOverlaps = findCrossChapterNgramOverlaps(draftText, siblingDrafts, 12);
      const totalNgramHits = ngramOverlaps.reduce((acc, m) => acc + m.count, 0);
      mergedDiagnostics.push(
        `终验扫描：废名 rc=${namesRes.exitCode}｜幽灵回指 ${ghostCount} 处（解析${ghostParsed ? '成功' : '失败'}）｜术语漂移 rc=${termsRes.exitCode}｜跨章12字重合 ${totalNgramHits} 处（候选定位，不自动判定）`,
      );

      // Step 39: 事件账本、运行证据包与 STATUS.md 归档
      this.runState.currentStage = `第 ${num} 章：保存证据并更新台账与 STATUS.md`;
      this.updateChapterRecord(num, { stage: '归档事件账本与 STATUS.md' });
      // 硬门槛口径（双席审计 A9/A10/A11）：verify(含文本完整性)＋废名＋术语漂移＋幽灵回指＋
      // 涌现两道＋状态账核对＋快照＋盲审（PASS/WARN 才算数；F 修后复盲审、异常＝未审）。
      // 跨章 12 字重合是候选定位，不进闸门；word_gravity 仅在配置了 banned_words 时运行。
      const blindOk = blindResult.verdict === 'PASS' || blindResult.verdict === 'WARN';
      const hardPassed =
        verifyRes.exitCode === 0 &&
        namesRes.exitCode === 0 &&
        termsRes.exitCode === 0 &&
        ghostRes.exitCode === 0 &&
        ghostParsed &&
        ghostCount === 0 &&
        gravityRc === 0 &&
        syncEmRes.exitCode === 0 &&
        checkEmRes.exitCode === 0 &&
        !stateChangeFailed &&
        objectLedgerError === null &&
        scCheckRes.exitCode === 0 &&
        snapshotRc === 0 &&
        blindOk;

      const chapterRunId = `${this.runState.runId}-ch${num}`;
      const evidenceDirRel = `${this.paths.runsRel}/${chapterRunId}`;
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
          blind_review_parse_ok: blindResult.parseOk,
          emergence_sync_rc: syncEmRes.exitCode,
          emergence_check_rc: checkEmRes.exitCode,
          state_change_check_rc: scCheckRes.exitCode,
          state_change_error: stateChangeFailed,
          object_ledger_error: objectLedgerError,
          state_snapshot_rc: snapshotRc,
          names_rc: namesRes.exitCode,
          ghost_reference_hits: ghostCount,
          ghost_reference_rc: ghostRes.exitCode,
          ghost_reference_parsed: ghostParsed,
          terms_rc: termsRes.exitCode,
          word_gravity_rc: gravityRc,
          cross_chapter_12gram_hits: totalNgramHits,
        },
        diagnostics: [...mergedDiagnostics, ...diagnosticNotes.slice(diagLenAtMerge)],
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
        // 章节状态与证据包判定一致（审计 A11）：全部硬门槛过＝done；
        // 正文过但盲审/台账核验没全过＝needs_review（不得再标 done）；正文机检挂＝failed。
        status: hardPassed ? 'done' : verifyRes.exitCode === 0 ? 'needs_review' : 'failed',
        stage:
          hardPassed
            ? '已完成审校、状态快照、终验与台账归档'
            : verifyRes.exitCode === 0
              ? '正文通过，盲审/台账核验未全过——待复核'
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
    const ledgerDirAbs = path.dirname(this.abs(this.paths.eventsRel));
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
      await fs.appendFile(this.abs(this.paths.eventsRel), `${linesToAppend}\n`, 'utf-8');
    }

    const rawEvents = await this.readOptional(this.paths.eventsRel);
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

    const tmpPath = `${this.abs(this.paths.ledgerJsonRel)}.tmp`;
    await fs.writeFile(tmpPath, `${JSON.stringify(projected, null, 2)}\n`, 'utf-8');
    await fs.rename(tmpPath, this.abs(this.paths.ledgerJsonRel));
  }
}
