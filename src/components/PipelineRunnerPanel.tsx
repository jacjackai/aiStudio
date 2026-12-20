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
  ChapterRunRecord,
  EnvVarKeyStatus,
  PipelineConfig,
  PipelineConfigResponse,
  PipelineMode,
  PipelineProgress,
  PipelineRunState,
  PipelineRunnerConfig,
  TargetWordRange,
} from '../types';
import {
  ALLOWED_API_KEY_ENV_VARS,
  DEFAULT_RUNNER_CONFIG,
  legacyFieldsFromProfile,
  MODEL_STEP_CATALOG,
  PIPELINE_STAGE_NAMES,
  PIPELINE_STAGE_ORDER,
  resolveProjectWordRange,
  resolveStepLlm,
  stageModelSummaries,
} from '../lib/pipelineLogic';
import { isWebWriterProfile } from '../lib/webWriter';
import { CellSelect } from './CellSelect';

interface PipelineRunnerPanelProps {
  pipelineConfig?: PipelineConfig;
  onWorkspaceRefresh?: () => void;
  onClose: () => void;
  onRunFinished: () => void;
  onOpenSettings: () => void;
}

const RUN_STATUS_LABEL: Record<PipelineRunState['status'], string> = {
  idle: '待命',
  running: '运行中',
  paused: '已暂停',
  completed: '已完成',
  failed: '执行中断',
  cancelled: '已手动停止',
};

const CHAPTER_STATUS_STYLE: Record<string, string> = {
  pending: 'text-slate-500',
  running: 'font-medium text-[#1E40AF]',
  done: 'font-medium text-emerald-700',
  paused: 'font-medium text-amber-700',
  needs_review: 'font-medium text-amber-700',
  failed: 'font-medium text-red-700',
  skipped: 'text-slate-400',
};

const CHAPTER_STATUS_LABEL: Record<string, string> = {
  pending: '等待中',
  running: '执行中',
  done: '已写完',
  paused: '已暂停',
  needs_review: '待复核',
  failed: '未通过',
  skipped: '已跳过',
};

// 每章的里程碑清单：完成划掉、进行中高亮、被闸门拦下标红。
// 状态判定＝完成标记优先，工序名匹配兜底（推进推断：走到后面一步，前面的视为已完成）。
type ChapterStepState = 'done' | 'active' | 'pending' | 'blocked';

interface ChapterStepItem {
  key: string;
  label: string;
  state: ChapterStepState;
  detail?: string;
}

