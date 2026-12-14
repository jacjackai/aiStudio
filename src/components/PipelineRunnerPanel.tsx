import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Play,
  PlugZap,
  Square,
} from 'lucide-react';
import type {
  EnvVarKeyStatus,
  PipelineConfigResponse,
  PipelineMode,
  PipelineRunState,
  PipelineRunnerConfig,
  PipelineWorkMode,
} from '../types';
import {
  ALLOWED_API_KEY_ENV_VARS,
  DEFAULT_RUNNER_CONFIG,
  resolveStageProfile,
} from '../lib/pipelineLogic';

interface PipelineRunnerPanelProps {
  onClose: () => void;
  onRunFinished: () => void;
  onOpenSettings: () => void;
}

const RUN_STATUS_LABEL: Record<PipelineRunState['status'], string> = {
  idle: '待命',
  running: '运行中',
  paused: '已暂停（待巡检确认）',
  completed: '已完成',
  failed: '执行中断',
  cancelled: '已手动停止',
};

const CHAPTER_STATUS_STYLE: Record<string, string> = {
  pending: 'text-slate-500',
  running: 'font-medium text-[#1E40AF]',
  done: 'font-medium text-emerald-700',
  paused: 'font-medium text-amber-700',
  failed: 'font-medium text-red-700',
  skipped: 'text-slate-400',
};

const CHAPTER_STATUS_LABEL: Record<string, string> = {
  pending: '等待中',
  running: '执行中',
  done: '已完成',
  paused: '待确认',
  failed: '未通过',
  skipped: '已跳过',
};

