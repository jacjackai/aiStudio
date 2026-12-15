import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  PlugZap,
  Plus,
  Save,
  Trash2,
} from 'lucide-react';
import type {
  AllowedApiKeyEnvVar,
  ArcCheckpointPolicy,
  EnvVarKeyStatus,
  LlmModelProfile,
  LlmProviderConfig,
  LlmProviderType,
  PipelineConfigResponse,
  PipelineRunnerConfig,
  PipelineThinkingLevel,
  TargetWordRange,
  PipelineStageKey,
  StepModelAssign,
  WritingProfile,
  WritingProfileQa,
} from '../types';
import {
  ALLOWED_API_KEY_ENV_VARS,
  buildDefaultProfileName,
  createProfilesFromProvider,
  DEFAULT_RUNNER_CONFIG,
  isValidApiKeyEnvVar,
  getModelStep,
  legacyFieldsFromProfile,
  MODEL_STEP_CATALOG,
  resolveStepAssign,
  stripProfileMeta,
  withStageBulk,
  validateLlmBaseUrl,
} from '../lib/pipelineLogic';

const STAGE_SECTIONS: Array<{
  stage: PipelineStageKey;
  name: string;
  rows: Array<{
    no: number;
    title: string;
    detail: string;
    actor: string;
    stepId?: string;
    other?: string;
  }>;
}> = [
  {
    stage: 'arc',
    name: '统筹巡检',
    rows: [
                { no: 3, title: "计算幕间巡检是否到期", detail: "间隔到期或有未处理涌现即到期", actor: "代码" },
                { no: 4, title: "幕间策略分流", detail: "pause 暂停 / ignore 跳过校准 / auto-calibrate 自动校准", actor: "代码", other: "幕间闸门见下方「全章校验」行" },
                { no: 5, title: "幕间五问校准", detail: "生成校准备忘 memo", actor: "规划模型 plannerLlm", stepId: 'arc-calibrate' },
                { no: 6, title: "保存巡检基线", detail: "记录本次巡检章节号", actor: "代码" }
              ],
  },
  {
    stage: 'card',
    name: '出卡规划',
    rows: [
                { no: 0, title: "批次初始化", detail: "解析模型、运行配置与人物姓名清单", actor: "代码" },
                { no: 1, title: "取消检查", detail: "收到取消请求则终止后续章节", actor: "代码" },
                { no: 2, title: "读取规划状态与涌现记录", detail: "统计未处理涌现数量", actor: "代码" },
                { no: 7, title: "读取上一章正文", detail: "取上一章正文末尾 1400 字", actor: "代码" },
                { no: 8, title: "读取世界观摘录", detail: "取世界观前 2600 字", actor: "代码" },
                { no: 9, title: "第一卷规划定位当前拍与下一拍", detail: "读取第一卷规划并定位拍点", actor: "代码" },
                { no: 10, title: "读取并格式化物件账", detail: "生成活跃物件摘要", actor: "代码" },
                { no: 11, title: "判断是否生成章节卡", detail: "full / card-only 模式，或卡为空时生成", actor: "代码" },
                { no: 12, title: "条件备份已有章节卡", detail: "开启覆盖前备份时先备份", actor: "代码", other: "覆盖前快照开关见下方「全章校验」行" },
                { no: 13, title: "提取已接受事实并构建提示词", detail: "提取 priorFactIds 等并组装出卡提示词", actor: "代码" },
                { no: 14, title: "生成章节卡", detail: "按提示词生成卡面", actor: "规划模型", stepId: 'card-generate' },
                { no: 15, title: "写入章节卡文件", detail: "把生成结果写回章节卡", actor: "代码" },
                { no: 16, title: "第一轮机检套件", detail: "结构、依赖、禁词同步、artifact 登记；失败不阻断", actor: "机检" },
                { no: 17, title: "卡面自省六项", detail: "五问 + 单章单 POV", actor: "规划模型 plannerLlm", stepId: 'card-self-review' },
                { no: 18, title: "按自省结果修订章节卡", detail: "needsRevise 时修订并写回", actor: "规划模型 plannerLlm", stepId: 'card-revise' },
                { no: 19, title: "第二轮机检套件", detail: "修订后重跑机检；失败不阻断", actor: "机检" },
                { no: 20, title: "提取标题并更新章节记录", detail: "从卡面提取标题并更新记录", actor: "代码" },
                { no: 21, title: "card-only 结束判定", detail: "card-only 模式到此结束本章", actor: "代码" }
              ],
  },
  {
    stage: 'draft',
    name: '正文写作',
    rows: [
                { no: 22, title: "条件备份正文", detail: "开启覆盖前备份时先备份现有稿", actor: "代码" },
                { no: 23, title: "读在场人物卡与回避词", detail: "读出场人物档案全文与不出场回避清单", actor: "代码" },
                { no: 24, title: "正文执笔", detail: "把章节卡写成完整正文", actor: "正文写手", stepId: 'draft-write' },
                { no: 25, title: "写入正文文件", detail: "落盘 manuscript/第一卷/第NN章.md", actor: "代码" },
                { no: 26, title: "诊断三件套与接缝检查", detail: "POV 时序/对话形状/物件流转定位 + 章间接缝候选", actor: "机检", other: "定位非判官，信号喂给写后反省" },
                { no: 27, title: "写后反省四问", detail: "挑阻力/重复/POV/口癖问题", actor: "正文写手", stepId: 'draft-rethink' },
                { no: 28, title: "按反省定点微调", detail: "needsRevise 时外科修文，禁整章重写", actor: "正文写手", stepId: 'draft-revise' },
                { no: 29, title: "verify_chapter 机检", detail: "字数硬边界 + 退役废名 + 回避词扫描", actor: "机检" },
                { no: 30, title: "机检失败自动返修", detail: "带机检报错定点修硬指标，重检一次", actor: "正文写手", stepId: 'draft-verify-retry' }
              ],
  },
  {
    stage: 'reviewLedger',
    name: '审校台账',
    rows: [
                { no: 31, title: "独立读者三问盲审", detail: "独立读者视角挑刺（判官≠写手才有效）", actor: "审校台账模型", stepId: 'review-blind' },
                { no: 32, title: "事实摘要落盘", detail: "概括本章硬事件入 planning_state", actor: "审校台账模型", stepId: 'fact-summary' },
                { no: 33, title: "物件账更新", detail: "抽取物件位置/持有/完好变化入 objects.json", actor: "审校台账模型", stepId: 'object-ledger' },
                { no: 34, title: "STATUS.md 更新", detail: "刷新项目状态声明的最后更新与进度行", actor: "代码" }
              ],
  },
];

interface SettingsPanelProps {}

interface ProviderFormDraft {
  displayName: string;
  api: LlmProviderType;
  baseURL: string;
  apiKeyEnv: string;
  modelsText: string;
  apiKey: string;
}

// 密钥变量名不需要用户手填：按协议与接口地址自动决定，密钥本身写进本机 .env。
// 同名账号并存时往后编号：BIGMODEL_API_KEY、BIGMODEL_API_KEY_2 …
const nextApiKeyEnv = (
  base: string,
  providers: Record<string, LlmProviderConfig>,
): string => {
  const used = new Set(Object.values(providers).map((p) => p.apiKeyEnv));
  if (!used.has(base)) return base;
  let n = 2;
  while (used.has(`${base}_${n}`)) n += 1;
  return `${base}_${n}`;
};

const apiKeyEnvFor = (
  api: LlmProviderType,
  baseURL: string,
): AllowedApiKeyEnvVar => {
  let host = baseURL.toLowerCase();
  try {
    host = new URL(baseURL).hostname.toLowerCase();
  } catch {
    // 地址还没填完整时按原始字符串判断
  }
  if (api === 'gemini' || host.includes('googleapis.com')) return 'GEMINI_API_KEY';
  if (api === 'anthropic' || host.includes('anthropic.com')) return 'ANTHROPIC_API_KEY';
  if (host.includes('bigmodel.cn')) return 'BIGMODEL_API_KEY';
  if (host.includes('deepseek')) return 'DEEPSEEK_API_KEY';
  if (host.includes('openrouter')) return 'OPENROUTER_API_KEY';
  if (host.endsWith('openai.com')) return 'OPENAI_API_KEY';
  return 'CUSTOM_LLM_API_KEY';
};