function buildChapterSteps(ch: ChapterRunRecord): ChapterStepItem[] {
  const stage = ch.stage ?? '';
  const notes = ch.diagnosticNotes ?? [];
  const blindDone = notes.some((n) => n.startsWith('独立读者盲审'));
  const cardChecked = typeof ch.cardCheckRc === 'number';
  const cardOk = ch.cardCheckRc === 0;
  const draftChecked = typeof ch.draftCheckRc === 'number';
  const draftOk = ch.draftCheckRc === 0;

  const defs: Array<{
    key: string;
    label: string;
    matched: boolean;
    ok: boolean;
    hasResult?: boolean;
    detail?: string;
  }> = [
    {
      key: 'arc',
      label: '幕间五问巡检',
      matched: stage.includes('巡检'),
      ok: ch.arcCalibrated === true,
    },
    {
      key: 'card',
      label: '出卡（或验已有卡）',
      matched: stage.includes('生成章节卡'),
      ok: ch.cardSelfReviewed === true || draftCharsDone(ch),
    },
    {
      key: 'card-self',
      label: '卡面自省与修补',
      matched: stage.includes('卡面自省') || stage.includes('修补章节卡'),
      ok: ch.cardSelfReviewed === true,
      detail: ch.cardRevised ? '已修补' : undefined,
    },
    {
      key: 'gate',
      label: '卡检闸门（常量预填＋四道）',
      matched: stage.includes('卡检') || stage.includes('复核'),
      ok: cardChecked && cardOk,
      hasResult: cardChecked,
      detail: cardChecked ? (cardOk ? 'rc=0' : `rc=${ch.cardCheckRc}`) : undefined,
    },
    {
      key: 'draft',
      label: '正文执笔',
      // 执笔步选了网页写手时工序文案是「等待网页交稿：第 N 章 · 正文执笔」——同样算进行到这一步
      matched:
        stage.includes('独立热写正文') ||
        (stage.includes('等待网页交稿') && stage.includes('正文执笔')),
      ok: typeof ch.draftChars === 'number',
      hasResult: typeof ch.draftChars === 'number',
      detail: typeof ch.draftChars === 'number' ? `${ch.draftChars} 字` : undefined,
    },
    {
      key: 'dialogue',
      label: '对话审查',
      matched: stage.includes('对话审查'),
      ok: typeof ch.dialogueReviewNote === 'string' && ch.dialogueReviewNote.length > 0,
    },
    {
      key: 'rethink',
      label: '写后反省六问',
      matched: stage.includes('写后反省'),
      ok: typeof ch.rethinkNote === 'string' && ch.rethinkNote.length > 0,
    },
    {
      key: 'revise',
      label: '条件微调',
      matched: stage.includes('按反省定点微调'),
      ok: ch.revised === true,
      detail: ch.revised ? '已微调' : undefined,
    },
    {
      key: 'check',
      label: '全套正文机检',
      matched: stage.includes('正文机检') || stage.includes('机检未过'),
      ok: draftChecked && draftOk,
      hasResult: draftChecked,
      detail: draftChecked ? (draftOk ? 'rc=0' : `rc=${ch.draftCheckRc}`) : undefined,
    },
    {
      key: 'blind',
      label: '读者盲审与涌现识别',
      matched: stage.includes('盲审'),
      ok: blindDone,
    },
    {
      key: 'ledger',
      label: '状态变化与台账归档',
      matched:
        stage.includes('事实摘要') ||
        stage.includes('物件台账') ||
        stage.includes('状态变化') ||
        stage.includes('快照') ||
        stage.includes('台账') ||
        stage.includes('终验') ||
        stage.includes('审稿记录'),
      ok: ch.status === 'done',
    },
  ];

  const reachedIdx = defs.reduce(
    (acc, d, i) => (d.ok || d.matched || (d.hasResult ?? false) ? Math.max(acc, i) : acc),
    -1,
  );

  return defs.map((d, i) => {
    let state: ChapterStepState;
    if (ch.status === 'done') state = 'done';
    else if (ch.status === 'pending') state = 'pending';
    else if (i < reachedIdx) state = 'done';
    else if (i === reachedIdx) {
      if (d.ok) state = 'done';
      else if (d.hasResult && !d.ok) state = 'blocked';
      else state = ch.status === 'running' ? 'active' : 'blocked';
    } else state = 'pending';
    return { key: d.key, label: d.label, state, detail: d.detail };
  });
}

function draftCharsDone(ch: ChapterRunRecord): boolean {
  return typeof ch.draftChars === 'number';
}

const CHAPTER_STEP_STYLE: Record<ChapterStepState, { icon: string; cls: string }> = {
  done: { icon: '✓', cls: 'text-slate-400' },
  active: { icon: '▶', cls: 'text-[#1E40AF] font-medium' },
  pending: { icon: '○', cls: 'text-slate-300' },
  blocked: { icon: '⚠', cls: 'text-red-600 font-medium' },
};

// 「等待网页交稿」已等多久（随 1.5 秒轮询刷新）
const formatWaited = (since: string): string => {
  const ms = Date.now() - Date.parse(since);
  if (!Number.isFinite(ms) || ms < 0) return '—';
  const total = Math.floor(ms / 1000);
  return `${Math.floor(total / 60)} 分 ${total % 60} 秒`;
};


