import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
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
  StepModelAssign,
  WritingProfile,
  WritingProfileQa,
} from '../types';
import { CellSelect } from './CellSelect';
import {
  ALLOWED_API_KEY_ENV_VARS,
  buildDefaultProfileName,
  canonicalJson,
  createProfilesFromProvider,
  DEFAULT_RUNNER_CONFIG,
  isValidApiKeyEnvVar,
  getModelStep,
  legacyFieldsFromProfile,
  MODEL_STEP_CATALOG,
  PIPELINE_STAGE_NAMES,
  PIPELINE_STAGE_ORDER,
  PIPELINE_STAGE_STEPS,
  resolveStepAssign,
  stripProfileMeta,
  validateLlmBaseUrl,
} from '../lib/pipelineLogic';
import { isWebWriterProfile, selectableStepProfiles } from '../lib/webWriter';

interface SettingsPanelProps {
  // 配置草稿与服务器上次保存的配置不一致时置真（App 用它在切页前拦截丢弃）
  onDirtyChange?: (dirty: boolean) => void;
}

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
  return {
    ...prev,
    providers: { ...prev.providers, [providerId]: provider },
    llmProfiles,
    activeProfileId,
  };
};

export const SettingsPanel: React.FC<SettingsPanelProps> = ({ onDirtyChange }) => {
  const [config, setConfig] = useState<PipelineRunnerConfig>(
    DEFAULT_RUNNER_CONFIG,
  );
  // 服务器侧基线（canonical 序列化）。config 与它不一致＝有未保存改动。
  const [savedSnapshot, setSavedSnapshot] = useState('');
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

  // 有未保存改动＝当前草稿与服务器上次保存的基线不等（键序无关比较）。
  const dirty = useMemo(
    () => savedSnapshot !== '' && canonicalJson(config) !== savedSnapshot,
    [config, savedSnapshot],
  );

  useEffect(() => {
    onDirtyChange?.(dirty);
  }, [dirty, onDirtyChange]);

  // 不挂 beforeunload：内置浏览器（Electron）对它是静默取消卸载、不弹提示——刷新会毫无反应，关页又拦不住。
  // 丢弃确认放在 App 的页内切页处（window.confirm 在内置浏览器里是可应答的真弹窗）。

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
      setSavedSnapshot(canonicalJson(data.config));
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

  // 方案编辑统一入口：改完方案立即桥接顶层模式/质检字段，runner/执行台无需改造即按方案执行。
  const patchActiveProfile = (
    patch: {
      name?: string;
      steps?: { stepId: string; assign: StepModelAssign };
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
      setSavedSnapshot(canonicalJson(data.config));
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
      return {
        ...prev,
        llmProfiles: remaining,
        activeProfileId: nextActiveId,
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
      setSavedSnapshot(canonicalJson(data.config));
      if (!data.config.llmProfiles.some((p) => p.id === selectedProfileId)) {
        setSelectedProfileId(data.config.activeProfileId);
      }
      if (Array.isArray(data.envStatuses)) {
        setEnvStatuses(data.envStatuses);
      }
      setNotice({
        kind: 'ok',
        text: `已保存 ${data.config.llmProfiles.length} 个写手档案、${data.config.writingProfiles.length} 个写作方案。`,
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
          return {
            ...prev,
            providers: { ...prev.providers, [providerId]: provider },
            llmProfiles,
            activeProfileId,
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
              在这里集中维护多个大模型接口与参数档案，并在「写作方案与步骤配置」里给每个模型步骤直接指派档案。
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            {dirty && (
              <span className="text-xs font-medium text-amber-700">
                有未保存的改动——点「保存全部配置」后才会对连写生效
              </span>
            )}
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
              选中供应商后在右侧编辑它的协议、地址、密钥与模型清单；各步骤用哪个档案在下方「写作方案与步骤配置」里指派。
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
                  <CellSelect
                    id="detail-api"
                    ariaLabel="接口协议（api）"
                    value={detail.api}
                    disabled={isPipelineRunning}
                    onChange={(v) => updateDetail({ api: v as LlmProviderType })}
                    options={[
                      { value: 'openai-compatible', label: 'openai-completions（OpenAI 兼容）' },
                      { value: 'gemini', label: 'gemini（Google SDK）' },
                      { value: 'anthropic', label: 'anthropic（Messages）' },
                    ]}
                    triggerClassName="flex w-full cursor-pointer items-center justify-between gap-1 rounded-lg border border-slate-200 bg-white px-3 py-2 text-left text-sm text-slate-900 hover:bg-slate-50 focus:border-[#1E40AF] focus:outline-none disabled:bg-slate-50 disabled:text-slate-400"
                  />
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
                    每个模型会生成一个写手档案；各步骤用哪个档案在下方「写作方案与步骤配置」里设置。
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
            一个方案 = 一次批量写作的完整阵容与策略。每个模型步骤都直接配置具体的模型与手感参数（是什么就是什么）。改动后点「保存全部配置」生效，执行台选择方案即按此运行。
            推理深度按供应商真实下发：Gemini 原生、智谱 thinking、agnes reasoning_effort 均已实测生效；其余协议暂不下发（配置保留备用）。
            「输出上限」＝正文可见输出预算（智谱开推理时思考余量约 +12288 由系统自动另加，保存时校验总预算不超接口上限）；「降级重试」＝空内容重试到第 3 次时是否允许降为关推理换取可用输出——质量档的出卡/执笔应设「禁止」，失败就停待复核，不让降档稿件冒充满档。
            选了「网页 ChatGPT」这类网页写手的步骤不经 API：流水线把料包落盘并停在「等待网页交稿」，稿件交回即自动续跑；温度／输出上限对它无效，推理深度对应网页上的思考开关。
          </p>

          <div className="mt-4 flex flex-wrap items-center gap-2">
            {(config.writingProfiles?.length ?? 0) > 1 ? (
              <>
                <span className="text-xs font-medium text-slate-700">当前方案</span>
                <CellSelect
                  ariaLabel="当前方案"
                  disabled={isPipelineRunning}
                  className="w-56"
                  value={config.activeWritingProfileId ?? ''}
                  options={(config.writingProfiles ?? []).map((p) => ({
                    value: p.id,
                    label: p.name,
                  }))}
                  onChange={(v) => switchWritingProfile(v)}
                />
              </>
            ) : null}
            <label htmlFor="writing-profile-name" className="text-xs font-medium text-slate-700">
              方案名称
            </label>
            <input
              id="writing-profile-name"
              value={activeWritingProfile?.name ?? ''}
              disabled={isPipelineRunning || !activeWritingProfile}
              onChange={(e) => patchActiveProfile({ name: e.target.value })}
              placeholder="方案名称"
              className="w-56 rounded border-0 bg-transparent px-1 py-1 text-[13px] text-slate-900 hover:bg-slate-100 focus:bg-white focus:outline-none disabled:text-slate-400"
            />
            <button
              type="button"
              disabled={isPipelineRunning || !activeWritingProfile}
              onClick={duplicateWritingProfile}
              className="inline-flex cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            >
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              <span>复制为新方案</span>
            </button>
            <button
              type="button"
              disabled={isPipelineRunning || (config.writingProfiles?.length ?? 0) <= 1}
              onClick={deleteWritingProfile}
              className="inline-flex cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            >
              <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
              <span>删除方案</span>
            </button>
          </div>

          <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-2 rounded-lg border border-slate-200 bg-slate-50/70 px-3.5 py-2.5 text-xs">
            <span className="font-medium text-slate-800">方案全局策略</span>
            <label
              htmlFor="settings-arc-gate"
              className="flex items-center gap-1.5 whitespace-nowrap text-slate-600"
            >
              <span>幕间闸门</span>
              <CellSelect
                ariaLabel="幕间闸门"
                disabled={isPipelineRunning}
                className="w-44"
                value={
                  activeWritingProfile?.qa.arcCheckpointPolicy ??
                  config.arcCheckpointPolicy
                }
                options={[
                  { value: 'auto-calibrate', label: '自动续推' },
                  { value: 'pause', label: '到点暂停确认' },
                  { value: 'ignore', label: '跳过（仅记录提醒）' },
                ]}
                onChange={(v) =>
                  patchActiveProfile({ qa: { arcCheckpointPolicy: v as ArcCheckpointPolicy } })
                }
              />
            </label>
            <label className="flex cursor-pointer items-center gap-1.5 whitespace-nowrap text-slate-700">
              <input
                type="checkbox"
                disabled={isPipelineRunning}
                checked={activeWritingProfile?.qa.backupBeforeOverwrite ?? true}
                onChange={(e) =>
                  patchActiveProfile({ qa: { backupBeforeOverwrite: e.target.checked } })
                }
                className="h-3.5 w-3.5 rounded border-slate-300 text-[#1E40AF]"
              />
              <span>覆盖前保留 .history 快照</span>
            </label>
          </div>

          <div className="mt-4 overflow-x-auto">
            <table className="w-full min-w-[72rem] border-collapse text-left text-[13px]">
              <thead>
                <tr className="border-b border-slate-200 text-slate-500">
                  <th className="w-10 py-2 pr-2 text-right font-medium">序号</th>
                  <th className="w-40 py-2 pr-2 font-medium">步骤名称</th>
                  <th className="py-2 pr-2 font-medium">说明</th>
                  <th className="w-44 py-2 pr-2 font-medium">承担模型</th>
                  <th className="w-16 py-2 pr-2 font-medium">温度</th>
                  <th className="w-20 py-2 pr-2 font-medium">输出上限</th>
                  <th className="w-28 py-2 pr-2 font-medium">推理深度</th>
                  <th className="w-16 py-2 pr-2 font-medium">降级重试</th>
                </tr>
              </thead>
              <tbody className="align-top">
                {PIPELINE_STAGE_ORDER.map((stage) => {
                  const rows = PIPELINE_STAGE_STEPS.filter((row) => row.stage === stage);
                  const name = PIPELINE_STAGE_NAMES[stage];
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
                                {row.actorLabel}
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
                          allowThinkingFallback: resolved?.allowThinkingFallback ?? true,
                        };
                        // 盲审≠写手：按「有效模型身份」（provider+baseUrl+modelId）比较，与启动硬拦同口径——
                        // 两个不同档案若实际指向同一模型，同样会跟着写手走眼（验收 FAIL C3）
                        const identityOf = (profileId: string) => {
                          const p = config.llmProfiles.find((x) => x.id === profileId);
                          return p ? `${p.provider}|${p.baseUrl}|${p.modelId}` : profileId;
                        };
                        const writerIdentity = identityOf(
                          activeWritingProfile?.steps?.['draft-write']?.profileId ||
                            config.activeProfileId,
                        );
                        const judgeIdentity = identityOf(
                          cur?.profileId || config.activeProfileId,
                        );
                        const judgeEqualsWriter =
                          step.id === 'review-blind' && judgeIdentity === writerIdentity;
                        // 这一行当前指派的是网页写手：不经 API，温度/输出上限/降级重试三格对它无效（存储值原样保留）
                        const rowProfile = config.llmProfiles.find(
                          (x) => x.id === (cur?.profileId ?? base.profileId),
                        );
                        const rowIsWeb = rowProfile ? isWebWriterProfile(rowProfile) : false;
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
                              {judgeEqualsWriter ? (
                                <span className="mt-0.5 block text-amber-600">
                                  判官与写手是同一个模型，盲审容易跟着写手走眼——建议在「承担模型」换一份不同供应商的档案。
                                </span>
                              ) : null}
                            </td>
                            <td className="py-2.5 pr-3">
                              <CellSelect
                              ariaLabel={`${row.title}模型`}
                              disabled={isPipelineRunning}
                              value={cur?.profileId ?? base.profileId ?? ""}
                              // API 档案显示 modelId；网页写手显示登记名称（如「网页 ChatGPT」），未验证可用的不进下拉
                              options={selectableStepProfiles(config).map((p) => ({
                                value: p.id,
                                label: isWebWriterProfile(p) ? p.name : p.modelId,
                              }))}
                              onChange={(v) =>
                                patchActiveProfile({
                                  steps: {
                                    stepId: step.id,
                                    assign: { ...base, ...(cur ?? {}), profileId: v },
                                  },
                                })
                              }
                            />
                            </td>
                            <td className="py-2.5 pr-3">
                              {rowIsWeb ? (
                                <span className="text-slate-300">—</span>
                              ) : (
                              <input
                                aria-label={`${row.title}温度`}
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
                              )}
                            </td>
                            <td className="py-2.5 pr-3">
                              {rowIsWeb ? (
                                <span className="text-slate-300">—</span>
                              ) : (
                              <CellSelect
                                ariaLabel={`${row.title}输出上限`}
                              disabled={isPipelineRunning}
                              value={String(cur?.maxTokens ?? base.maxTokens)}
                              options={[
                                { value: '4096', label: '4096' },
                                { value: '8192', label: '8192' },
                                { value: '16384', label: '16384' },
                                { value: '24576', label: '24576' },
                                { value: '32768', label: '32768' },
                                { value: '45056', label: '45056' },
                                { value: '86016', label: '86016' },
                                { value: '98304', label: '98304' },
                              ]}
                              onChange={(v) =>
                                patchActiveProfile({
                                  steps: {
                                    stepId: step.id,
                                    assign: { ...base, ...(cur ?? {}), maxTokens: Number(v) },
                                  },
                                })
                              }
                            />
                              )}
                            </td>
                            <td className="py-2.5 pr-3">
                              <CellSelect
                                ariaLabel={`${row.title}推理深度`}
                              disabled={isPipelineRunning}
                              value={cur?.thinking ?? base.thinking ?? "MEDIUM"}
                              options={[
                                { value: 'LOW', label: 'LOW' },
                                { value: 'MEDIUM', label: 'MEDIUM' },
                                { value: 'HIGH', label: 'HIGH' },
                                { value: 'XHIGH', label: 'XHIGH' },
                              ]}
                              onChange={(v) =>
                                patchActiveProfile({
                                  steps: {
                                    stepId: step.id,
                                    assign: {
                                      ...base,
                                      ...(cur ?? {}),
                                      thinking: v as PipelineThinkingLevel,
                                    },
                                  },
                                })
                              }
                            />
                            </td>
                            <td className="py-2.5 pr-3">
                              {rowIsWeb ? (
                                <span className="text-slate-300">—</span>
                              ) : (
                              <CellSelect
                                ariaLabel={`${row.title}降级重试`}
                              disabled={isPipelineRunning}
                              value={String(cur?.allowThinkingFallback ?? base.allowThinkingFallback ?? true)}
                              options={[
                                { value: 'true', label: '允许' },
                                { value: 'false', label: '禁止' },
                              ]}
                              onChange={(v) =>
                                patchActiveProfile({
                                  steps: {
                                    stepId: step.id,
                                    assign: {
                                      ...base,
                                      ...(cur ?? {}),
                                      allowThinkingFallback: v === 'true',
                                    },
                                  },
                                })
                              }
                            />
                              )}
                            </td>
                          </tr>
                        );
                      })}
                    </React.Fragment>
                  );
                })}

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
              <CellSelect
                id="provider-api"
                ariaLabel="接口协议（api）"
                className="mt-1.5 w-full"
                value={providerDraft.api}
                onChange={(v) =>
                  setProviderDraft((prev) => {
                    const api = v as LlmProviderType;
                    return {
                      ...prev,
                      api,
                      apiKeyEnv: apiKeyEnvFor(api, prev.baseURL),
                    };
                  })
                }
                options={[
                  { value: 'openai-compatible', label: 'openai-completions（OpenAI 兼容）' },
                  { value: 'gemini', label: 'gemini（Google SDK）' },
                  { value: 'anthropic', label: 'anthropic（Messages）' },
                ]}
                triggerClassName="flex w-full cursor-pointer items-center justify-between gap-1 rounded-lg border border-slate-200 bg-white px-3 py-2 text-left text-sm text-slate-900 hover:bg-slate-50 focus:border-[#1E40AF] focus:outline-none"
              />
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
