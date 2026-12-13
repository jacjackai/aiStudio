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
  LlmProviderType,
  PipelineConfigResponse,
  PipelineRunnerConfig,
  PipelineThinkingLevel,
  TargetWordRange,
} from '../types';
import {
  ALLOWED_API_KEY_ENV_VARS,
  buildDefaultProfileName,
  createProfileFromPreset,
  DEFAULT_RUNNER_CONFIG,
  LLM_PRESETS,
  stripProfileMeta,
} from '../lib/pipelineLogic';

interface SettingsPanelProps {
  onOpenStudio: () => void;
}

export const SettingsPanel: React.FC<SettingsPanelProps> = ({
  onOpenStudio,
}) => {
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

  const loadConfig = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch('/api/studio/pipeline/config');
      if (!res.ok) throw new Error('无法读取系统模型配置');
      const data = (await res.json()) as PipelineConfigResponse;
      setConfig(data.config);
      setSelectedProfileId(data.config.activeProfileId);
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
    const map = new Map<AllowedApiKeyEnvVar, boolean>();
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

  const updateSelectedProfile = (
    updater: (prev: LlmModelProfile) => LlmModelProfile,
  ) => {
    if (!selectedProfile) return;
    setNotice(null);
    setConfig((prev) => ({
      ...prev,
      llmProfiles: prev.llmProfiles.map((p) =>
        p.id === selectedProfile.id ? updater(p) : p,
      ),
    }));
  };

  const handlePresetChange = (presetId: string) => {
    const preset = LLM_PRESETS.find((p) => p.id === presetId);
    if (!preset || !selectedProfile) return;
    updateSelectedProfile((prev) => {
      const prevAutoName = buildDefaultProfileName(prev);
      const nextLlm = {
        ...prev,
        presetId: preset.id,
        provider: preset.provider,
        modelId:
          preset.id === 'custom'
            ? prev.modelId || 'gpt-4o'
            : preset.modelId,
        baseUrl:
          preset.id === 'custom'
            ? prev.provider === 'gemini'
              ? ''
              : prev.baseUrl
            : preset.baseUrl,
        apiKeyEnvVar: preset.apiKeyEnvVar,
      };
      const keepCustomName = prev.name.trim() && prev.name !== prevAutoName;
      return {
        ...nextLlm,
        name: keepCustomName ? prev.name : buildDefaultProfileName(nextLlm),
      };
    });
  };

  const handleProviderChange = (provider: LlmProviderType) => {
    if (!selectedProfile) return;
    updateSelectedProfile((prev) => ({
      ...prev,
      provider,
      presetId:
        provider === 'gemini'
          ? 'gemini'
          : provider === 'anthropic'
            ? 'anthropic'
            : 'custom',
      baseUrl:
        provider === 'gemini'
          ? 'https://generativelanguage.googleapis.com'
          : provider === 'anthropic'
            ? 'https://api.anthropic.com/v1'
            : prev.provider === 'gemini'
              ? 'https://api.openai.com/v1'
              : prev.baseUrl,
      modelId:
        provider === 'gemini'
          ? 'gemini-4-hydrogen'
          : provider === 'anthropic'
            ? 'claude-sonnet-4-5'
            : prev.modelId || 'gpt-4o',
      apiKeyEnvVar:
        provider === 'gemini'
          ? 'GEMINI_API_KEY'
          : provider === 'anthropic'
            ? 'ANTHROPIC_API_KEY'
            : prev.apiKeyEnvVar === 'GEMINI_API_KEY'
              ? 'CUSTOM_LLM_API_KEY'
              : prev.apiKeyEnvVar,
    }));
  };

  const handleAddProfile = (presetId: string) => {
    if (isPipelineRunning) return;
    const created = createProfileFromPreset(presetId, config.llmProfiles);
    setNotice(null);
    setConfig((prev) => ({
      ...prev,
      llmProfiles: [...prev.llmProfiles, created],
    }));
    setSelectedProfileId(created.id);
  };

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

  const handleTestSelectedProfile = async () => {
    if (!selectedProfile) return;
    setBusyAction('test');
    setNotice(null);
    try {
      const res = await fetch('/api/studio/pipeline/test-connection', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ llm: stripProfileMeta(selectedProfile) }),
      });
      const data = (await res.json()) as {
        ok?: boolean;
        modelLabel?: string;
        latencyMs?: number;
        replyPreview?: string;
        error?: string;
      };
      if (!res.ok || !data.ok) {
        throw new Error(data.error ?? '模型连通性测试失败');
      }
      setNotice({
        kind: 'ok',
        text: `「${selectedProfile.name}」连通性正常（${data.latencyMs}ms · 返回「${data.replyPreview}」）。`,
      });
    } catch (err) {
      setNotice({
        kind: 'error',
        text: err instanceof Error ? err.message : '连通性测试失败',
      });
    } finally {
      setBusyAction(null);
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
                已配置 {config.llmProfiles.length} 个大模型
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
              type="button"
              onClick={onOpenStudio}
              className="inline-flex cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border border-slate-200 bg-white px-4 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <span>前往创作工作台</span>
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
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
        <div className="grid grid-cols-1 divide-y divide-slate-200 lg:grid-cols-12 lg:divide-x lg:divide-y-0">
          <div className="p-5 sm:p-6 lg:col-span-5">
            <div className="flex items-center justify-between gap-2 pb-3">
              <h2 className="text-sm font-semibold text-slate-900">
                已配置模型写手列表
              </h2>
              <span className="font-mono text-xs tabular-nums text-slate-500">
                {config.llmProfiles.length} / 20
              </span>
            </div>

            <div className="divide-y divide-slate-100 border-y border-slate-200">
              {config.llmProfiles.map((profile) => {
                const isSelected = profile.id === selectedProfile?.id;
                const isDefaultWriter = profile.id === config.activeProfileId;
                const isPlanner = profile.id === config.plannerProfileId;
                const keyReady = envReadyMap.get(profile.apiKeyEnvVar) ?? false;

                return (
                  <div
                    key={profile.id}
                    className={`flex items-start justify-between gap-3 px-3 py-3 transition-colors ${
                      isSelected ? 'bg-slate-50' : 'hover:bg-slate-50/60'
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => setSelectedProfileId(profile.id)}
                      className="min-w-0 flex-1 cursor-pointer text-left"
                    >
                      <div className="truncate text-sm font-medium text-slate-900">
                        {profile.name}
                      </div>
                      <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-slate-500">
                        <span className="font-mono">{profile.modelId || '未填模型'}</span>
                        <span aria-hidden="true">·</span>
                        <span className={keyReady ? 'text-emerald-700' : 'text-amber-700'}>
                          {keyReady ? '密钥就绪' : `待配 ${profile.apiKeyEnvVar}`}
                        </span>
                        {isDefaultWriter && (
                          <>
                            <span aria-hidden="true">·</span>
                            <span className="font-medium text-[#1E40AF]">默认写手</span>
                          </>
                        )}
                        {isPlanner && (
                          <>
                            <span aria-hidden="true">·</span>
                            <span className="font-medium text-slate-700">规划席</span>
                          </>
                        )}
                      </div>
                      {profile.roleNote && (
                        <div className="mt-1 truncate text-[11px] text-slate-500">
                          {profile.roleNote}
                        </div>
                      )}
                    </button>

                    <div className="flex shrink-0 items-center gap-1.5 pt-0.5">
                      {!isDefaultWriter && (
                        <button
                          type="button"
                          disabled={isPipelineRunning}
                          onClick={() =>
                            setConfig((prev) => ({
                              ...prev,
                              activeProfileId: profile.id,
                            }))
                          }
                          className="cursor-pointer whitespace-nowrap rounded border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                        >
                          设为写手
                        </button>
                      )}
                      {config.llmProfiles.length > 1 && (
                        <button
                          type="button"
                          disabled={isPipelineRunning}
                          aria-label={`删除模型「${profile.name}」`}
                          onClick={() => handleDeleteProfile(profile.id)}
                          className="cursor-pointer rounded p-1 text-slate-400 hover:bg-red-50 hover:text-red-700 disabled:opacity-50"
                        >
                          <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>

            <div className="mt-4">
              <div className="text-xs font-medium text-slate-700">
                添加新的大模型写手
              </div>
              <div className="mt-2 flex flex-wrap gap-2">
                {LLM_PRESETS.map((preset) => {
                  const shortLabelMap: Record<string, string> = {
                    gemini: 'Gemini',
                    deepseek: 'DeepSeek',
                    openai: 'OpenAI',
                    anthropic: 'Claude',
                    openrouter: 'OpenRouter',
                    'bigmodel-coding': '智谱 Coding',
                    bigmodel: '智谱标准版',
                    moonshot: 'Kimi',
                    qwen: '通义千问',
                    custom: '自定义接口',
                  };
                  const shortLabel =
                    shortLabelMap[preset.id] ??
                    preset.label.replace(/（.*?）|\(.*?\)/g, '').trim();
                  return (
                    <button
                      key={preset.id}
                      type="button"
                      disabled={isPipelineRunning || config.llmProfiles.length >= 20}
                      onClick={() => handleAddProfile(preset.id)}
                      className="inline-flex cursor-pointer items-center gap-1 whitespace-nowrap rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:border-[#1E40AF] hover:text-[#1E40AF] disabled:opacity-50"
                    >
                      <Plus className="h-3 w-3" aria-hidden="true" />
                      <span>{shortLabel}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>

          {selectedProfile && (
            <div className="p-5 sm:p-6 lg:col-span-7">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
                <div>
                  <h2 className="text-sm font-semibold text-slate-900">
                    模型参数与写手定位
                  </h2>
                  <p className="mt-0.5 text-xs text-slate-500">
                    {LLM_PRESETS.find((p) => p.id === selectedProfile.presetId)?.note ??
                      '自定义 OpenAI 兼容或原生大模型端点'}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => void handleTestSelectedProfile()}
                  disabled={busyAction !== null}
                  className="inline-flex cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                >
                  <PlugZap className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{busyAction === 'test' ? '测试中…' : '测试此模型连通性'}</span>
                </button>
              </div>

              <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div>
                  <label
                    htmlFor="profile-name"
                    className="block text-xs font-medium text-slate-700"
                  >
                    写手名称 / 档案别名
                  </label>
                  <input
                    id="profile-name"
                    type="text"
                    disabled={isPipelineRunning}
                    value={selectedProfile.name}
                    onChange={(e) =>
                      updateSelectedProfile((prev) => ({
                        ...prev,
                        name: e.target.value,
                      }))
                    }
                    placeholder="例如：智谱 GLM-4.7 主写手"
                    className="mt-1.5 w-full rounded-lg border border-slate-200 px-3 py-2 text-sm text-slate-900 focus:border-[#1E40AF] focus:outline-none disabled:bg-slate-50"
                  />
                </div>

                <div>
                  <label
                    htmlFor="profile-role-note"
                    className="block text-xs font-medium text-slate-700"
                  >
                    文风或分工备注（选填）
                  </label>
                  <input
                    id="profile-role-note"
                    type="text"
                    disabled={isPipelineRunning}
                    value={selectedProfile.roleNote ?? ''}
                    onChange={(e) =>
                      updateSelectedProfile((prev) => ({
                        ...prev,
                        roleNote: e.target.value,
                      }))
                    }
                    placeholder="例如：适合群像动作戏 / 适合出卡与逻辑审校"
                    className="mt-1.5 w-full rounded-lg border border-slate-200 px-3 py-2 text-sm text-slate-900 focus:border-[#1E40AF] focus:outline-none disabled:bg-slate-50"
                  />
                </div>

                <div>
                  <label
                    htmlFor="llm-preset"
                    className="block text-xs font-medium text-slate-700"
                  >
                    服务商模板预设
                  </label>
                  <select
                    id="llm-preset"
                    disabled={isPipelineRunning}
                    value={selectedProfile.presetId}
                    onChange={(e) => handlePresetChange(e.target.value)}
                    className="mt-1.5 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-[#1E40AF] focus:outline-none disabled:bg-slate-50"
                  >
                    {LLM_PRESETS.map((preset) => (
                      <option key={preset.id} value={preset.id}>
                        {preset.label}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label
                    htmlFor="llm-provider"
                    className="block text-xs font-medium text-slate-700"
                  >
                    调用协议
                  </label>
                  <select
                    id="llm-provider"
                    disabled={isPipelineRunning}
                    value={selectedProfile.provider}
                    onChange={(e) =>
                      handleProviderChange(e.target.value as LlmProviderType)
                    }
                    className="mt-1.5 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-[#1E40AF] focus:outline-none disabled:bg-slate-50"
                  >
                    <option value="gemini">Google Gemini SDK</option>
                    <option value="openai-compatible">OpenAI 兼容协议</option>
                    <option value="anthropic">Anthropic Messages</option>
                  </select>
                </div>

                <div>
                  <label
                    htmlFor="llm-model-id"
                    className="block text-xs font-medium text-slate-700"
                  >
                    模型 ID（Model Name）
                  </label>
                  <input
                    id="llm-model-id"
                    type="text"
                    disabled={isPipelineRunning}
                    value={selectedProfile.modelId}
                    onChange={(e) =>
                      updateSelectedProfile((prev) => ({
                        ...prev,
                        modelId: e.target.value,
                      }))
                    }
                    placeholder="例如：glm-4.7 / deepseek-chat / gemini-4-hydrogen"
                    className="mt-1.5 w-full rounded-lg border border-slate-200 px-3 py-2 font-mono text-sm text-slate-900 focus:border-[#1E40AF] focus:outline-none disabled:bg-slate-50"
                  />
                </div>

                <div>
                  <label
                    htmlFor="llm-env-var"
                    className="block text-xs font-medium text-slate-700"
                  >
                    服务端密钥变量（Secrets）
                  </label>
                  <select
                    id="llm-env-var"
                    disabled={isPipelineRunning}
                    value={selectedProfile.apiKeyEnvVar}
                    onChange={(e) =>
                      updateSelectedProfile((prev) => ({
                        ...prev,
                        apiKeyEnvVar: e.target.value as AllowedApiKeyEnvVar,
                      }))
                    }
                    className="mt-1.5 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 font-mono text-xs text-slate-900 focus:border-[#1E40AF] focus:outline-none disabled:bg-slate-50"
                  >
                    {envStatuses.map((envItem) => (
                      <option key={envItem.name} value={envItem.name}>
                        {envItem.name}（{envItem.configured ? '已注入' : '未配置'}）
                      </option>
                    ))}
                  </select>
                </div>

                <div className="sm:col-span-2">
                  <label
                    htmlFor="llm-base-url"
                    className="block text-xs font-medium text-slate-700"
                  >
                    {selectedProfile.provider === 'gemini'
                      ? '接口地址（内置 Gemini 官方端点）'
                      : '公网 HTTPS 接口地址（Base URL）'}
                  </label>
                  <input
                    id="llm-base-url"
                    type="url"
                    disabled={isPipelineRunning || selectedProfile.provider === 'gemini'}
                    value={
                      selectedProfile.provider === 'gemini'
                        ? 'https://generativelanguage.googleapis.com'
                        : selectedProfile.baseUrl
                    }
                    onChange={(e) =>
                      updateSelectedProfile((prev) => ({
                        ...prev,
                        baseUrl: e.target.value,
                      }))
                    }
                    placeholder="https://open.bigmodel.cn/api/coding/paas/v4"
                    className="mt-1.5 w-full rounded-lg border border-slate-200 px-3 py-2 font-mono text-xs text-slate-900 focus:border-[#1E40AF] focus:outline-none disabled:bg-slate-50 disabled:text-slate-500"
                  />
                </div>

                <div>
                  <label
                    htmlFor="llm-temperature"
                    className="block text-xs font-medium text-slate-700"
                  >
                    采样温度（Temperature · 0–1.5）
                  </label>
                  <input
                    id="llm-temperature"
                    type="number"
                    step="0.1"
                    min={0}
                    max={1.5}
                    disabled={isPipelineRunning}
                    value={selectedProfile.temperature}
                    onChange={(e) => {
                      const num = Number(e.target.value);
                      updateSelectedProfile((prev) => ({
                        ...prev,
                        temperature: Number.isFinite(num)
                          ? Math.max(0, Math.min(1.5, num))
                          : 0.7,
                      }));
                    }}
                    className="mt-1.5 w-full rounded-lg border border-slate-200 px-3 py-2 font-mono text-sm tabular-nums text-slate-900 focus:border-[#1E40AF] focus:outline-none disabled:bg-slate-50"
                  />
                </div>

                <div>
                  <label
                    htmlFor="llm-max-tokens"
                    className="block text-xs font-medium text-slate-700"
                  >
                    单次输出上限（Max Tokens）
                  </label>
                  <select
                    id="llm-max-tokens"
                    disabled={isPipelineRunning}
                    value={selectedProfile.maxTokens}
                    onChange={(e) =>
                      updateSelectedProfile((prev) => ({
                        ...prev,
                        maxTokens: Number(e.target.value) || 8192,
                      }))
                    }
                    className="mt-1.5 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 font-mono text-sm tabular-nums text-slate-900 focus:border-[#1E40AF] focus:outline-none disabled:bg-slate-50"
                  >
                    <option value={4096}>4096 tokens</option>
                    <option value={8192}>8192 tokens（推荐）</option>
                    <option value={16384}>16384 tokens</option>
                    <option value={24576}>24576 tokens</option>
                  </select>
                </div>
              </div>
            </div>
          )}
        </div>
      </section>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <section className="rounded-xl border border-slate-200 bg-white p-5 sm:p-6 lg:col-span-2">
          <h2 className="border-b border-slate-200 pb-3 text-sm font-semibold text-slate-900">
            默认席位分工与质检策略
          </h2>

          <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label
                htmlFor="settings-default-writer"
                className="block text-xs font-medium text-slate-700"
              >
                默认写手模型（正文执笔与微调）
              </label>
              <select
                id="settings-default-writer"
                disabled={isPipelineRunning}
                value={config.activeProfileId}
                onChange={(e) =>
                  setConfig((prev) => ({
                    ...prev,
                    activeProfileId: e.target.value,
                  }))
                }
                className="mt-1.5 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-[#1E40AF] focus:outline-none disabled:bg-slate-50"
              >
                {config.llmProfiles.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}（{p.modelId}）
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label
                htmlFor="settings-planner-profile"
                className="block text-xs font-medium text-slate-700"
              >
                默认出卡规划模型（章节卡与自省）
              </label>
              <select
                id="settings-planner-profile"
                disabled={isPipelineRunning}
                value={config.plannerProfileId ?? ''}
                onChange={(e) =>
                  setConfig((prev) => ({
                    ...prev,
                    plannerProfileId: e.target.value,
                  }))
                }
                className="mt-1.5 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-[#1E40AF] focus:outline-none disabled:bg-slate-50"
              >
                <option value="">同默认写手模型</option>
                {config.llmProfiles.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}（{p.modelId}）
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label
                htmlFor="settings-thinking"
                className="block text-xs font-medium text-slate-700"
              >
                推理深度（Gemini 生效）
              </label>
              <select
                id="settings-thinking"
                disabled={isPipelineRunning}
                value={config.thinkingLevel}
                onChange={(e) =>
                  setConfig((prev) => ({
                    ...prev,
                    thinkingLevel: e.target.value as PipelineThinkingLevel,
                  }))
                }
                className="mt-1.5 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-[#1E40AF] focus:outline-none disabled:bg-slate-50"
              >
                <option value="LOW">快速草拟（LOW）</option>
                <option value="MEDIUM">均衡推进（MEDIUM）</option>
                <option value="HIGH">标准深思（HIGH · 推荐）</option>
                <option value="XHIGH">高难章节精磨（XHIGH）</option>
              </select>
            </div>

            <div>
              <label
                htmlFor="settings-arc-policy"
                className="block text-xs font-medium text-slate-700"
              >
                幕间五问巡检闸门
              </label>
              <select
                id="settings-arc-policy"
                disabled={isPipelineRunning}
                value={config.arcCheckpointPolicy}
                onChange={(e) =>
                  setConfig((prev) => ({
                    ...prev,
                    arcCheckpointPolicy: e.target.value as ArcCheckpointPolicy,
                  }))
                }
                className="mt-1.5 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-[#1E40AF] focus:outline-none disabled:bg-slate-50"
              >
                <option value="auto-calibrate">到达周期自动跑五问校准并续推</option>
                <option value="pause">到达周期暂停，等人工确认后继续</option>
                <option value="ignore">仅记录提醒，不暂停流水线</option>
              </select>
            </div>

            <div>
              <label
                htmlFor="settings-word-range"
                className="block text-xs font-medium text-slate-700"
              >
                单章去空白字数软目标
              </label>
              <select
                id="settings-word-range"
                disabled={isPipelineRunning}
                value={config.targetWordRange}
                onChange={(e) =>
                  setConfig((prev) => ({
                    ...prev,
                    targetWordRange: e.target.value as TargetWordRange,
                  }))
                }
                className="mt-1.5 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-[#1E40AF] focus:outline-none disabled:bg-slate-50"
              >
                <option value="2400-3600">2400–3600 字（紧凑）</option>
                <option value="2800-3800">2800–3800 字（标准）</option>
                <option value="3500-4800">3500–4800 字（加厚群像）</option>
              </select>
            </div>

            <div className="flex flex-col justify-center gap-2 pt-1 text-xs text-slate-700">
              <label className="inline-flex cursor-pointer items-center gap-2">
                <input
                  type="checkbox"
                  disabled={isPipelineRunning}
                  checked={config.enableCardSelfReview}
                  onChange={(e) =>
                    setConfig((prev) => ({
                      ...prev,
                      enableCardSelfReview: e.target.checked,
                    }))
                  }
                  className="h-4 w-4 rounded border-slate-300 text-[#1E40AF]"
                />
                <span>启用卡面自省五问与单 POV 校验</span>
              </label>
              <label className="inline-flex cursor-pointer items-center gap-2">
                <input
                  type="checkbox"
                  disabled={isPipelineRunning}
                  checked={config.enableRethinkRevise}
                  onChange={(e) =>
                    setConfig((prev) => ({
                      ...prev,
                      enableRethinkRevise: e.target.checked,
                    }))
                  }
                  className="h-4 w-4 rounded border-slate-300 text-[#1E40AF]"
                />
                <span>启用写后反省四问与条件微调</span>
              </label>
              <label className="inline-flex cursor-pointer items-center gap-2">
                <input
                  type="checkbox"
                  disabled={isPipelineRunning}
                  checked={config.autoRetryOnVerifyFail}
                  onChange={(e) =>
                    setConfig((prev) => ({
                      ...prev,
                      autoRetryOnVerifyFail: e.target.checked,
                    }))
                  }
                  className="h-4 w-4 rounded border-slate-300 text-[#1E40AF]"
                />
                <span>机检未过时自动带错返修一次</span>
              </label>
              <label className="inline-flex cursor-pointer items-center gap-2">
                <input
                  type="checkbox"
                  disabled={isPipelineRunning}
                  checked={config.backupBeforeOverwrite}
                  onChange={(e) =>
                    setConfig((prev) => ({
                      ...prev,
                      backupBeforeOverwrite: e.target.checked,
                    }))
                  }
                  className="h-4 w-4 rounded border-slate-300 text-[#1E40AF]"
                />
                <span>覆盖前自动保留 .history 对比快照</span>
              </label>
            </div>
          </div>
        </section>

        <section className="rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
          <h2 className="border-b border-slate-200 pb-3 text-sm font-semibold text-slate-900">
            服务端密钥就绪状态
          </h2>
          <p className="mt-3 text-xs leading-5 text-slate-500">
            密钥统一从 AI Studio 右上角「Settings &gt; Secrets」读取，不保存在仓库或浏览器中。
          </p>
          <dl className="mt-4 divide-y divide-slate-100 text-xs">
            {envStatuses.map((item) => (
              <div
                key={item.name}
                className="flex items-center justify-between gap-2 py-2.5"
              >
                <dt className="font-mono text-slate-700">{item.name}</dt>
                <dd
                  className={
                    item.configured
                      ? 'font-medium text-emerald-700'
                      : 'text-slate-400'
                  }
                >
                  {item.configured ? '已注入' : '未配置'}
                </dd>
              </div>
            ))}
          </dl>
        </section>
      </div>
    </form>
  );
};