export const PipelineRunnerPanel: React.FC<PipelineRunnerPanelProps> = ({
  pipelineConfig,
  onWorkspaceRefresh,
  onClose,
  onRunFinished,
  onOpenSettings,
}) => {
  const [config, setConfig] = useState<PipelineRunnerConfig>(
    DEFAULT_RUNNER_CONFIG,
  );
  const [savingWordRange, setSavingWordRange] = useState(false);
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
  // 项目进度（服务器按已有正文推断）与「起始章被自动调整」标记
  const [progress, setProgress] = useState<PipelineProgress | null>(null);
  const [startAdjusted, setStartAdjusted] = useState(false);
  // 连写期间对 /status 的连续轮询失败计数：≥3 判定服务失联（进程停了页面不能装作还在跑）
  const [pollFailures, setPollFailures] = useState(0);
  // 「等待网页交稿」卡：复制料包 / 手工贴入稿件
  const [webBusy, setWebBusy] = useState<'copy' | 'deliver' | null>(null);
  const [webPasteOpen, setWebPasteOpen] = useState(false);
  const [webPasteText, setWebPasteText] = useState('');
  const [webCopyNotice, setWebCopyNotice] = useState<{
    kind: 'ok' | 'error';
    text: string;
  } | null>(null);
  const [webDeliverError, setWebDeliverError] = useState<string | null>(null);

  const envReadyMap = useMemo(() => {
    const m = new Map<string, boolean>();
    for (const item of envStatuses) {
      m.set(item.name, item.configured);
    }
    return m;
  }, [envStatuses]);

  // 执笔模型：连通性测试与「正文写手」展示都取执笔步骤的指派——与 runner 实际发出的值同源
  const draftLlm = useMemo(
    () => resolveStepLlm(config, 'draft-write')?.llm ?? config.llmProfiles[0],
    [config],
  );
  // 执笔步选了网页写手：没有接口可测，连通性测试按钮不出现
  const draftIsWeb = isWebWriterProfile(draftLlm);
  const activeProfile = useMemo(
    () =>
      config.writingProfiles?.find(
        (p) => p.id === config.activeWritingProfileId,
      ),
    [config],
  );
  // 底部「四阶段分工」与密钥就绪检查都按方案里全部模型步骤算（与启动时服务端预检同口径）
  const stageSummary = useMemo(() => stageModelSummaries(config), [config]);
  const stageSummaryText = useMemo(
    () =>
      PIPELINE_STAGE_ORDER.map(
        (stage) =>
          `${PIPELINE_STAGE_NAMES[stage]} ${stageSummary[stage].join('+') || '—'}`,
      ).join(' · '),
    [stageSummary],
  );

  const missingStageEnv = useMemo(() => {
    for (const step of MODEL_STEP_CATALOG) {
      const prof = resolveStepLlm(config, step.id)?.llm;
      // 网页写手步骤不经 API，不查密钥（与启动预检同口径）
      if (
        prof &&
        !isWebWriterProfile(prof) &&
        !(envReadyMap.get(prof.apiKeyEnvVar) ?? false)
      ) {
        return prof.apiKeyEnvVar;
      }
    }
    return null;
  }, [config, envReadyMap]);
  const allStagesReady = missingStageEnv === null;

  const loadConfigAndStatus = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch('/api/studio/pipeline/config');
      if (!res.ok) throw new Error('加载流水线执行台失败');
      const data = (await res.json()) as PipelineConfigResponse;
      setConfig(data.config);
      // 起始章过时（≤已完成章）时按项目进度自动改到该写的章，并明说改了什么；
      // 真想返工已完成的章，自己改回数字即可，系统不拦。
      setProgress(data.progress ?? null);
      if (data.progress && data.config.startChapter <= data.progress.lastDoneChapter) {
        const start = Math.min(99, data.progress.suggestedStartChapter);
        setConfig((prev) => ({
          ...prev,
          startChapter: start,
          endChapter: Math.max(prev.endChapter, start),
        }));
        setStartAdjusted(true);
      } else {
        setStartAdjusted(false);
      }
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
        if (!res.ok) {
          setPollFailures((f) => f + 1);
          return;
        }
        setPollFailures(0);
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
        // 网络异常也计数：连续失败即判定服务失联（横幅提示，见下）
        setPollFailures((f) => f + 1);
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
    if (draftIsWeb) return;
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
      const res = await fetch('/api/studio/pipeline/start', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          startChapter: config.startChapter,
          endChapter: config.endChapter,
          mode: config.mode,
          workMode: config.workMode,
          activeProfileId: config.activeProfileId,
          recardChapter: config.recardChapter,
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
      // 「重出卡章号」是一次性指令：服务端启动即消费并清掉存量，界面同步清空
      setConfig((prev) => (prev.recardChapter ? { ...prev, recardChapter: 0 } : prev));
      setNotice({
        kind: 'ok',
        text: `已按写作方案「${activeProfile?.name ?? '默认方案'}」（${
          config.workMode === 'standalone' ? '独立模式' : '协同模式'
        }）启动第 ${String(config.startChapter).padStart(2, '0')}–${String(
          config.endChapter,
        ).padStart(2, '0')} 章单章隔离连写${
          config.recardChapter
            ? `，第 ${String(config.recardChapter).padStart(2, '0')} 章无视已有卡强制重出`
            : ''
        }。`,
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

  // 换到另一个等待中的步骤（或等稿结束）时清掉上一稿的输入与提示
  const webWaitKey = runState.webWait?.requestPath ?? null;
  useEffect(() => {
    setWebPasteOpen(false);
    setWebPasteText('');
    setWebCopyNotice(null);
    setWebDeliverError(null);
  }, [webWaitKey]);

  const handleCopyWebRequest = async () => {
    const wait = runState.webWait;
    if (!wait || !runState.runId) return;
    setWebBusy('copy');
    setWebCopyNotice(null);
    try {
      const query = new URLSearchParams({
        runId: runState.runId,
        chapter: wait.chapter,
        stepId: wait.stepId,
      });
      const res = await fetch(`/api/studio/pipeline/web/request?${query.toString()}`);
      const data = (await res.json()) as { ok?: boolean; error?: string; text?: string };
      if (!res.ok || !data.ok || typeof data.text !== 'string') {
        throw new Error(data.error || '读取料包失败');
      }
      try {
        await navigator.clipboard.writeText(data.text);
        setWebCopyNotice({
          kind: 'ok',
          text: `料包已复制（${data.text.length} 字），贴进网页写手的对话框即可`,
        });
      } catch {
        // 剪贴板接口不可用（非安全上下文／权限被拒）：把料包放进下方文本框，全选复制即可
        setWebPasteText(data.text);
        setWebPasteOpen(true);
        setWebCopyNotice({
          kind: 'error',
          text: '自动复制没成功——料包已放进下方文本框，请在框内全选复制',
        });
      }
    } catch (err) {
      setWebCopyNotice({ kind: 'error', text: err instanceof Error ? err.message : '读取料包失败' });
    } finally {
      setWebBusy(null);
    }
  };

  const handleDeliverWebResponse = async () => {
    const wait = runState.webWait;
    if (!wait || !runState.runId) return;
    setWebBusy('deliver');
    setWebDeliverError(null);
    try {
      const res = await fetch('/api/studio/pipeline/web/deliver', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          runId: runState.runId,
          chapter: wait.chapter,
          stepId: wait.stepId,
          text: webPasteText,
          via: 'manual',
        }),
      });
      const data = (await res.json()) as { ok?: boolean; error?: string };
      if (!res.ok || !data.ok) throw new Error(data.error || '交稿失败');
      setWebPasteText('');
      setWebPasteOpen(false);
    } catch (err) {
      setWebDeliverError(err instanceof Error ? err.message : '交稿失败');
    } finally {
      setWebBusy(null);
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
            选好写作方案与执行模式并启动单章隔离连写
          </h2>
        </div>
        <div className="flex flex-wrap items-center gap-3 self-start sm:self-auto">
          <button
            type="button"
            onClick={onOpenSettings}
            className="inline-flex cursor-pointer items-center gap-1 whitespace-nowrap text-xs font-medium text-[#1E40AF] hover:underline"
          >
            <span>去系统配置调整步骤指派</span>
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
            尚未注入。去「系统配置」页给对应供应商填密钥并保存；或在方案表里把相关步骤换到已配好密钥的档案。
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
              <span className="font-medium text-slate-900">写作方案：</span>
              {activeProfile
                ? `${activeProfile.name} · ${activeProfile.workMode === 'standalone' ? '独立模式（自动幕间校准）' : '协同模式'}`
                : '默认方案'}
            </div>
            <CellSelect
              ariaLabel="写作方案"
              disabled={isRunning || busyAction === 'switch'}
              value={config.activeWritingProfileId ?? ''}
              onChange={(nextId) => {
                const nextProfile = config.writingProfiles?.find(
                  (p) => p.id === nextId,
                );
                const legacy = legacyFieldsFromProfile(nextProfile, config);
                setConfig((prev) => ({
                  ...prev,
                  activeWritingProfileId: nextId,
                  ...legacy,
                }));
                void persistSelectionPatch(
                  { activeWritingProfileId: nextId, ...legacy },
                  `已切换写作方案「${nextProfile?.name ?? nextId}」。`,
                );
              }}
              options={(config.writingProfiles ?? []).map((profile) => ({
                value: profile.id,
                label: profile.name,
              }))}
              className="w-full shrink-0 sm:w-72"
              triggerClassName="flex w-full cursor-pointer items-center justify-between gap-1 rounded-lg border border-slate-200 bg-white px-3 py-2 text-left text-sm text-slate-900 hover:bg-slate-50 focus:border-[#1E40AF] focus:outline-none disabled:bg-slate-50 disabled:text-slate-400"
            />
          </div>

          <div className="flex flex-col justify-between gap-3 rounded-lg border border-slate-200 bg-white px-3.5 py-2.5 sm:flex-row sm:items-center">
            <div className="text-xs leading-5 text-slate-600">
              <span className="font-medium text-slate-900">项目字数软目标：</span>
              硬区间 {pipelineConfig?.char_min ?? 2000}–{pipelineConfig?.char_max ?? 5200} 字（存放在当前小说项目配置中）
            </div>
            <CellSelect
              ariaLabel="项目字数软目标"
              disabled={isRunning || savingWordRange}
              value={resolveProjectWordRange(
                pipelineConfig?.target_word_range,
                config.targetWordRange,
              )}
              onChange={(nextRange) => {
                void (async () => {
                  setSavingWordRange(true);
                  setNotice(null);
                  try {
                    const res = await fetch('/api/workspace/pipeline-config', {
                      method: 'PUT',
                      headers: { 'Content-Type': 'application/json' },
                      body: JSON.stringify({
                        target_word_range: nextRange as TargetWordRange,
                      }),
                    });
                    const data = (await res.json()) as { ok?: boolean; error?: string };
                    if (!res.ok || !data.ok) {
                      throw new Error(data.error ?? '保存项目字数目标失败');
                    }
                    setNotice({
                      kind: 'ok',
                      text: `已将当前项目字数软目标更新为 ${nextRange} 字。`,
                    });
                    onWorkspaceRefresh?.();
                  } catch (err) {
                    setNotice({
                      kind: 'error',
                      text:
                        err instanceof Error
                          ? err.message
                          : '保存项目字数目标失败',
                    });
                  } finally {
                    setSavingWordRange(false);
                  }
                })();
              }}
              options={[
                { value: '2400-3600', label: '2400–3600 字' },
                { value: '2800-3800', label: '2800–3800 字' },
                { value: '3500-4800', label: '3500–4800 字' },
              ]}
              className="w-full shrink-0 sm:w-44"
              triggerClassName="flex w-full cursor-pointer items-center justify-between gap-1 rounded-lg border border-slate-200 bg-white px-3 py-2 text-left text-sm text-slate-900 hover:bg-slate-50 focus:border-[#1E40AF] focus:outline-none disabled:bg-slate-50 disabled:text-slate-400"
            />
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-medium text-slate-700">
                执行模式
              </label>
              <CellSelect
                ariaLabel="执行模式"
                className="mt-1.5 w-full"
                disabled={isRunning}
                value={config.mode}
                onChange={(v) =>
                  setConfig((prev) => ({
                    ...prev,
                    mode: v as PipelineMode,
                  }))
                }
                options={[
                  { value: 'full', label: '全闭环（出卡 → 正文 → 反省 → 机检）' },
                  { value: 'card-only', label: '仅批量出卡' },
                  { value: 'draft-only', label: '按卡写正文' },
                ]}
                triggerClassName="flex w-full cursor-pointer items-center justify-between gap-1 rounded-lg border border-slate-200 bg-white px-3 py-2 text-left text-sm text-slate-900 hover:bg-slate-50 focus:border-[#1E40AF] focus:outline-none disabled:bg-slate-50 disabled:text-slate-400"
              />
              {config.mode === 'draft-only' && (
                <div className="mt-1.5 flex flex-wrap items-center gap-2">
                  <label
                    htmlFor="recard-ch"
                    className="whitespace-nowrap text-xs font-medium text-slate-700"
                  >
                    重出卡章号
                  </label>
                  <input
                    id="recard-ch"
                    type="number"
                    min={0}
                    max={99}
                    disabled={isRunning}
                    value={config.recardChapter || ''}
                    placeholder="不填"
                    onChange={(e) => {
                      const num = Number(e.target.value);
                      const val =
                        Number.isInteger(num) && num >= 1 && num <= 99 ? num : 0;
                      setConfig((prev) => ({ ...prev, recardChapter: val }));
                    }}
                    className="w-20 rounded-lg border border-slate-200 px-2.5 py-1.5 font-mono text-sm tabular-nums text-slate-900 focus:border-[#1E40AF] focus:outline-none disabled:bg-slate-50"
                  />
                  <span className="text-xs leading-4 text-slate-500">
                    填了＝这一章无视已有卡强制重出，其他章照旧跳过出卡；只对本次启动的批次生效，启动后自动清空
                  </span>
                </div>
              )}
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

            {progress && (
              <div className="text-xs leading-5 text-slate-500">
                当前进度：第 01–{String(progress.lastDoneChapter).padStart(2, '0')} 章已有正文
                {startAdjusted ? (
                  <span className="text-amber-700">
                    ；起始章原为第 {String(progress.lastDoneChapter).padStart(2, '0')} 章（已完成），已自动改到第 {String(config.startChapter).padStart(2, '0')} 章。想返工已完成的章，把数字改回去即可。
                  </span>
                ) : (
                  `，本次从第 ${String(config.startChapter).padStart(2, '0')} 章写起`
                )}
              </div>
            )}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 pt-4">
            <div className="space-y-1 text-xs text-slate-500">
              <div className="font-mono text-[11px] text-slate-600">
                四阶段分工：{stageSummaryText}
              </div>
              <div>
                当前质检策略：项目字数软目标{' '}
                {resolveProjectWordRange(
                  pipelineConfig?.target_word_range,
                  config.targetWordRange,
                )}
                （硬区间 {pipelineConfig?.char_min ?? 2000}–{pipelineConfig?.char_max ?? 5200}） · 卡面自省 / 写后微调 / 机检返修 / 独立读者盲审 / 状态快照核对全部必跑
                {draftLlm.roleNote ? ` · ${draftLlm.roleNote}` : ''}
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              {!draftIsWeb && (
                <button
                  type="button"
                  onClick={() => void handleTestWriter()}
                  disabled={isRunning || busyAction !== null}
                  className="inline-flex cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border border-slate-200 bg-white px-3.5 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                >
                  <PlugZap className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{busyAction === 'test' ? '测试中…' : '测试正文写手'}</span>
                </button>
              )}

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
        {pollFailures >= 3 && (
          <div
            role="alert"
            className="mb-3 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs leading-5 text-red-800"
          >
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" aria-hidden="true" />
            <span>
              工作台服务失联——以下为最后已知快照，可能已过期。请确认工作台服务是否仍在运行；进程重启后连写批次不会自动接续，需重新启动。
            </span>
          </div>
        )}
        {runState.webWait && (
          <div
            role="status"
            className="mb-3 rounded-lg border border-[#1E40AF]/30 bg-[#1E40AF]/5 px-3.5 py-3 text-xs leading-5 text-slate-800"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="font-medium text-[#1E40AF]">
                等待网页交稿：第 {runState.webWait.chapter} 章 · {runState.webWait.stepTitle} ·{' '}
                {runState.webWait.writerName}
              </div>
              <div className="font-mono tabular-nums text-slate-500">
                已等待 {formatWaited(runState.webWait.since)}
              </div>
            </div>
            <div className="mt-1 text-slate-600">
              料包已落盘，交回稿件即自动续跑。平时由本地代理席自动送稿收稿；要手工来：点「复制料包」贴进网页写手，写完点「贴入稿件」交回。
            </div>
            <div className="mt-1 truncate font-mono text-[11px] text-slate-500" title={runState.webWait.requestPath}>
              {runState.webWait.requestPath}
            </div>
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => void handleCopyWebRequest()}
                disabled={webBusy !== null}
                className="inline-flex cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border border-slate-200 bg-white px-3.5 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
              >
                <span>{webBusy === 'copy' ? '复制中…' : '复制料包'}</span>
              </button>
              <button
                type="button"
                onClick={() => setWebPasteOpen((v) => !v)}
                disabled={webBusy !== null}
                className="inline-flex cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border border-slate-200 bg-white px-3.5 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
              >
                <span>{webPasteOpen ? '收起' : '贴入稿件'}</span>
              </button>
              {webCopyNotice ? (
                <span className={webCopyNotice.kind === 'ok' ? 'text-emerald-700' : 'text-amber-700'}>
                  {webCopyNotice.text}
                </span>
              ) : null}
            </div>
            {webPasteOpen && (
              <div className="mt-2 space-y-2">
                <textarea
                  aria-label="网页写手稿件"
                  rows={8}
                  value={webPasteText}
                  onChange={(e) => setWebPasteText(e.target.value)}
                  placeholder="把网页写手给出的内容整段粘贴到这里（「以下是正文」之类的引导语和代码框会自动去掉）"
                  className="w-full rounded-lg border border-slate-200 px-3 py-2 text-xs leading-5 text-slate-900 focus:border-[#1E40AF] focus:outline-none"
                />
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={() => void handleDeliverWebResponse()}
                    disabled={webBusy !== null || !webPasteText.trim()}
                    className="inline-flex cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg bg-[#1E40AF] px-4 py-2 text-xs font-medium text-white hover:bg-[#1E3A8A] disabled:opacity-50"
                  >
                    <span>{webBusy === 'deliver' ? '交稿中…' : '交稿'}</span>
                  </button>
                  {webDeliverError && <span className="text-red-700">{webDeliverError}</span>}
                </div>
              </div>
            )}
          </div>
        )}
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="font-medium text-slate-800">
            队列状态：{pollFailures >= 3 ? '未知（服务失联）' : RUN_STATUS_LABEL[runState.status]}
            {runState.currentStage ? ` · ${runState.currentStage}` : ''}
          </div>
          {runState.pauseReason && (
            <span className="text-amber-700">{runState.pauseReason}</span>
          )}
          {runState.error && <span className="text-red-700">{runState.error}</span>}
        </div>

        {runState.chapters.length === 0 ? (
          <p className="mt-2 text-xs text-slate-500">
            尚未启动批量连写任务；上方选好写作方案、执行模式与起止章号并点击启动后，此处将实时追踪各章推进与机检结果。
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
                    {ch.status !== 'pending' && (
                      <tr>
                        <td colSpan={6} className="px-2 pb-2 pt-0.5">
                          <div className="grid grid-cols-1 gap-x-10 gap-y-0.5 sm:grid-cols-2">
                            {buildChapterSteps(ch).map((s) => {
                              const st = CHAPTER_STEP_STYLE[s.state];
                              return (
                                <div
                                  key={s.key}
                                  className={`flex items-center gap-1.5 text-[11px] leading-4 ${st.cls}`}
                                >
                                  <span className="w-3 shrink-0 text-center">
                                    {st.icon}
                                  </span>
                                  <span
                                    className={
                                      s.state === 'done'
                                        ? 'line-through decoration-slate-300'
                                        : ''
                                    }
                                  >
                                    {s.label}
                                  </span>
                                  {s.detail ? (
                                    <span className="text-slate-400">
                                      {s.detail}
                                    </span>
                                  ) : null}
                                </div>
                              );
                            })}
                          </div>
                        </td>
                      </tr>
                    )}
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