const draftFromProvider = (provider: LlmProviderConfig): ProviderFormDraft => ({
  displayName: provider.displayName,
  api: provider.api,
  baseURL: provider.baseURL,
  apiKeyEnv: provider.apiKeyEnv,
  modelsText: provider.models.map((model) => model.id).join(', '),
  apiKey: '',
});

// 供应商是唯一的配置源：改供应商时同步它名下的写手档案。
const syncProviderConfig = (
  prev: PipelineRunnerConfig,
  providerId: string,
  provider: LlmProviderConfig,
): PipelineRunnerConfig => {
  const modelIds = provider.models.map((model) => model.id);
  const existing = prev.llmProfiles.filter((p) => p.presetId === providerId);
  const kept = existing
    .filter((p) => modelIds.includes(p.modelId))
    .map((p) => ({
      ...p,
      provider: provider.api,
      baseUrl: provider.baseURL,
      apiKeyEnvVar: provider.apiKeyEnv,
    }));
  const missing = modelIds.filter((id) => !kept.some((p) => p.modelId === id));
  const created = createProfilesFromProvider(
    providerId,
    {
      ...provider,
      models: provider.models.filter((model) => missing.includes(model.id)),
    },
    [...prev.llmProfiles, ...kept],
  );
  const llmProfiles = [
    ...prev.llmProfiles.filter((p) => p.presetId !== providerId),
    ...kept,
    ...created,
  ].slice(0, 20);
  const activeProfileId = llmProfiles.some((p) => p.id === prev.activeProfileId)
    ? prev.activeProfileId
    : llmProfiles[0]?.id ?? prev.activeProfileId;
  const plannerProfileId = llmProfiles.some((p) => p.id === prev.plannerProfileId)
    ? prev.plannerProfileId
    : '';
  return {
    ...prev,
    providers: { ...prev.providers, [providerId]: provider },
    llmProfiles,
    activeProfileId,
    plannerProfileId,
  };
};