export const PipelineRunnerPanel: React.FC<PipelineRunnerPanelProps> = ({
  onClose,
  onRunFinished,
  onOpenSettings,
}) => {
  const [config, setConfig] = useState<PipelineRunnerConfig>(
    DEFAULT_RUNNER_CONFIG,
  );
  const [envStatuses, setEnvStatuses] = useState<EnvVarKeyStatus[]>(() =>
    ALLOWED_API_KEY_ENV_VARS.map((name) => ({ name, configured: false })),
  );
  const [runState, setRunState] = useState<PipelineRunState>({
    runId: null,
    status: 'idle',
    currentChapter: null,
    currentStage: '',
    chapters: [],
  });
  const [loading, setLoading] = useState(true);
  const [busyAction, setBusyAction] = useState<
    'start' | 'cancel' | 'test' | 'switch' | null
  >(null);
  const [notice, setNotice] = useState<{
    kind: 'ok' | 'error';
    text: string;
  } | null>(null);

  const envReadyMap = useMemo(() => {
    const m = new Map<string, boolean>();
    for (const item of envStatuses) {
      m.set(item.name, item.configured);
    }
    return m;
  }, [envStatuses]);

  const arcLlm = useMemo(
    () => resolveStageProfile(config, 'arc'),
    [config],
  );
  const cardLlm = useMemo(
    () => resolveStageProfile(config, 'card'),
    [config],
  );
  const draftLlm = useMemo(
    () => resolveStageProfile(config, 'draft'),
    [config],
  );
  const reviewLedgerLlm = useMemo(
    () => resolveStageProfile(config, 'reviewLedger'),
    [config],
  );

  const missingStageEnv = useMemo(() => {
    for (const prof of [arcLlm, cardLlm, draftLlm, reviewLedgerLlm]) {
      if (!(envReadyMap.get(prof.apiKeyEnvVar) ?? false)) {
        return prof.apiKeyEnvVar;
      }
    }
    return null;
  }, [arcLlm, cardLlm, draftLlm, reviewLedgerLlm, envReadyMap]);
  const allStagesReady = missingStageEnv === null;

  const loadConfigAndStatus = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch('/api/studio/pipeline/config');
      if (!res.ok) throw new Error('加载流水线执行台失败');
      const data = (await res.json()) as PipelineConfigResponse;
      setConfig(data.config);
      if (Array.isArray(data.envStatuses)) {
        setEnvStatuses(data.envStatuses);
      }
      setRunState(data.runState);
    } catch (err) {
      setNotice({
        kind: 'error',
        text: err instanceof Error ? err.message : '无法加载流水线执行台',
      });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadConfigAndStatus();
  }, [loadConfigAndStatus]);

  useEffect(() => {
    if (runState.status !== 'running') return undefined;
    const timer = window.setInterval(async () => {
      try {
        const res = await fetch('/api/studio/pipeline/status');
        if (!res.ok) return;
        const data = (await res.json()) as {
          envStatuses?: EnvVarKeyStatus[];
          runState: PipelineRunState;
        };
        if (Array.isArray(data.envStatuses)) {
          setEnvStatuses(data.envStatuses);
        }
        setRunState(data.runState);
        if (data.runState.status !== 'running') {
          onRunFinished();
        }
      } catch {
        // ignore transient poll hiccup
      }
    }, 1500);
    return () => window.clearInterval(timer);
  }, [runState.status, onRunFinished]);

  const persistSelectionPatch = async (
    patch: Partial<PipelineRunnerConfig>,
    feedbackText?: string,
  ) => {
    setBusyAction('switch');
    setNotice(null);
    try {
      const res = await fetch('/api/studio/pipeline/config', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(patch),
      });
      const data = (await res.json()) as PipelineConfigResponse & {
        ok?: boolean;
        error?: string;
      };
      if (!res.ok || !data.ok) {
        throw new Error(data.error ?? '切换写手模型失败');
      }
      setConfig(data.config);
      if (feedbackText) {
        setNotice({ kind: 'ok', text: feedbackText });
      }
    } catch (err) {
      setNotice({
        kind: 'error',
        text: err instanceof Error ? err.message : '切换写手模型失败',
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleTestWriter = async () => {
    setBusyAction('test');
    setNotice(null);
    try {
      const res = await fetch('/api/studio/pipeline/test-connection', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ profileId: draftLlm.id }),
      });
      const data = (await res.json()) as {
        ok?: boolean;
        modelLabel?: string;
        latencyMs?: number;
        replyPreview?: string;
        error?: string;
      };
      if (!res.ok || !data.ok) {
        throw new Error(data.error ?? '写手模型连通性测试失败');
      }
      setNotice({
        kind: 'ok',
        text: `正文写手「${draftLlm.name}」连通性正常（${data.latencyMs}ms · 返回「${data.replyPreview}」）。`,
      });
    } catch (err) {
      setNotice({
        kind: 'error',
        text: err instanceof Error ? err.message : '写手模型连通性测试失败',
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleStartRun = async () => {
    setBusyAction('start');
    setNotice(null);
    try {
      const cardExplicitId = config.stageModels?.card ?? config.plannerProfileId ?? '';
      const res = await fetch('/api/studio/pipeline/start', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          startChapter: config.startChapter,
          endChapter: config.endChapter,
          mode: config.mode,
          workMode: config.workMode,
          activeProfileId: config.activeProfileId,
          plannerProfileId: cardExplicitId,
          stageModels: config.stageModels,
        }),
      });
      const data = (await res.json()) as {
        ok?: boolean;
        error?: string;
        runState?: PipelineRunState;
      };
      if (data.runState) setRunState(data.runState);
      if (!res.ok || !data.ok) {
        throw new Error(data.error ?? '启动自动连写失败');
      }
      setNotice({
        kind: 'ok',
        text: `已按「${config.workMode === 'standalone' ? '独立模式' : '协同模式'}」指派「${draftLlm.name}」启动第 ${String(config.startChapter).padStart(2, '0')}–${String(config.endChapter).padStart(2, '0')} 章单章隔离连写。`,
      });
    } catch (err) {
      setNotice({
        kind: 'error',
        text: err instanceof Error ? err.message : '启动失败',
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleCancelRun = async () => {
    setBusyAction('cancel');
    try {
      const res = await fetch('/api/studio/pipeline/cancel', { method: 'POST' });
      const data = (await res.json()) as { runState?: PipelineRunState };
      if (data.runState) setRunState(data.runState);
    } finally {
      setBusyAction(null);
    }
  };

  const isRunning = runState.status === 'running';

  return (
    <section
      aria-label="批量自动连写执行台"
      className="rounded-xl border border-slate-200 bg-white p-5 sm:p-6"
    >
      <div className="flex flex-col justify-between gap-3 border-b border-slate-200 pb-4 sm:flex-row sm:items-center">
        <div>
          <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
            <span>批量自动连写</span>
            <span aria-hidden="true">·</span>
            <span className="font-medium text-[#1E40AF]">
              {config.workMode === 'standalone' ? '独立模式（全自主四阶段）' : '协同模式'}
            </span>
            <span aria-hidden="true">·</span>
            <span className="font-medium text-slate-700">
              正文写手：{draftLlm.name}
            </span>
            <span aria-hidden="true">·</span>
            <span className={allStagesReady ? 'text-emerald-700' : 'text-amber-700'}>
              {allStagesReady ? '密钥已就绪' : `待配置 ${missingStageEnv}`}
            </span>
          </div>
          <h2 className="mt-1 text-base font-semibold text-slate-900">
            指派四阶段模型与工作模式并启动单章隔离连写
          </h2>
        </div>
        <div className="flex flex-wrap items-center gap-3 self-start sm:self-auto">
          <button
            type="button"
            onClick={onOpenSettings}
            className="inline-flex cursor-pointer items-center gap-1 whitespace-nowrap text-xs font-medium text-[#1E40AF] hover:underline"
          >
            <span>去系统配置调整四阶段</span>
            <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
          <button
            type="button"
            onClick={onClose}
            className="cursor-pointer whitespace-nowrap text-xs text-slate-500 hover:text-slate-800"
          >
            收起执行台
          </button>
        </div>
      </div>

      {!allStagesReady && (
        <div
          role="status"
          className="mt-4 flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs leading-5 text-amber-900"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" aria-hidden="true" />
          <span>
            当前阶段分工所需的服务端环境变量{' '}
            <code className="rounded bg-amber-100/80 px-1 py-0.5 font-mono text-[11px]">
              {missingStageEnv}
            </code>{' '}
            尚未注入。请在右上角「Settings &gt; Secrets」补充，或去系统配置调整对应阶段模型。
          </span>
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

      {loading ? (
        <div className="mt-5 h-32 animate-pulse rounded-lg bg-slate-50" />
      ) : (
        <div className="mt-5 space-y-5">
          <div className="flex flex-col justify-between gap-3 rounded-lg border border-slate-200 bg-slate-50/60 px-3.5 py-2.5 sm:flex-row sm:items-center">
            <div className="text-xs leading-5 text-slate-600">
              <span className="font-medium text-slate-900">运行模式：</span>
              {config.workMode === 'standalone'
                ? '独立模式（四阶段全自主：自动幕间校准 · 独立读者三问盲审）'
                : '协同模式（外围 AI/人工分担统筹巡检与终审，模型聚焦单章产出）'}
            </div>
            <div
              role="radiogroup"
              aria-label="运行模式切换"
              className="inline-flex shrink-0 rounded-lg border border-slate-200 bg-white p-0.5 text-xs"
            >
              {(
                [
                  { id: 'collaborative', label: '协同模式' },
                  { id: 'standalone', label: '独立模式' },
                ] as Array<{ id: PipelineWorkMode; label: string }>
              ).map((item) => {
                const active = config.workMode === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    role="radio"
                    aria-checked={active}
                    disabled={isRunning || busyAction === 'switch'}
                    onClick={() => {
                      if (active) return;
                      const nextPolicy =
                        item.id === 'standalone' && config.arcCheckpointPolicy === 'pause'
                          ? 'auto-calibrate'
                          : config.arcCheckpointPolicy;
                      setConfig((prev) => ({
                        ...prev,
                        workMode: item.id,
                        arcCheckpointPolicy: nextPolicy,
                      }));
                      void persistSelectionPatch(
                        { workMode: item.id, arcCheckpointPolicy: nextPolicy },
                        `已切换为「${item.label}」。`,
                      );
                    }}
                    className={`cursor-pointer whitespace-nowrap rounded-md px-3 py-1 font-medium transition-colors disabled:opacity-50 ${
                      active
                        ? 'bg-[#1E40AF] text-white'
                        : 'text-slate-600 hover:text-slate-900'
                    }`}
                  >
                    {item.label}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
            <div className="lg:col-span-2">
              <label
                htmlFor="studio-writer-select"
                className="block text-xs font-medium text-slate-700"
              >
                正文写手模型（阶段三执笔与微调）
              </label>
              <select
                id="studio-writer-select"
                disabled={isRunning || busyAction === 'switch'}
                value={draftLlm.id}
                onChange={(e) => {
                  const nextId = e.target.value;
                  const picked = config.llmProfiles.find((p) => p.id === nextId);
                  setConfig((prev) => {
                    const nextStages = { ...(prev.stageModels ?? {}) };
                    delete nextStages.draft;
                    return {
                      ...prev,
                      activeProfileId: nextId,
                      stageModels: nextStages,
                    };
                  });
                  if (picked) {
                    void persistSelectionPatch(
                      {
                        activeProfileId: nextId,
                        stageModels: { ...config.stageModels, draft: '' },
                      },
                      `已切换默认及正文写手为「${picked.name}」。`,
                    );
                  }
                }}
                className="mt-1.5 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-[#1E40AF] focus:outline-none disabled:bg-slate-50"
              >
                {config.llmProfiles.map((profile) => {
                  const ready = envReadyMap.get(profile.apiKeyEnvVar);
                  const modelPart =
                    profile.modelId && !profile.name.includes(profile.modelId)
                      ? ` · ${profile.modelId}`
                      : '';
                  return (
                    <option key={profile.id} value={profile.id}>
                      {profile.name}
                      {modelPart}（{ready ? '密钥就绪' : '待配密钥'}）
                    </option>
                  );
                })}
              </select>
            </div>

            <div>
              <label
                htmlFor="studio-planner-select"
                className="block text-xs font-medium text-slate-700"
              >
                出卡规划模型（阶段二）
              </label>
              <select
                id="studio-planner-select"
                disabled={isRunning || busyAction === 'switch'}
                value={config.stageModels?.card ?? config.plannerProfileId ?? ''}
                onChange={(e) => {
                  const nextId = e.target.value;
                  setConfig((prev) => {
                    const nextStages = { ...(prev.stageModels ?? {}) };
                    if (nextId) {
                      nextStages.card = nextId;
                    } else {
                      delete nextStages.card;
                    }
                    return {
                      ...prev,
                      plannerProfileId: nextId,
                      stageModels: nextStages,
                    };
                  });
                  void persistSelectionPatch({
                    plannerProfileId: nextId,
                    stageModels: { ...config.stageModels, card: nextId },
                  });
                }}
                className="mt-1.5 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-[#1E40AF] focus:outline-none disabled:bg-slate-50"
              >
                <option value="">跟随默认主模型</option>
                {config.llmProfiles.map((profile) => (
                  <option key={profile.id} value={profile.id}>
                    {profile.name}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label
                htmlFor="pipeline-mode"
                className="block text-xs font-medium text-slate-700"
              >
                执行模式
              </label>
              <select
                id="pipeline-mode"
                disabled={isRunning}
                value={config.mode}
                onChange={(e) =>
                  setConfig((prev) => ({
                    ...prev,
                    mode: e.target.value as PipelineMode,
                  }))
                }
                className="mt-1.5 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-[#1E40AF] focus:outline-none disabled:bg-slate-50"
              >
                <option value="full">全闭环（出卡 → 正文 → 反省 → 机检）</option>
                <option value="card-only">仅批量出卡</option>
                <option value="draft-only">按卡写正文</option>
              </select>
            </div>

            <div className="grid grid-cols-2 gap-2">
              <div>
                <label
                  htmlFor="pipeline-start-ch"
                  className="block text-xs font-medium text-slate-700"
                >
                  起始章
                </label>
                <input
                  id="pipeline-start-ch"
                  type="number"
                  min={1}
                  max={99}
                  disabled={isRunning}
                  value={config.startChapter}
                  onChange={(e) => {
                    const val = Math.max(1, Math.min(99, Number(e.target.value) || 1));
                    setConfig((prev) => ({
                      ...prev,
                      startChapter: val,
                      endChapter: Math.max(val, prev.endChapter),
                    }));
                  }}
                  className="mt-1.5 w-full rounded-lg border border-slate-200 px-2.5 py-2 font-mono text-sm tabular-nums text-slate-900 focus:border-[#1E40AF] focus:outline-none disabled:bg-slate-50"
                />
              </div>
              <div>
                <label
                  htmlFor="pipeline-end-ch"
                  className="block text-xs font-medium text-slate-700"
                >
                  结束章
                </label>
                <input
                  id="pipeline-end-ch"
                  type="number"
                  min={config.startChapter}
                  max={Math.min(99, config.startChapter + 9)}
                  disabled={isRunning}
                  value={config.endChapter}
                  onChange={(e) => {
                    const raw = Number(e.target.value) || config.startChapter;
                    const val = Math.max(
                      config.startChapter,
                      Math.min(99, Math.min(config.startChapter + 9, raw)),
                    );
                    setConfig((prev) => ({ ...prev, endChapter: val }));
                  }}
                  className="mt-1.5 w-full rounded-lg border border-slate-200 px-2.5 py-2 font-mono text-sm tabular-nums text-slate-900 focus:border-[#1E40AF] focus:outline-none disabled:bg-slate-50"
                />
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 pt-4">
            <div className="space-y-1 text-xs text-slate-500">
              <div className="font-mono text-[11px] text-slate-600">
                四阶段分工：统筹 {arcLlm.modelId}
                {!config.stageModels?.arc ? '(跟主)' : ''} · 出卡 {cardLlm.modelId}
                {!(config.stageModels?.card || config.plannerProfileId) ? '(跟主)' : ''} · 正文{' '}
                {draftLlm.modelId}
                {!config.stageModels?.draft ? '(跟主)' : ''} · 审校台账 {reviewLedgerLlm.modelId}
                {!config.stageModels?.reviewLedger ? '(跟主)' : ''}
              </div>
              <div>
                当前质检策略：字数 {config.targetWordRange} ·{' '}
                {config.enableCardSelfReview ? '卡面自省开启' : '跳过卡面自省'} ·{' '}
                {config.enableRethinkRevise ? '写后微调开启' : '跳过写后微调'}
                {config.workMode === 'standalone' && config.enableStandaloneReaderReview
                  ? ' · 独立读者盲审开启'
                  : ''}
                {draftLlm.roleNote ? ` · ${draftLlm.roleNote}` : ''}
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              <button
                type="button"
                onClick={() => void handleTestWriter()}
                disabled={isRunning || busyAction !== null}
                className="inline-flex cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border border-slate-200 bg-white px-3.5 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
              >
                <PlugZap className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{busyAction === 'test' ? '测试中…' : '测试所选写手'}</span>
              </button>

              {isRunning ? (
                <button
                  type="button"
                  onClick={() => void handleCancelRun()}
                  disabled={busyAction === 'cancel'}
                  className="inline-flex cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg bg-red-700 px-4 py-2 text-xs font-medium text-white hover:bg-red-800 disabled:opacity-50"
                >
                  <Square className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{busyAction === 'cancel' ? '停止中…' : '停止后续章节'}</span>
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => void handleStartRun()}
                  disabled={busyAction !== null}
                  className="inline-flex cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg bg-[#1E40AF] px-4 py-2 text-xs font-medium text-white hover:bg-[#1E3A8A] disabled:opacity-50"
                >
                  <Play className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>
                    {busyAction === 'start'
                      ? '启动中…'
                      : `启动连写（第 ${String(config.startChapter).padStart(2, '0')}–${String(config.endChapter).padStart(2, '0')} 章）`}
                  </span>
                </button>
              )}
            </div>
          </div>
        </div>
      )}

      <div className="mt-5 border-t border-slate-200 pt-4">
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="font-medium text-slate-800">
            队列状态：{RUN_STATUS_LABEL[runState.status]}
            {runState.currentStage ? ` · ${runState.currentStage}` : ''}
          </div>
          {runState.pauseReason && (
            <span className="text-amber-700">{runState.pauseReason}</span>
          )}
          {runState.error && <span className="text-red-700">{runState.error}</span>}
        </div>

        {runState.chapters.length === 0 ? (
          <p className="mt-2 text-xs text-slate-500">
            尚未启动批量连写任务；上方选好写手模型与起止章号并点击启动后，此处将实时追踪各章推进与机检结果。
          </p>
        ) : (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-slate-500">
                  <th className="py-2 pr-3 font-medium">章号</th>
                  <th className="py-2 pr-3 font-medium">状态</th>
                  <th className="py-2 pr-3 font-medium">当前工序</th>
                  <th className="py-2 pr-3 text-right font-medium">字数</th>
                  <th className="py-2 pr-3 font-medium">巡检 / 自省 / 微调</th>
                  <th className="py-2 font-medium">机检</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {runState.chapters.map((ch) => (
                  <React.Fragment key={ch.chapterNum}>
                    <tr>
                      <td className="py-2 pr-3 font-mono tabular-nums text-slate-900">
                        第 {ch.chapterNum} 章
                      </td>
                      <td className={`py-2 pr-3 whitespace-nowrap ${CHAPTER_STATUS_STYLE[ch.status] ?? ''}`}>
                        {CHAPTER_STATUS_LABEL[ch.status] ?? ch.status}
                      </td>
                      <td className="py-2 pr-3 text-slate-700">{ch.stage}</td>
                      <td className="py-2 pr-3 text-right font-mono tabular-nums text-slate-700">
                        {typeof ch.draftChars === 'number' ? ch.draftChars : '—'}
                      </td>
                      <td className="py-2 pr-3 text-slate-600">
                        {[
                          ch.arcCalibrated ? '已自动巡检' : '',
                          ch.cardSelfReviewed
                            ? ch.cardRevised
                              ? '卡自省修补'
                              : '卡自省通过'
                            : '',
                          ch.revised ? '正文已微调' : '',
                        ]
                          .filter(Boolean)
                          .join(' · ') || '—'}
                      </td>
                      <td className="py-2 font-mono tabular-nums text-slate-700">
                        {typeof ch.draftCheckRc === 'number'
                          ? ch.draftCheckRc === 0
                            ? 'PASS'
                            : `rc=${ch.draftCheckRc}`
                          : typeof ch.cardCheckRc === 'number'
                            ? ch.cardCheckRc === 0
                              ? '卡PASS'
                              : `卡rc=${ch.cardCheckRc}`
                            : '—'}
                      </td>
                    </tr>
                    {ch.diagnosticNotes && ch.diagnosticNotes.length > 0 && (
                      <tr className="bg-slate-50/70">
                        <td colSpan={6} className="px-2 py-1.5 text-[11px] leading-5 text-slate-600">
                          {ch.diagnosticNotes.join(' ｜ ')}
                        </td>
                      </tr>
                    )}
                  </React.Fragment>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  );
};