export const SettingsPanel: React.FC<SettingsPanelProps> = () => {
  const [config, setConfig] = useState<PipelineRunnerConfig>(
    DEFAULT_RUNNER_CONFIG,
  );
  const [envStatuses, setEnvStatuses] = useState<EnvVarKeyStatus[]>(() =>
    ALLOWED_API_KEY_ENV_VARS.map((name) => ({ name, configured: false })),
  );
  const [selectedProfileId, setSelectedProfileId] = useState<string>(
    DEFAULT_RUNNER_CONFIG.activeProfileId,
  );
  const [loading, setLoading] = useState(true);
  const [isPipelineRunning, setIsPipelineRunning] = useState(false);
  const [busyAction, setBusyAction] = useState<'save' | 'test' | null>(null);
  const [notice, setNotice] = useState<{
    kind: 'ok' | 'error';
    text: string;
  } | null>(null);
  const [providerDraft, setProviderDraft] = useState<ProviderFormDraft>({
    displayName: '',
    api: 'openai-compatible',
    baseURL: '',
    apiKeyEnv: 'CUSTOM_LLM_API_KEY',
    modelsText: '',
    apiKey: '',
  });
  const [addingProvider, setAddingProvider] = useState(false);
  const [providerModalOpen, setProviderModalOpen] = useState(false);
  const [editingProviderId, setEditingProviderId] = useState<string | null>(null);
  const [selectedProviderId, setSelectedProviderId] = useState<string | null>(null);
  const [detail, setDetail] = useState<ProviderFormDraft | null>(null);
  const [detailModels, setDetailModels] = useState<string[]>([]);
  const [detailNotice, setDetailNotice] = useState<{
    kind: 'ok' | 'error';
    text: string;
  } | null>(null);
  const [savingDetail, setSavingDetail] = useState(false);
  const [fetchingDetailModels, setFetchingDetailModels] = useState(false);
  const [availableModels, setAvailableModels] = useState<string[]>([]);
  const [fetchingModels, setFetchingModels] = useState(false);
  const [modelsNotice, setModelsNotice] = useState<{
    kind: 'ok' | 'error';
    text: string;
  } | null>(null);

  const draftModelIds = useMemo(
    () =>
      providerDraft.modelsText
        .split(/[,，\s]+/)
        .map((item) => item.trim())
        .filter(Boolean),
    [providerDraft.modelsText],
  );

  const toggleDraftModel = (modelId: string) => {
    setProviderDraft((prev) => {
      const list = prev.modelsText
        .split(/[,，\s]+/)
        .map((item) => item.trim())
        .filter(Boolean);
      const next = list.includes(modelId)
        ? list.filter((item) => item !== modelId)
        : [...list, modelId];
      return { ...prev, modelsText: next.join(', ') };
    });
  };

  const emptyProviderDraft = {
    displayName: '',
    api: 'openai-compatible' as LlmProviderType,
    baseURL: '',
    apiKeyEnv: 'CUSTOM_LLM_API_KEY',
    modelsText: '',
    apiKey: '',
  };

  const openAddProviderModal = () => {
    setEditingProviderId(null);
    setProviderDraft(emptyProviderDraft);
    setAvailableModels([]);
    setModelsNotice(null);
    setProviderModalOpen(true);
  };

  const selectProvider = (providerId: string) => {
    const provider = config.providers?.[providerId];
    if (!provider) return;
    setSelectedProviderId(providerId);
    setDetail(draftFromProvider(provider));
    setDetailModels(provider.models.map((model) => model.id));
    setDetailNotice(null);
  };

  const updateDetail = (patch: Partial<ProviderFormDraft>) => {
    setDetail((prev) => (prev ? { ...prev, ...patch } : prev));
    setDetailNotice(null);
  };

  const toggleDetailModel = (modelId: string) => {
    setDetail((prev) => {
      if (!prev) return prev;
      const list = prev.modelsText
        .split(/[,\uff0c\s]+/)
        .map((item) => item.trim())
        .filter(Boolean);
      const next = list.includes(modelId)
        ? list.filter((item) => item !== modelId)
        : [...list, modelId];
      return { ...prev, modelsText: next.join(', ') };
    });
    setDetailNotice(null);
  };

  const handleFetchDetailModels = async () => {
    if (!detail) return;
    const baseURL = detail.baseURL.trim();
    if (!baseURL) {
      setDetailNotice({ kind: 'error', text: '请先填写 Base URL。' });
      return;
    }
    setFetchingDetailModels(true);
    setDetailNotice({ kind: 'ok', text: '正在向供应商请求模型清单…' });
    try {
      const res = await fetch('/api/studio/providers/models', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          provider: detail.api,
          baseUrl: baseURL,
          apiKeyEnvVar: detail.apiKeyEnv,
          apiKeyOverride: detail.apiKey.trim() || undefined,
        }),
      });
      const data = (await res.json().catch(() => null)) as {
        ok?: boolean;
        models?: string[];
        error?: string;
      } | null;
      if (!res.ok || !data?.ok) {
        throw new Error(data?.error ?? '获取模型清单失败');
      }
      const models = data.models ?? [];
      setDetailModels(models);
      setDetail((prev) =>
        prev
          ? {
              ...prev,
              modelsText: (prev.modelsText.trim() ? prev.modelsText : models.join(', ')),
            }
          : prev,
      );
      setDetailNotice({
        kind: 'ok',
        text: `已获取 ${models.length} 个模型，点模型名可勾选或取消。`,
      });
    } catch (err) {
      setDetailNotice({
        kind: 'error',
        text: err instanceof Error ? err.message : '获取模型清单失败',
      });
    } finally {
      setFetchingDetailModels(false);
    }
  };

  const handleSaveDetail = async () => {
    if (!detail || !selectedProviderId) return;
    const displayName = detail.displayName.trim();
    const baseURL = detail.baseURL.trim();
    const modelIds = detail.modelsText
      .split(/[,\uff0c\s]+/)
      .map((item) => item.trim())
      .filter(Boolean);
    if (!displayName || !baseURL || modelIds.length === 0) {
      setDetailNotice({
        kind: 'error',
        text: '请填供应商名称、Base URL 和至少一个模型 ID。',
      });
      return;
    }
    const urlCheck = validateLlmBaseUrl(baseURL, detail.api);
    if (!urlCheck.ok) {
      setDetailNotice({ kind: 'error', text: urlCheck.error });
      return;
    }
    const apiKeyEnv = detail.apiKeyEnv.trim();
    if (!isValidApiKeyEnvVar(apiKeyEnv)) {
      setDetailNotice({ kind: 'error', text: '密钥变量名不合法。' });
      return;
    }
    setSavingDetail(true);
    setDetailNotice(null);
    try {
      const apiKey = detail.apiKey.trim();
      if (apiKey) {
        const ok = await postSecret(apiKeyEnv as AllowedApiKeyEnvVar, apiKey);
        if (!ok) return;
      }
      const provider: LlmProviderConfig = {
        api: detail.api,
        apiKeyEnv: apiKeyEnv as AllowedApiKeyEnvVar,
        baseURL: urlCheck.normalized,
        displayName,
        models: modelIds.map((id) => ({ id })),
      };
      const next = syncProviderConfig(config, selectedProviderId, provider);
      const res = await fetch('/api/studio/pipeline/config', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(next),
      });
      const data = (await res.json()) as PipelineConfigResponse & {
        ok?: boolean;
        error?: string;
      };
      if (!res.ok || !data.ok) {
        throw new Error(data.error ?? '保存供应商失败');
      }
      setConfig(data.config);
      if (Array.isArray(data.envStatuses)) {
        setEnvStatuses(data.envStatuses);
      }
      setSelectedProfileId(data.config.activeProfileId);
      setDetail({ ...detail, apiKey: '' });
      setDetailNotice({ kind: 'ok', text: `供应商「${displayName}」已保存。` });
    } catch (err) {
      setDetailNotice({
        kind: 'error',
        text: err instanceof Error ? err.message : '保存供应商失败',
      });
    } finally {
      setSavingDetail(false);
    }
  };

  const handleTestProvider = async () => {
    if (!detail) return;
    const modelId = detail.modelsText
      .split(/[,\uff0c\s]+/)
      .map((item) => item.trim())
      .filter(Boolean)[0];
    if (!modelId) {
      setDetailNotice({ kind: 'error', text: '请先填至少一个模型 ID。' });
      return;
    }
    setBusyAction('test');
    setDetailNotice(null);
    try {
      const res = await fetch('/api/studio/pipeline/test-connection', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          llm: {
            provider: detail.api,
            modelId,
            baseUrl: detail.baseURL.trim(),
            apiKeyEnvVar: detail.apiKeyEnv.trim(),
            temperature: 0.7,
            maxTokens: 8192,
          },
          apiKey: detail.apiKey.trim(),
        }),
      });
      const data = (await res.json()) as {
        ok?: boolean;
        latencyMs?: number;
        replyPreview?: string;
        error?: string;
      };
      if (!res.ok || !data.ok) {
        throw new Error(data.error ?? '连通性测试失败');
      }
      setDetailNotice({
        kind: 'ok',
        text: `「${modelId}」连通性正常（${data.latencyMs}ms · 返回「${data.replyPreview}」）。`,
      });
    } catch (err) {
      setDetailNotice({
        kind: 'error',
        text: err instanceof Error ? err.message : '连通性测试失败',
      });
    } finally {
      setBusyAction(null);
    }
  };

  const activeWritingProfile = useMemo(
    () =>
      config.writingProfiles?.find(
        (p) => p.id === config.activeWritingProfileId,
      ),
    [config],
  );

  // 方案编辑统一入口：改完方案立即桥接旧顶层字段，runner/执行台无需改造即按方案执行。
  const patchActiveProfile = (
    patch: {
      name?: string;
      steps?: { stepId: string; assign: StepModelAssign };
      stepsBulk?: { stage: PipelineStageKey; patch: StepModelAssign };
      qa?: Partial<WritingProfileQa>;
    },
  ) => {
    setConfig((prev) => {
      const profiles = (prev.writingProfiles ?? []).map((p) => {
        if (p.id !== prev.activeWritingProfileId) return p;
        const next: WritingProfile = { ...p, steps: { ...(p.steps ?? {}) } };
        if (patch.name !== undefined) next.name = patch.name;
        if (patch.steps) {
          next.steps[patch.steps.stepId] = patch.steps.assign;
        }
        if (patch.stepsBulk) {
          next.steps = withStageBulk(next, patch.stepsBulk.stage, patch.stepsBulk.patch);
        }
        if (patch.qa) next.qa = { ...next.qa, ...patch.qa };
        return next;
      });
      const updated = profiles.find((p) => p.id === prev.activeWritingProfileId);
      return {
        ...prev,
        writingProfiles: profiles,
        ...legacyFieldsFromProfile(updated, prev),
      };
    });
  };

  const switchWritingProfile = (nextId: string) => {
    setConfig((prev) => {
      const found = prev.writingProfiles?.find((p) => p.id === nextId);
      return {
        ...prev,
        activeWritingProfileId: nextId,
        ...legacyFieldsFromProfile(found, prev),
      };
    });
  };

  const duplicateWritingProfile = () => {
    setConfig((prev) => {
      const cur = prev.writingProfiles?.find(
        (p) => p.id === prev.activeWritingProfileId,
      );
      if (!cur) return prev;
      const newId = `${cur.id}-c${Date.now().toString(36).slice(-4)}`;
      return {
        ...prev,
        writingProfiles: [
          ...(prev.writingProfiles ?? []),
          { ...cur, id: newId, name: `${cur.name} 副本` },
        ],
        activeWritingProfileId: newId,
      };
    });
  };

  const deleteWritingProfile = () => {
    setConfig((prev) => {
      const list = prev.writingProfiles ?? [];
      if (list.length <= 1) return prev;
      const remaining = list.filter(
        (p) => p.id !== prev.activeWritingProfileId,
      );
      return {
        ...prev,
        writingProfiles: remaining,
        activeWritingProfileId: remaining[0]?.id ?? '',
        ...legacyFieldsFromProfile(remaining[0], prev),
      };
    });
  };

  const renderTemperature = (profileId: string) => {
    const profile = config.llmProfiles.find((item) => item.id === profileId);
    if (!profile) {
      return <span className="text-[11px] text-slate-400">—</span>;
    }
    return (
      <input
        aria-label="温度"
        type="number"
        step="0.1"
        min={0}
        max={1.5}
        disabled={isPipelineRunning}
        value={profile.temperature}
        onChange={(e) => {
          const num = Number(e.target.value);
          setConfig((prev) => ({
            ...prev,
            llmProfiles: prev.llmProfiles.map((p) =>
              p.id === profile.id
                ? {
                    ...p,
                    temperature: Number.isFinite(num)
                      ? Math.max(0, Math.min(1.5, num))
                      : 0.7,
                  }
                : p,
            ),
          }));
        }}
        className="w-16 rounded border border-slate-200 px-1.5 py-1 font-mono tabular-nums text-slate-900"
      />
    );
  };

  const renderMaxTokens = (profileId: string) => {
    const profile = config.llmProfiles.find((item) => item.id === profileId);
    if (!profile) {
      return <span className="text-[11px] text-slate-400">—</span>;
    }
    return (
      <select
        aria-label="输出上限"
        disabled={isPipelineRunning}
        value={profile.maxTokens}
        onChange={(e) =>
          setConfig((prev) => ({
            ...prev,
            llmProfiles: prev.llmProfiles.map((p) =>
              p.id === profile.id
                ? { ...p, maxTokens: Number(e.target.value) || 8192 }
                : p,
            ),
          }))
        }
        className="rounded border border-slate-200 bg-white px-1.5 py-1 font-mono tabular-nums text-slate-900"
      >
        <option value={4096}>4096</option>
        <option value={8192}>8192</option>
        <option value={16384}>16384</option>
        <option value={24576}>24576</option>
      </select>
    );
  };

  const handleFetchModels = async () => {
    const baseURL = providerDraft.baseURL.trim();
    if (!baseURL) {
      setModelsNotice({ kind: 'error', text: '请先填写 API 地址（Base URL）。' });
      return;
    }
    setFetchingModels(true);
    setModelsNotice({ kind: 'ok', text: '正在向供应商请求模型清单…' });
    try {
      const res = await fetch('/api/studio/providers/models', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          provider: providerDraft.api,
          baseUrl: baseURL,
          apiKeyEnvVar: providerDraft.apiKeyEnv,
          apiKeyOverride: providerDraft.apiKey.trim() || undefined,
        }),
      });
      const data = (await res.json().catch(() => null)) as {
        ok?: boolean;
        models?: string[];
        error?: string;
      } | null;
      if (!res.ok || !data?.ok) {
        throw new Error(data?.error ?? '获取模型清单失败');
      }
      const models = data.models ?? [];
      setAvailableModels(models);
      setProviderDraft((prev) => {
        const existing = prev.modelsText
          .split(/[,，\s]+/)
          .map((item) => item.trim())
          .filter(Boolean);
        return { ...prev, modelsText: (existing.length ? existing : models).join(', ') };
      });
      setModelsNotice({
        kind: 'ok',
        text: `已获取 ${models.length} 个模型，点模型名可勾选或取消。`,
      });
    } catch (err) {
      setModelsNotice({
        kind: 'error',
        text: err instanceof Error ? err.message : '获取模型清单失败',
      });
    } finally {
      setFetchingModels(false);
    }
  };

  const loadConfig = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch('/api/studio/pipeline/config');
      if (!res.ok) throw new Error('无法读取系统模型配置');
      const data = (await res.json()) as PipelineConfigResponse;
      setConfig(data.config);
      setSelectedProfileId(data.config.activeProfileId);
      const initialProviderId =
        data.config.llmProfiles.find(
          (p) => p.id === data.config.activeProfileId,
        )?.presetId ?? Object.keys(data.config.providers ?? {})[0];
      const initialProvider = initialProviderId
        ? data.config.providers?.[initialProviderId]
        : undefined;
      if (initialProviderId && initialProvider) {
        setSelectedProviderId(initialProviderId);
        setDetail(draftFromProvider(initialProvider));
        setDetailModels(initialProvider.models.map((model) => model.id));
      }
      if (Array.isArray(data.envStatuses)) {
        setEnvStatuses(data.envStatuses);
      }
      setIsPipelineRunning(data.runState?.status === 'running');
    } catch (err) {
      setNotice({
        kind: 'error',
        text: err instanceof Error ? err.message : '加载配置失败',
      });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadConfig();
  }, [loadConfig]);

  const envReadyMap = useMemo(() => {
    const map = new Map<string, boolean>();
    for (const item of envStatuses) {
      map.set(item.name, item.configured);
    }
    return map;
  }, [envStatuses]);

  const selectedProfile = useMemo(() => {
    return (
      config.llmProfiles.find((p) => p.id === selectedProfileId) ??
      config.llmProfiles[0]
    );
  }, [config.llmProfiles, selectedProfileId]);

  const selectedProvider = useMemo(() => {
    if (!selectedProfile) return null;
    return config.providers?.[selectedProfile.presetId] ?? null;
  }, [config.providers, selectedProfile]);

  const handleDeleteProfile = (profileId: string) => {
    if (isPipelineRunning || config.llmProfiles.length <= 1) return;
    setNotice(null);
    setConfig((prev) => {
      const remaining = prev.llmProfiles.filter((p) => p.id !== profileId);
      const nextActiveId =
        prev.activeProfileId === profileId
          ? remaining[0].id
          : prev.activeProfileId;
      const nextPlannerId =
        prev.plannerProfileId === profileId ? '' : prev.plannerProfileId;
      return {
        ...prev,
        llmProfiles: remaining,
        activeProfileId: nextActiveId,
        plannerProfileId: nextPlannerId,
      };
    });
    if (selectedProfileId === profileId) {
      const next = config.llmProfiles.find((p) => p.id !== profileId);
      if (next) setSelectedProfileId(next.id);
    }
  };

  const handleSaveAll = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    setBusyAction('save');
    setNotice(null);
    try {
      const res = await fetch('/api/studio/pipeline/config', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(config),
      });
      const data = (await res.json()) as PipelineConfigResponse & {
        ok?: boolean;
        error?: string;
      };
      if (!res.ok || !data.ok) {
        throw new Error(data.error ?? '保存系统配置失败');
      }
      setConfig(data.config);
      if (!data.config.llmProfiles.some((p) => p.id === selectedProfileId)) {
        setSelectedProfileId(data.config.activeProfileId);
      }
      if (Array.isArray(data.envStatuses)) {
        setEnvStatuses(data.envStatuses);
      }
      setNotice({
        kind: 'ok',
        text: `已保存 ${data.config.llmProfiles.length} 个大模型配置；当前默认写手：${data.modelLabel}。`,
      });
    } catch (err) {
      setNotice({
        kind: 'error',
        text: err instanceof Error ? err.message : '保存失败',
      });
    } finally {
      setBusyAction(null);
    }
  };

  const postSecret = async (
    name: AllowedApiKeyEnvVar,
    value: string,
  ): Promise<boolean> => {
    try {
      const res = await fetch('/api/studio/secrets', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, value }),
      });
      const data = (await res.json().catch(() => null)) as {
        ok?: boolean;
        error?: string;
        envStatuses?: EnvVarKeyStatus[];
      } | null;
      if (!res.ok || !data?.ok) {
        throw new Error(data?.error ?? '保存密钥失败');
      }
      if (Array.isArray(data.envStatuses)) {
        setEnvStatuses(data.envStatuses);
      }
      return true;
    } catch (err) {
      setNotice({
        kind: 'error',
        text: err instanceof Error ? err.message : '保存密钥失败',
      });
      return false;
    }
  };

  const handleSaveProvider = async () => {
    const isEditing = editingProviderId !== null;
    const displayName = providerDraft.displayName.trim();
    const baseURL = providerDraft.baseURL.trim();
    const modelIds = providerDraft.modelsText
      .split(/[,，\s]+/)
      .map((item) => item.trim())
      .filter(Boolean);
    if (!displayName || !baseURL || modelIds.length === 0) {
      setModelsNotice({
        kind: 'error',
        text: '请填供应商名称、Base URL 和至少一个模型 ID。',
      });
      return;
    }
    const urlCheck = validateLlmBaseUrl(baseURL, providerDraft.api);
    if (!urlCheck.ok) {
      setModelsNotice({ kind: 'error', text: urlCheck.error });
      return;
    }
    const apiKeyEnv = isEditing
      ? providerDraft.apiKeyEnv
      : nextApiKeyEnv(
          apiKeyEnvFor(providerDraft.api, providerDraft.baseURL),
          config.providers ?? {},
        );
    if (!isValidApiKeyEnvVar(apiKeyEnv)) {
      setModelsNotice({ kind: 'error', text: '密钥变量名不合法。' });
      return;
    }
    setAddingProvider(true);
    setModelsNotice(null);
    try {
      const apiKey = providerDraft.apiKey.trim();
      if (apiKey) {
        const ok = await postSecret(apiKeyEnv as AllowedApiKeyEnvVar, apiKey);
        if (!ok) return;
      }
      const provider: LlmProviderConfig = {
        api: providerDraft.api,
        apiKeyEnv: apiKeyEnv as AllowedApiKeyEnvVar,
        baseURL: urlCheck.normalized,
        displayName,
        models: modelIds.map((id) => ({ id })),
      };

      if (isEditing) {
        const providerId = editingProviderId as string;
        setConfig((prev) => {
          const existing = prev.llmProfiles.filter(
            (p) => p.presetId === providerId,
          );
          const kept = existing
            .filter((p) => modelIds.includes(p.modelId))
            .map((p) => ({
              ...p,
              provider: provider.api,
              baseUrl: provider.baseURL,
              apiKeyEnvVar: provider.apiKeyEnv,
            }));
          const missing = modelIds.filter(
            (id) => !kept.some((p) => p.modelId === id),
          );
          const created = createProfilesFromProvider(
            providerId,
            {
              ...provider,
              models: provider.models.filter((m) => missing.includes(m.id)),
            },
            [...prev.llmProfiles, ...kept],
          );
          const llmProfiles = [
            ...prev.llmProfiles.filter((p) => p.presetId !== providerId),
            ...kept,
            ...created,
          ];
          const activeProfileId = llmProfiles.some(
            (p) => p.id === prev.activeProfileId,
          )
            ? prev.activeProfileId
            : llmProfiles[0]?.id ?? prev.activeProfileId;
          const plannerProfileId = llmProfiles.some(
            (p) => p.id === prev.plannerProfileId,
          )
            ? prev.plannerProfileId
            : '';
          return {
            ...prev,
            providers: { ...prev.providers, [providerId]: provider },
            llmProfiles,
            activeProfileId,
            plannerProfileId,
          };
        });
        setModelsNotice(null);
        setProviderModalOpen(false);
        setEditingProviderId(null);
        setNotice({
          kind: 'ok',
          text: `已更新供应商「${displayName}」；点「保存全部配置」后生效。`,
        });
        return;
      }

      let providerId =
        displayName
          .toLowerCase()
          .replace(/[^a-z0-9]+/g, '-')
          .replace(/^-+|-+$/g, '')
          .slice(0, 40) ||
        urlCheck.normalized
          .replace(/^https?:\/\//, '')
          .replace(/[^a-z0-9]+/gi, '-')
          .replace(/^-+|-+$/g, '')
          .slice(0, 40) ||
        'provider';
      let seq = 1;
      while (config.providers?.[providerId]) {
        seq += 1;
        providerId = `${providerId.replace(/-\d+$/, '')}-${seq}`.slice(0, 48);
      }
      const created = createProfilesFromProvider(
        providerId,
        provider,
        config.llmProfiles,
      );
      if (created.length === 0) {
        throw new Error('没有可用的模型 ID');
      }
      setConfig((prev) => ({
        ...prev,
        providers: { ...prev.providers, [providerId]: provider },
        llmProfiles: [...prev.llmProfiles, ...created].slice(0, 20),
      }));
      setSelectedProfileId(created[0].id);
      setProviderDraft(emptyProviderDraft);
      setAvailableModels([]);
      setModelsNotice(null);
      setProviderModalOpen(false);
      setNotice({
        kind: 'ok',
        text: `已添加供应商「${displayName}」，生成 ${created.length} 个写手档案；点「保存全部配置」后生效。`,
      });
    } catch (err) {
      setModelsNotice({
        kind: 'error',
        text: err instanceof Error ? err.message : '保存供应商失败',
      });
    } finally {
      setAddingProvider(false);
    }
  };

  if (loading) {
    return (
      <div className="space-y-6">
        <div className="h-40 animate-pulse rounded-xl border border-slate-200 bg-white" />
        <div className="h-96 animate-pulse rounded-xl border border-slate-200 bg-white" />
      </div>
    );
  }

  return (
    <form onSubmit={(e) => void handleSaveAll(e)} className="space-y-6">
      <section className="rounded-xl border border-slate-200 bg-white p-6">
        <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-end">
          <div className="max-w-2xl space-y-2">
            <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
              <span>系统配置</span>
              <span aria-hidden="true">·</span>
              <span className="font-mono tabular-nums">
                已配置 {Object.keys(config.providers ?? {}).length} 个供应商 ·{' '}
                {config.llmProfiles.length} 个写手档案
              </span>
              <span aria-hidden="true">·</span>
              <span>密钥仅读取服务端环境变量</span>
            </div>
            <h1 className="text-balance text-2xl font-bold tracking-tight text-slate-900">
              多大模型写手库与写作策略
            </h1>
            <p className="text-sm leading-6 text-slate-600">
              在这里集中维护多个大模型接口与参数档案；回到「创作工作台」时，只需直接切换不同大模型即可指派不同风格的写手或规划编辑。
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <button
              type="submit"
              disabled={isPipelineRunning || busyAction !== null}
              className="inline-flex cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg bg-[#1E40AF] px-4 py-2 text-xs font-medium text-white hover:bg-[#1E3A8A] disabled:opacity-50"
            >
              <Save className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{busyAction === 'save' ? '保存中…' : '保存全部配置'}</span>
            </button>
          </div>
        </div>

        {isPipelineRunning && (
          <div
            role="status"
            className="mt-4 flex items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-900"
          >
            <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600" aria-hidden="true" />
            <span>当前有批量连写任务正在执行，模型与策略配置已临时锁定，待本批结束或停止后可修改。</span>
          </div>
        )}

        {notice && (
          <div
            role="status"
            className={`mt-4 flex items-start gap-2 rounded-lg border px-3.5 py-2.5 text-xs leading-5 ${
              notice.kind === 'ok'
                ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                : 'border-red-200 bg-red-50 text-red-800'
            }`}
          >
            {notice.kind === 'ok' ? (
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            ) : (
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            )}
            <span>{notice.text}</span>
          </div>
        )}
      </section>


      <section className="rounded-xl border border-slate-200 bg-white">
        <div className="grid grid-cols-1 divide-y divide-slate-200 md:grid-cols-12 md:divide-x md:divide-y-0">
          <div className="p-5 sm:p-6 md:col-span-5">
            <div className="flex flex-wrap items-center justify-between gap-2 pb-3">
              <h2 className="text-sm font-semibold text-slate-900">
                已配置供应商列表
              </h2>
              <div className="flex items-center gap-2">
                <span className="whitespace-nowrap font-mono text-xs tabular-nums text-slate-500">
                  {Object.keys(config.providers ?? {}).length} 个供应商
                </span>
                <button
                  type="button"
                  onClick={openAddProviderModal}
                  disabled={isPipelineRunning}
                  className="inline-flex cursor-pointer items-center gap-1 whitespace-nowrap rounded-lg bg-[#1E40AF] px-2.5 py-1 text-[11px] font-medium text-white hover:bg-[#1E3A8A] disabled:opacity-50"
                >
                  <Plus className="h-3 w-3" aria-hidden="true" />
                  <span>添加供应商</span>
                </button>
              </div>
            </div>
            <p className="pb-3 text-xs leading-5 text-slate-500">
              选中供应商后在右侧编辑它的协议、地址、密钥与模型清单；写手在下方「写手配置」里指派。
            </p>

            <div className="divide-y divide-slate-100 border-y border-slate-200">
              {Object.entries(config.providers ?? {}).map(([providerId, provider]) => {
                const providerProfiles = config.llmProfiles.filter(
                  (p) => p.presetId === providerId,
                );
                const keyReady = envReadyMap.get(provider.apiKeyEnv) ?? false;
                const isSelected = providerId === selectedProviderId;
                return (
                  <button
                    key={providerId}
                    type="button"
                    onClick={() => selectProvider(providerId)}
                    className={`block w-full cursor-pointer px-3 py-3 text-left transition-colors ${
                      isSelected ? 'bg-slate-50' : 'hover:bg-slate-50/60'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="truncate text-sm font-medium text-slate-900">
                          {provider.displayName}
                        </div>
                        <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-slate-500">
                          <span className="font-mono text-[11px]">{providerId}</span>
                          <span aria-hidden="true">·</span>
                          <span>{provider.api}</span>
                        </div>
                        <div className="mt-0.5 truncate font-mono text-[11px] text-slate-500">
                          {provider.baseURL}
                        </div>
                        <div className="mt-1 text-[11px] text-slate-500">
                          {provider.models.length} 个模型 ·{' '}
                          {providerProfiles.length} 个写手档案
                        </div>
                      </div>
                      <span
                        className={`shrink-0 text-[11px] ${
                          keyReady ? 'text-emerald-700' : 'text-amber-700'
                        }`}
                      >
                        {keyReady ? '密钥就绪' : '待配密钥'}
                      </span>
                    </div>
                  </button>
                );
              })}
              {Object.keys(config.providers ?? {}).length === 0 && (
                <div className="px-3 py-6 text-center text-xs text-slate-500">
                  还没有供应商，点上方「添加供应商」开始配置。
                </div>
              )}
            </div>
          </div>

          <div className="p-5 sm:p-6 md:col-span-7">
            <div className="flex flex-wrap items-start justify-between gap-2 border-b border-slate-100 pb-3">
              <div>
                <h2 className="text-sm font-semibold text-slate-900">
                  供应商配置
                </h2>
                <p className="mt-0.5 text-xs text-slate-500">
                  {detail && selectedProviderId
                    ? `正在编辑「${selectedProviderId}」：协议、地址、密钥、模型清单。`
                    : '请在左侧选择一个供应商。'}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => void handleTestProvider()}
                  disabled={!detail || busyAction !== null}
                  className="inline-flex cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                >
                  <PlugZap className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{busyAction === 'test' ? '测试中…' : '测试连通性'}</span>
                </button>
                <button
                  type="button"
                  onClick={() => void handleSaveDetail()}
                  disabled={!detail || savingDetail || isPipelineRunning}
                  className="inline-flex cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg bg-[#1E40AF] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#1E3A8A] disabled:opacity-50"
                >
                  <Save className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{savingDetail ? '保存中…' : '保存供应商'}</span>
                </button>
              </div>
            </div>

            {detailNotice && (
              <div
                role="status"
                className={`mt-3 flex items-start gap-2 rounded-lg border px-3 py-2 text-xs leading-5 ${
                  detailNotice.kind === 'ok'
                    ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                    : 'border-red-200 bg-red-50 text-red-800'
                }`}
              >
                <span>{detailNotice.text}</span>
              </div>
            )}

            {detail ? (
              <div className="mt-4 space-y-3">
                <div className="grid grid-cols-1 gap-1.5 md:grid-cols-[9rem_1fr] md:items-center md:gap-4">
                  <label
                    htmlFor="detail-name"
                    className="text-xs font-medium text-slate-700"
                  >
                    供应商名称
                  </label>
                  <input
                    id="detail-name"
                    value={detail.displayName}
                    disabled={isPipelineRunning}
                    onChange={(e) => updateDetail({ displayName: e.target.value })}
                    className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm text-slate-900 focus:border-[#1E40AF] focus:outline-none disabled:bg-slate-50"
                  />
                </div>

                <div className="grid grid-cols-1 gap-1.5 md:grid-cols-[9rem_1fr] md:items-center md:gap-4">
                  <label
                    htmlFor="detail-api"
                    className="text-xs font-medium text-slate-700"
                  >
                    接口协议（api）
                  </label>
                  <select
                    id="detail-api"
                    value={detail.api}
                    disabled={isPipelineRunning}
                    onChange={(e) =>
                      updateDetail({ api: e.target.value as LlmProviderType })
                    }
                    className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-[#1E40AF] focus:outline-none disabled:bg-slate-50"
                  >
                    <option value="openai-compatible">openai-completions（OpenAI 兼容）</option>
                    <option value="gemini">gemini（Google SDK）</option>
                    <option value="anthropic">anthropic（Messages）</option>
                  </select>
                </div>

                <div className="grid grid-cols-1 gap-1.5 md:grid-cols-[9rem_1fr] md:items-center md:gap-4">
                  <label
                    htmlFor="detail-base-url"
                    className="text-xs font-medium text-slate-700"
                  >
                    Base URL
                  </label>
                  <input
                    id="detail-base-url"
                    value={detail.baseURL}
                    disabled={isPipelineRunning}
                    onChange={(e) => updateDetail({ baseURL: e.target.value })}
                    placeholder="https://open.bigmodel.cn/api/coding/paas/v4"
                    className="w-full rounded-lg border border-slate-200 px-3 py-2 font-mono text-xs text-slate-900 focus:border-[#1E40AF] focus:outline-none disabled:bg-slate-50"
                  />
                </div>

                <div className="grid grid-cols-1 gap-1.5 md:grid-cols-[9rem_1fr] md:items-center md:gap-4">
                  <label
                    htmlFor="detail-secret"
                    className="text-xs font-medium text-slate-700"
                  >
                    密钥
                  </label>
                  <div>
                    <input
                      id="detail-secret"
                      type="password"
                      autoComplete="new-password"
                      value={detail.apiKey}
                      disabled={savingDetail || isPipelineRunning}
                      onChange={(e) => updateDetail({ apiKey: e.target.value })}
                      placeholder="留空则沿用已配置的密钥"
                      className="w-full rounded-lg border border-slate-200 px-3 py-2 font-mono text-xs text-slate-900 focus:border-[#1E40AF] focus:outline-none disabled:bg-slate-50"
                    />
                    <p className="mt-1 text-[11px] leading-4 text-slate-500">
                      填写后随「保存供应商」写入本机 .env；保存后不回显，也不进入版本库。
                    </p>
                  </div>
                </div>

                <div className="grid grid-cols-1 gap-1.5 md:grid-cols-[9rem_1fr] md:gap-4">
                  <div className="flex flex-col gap-1 md:pt-2">
                    <label
                      htmlFor="detail-models"
                      className="text-xs font-medium text-slate-700"
                    >
                      模型清单（逗号分隔）
                    </label>
                    <button
                      type="button"
                      onClick={() => void handleFetchDetailModels()}
                      disabled={fetchingDetailModels || isPipelineRunning}
                      className="cursor-pointer self-start whitespace-nowrap text-[11px] font-medium text-[#1E40AF] hover:underline disabled:opacity-50"
                    >
                      {fetchingDetailModels ? '获取中…' : '获取可用模型'}
                    </button>
                  </div>
                  <div>
                  <input
                    id="detail-models"
                    value={detail.modelsText}
                    disabled={isPipelineRunning}
                    onChange={(e) => updateDetail({ modelsText: e.target.value })}
                    className="w-full rounded-lg border border-slate-200 px-3 py-2 font-mono text-xs text-slate-900 focus:border-[#1E40AF] focus:outline-none disabled:bg-slate-50"
                  />
                  {detailModels.length > 0 && (
                    <div className="mt-2 flex max-h-40 flex-wrap gap-1.5 overflow-y-auto rounded-lg border border-slate-100 bg-slate-50/60 p-2">
                      {detailModels.map((modelId) => {
                        const picked = detail.modelsText
                          .split(/[,\uff0c\s]+/)
                          .map((item) => item.trim())
                          .includes(modelId);
                        return (
                          <button
                            key={modelId}
                            type="button"
                            onClick={() => toggleDetailModel(modelId)}
                            aria-pressed={picked}
                            className={`cursor-pointer rounded border px-2 py-1 font-mono text-[11px] ${
                              picked
                                ? 'border-[#1E40AF] bg-white text-[#1E40AF]'
                                : 'border-slate-200 bg-white text-slate-600 hover:border-slate-300'
                            }`}
                          >
                            {picked ? '✓ ' : ''}
                            {modelId}
                          </button>
                        );
                      })}
                    </div>
                  )}
                  <p className="mt-1 text-[11px] leading-4 text-slate-500">
                    每个模型会生成一个写手档案；写手指派与参数在下方「写手配置」里设置。
                  </p>
                  </div>
                </div>
              </div>
            ) : (
              <p className="mt-6 text-xs text-slate-500">
                左侧还没有供应商。点上方「添加供应商」新建一个。
              </p>
            )}
          </div>
        </div>
      </section>

      <section className="rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
          <h2 className="border-b border-slate-200 pb-3 text-sm font-semibold text-slate-900">
            写作方案与步骤配置
          </h2>
          <p className="mt-3 leading-5 text-slate-500">
            一个方案 = 一次批量写作的完整阵容与策略。每个模型步骤都直接配置具体的模型与手感参数（是什么就是什么）；大阶段行可把模型/参数一次性套用到该阶段全部步骤，套用后仍可逐步骤单独调整。改动后点「保存全部配置」生效，执行台选择方案即按此运行。
          </p>

          <div className="mt-4 flex flex-wrap items-center gap-2">
            <label htmlFor="writing-profile-select" className="text-xs font-medium text-slate-700">
              当前方案
            </label>
            <select
              id="writing-profile-select"
              disabled={isPipelineRunning}
              value={config.activeWritingProfileId ?? ''}
              onChange={(e) => switchWritingProfile(e.target.value)}
              className="rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-slate-900 focus:border-[#1E40AF] focus:outline-none"
            >
              {(config.writingProfiles ?? []).map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
            <input
              value={activeWritingProfile?.name ?? ''}
              disabled={isPipelineRunning || !activeWritingProfile}
              onChange={(e) => patchActiveProfile({ name: e.target.value })}
              placeholder="方案名称"
              className="w-44 rounded-lg border border-slate-200 px-2 py-1.5 text-slate-900 focus:border-[#1E40AF] focus:outline-none"
            />
            <button
              type="button"
              disabled={isPipelineRunning || !activeWritingProfile}
              onClick={duplicateWritingProfile}
              className="cursor-pointer rounded-lg border border-slate-200 px-2.5 py-1.5 text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            >
              复制为新方案
            </button>
            <button
              type="button"
              disabled={isPipelineRunning || (config.writingProfiles?.length ?? 0) <= 1}
              onClick={deleteWritingProfile}
              className="cursor-pointer rounded-lg border border-slate-200 px-2.5 py-1.5 text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            >
              删除方案
            </button>
          </div>

          <div className="mt-4 overflow-x-auto">
            <table className="w-full min-w-[64rem] border-collapse text-left text-[13px]">
              <thead>
                <tr className="border-b border-slate-200 text-slate-500">
                  <th className="w-10 py-2 pr-2 text-right font-medium">序号</th>
                  <th className="w-40 py-2 pr-2 font-medium">步骤名称</th>
                  <th className="py-2 pr-2 font-medium">说明</th>
                  <th className="w-44 py-2 pr-2 font-medium">承担模型</th>
                  <th className="w-16 py-2 pr-2 font-medium">温度</th>
                  <th className="w-20 py-2 pr-2 font-medium">输出上限</th>
                  <th className="w-28 py-2 pr-2 font-medium">推理深度</th>
                  <th className="w-24 py-2 text-center font-medium">启用</th>
                </tr>
              </thead>
              <tbody className="align-top">
                {STAGE_SECTIONS.map(({ stage, name, rows }) => {
                  return (
                    <React.Fragment key={stage}>
                      <tr className="border-b border-slate-300 bg-slate-200/80">
                        <td className="py-3 pl-4 pr-3 align-top text-right text-slate-400">—</td>
                        <td className="py-3 pr-3 font-medium whitespace-nowrap text-slate-900">
                          {name}
                        </td>
                        <td className="py-3 pr-3 align-top text-slate-300">—</td>
                        <td className="py-3 pr-3 align-top text-slate-300">—</td>
                        <td className="py-3 pr-3 align-top text-slate-300">—</td>
                        <td className="py-3 pr-3 align-top text-slate-300">—</td>
                        <td className="py-3 align-top text-slate-300">—</td>
                      </tr>

                      {rows.map((row) => {
                        if (!row.stepId) {
                          return (
                            <tr
                              key={`code-${row.no}`}
                              className="border-b border-slate-50"
                            >
                              <td className="py-2.5 pl-4 pr-3 text-right font-mono tabular-nums text-slate-500">
                                {row.no}
                              </td>
                              <td className="py-2 pr-3 text-slate-600">
                                {row.title}
                              </td>
                              <td className="py-2 pr-3 text-slate-600">
                                {row.detail}
                                {row.other ? (
                                  <span className="mt-0.5 block">
                                    {row.other}
                                  </span>
                                ) : null}
                              </td>
                              <td className="py-2 pr-3 text-slate-600">
                                {row.actor}
                              </td>
                              <td className="py-2 pr-3 align-top text-slate-300">—</td>
                              <td className="py-2 pr-3 align-top text-slate-300">—</td>
                              <td className="py-2 pr-3 align-top text-slate-300">—</td>
                              <td className="py-2 align-top text-slate-300">—</td>
                            </tr>
                          );
                        }
                        const step = getModelStep(row.stepId);
                        if (!step) return null;
                        const cur = activeWritingProfile?.steps?.[step.id];
                        const resolved = resolveStepAssign(activeWritingProfile, step.id);
                        const base: StepModelAssign = {
                          profileId: resolved?.profileId ?? '',
                          temperature: resolved?.temperature ?? 0.7,
                          maxTokens: resolved?.maxTokens ?? 8192,
                          thinking: resolved?.thinking ?? 'MEDIUM',
                        };
                        const stepEnabled = cur?.enabled ?? true;
                        return (
                          <tr key={step.id} className="border-b border-slate-100">
                            <td className="py-2.5 pl-4 pr-3 text-right font-mono tabular-nums text-slate-500">
                              {row.no}
                            </td>
                            <td className="py-2 pr-3 text-slate-600">
                              {row.title}
                            </td>
                            <td className="py-2 pr-3 text-slate-600">
                              {row.detail}
                              {row.other ? (
                                <span className="mt-0.5 block">{row.other}</span>
                              ) : null}
                            </td>
                            <td className="py-2.5 pr-3">
                              <select
                                aria-label={`${step.title}模型`}
                                disabled={isPipelineRunning}
                                value={cur?.profileId ?? base.profileId}
                                onChange={(e) =>
                                  patchActiveProfile({
                                    steps: {
                                      stepId: step.id,
                                      assign: {
                                        ...base,
                                        ...(cur ?? {}),
                                        profileId: e.target.value,
                                      },
                                    },
                                  })
                                }
                                className="w-full cursor-pointer border-0 bg-transparent py-1.5 pl-0 pr-6 text-slate-900 hover:bg-slate-100 focus:bg-white focus:outline-none disabled:text-slate-400"
                              >
                                <option value="">跟随默认主模型</option>
                                {config.llmProfiles.map((p) => (
                                  <option key={p.id} value={p.id}>
                                    {p.modelId}
                                  </option>
                                ))}
                              </select>
                            </td>
                            <td className="py-2.5 pr-3">
                              <input
                                aria-label={`${step.title}温度`}
                                type="number"
                                step="0.1"
                                min="0"
                                max="1.5"
                                disabled={isPipelineRunning}
                                value={cur?.temperature ?? base.temperature}
                                onChange={(e) => {
                                  const num = Number(e.target.value);
                                  if (Number.isNaN(num)) return;
                                  patchActiveProfile({
                                    steps: {
                                      stepId: step.id,
                                      assign: { ...base, ...(cur ?? {}), temperature: num },
                                    },
                                  });
                                }}
                                className="w-full border-0 bg-transparent py-1.5 pl-0 pr-2 font-mono tabular-nums text-slate-900 hover:bg-slate-100 focus:bg-white focus:outline-none"
                              />
                            </td>
                            <td className="py-2.5 pr-3">
                              <select
                                aria-label={`${step.title}输出上限`}
                                disabled={isPipelineRunning}
                                value={cur?.maxTokens ?? base.maxTokens}
                                onChange={(e) =>
                                  patchActiveProfile({
                                    steps: {
                                      stepId: step.id,
                                      assign: {
                                        ...base,
                                        ...(cur ?? {}),
                                        maxTokens: Number(e.target.value),
                                      },
                                    },
                                  })
                                }
                                className="w-full cursor-pointer border-0 bg-transparent py-1.5 pl-0 pr-6 font-mono tabular-nums text-slate-900 hover:bg-slate-100 focus:bg-white focus:outline-none"
                              >
                                <option value="4096">4096</option>
                                <option value="8192">8192</option>
                                <option value="16384">16384</option>
                                <option value="24576">24576</option>
                              </select>
                            </td>
                            <td className="py-2.5 pr-3">
                              <select
                                aria-label={`${step.title}推理深度`}
                                disabled={isPipelineRunning}
                                value={cur?.thinking ?? base.thinking}
                                onChange={(e) =>
                                  patchActiveProfile({
                                    steps: {
                                      stepId: step.id,
                                      assign: {
                                        ...base,
                                        ...(cur ?? {}),
                                        thinking: e.target.value as PipelineThinkingLevel,
                                      },
                                    },
                                  })
                                }
                                className="w-full cursor-pointer border-0 bg-transparent py-1.5 pl-0 pr-6 text-slate-900 hover:bg-slate-100 focus:bg-white focus:outline-none"
                              >
                                <option value="LOW">LOW</option>
                                <option value="MEDIUM">MEDIUM</option>
                                <option value="HIGH">HIGH</option>
                                <option value="XHIGH">XHIGH</option>
                              </select>
                            </td>
                            <td className="py-2.5 text-center">
                              <div className="flex items-center justify-center gap-2">
                                {step.id === 'arc-calibrate' && (
                                  <select
                                    aria-label="幕间闸门"
                                    disabled={isPipelineRunning}
                                    value={
                                      activeWritingProfile?.qa.arcCheckpointPolicy ??
                                      config.arcCheckpointPolicy
                                    }
                                    onChange={(e) =>
                                      patchActiveProfile({
                                        qa: {
                                          arcCheckpointPolicy:
                                            e.target.value as ArcCheckpointPolicy,
                                        },
                                      })
                                    }
                                    className="cursor-pointer border-0 bg-transparent px-1 py-1 text-slate-900 hover:bg-slate-100 focus:bg-white focus:outline-none"
                                  >
                                    <option value="auto-calibrate">自动续推</option>
                                    <option value="pause">到点暂停确认</option>
                                  </select>
                                )}
                                <input
                                  type="checkbox"
                                  aria-label={`启用${step.title}`}
                                  disabled={isPipelineRunning}
                                  checked={stepEnabled}
                                  onChange={(e) =>
                                    patchActiveProfile({
                                      steps: {
                                        stepId: step.id,
                                        assign: {
                                          ...base,
                                          ...(cur ?? {}),
                                          enabled: e.target.checked,
                                        },
                                      },
                                    })
                                  }
                                  className="h-3.5 w-3.5 cursor-pointer rounded border-slate-300 text-[#1E40AF]"
                                />
                              </div>
                            </td>
                          </tr>
                        );
                      })}
                    </React.Fragment>
                  );
                })}

                <tr className="border-b border-slate-300 bg-slate-200/80">
                  <td className="py-3 pr-3 align-top text-right text-slate-400">—</td>
                  <td className="py-3 pr-3 font-medium whitespace-nowrap text-slate-900">
                    全章校验
                  </td>
                  <td className="py-3 pr-3 leading-5 text-slate-600">
                    机检、字数软目标、幕间五问巡检、覆盖前快照、失败返修
                  </td>
                  <td className="py-3 pr-3 text-slate-500">
                    机检 + 各步骤模型（跟随上方指派）
                  </td>
                  <td className="py-3 pr-3 text-slate-400">—</td>
                  <td className="py-3 pr-3 text-slate-400">—</td>
                  <td className="py-3 pr-3 text-slate-400">—</td>
                  <td className="py-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <label
                        htmlFor="settings-word-range"
                        className="flex items-center gap-1 text-slate-600"
                      >
                        字数
                        <select
                          id="settings-word-range"
                          disabled={isPipelineRunning}
                          value={activeWritingProfile?.qa.targetWordRange ?? config.targetWordRange}
                          onChange={(e) =>
                            patchActiveProfile({
                              qa: { targetWordRange: e.target.value as TargetWordRange },
                            })
                          }
                          className="rounded border border-slate-200 bg-white px-1.5 py-1 text-slate-900"
                        >
                          <option value="2400-3600">2400–3600</option>
                          <option value="2800-3800">2800–3800</option>
                          <option value="3500-4800">3500–4800</option>
                        </select>
                      </label>
                    </div>
                    <label className="mt-1.5 flex cursor-pointer items-center gap-1.5 text-slate-700">
                      <input
                        type="checkbox"
                        disabled={isPipelineRunning}
                        checked={activeWritingProfile?.qa.backupBeforeOverwrite ?? true}
                        onChange={(e) =>
                          patchActiveProfile({ qa: { backupBeforeOverwrite: e.target.checked } })
                        }
                        className="h-3.5 w-3.5 rounded border-slate-300 text-[#1E40AF]"
                      />
                      <span>覆盖前自动保留 .history 对比快照</span>
                    </label>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
      </section>

        {providerModalOpen && (
          <div
            className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-900/40 p-4 sm:p-8"
            onClick={(e) => {
              if (e.target === e.currentTarget) {
                setProviderModalOpen(false);
                setEditingProviderId(null);
              }
            }}
          >
            <div
              role="dialog"
              aria-modal="true"
              aria-labelledby="provider-modal-title"
              className="w-full max-w-2xl rounded-xl border border-slate-200 bg-white p-5 shadow-xl sm:p-6"
            >
              <div className="flex items-start justify-between gap-3 border-b border-slate-200 pb-3">
                <div>
                  <h3
                    id="provider-modal-title"
                    className="text-sm font-semibold text-slate-900"
                  >
                    {editingProviderId ? '编辑供应商' : '添加供应商'}
                  </h3>
                  <p className="mt-1 text-xs leading-5 text-slate-500">
                    协议 + 密钥变量 + Base URL + 模型清单。密钥只写本机 .env。
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    setProviderModalOpen(false);
                    setEditingProviderId(null);
                  }}
                  className="shrink-0 cursor-pointer rounded-lg border border-slate-200 px-3 py-1.5 text-xs text-slate-600 hover:bg-slate-50"
                >
                  关闭
                </button>
              </div>
              <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="provider-name" className="text-xs font-medium text-slate-700">
                供应商名称
              </label>
              <input
                id="provider-name"
                value={providerDraft.displayName}
                onChange={(e) =>
                  setProviderDraft((prev) => ({ ...prev, displayName: e.target.value }))
                }
                placeholder="例如：智谱 BigModel"
                className="mt-1.5 w-full rounded-lg border border-slate-200 px-3 py-2 text-sm text-slate-900 focus:border-[#1E40AF] focus:outline-none"
              />
            </div>
            <div>
              <label htmlFor="provider-api" className="text-xs font-medium text-slate-700">
                接口协议（api）
              </label>
              <select
                id="provider-api"
                value={providerDraft.api}
                onChange={(e) =>
                  setProviderDraft((prev) => {
                    const api = e.target.value as LlmProviderType;
                    return {
                      ...prev,
                      api,
                      apiKeyEnv: apiKeyEnvFor(api, prev.baseURL),
                    };
                  })
                }
                className="mt-1.5 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-[#1E40AF] focus:outline-none"
              >
                <option value="openai-compatible">openai-completions（OpenAI 兼容）</option>
                <option value="gemini">gemini（Google SDK）</option>
                <option value="anthropic">anthropic（Messages）</option>
              </select>
            </div>
            <div className="sm:col-span-2">
              <label htmlFor="provider-base-url" className="text-xs font-medium text-slate-700">
                Base URL
              </label>
              <input
                id="provider-base-url"
                value={providerDraft.baseURL}
                onChange={(e) =>
                  setProviderDraft((prev) => ({
                    ...prev,
                    baseURL: e.target.value,
                    apiKeyEnv: apiKeyEnvFor(prev.api, e.target.value),
                  }))
                }
                placeholder="https://open.bigmodel.cn/api/coding/paas/v4"
                className="mt-1.5 w-full rounded-lg border border-slate-200 px-3 py-2 font-mono text-xs text-slate-900 focus:border-[#1E40AF] focus:outline-none"
              />
            </div>
            <div className="sm:col-span-2">
              <label htmlFor="provider-api-key" className="text-xs font-medium text-slate-700">
                密钥（可选，填写即写入本机 .env）
              </label>
              <input
                id="provider-api-key"
                type="password"
                autoComplete="new-password"
                value={providerDraft.apiKey}
                onChange={(e) =>
                  setProviderDraft((prev) => ({ ...prev, apiKey: e.target.value }))
                }
                placeholder="留空则沿用已配置的变量"
                className="mt-1.5 w-full rounded-lg border border-slate-200 px-3 py-2 font-mono text-xs text-slate-900 focus:border-[#1E40AF] focus:outline-none"
              />
            </div>
            <div className="sm:col-span-2">
              <div className="flex items-end justify-between gap-2">
                <label htmlFor="provider-models" className="text-xs font-medium text-slate-700">
                  模型清单（逗号分隔）
                </label>
                <button
                  type="button"
                  onClick={() => void handleFetchModels()}
                  disabled={fetchingModels || isPipelineRunning}
                  className="cursor-pointer whitespace-nowrap text-[11px] font-medium text-[#1E40AF] hover:underline disabled:opacity-50"
                >
                  {fetchingModels ? '获取中…' : '获取可用模型'}
                </button>
              </div>
              <input
                id="provider-models"
                value={providerDraft.modelsText}
                onChange={(e) =>
                  setProviderDraft((prev) => ({ ...prev, modelsText: e.target.value }))
                }
                placeholder="例如：glm-4.7, glm-4.6"
                className="mt-1.5 w-full rounded-lg border border-slate-200 px-3 py-2 font-mono text-xs text-slate-900 focus:border-[#1E40AF] focus:outline-none"
              />
              {availableModels.length > 0 && (
                <div className="mt-2 flex max-h-40 flex-wrap gap-1.5 overflow-y-auto rounded-lg border border-slate-100 bg-slate-50/60 p-2">
                  {availableModels.map((modelId) => {
                    const picked = draftModelIds.includes(modelId);
                    return (
                      <button
                        key={modelId}
                        type="button"
                        onClick={() => toggleDraftModel(modelId)}
                        aria-pressed={picked}
                        className={`cursor-pointer rounded border px-2 py-1 font-mono text-[11px] ${
                          picked
                            ? 'border-[#1E40AF] bg-white text-[#1E40AF]'
                            : 'border-slate-200 bg-white text-slate-600 hover:border-slate-300'
                        }`}
                      >
                        {picked ? '✓ ' : ''}
                        {modelId}
                      </button>
                    );
                  })}
                </div>
              )}
              {modelsNotice && (
                <p
                  className={`mt-1.5 text-[11px] leading-relaxed ${
                    modelsNotice.kind === 'error' ? 'text-red-600' : 'text-emerald-700'
                  }`}
                >
                  {modelsNotice.text}
                </p>
              )}
            </div>
            <div className="flex items-end">
              <button
                type="button"
                onClick={() => void handleSaveProvider()}
                disabled={addingProvider || isPipelineRunning}
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-[#1E40AF] px-4 py-2 text-xs font-medium text-white hover:bg-[#1E3A8A] disabled:opacity-50"
              >
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                <span>
                  {addingProvider
                    ? '保存中…'
                    : editingProviderId
                      ? '保存供应商'
                      : '添加供应商'}
                </span>
              </button>
            </div>
              </div>
            </div>
          </div>
        )}
    </form>
  );
};
