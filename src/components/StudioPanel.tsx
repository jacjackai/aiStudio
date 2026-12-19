import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  FilePlus2,
  FileText,
  Play,
  Save,
  Sparkles,
  Users,
} from 'lucide-react';
import type {
  ArcCheckpointPolicy,
  ArcCheckpointResponse,
  CardCheckResult,
  CharacterItem,
  DraftCheckResult,
  StudioChapterDetail,
  StudioChapterSummary,
  WorkspaceSummary,
} from '../types';
import {
  buildChapterCardFromBeats,
  buildDefaultDraftSkeleton,
  extractPresentCharacters,
  lintChapterCard,
  lintChapterDraft,
  normalizeChapterNum,
  type BeatItem,
} from '../lib/studioRules';
import { MarkdownView } from './MarkdownView';
import { PipelineRunnerPanel } from './PipelineRunnerPanel';

interface StudioPanelProps {
  workspace: WorkspaceSummary | null;
  characters: CharacterItem[];
  onWorkspaceRefresh?: () => void;
  onOpenSettings: () => void;
}

type EditorMode = 'card' | 'draft';

function parseCsvList(raw?: string): string[] {
  if (!raw) return [];
  return raw
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean);
}

const SUMMARY_STATUS_LABEL: Record<string, string> = {
  too_short: '低于硬下限 80',
  soft_low: '略短（目标 150–250）',
  ok: '字数合标',
  soft_high: '略长（目标 150–250）',
  too_long: '超出硬上限 600',
};

const DRAFT_LENGTH_LABEL: Record<string, string> = {
  too_short: '未达下限',
  ok: '在目标区间',
  over_tolerance: '超出目标上限（容差内）',
  over_hard: '超出硬上限',
};

const VERDICT_STYLE: Record<string, string> = {
  PASS: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  WARN: 'bg-amber-50 text-amber-700 border-amber-200',
  FAIL: 'bg-red-50 text-red-700 border-red-200',
  SKIP: 'bg-slate-100 text-slate-600 border-slate-200',
};

export const StudioPanel: React.FC<StudioPanelProps> = ({
  workspace,
  characters,
  onWorkspaceRefresh,
  onOpenSettings,
}) => {
  const [beats, setBeats] = useState<BeatItem[]>([]);
  const [chapters, setChapters] = useState<StudioChapterSummary[]>([]);
  const [loadingInit, setLoadingInit] = useState(true);
  const [initError, setInitError] = useState<string | null>(null);

  const [selectedNum, setSelectedNum] = useState<string>('');
  const [chapterDetail, setChapterDetail] =
    useState<StudioChapterDetail | null>(null);
  const [loadingChapter, setLoadingChapter] = useState(false);

  const [mode, setMode] = useState<EditorMode>('card');
  const [cardText, setCardText] = useState('');
  const [draftText, setDraftText] = useState('');
  const [savedCardText, setSavedCardText] = useState('');
  const [savedDraftText, setSavedDraftText] = useState('');

  const [saving, setSaving] = useState(false);
  const [runningAction, setRunningAction] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{
    kind: 'ok' | 'error';
    text: string;
  } | null>(null);

  const [showNewChapter, setShowNewChapter] = useState(false);
  const [showPipelineRunner, setShowPipelineRunner] = useState(false);
  const [newNumInput, setNewNumInput] = useState('01');
  const [newTitleInput, setNewTitleInput] = useState('');
  const [selectedBeatIds, setSelectedBeatIds] = useState<number[]>([1]);

  const [cardCheck, setCardCheck] = useState<CardCheckResult | null>(null);
  const [draftCheck, setDraftCheck] = useState<DraftCheckResult | null>(null);
  const [activeCharId, setActiveCharId] = useState<string | null>(null);
  const [showCardReference, setShowCardReference] = useState(true);
  const [arcCheckpoint, setArcCheckpoint] =
    useState<ArcCheckpointResponse | null>(null);
  const [showArcQuestions, setShowArcQuestions] = useState(false);
  // 幕间闸门策略（auto-calibrate / pause / ignore）：决定黄条是提示还是真的需要人动手
  const [arcPolicy, setArcPolicy] = useState<ArcCheckpointPolicy | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetch('/api/studio/pipeline/config')
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (!cancelled && d?.config?.arcCheckpointPolicy) {
          setArcPolicy(d.config.arcCheckpointPolicy);
        }
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  const cfg = workspace?.pipelineConfig;
  const charMin = cfg?.char_min ?? 2000;
  const charMax = cfg?.char_max ?? 5200;
  const forbidNames = useMemo(
    () => parseCsvList(cfg?.forbid_names),
    [cfg?.forbid_names],
  );
  const bannedWords = useMemo(
    () => parseCsvList(cfg?.banned_words),
    [cfg?.banned_words],
  );

  const refreshArcCheckpoint = useCallback(async () => {
    try {
      const res = await fetch('/api/studio/arc-checkpoint');
      if (res.ok) {
        const data = (await res.json()) as ArcCheckpointResponse;
        setArcCheckpoint(data);
      }
    } catch {
      // non-blocking reminder fetch
    }
  }, []);

  const loadStudioMeta = useCallback(async (preferNum?: string) => {
    setLoadingInit(true);
    setInitError(null);
    try {
      const [beatsRes, chaptersRes, arcRes] = await Promise.all([
        fetch('/api/studio/beats'),
        fetch('/api/studio/chapters'),
        fetch('/api/studio/arc-checkpoint'),
      ]);
      if (!beatsRes.ok || !chaptersRes.ok) {
        throw new Error('studio meta failed');
      }
      const beatsData = (await beatsRes.json()) as { beats: BeatItem[] };
      const chData = (await chaptersRes.json()) as {
        chapters: StudioChapterSummary[];
      };
      if (arcRes.ok) {
        setArcCheckpoint((await arcRes.json()) as ArcCheckpointResponse);
      }
      setBeats(beatsData.beats);
      setChapters(chData.chapters);

      if (preferNum) {
        setSelectedNum(preferNum);
      } else if (chData.chapters.length > 0) {
        setSelectedNum((prev) =>
          prev && chData.chapters.some((c) => c.chapterNum === prev)
            ? prev
            : chData.chapters[0].chapterNum,
        );
      } else {
        setSelectedNum('');
        setShowNewChapter(true);
      }

      const nextSuggest =
        chData.chapters.length > 0
          ? String(
              Math.min(
                99,
                Math.max(...chData.chapters.map((c) => Number(c.chapterNum))) + 1,
              ),
            ).padStart(2, '0')
          : '01';
      setNewNumInput(nextSuggest);
    } catch {
      setInitError('无法读取创作工作台数据，请重试。');
    } finally {
      setLoadingInit(false);
    }
  }, []);

  useEffect(() => {
    void loadStudioMeta();
  }, [loadStudioMeta]);

  const loadChapterDetail = useCallback(async (num: string) => {
    if (!num) {
      setChapterDetail(null);
      setCardText('');
      setDraftText('');
      setSavedCardText('');
      setSavedDraftText('');
      return;
    }
    setLoadingChapter(true);
    setCardCheck(null);
    setDraftCheck(null);
    try {
      const res = await fetch(`/api/studio/chapter/${num}`);
      if (!res.ok) throw new Error('chapter load failed');
      const data = (await res.json()) as StudioChapterDetail;
      setChapterDetail(data);
      setCardText(data.cardContent);
      setDraftText(data.draftContent);
      setSavedCardText(data.cardContent);
      setSavedDraftText(data.draftContent);
    } catch {
      setFeedback({ kind: 'error', text: `读取第 ${num} 章失败` });
    } finally {
      setLoadingChapter(false);
    }
  }, []);

  useEffect(() => {
    if (selectedNum) {
      void loadChapterDetail(selectedNum);
    }
  }, [selectedNum, loadChapterDetail]);

  const cardDirty = cardText !== savedCardText;
  const draftDirty = draftText !== savedDraftText;
  const currentDirty = mode === 'card' ? cardDirty : draftDirty;

  const cardLint = useMemo(
    () => lintChapterCard(cardText, forbidNames),
    [cardText, forbidNames],
  );
  const draftLint = useMemo(
    () =>
      lintChapterDraft({
        text: draftText,
        charMin,
        charMax,
        forbidNames,
        bannedWords,
      }),
    [draftText, charMin, charMax, forbidNames, bannedWords],
  );

  const presentCharacters = useMemo(() => {
    const matchedNames = extractPresentCharacters(
      cardText,
      characters.map((c) => c.name),
    );
    return characters.filter((c) => matchedNames.includes(c.name));
  }, [cardText, characters]);

  useEffect(() => {
    if (
      activeCharId &&
      !presentCharacters.some((c) => c.id === activeCharId)
    ) {
      setActiveCharId(presentCharacters[0]?.id ?? null);
    } else if (!activeCharId && presentCharacters.length > 0) {
      setActiveCharId(presentCharacters[0].id);
    }
  }, [presentCharacters, activeCharId]);

  const groupedBeats = useMemo(() => {
    const groups: Array<{ act: string; items: BeatItem[] }> = [];
    for (const beat of beats) {
      const existing = groups.find((g) => g.act === beat.act);
      if (existing) {
        existing.items.push(beat);
      } else {
        groups.push({ act: beat.act, items: [beat] });
      }
    }
    return groups;
  }, [beats]);

  const refreshChapterList = useCallback(
    async (targetNum?: string) => {
      const res = await fetch('/api/studio/chapters');
      if (res.ok) {
        const data = (await res.json()) as { chapters: StudioChapterSummary[] };
        setChapters(data.chapters);
        if (targetNum) {
          setSelectedNum(targetNum);
        }
      }
      void refreshArcCheckpoint();
    },
    [refreshArcCheckpoint],
  );

  const handleAckArcCheckpoint = useCallback(async () => {
    setRunningAction('ack-arc');
    setFeedback(null);
    try {
      const res = await fetch('/api/studio/arc-checkpoint/ack', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({}),
      });
      const data = (await res.json()) as ArcCheckpointResponse & {
        ok?: boolean;
        error?: string;
      };
      if (!res.ok || !data.ok) {
        throw new Error(data.error ?? '更新幕间巡检基准失败');
      }
      setArcCheckpoint({ status: data.status, questions: data.questions });
      setShowArcQuestions(false);
      setFeedback({
        kind: 'ok',
        text: `已将幕间巡检基准推进至第 ${String(data.status.lastCheckpointChapter).padStart(2, '0')} 章。`,
      });
    } catch (err) {
      setFeedback({
        kind: 'error',
        text: err instanceof Error ? err.message : '更新幕间巡检基准失败',
      });
    } finally {
      setRunningAction(null);
    }
  }, []);

  const saveCard = useCallback(
    async (num: string, content: string, autoPrefill = false) => {
      const res = await fetch(`/api/studio/chapter/${num}/card`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ content, autoPrefill }),
      });
      const data = (await res.json()) as {
        ok?: boolean;
        content?: string;
        prefillNote?: string;
        error?: string;
      };
      if (!res.ok || !data.ok) {
        throw new Error(data.error ?? '保存章节卡失败');
      }
      const nextContent = data.content ?? content;
      setCardText(nextContent);
      setSavedCardText(nextContent);
      setChapterDetail((prev) =>
        prev
          ? { ...prev, hasCard: true, cardContent: nextContent }
          : prev,
      );
      await refreshChapterList(num);
      return data;
    },
    [refreshChapterList],
  );

  const saveDraft = useCallback(
    async (num: string, content: string) => {
      const res = await fetch(`/api/studio/chapter/${num}/draft`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ content }),
      });
      const data = (await res.json()) as {
        ok?: boolean;
        charsNoWs?: number;
        error?: string;
      };
      if (!res.ok || !data.ok) {
        throw new Error(data.error ?? '保存正文草稿失败');
      }
      setSavedDraftText(content);
      setChapterDetail((prev) =>
        prev ? { ...prev, hasDraft: true, draftContent: content } : prev,
      );
      await refreshChapterList(num);
      return data;
    },
    [refreshChapterList],
  );

  const handleSaveCurrent = useCallback(async () => {
    if (!selectedNum) return;
    setSaving(true);
    setFeedback(null);
    try {
      if (mode === 'card') {
        await saveCard(selectedNum, cardText, false);
        setFeedback({
          kind: 'ok',
          text: `已保存第 ${selectedNum} 章章节卡到本地仓库。`,
        });
      } else {
        await saveDraft(selectedNum, draftText);
        setFeedback({
          kind: 'ok',
          text: `已保存第 ${selectedNum} 章正文草稿到本地仓库。`,
        });
      }
    } catch (err) {
      setFeedback({
        kind: 'error',
        text: err instanceof Error ? err.message : '保存失败',
      });
    } finally {
      setSaving(false);
    }
  }, [selectedNum, mode, cardText, draftText, saveCard, saveDraft]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 's') {
        if (!selectedNum) return;
        e.preventDefault();
        void handleSaveCurrent();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [selectedNum, handleSaveCurrent]);

  const handleToggleBeat = (beatNum: number) => {
    setSelectedBeatIds((prev) =>
      prev.includes(beatNum)
        ? prev.filter((id) => id !== beatNum)
        : [...prev, beatNum].sort((a, b) => a - b),
    );
  };

  const handleCreateChapter = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspace) {
      setFeedback({ kind: 'error', text: '工作区还没加载好，稍后再试。' });
      return;
    }
    const norm = normalizeChapterNum(newNumInput);
    if (!norm) {
      setFeedback({
        kind: 'error',
        text: '章号需为 01 到 99 之间的两位数。',
      });
      return;
    }

    const pickedBeats = beats.filter((b) => selectedBeatIds.includes(b.beat));
    const defaultTitle =
      pickedBeats.length > 0 ? pickedBeats[0].title : `第${norm}章`;
    const workingTitle = newTitleInput.trim() || defaultTitle;
    const prevChapter = chapters.find(
      (c) => Number(c.chapterNum) === Number(norm) - 1,
    );

    const cardMarkdown = buildChapterCardFromBeats({
      chapterNum: norm,
      workingTitle,
      selectedBeats: pickedBeats,
      prevChapterSummary: prevChapter ? prevChapter.title : undefined,
      project: workspace.cardContext,
    });

    setRunningAction('create');
    setFeedback(null);
    try {
      const saved = await saveCard(norm, cardMarkdown, true);
      setSelectedNum(norm);
      setMode('card');
      setShowNewChapter(false);
      setNewTitleInput('');
      setDraftText('');
      setSavedDraftText('');
      setChapterDetail({
        chapterNum: norm,
        cardPath: `${workspace?.cardsDir ?? 'outline/章节卡'}/第${norm}章.md`,
        draftPath: `${workspace?.draftsDir ?? 'manuscript/第一卷'}/第${norm}章.md`,
        hasCard: true,
        hasDraft: false,
        cardContent: saved.content ?? cardMarkdown,
        draftContent: '',
      });
      setFeedback({
        kind: 'ok',
        text: `已创建第 ${norm} 章章节卡并自动注入全书常驻常量。`,
      });
    } catch (err) {
      setFeedback({
        kind: 'error',
        text: err instanceof Error ? err.message : '创建章节卡失败',
      });
    } finally {
      setRunningAction(null);
    }
  };

  const handlePrefillConstants = async () => {
    if (!selectedNum) return;
    setRunningAction('prefill');
    setFeedback(null);
    try {
      if (cardDirty || !chapterDetail?.hasCard) {
        await saveCard(selectedNum, cardText, false);
      }
      const res = await fetch(
        `/api/studio/chapter/${selectedNum}/prefill-constants`,
        { method: 'POST' },
      );
      const data = (await res.json()) as {
        exitCode: number;
        output: string;
        content?: string;
        error?: string;
      };
      if (!res.ok) {
        throw new Error(data.error ?? '常量填充失败');
      }
      if (typeof data.content === 'string') {
        setCardText(data.content);
        setSavedCardText(data.content);
      }
      setFeedback({
        kind: data.exitCode === 0 ? 'ok' : 'error',
        text:
          data.output ||
          (data.exitCode === 0
            ? '已从 pipeline_config.json 同步全书常驻常量。'
            : '常量脚本执行异常'),
      });
    } catch (err) {
      setFeedback({
        kind: 'error',
        text: err instanceof Error ? err.message : '常量填充失败',
      });
    } finally {
      setRunningAction(null);
    }
  };

  const handleRunCardCheck = async () => {
    if (!selectedNum) return;
    setRunningAction('check-card');
    setFeedback(null);
    try {
      if (cardDirty || !chapterDetail?.hasCard) {
        await saveCard(selectedNum, cardText, false);
      }
      const res = await fetch(
        `/api/studio/chapter/${selectedNum}/check-card`,
        { method: 'POST' },
      );
      const data = (await res.json()) as CardCheckResult & { error?: string };
      if (!res.ok) {
        throw new Error(data.error ?? '卡面机检执行失败');
      }
      setCardCheck(data);
      const passed = data.exitCode === 0;
      setFeedback({
        kind: passed ? 'ok' : 'error',
        text: passed
          ? `第 ${selectedNum} 章章节卡机检通过 (rc=0)。`
          : `第 ${selectedNum} 章章节卡存在卡面问题，请查看右侧逐项检查报告。`,
      });
    } catch (err) {
      setFeedback({
        kind: 'error',
        text: err instanceof Error ? err.message : '卡面机检失败',
      });
    } finally {
      setRunningAction(null);
    }
  };

  const handleRunDraftCheck = async () => {
    if (!selectedNum) return;
    setRunningAction('check-draft');
    setFeedback(null);
    try {
      if (draftDirty || !chapterDetail?.hasDraft) {
        await saveDraft(selectedNum, draftText);
      }
      const res = await fetch(
        `/api/studio/chapter/${selectedNum}/check-draft`,
        { method: 'POST' },
      );
      const data = (await res.json()) as DraftCheckResult & { error?: string };
      if (!res.ok) {
        throw new Error(data.error ?? '正文机检执行失败');
      }
      setDraftCheck(data);
      const passed = data.exitCode === 0;
      setFeedback({
        kind: passed ? 'ok' : 'error',
        text: passed
          ? `第 ${selectedNum} 章正文机检通过 (rc=0)。`
          : `第 ${selectedNum} 章正文机检未通过，请依据右侧指标与关键词命中提示修改。`,
      });
    } catch (err) {
      setFeedback({
        kind: 'error',
        text: err instanceof Error ? err.message : '正文机检失败',
      });
    } finally {
      setRunningAction(null);
    }
  };

  if (loadingInit) {
    return (
      <div className="h-96 animate-pulse rounded-xl border border-slate-200 bg-white" />
    );
  }

  if (initError) {
    return (
      <div className="rounded-xl border border-red-200 bg-white p-8 text-center">
        <p className="text-sm text-red-700">{initError}</p>
        <button
          type="button"
          onClick={() => void loadStudioMeta()}
          className="mt-4 cursor-pointer rounded-lg border border-slate-200 px-4 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
        >
          重试
        </button>
      </div>
    );
  }

  const activeCharacter =
    presentCharacters.find((c) => c.id === activeCharId) ??
    presentCharacters[0] ??
    null;

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-slate-200 bg-white p-4 sm:p-5">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
          <div className="flex flex-wrap items-center gap-3">
            <label
              htmlFor="studio-chapter-select"
              className="text-xs font-medium text-slate-500"
            >
              当前工作章节
            </label>
            <select
              id="studio-chapter-select"
              value={selectedNum}
              onChange={(e) => setSelectedNum(e.target.value)}
              disabled={chapters.length === 0}
              className="min-w-[210px] rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm font-medium text-slate-900 focus:border-[#1E40AF] focus:outline-none disabled:bg-slate-50 disabled:text-slate-400"
            >
              {chapters.length === 0 ? (
                <option value="">暂无已创建章节</option>
              ) : (
                chapters.map((ch) => (
                  <option key={ch.chapterNum} value={ch.chapterNum}>
                    第 {ch.chapterNum} 章 · {ch.title.replace(/^第\d+章[\s　]*/, '')}
                    {ch.hasDraft ? ` (${ch.draftChars}字)` : ' (仅卡面)'}
                  </option>
                ))
              )}
            </select>

            <button
              type="button"
              onClick={() => {
                setShowNewChapter((v) => !v);
                setShowPipelineRunner(false);
              }}
              className={`inline-flex cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border px-3 py-2 text-xs font-medium transition-colors ${
                showNewChapter
                  ? 'border-[#1E40AF] bg-blue-50 text-[#1E40AF]'
                  : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
              }`}
            >
              <FilePlus2 className="h-3.5 w-3.5" aria-hidden="true" />
              <span>从规划拍点新建</span>
            </button>

            <button
              type="button"
              onClick={() => {
                setShowPipelineRunner((v) => !v);
                setShowNewChapter(false);
              }}
              className={`inline-flex cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border px-3 py-2 text-xs font-medium transition-colors ${
                showPipelineRunner
                  ? 'border-[#1E40AF] bg-blue-50 text-[#1E40AF]'
                  : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
              }`}
            >
              <Play className="h-3.5 w-3.5" aria-hidden="true" />
              <span>批量自动连写</span>
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <div
              role="tablist"
              aria-label="编辑模式切换"
              className="inline-flex rounded-lg border border-slate-200 bg-slate-50 p-0.5"
            >
              <button
                type="button"
                role="tab"
                aria-selected={mode === 'card'}
                onClick={() => setMode('card')}
                className={`cursor-pointer rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                  mode === 'card'
                    ? 'bg-white text-[#1E40AF] shadow-xs'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                章节卡
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={mode === 'draft'}
                onClick={() => setMode('draft')}
                className={`cursor-pointer rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                  mode === 'draft'
                    ? 'bg-white text-[#1E40AF] shadow-xs'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                正文草稿
              </button>
            </div>

            <span className="text-xs text-slate-500">
              {!selectedNum
                ? '未选择章节'
                : saving
                  ? '正在写入本地文件…'
                  : currentDirty
                    ? '有未保存修改'
                    : (mode === 'card' && chapterDetail?.hasCard) ||
                        (mode === 'draft' && chapterDetail?.hasDraft)
                      ? '已同步至本地仓库'
                      : '本地尚未生成文件'}
            </span>

            <button
              type="button"
              onClick={() => void handleSaveCurrent()}
              disabled={!selectedNum || saving}
              className="inline-flex cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg bg-[#1E40AF] px-3.5 py-2 text-xs font-medium text-white transition-colors hover:bg-[#1E3A8A] disabled:cursor-not-allowed disabled:bg-slate-300"
            >
              <Save className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{mode === 'card' ? '保存章节卡' : '保存正文草稿'}</span>
            </button>
          </div>
        </div>

        {feedback && (
          <div
            role="status"
            className={`mt-4 flex items-center gap-2 rounded-lg border px-3.5 py-2.5 text-xs ${
              feedback.kind === 'ok'
                ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                : 'border-red-200 bg-red-50 text-red-800'
            }`}
          >
            {feedback.kind === 'ok' ? (
              <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
            ) : (
              <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
            )}
            <span>{feedback.text}</span>
          </div>
        )}

        {arcCheckpoint && (
          <div
            role={arcCheckpoint.status.due ? 'status' : undefined}
            className={`mt-3 rounded-lg border px-3.5 py-2.5 text-xs ${
              arcCheckpoint.status.due
                ? 'border-amber-200 bg-amber-50 text-amber-900'
                : 'border-slate-100 bg-slate-50/70 text-slate-600'
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                {arcCheckpoint.status.due && (
                  <AlertTriangle
                    className="h-4 w-4 shrink-0 text-amber-600"
                    aria-hidden="true"
                  />
                )}
                <span className={arcCheckpoint.status.due ? 'font-medium' : ''}>
                  {arcCheckpoint.status.message}
                </span>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => setShowArcQuestions((v) => !v)}
                  className="cursor-pointer rounded border border-current/20 bg-white/70 px-2.5 py-1 text-[11px] font-medium hover:bg-white"
                >
                  {showArcQuestions ? '收起五问' : '查看幕间五问'}
                </button>
                {arcCheckpoint.status.due && arcPolicy !== 'auto-calibrate' && (
                  <button
                    type="button"
                    disabled={runningAction !== null}
                    onClick={() => void handleAckArcCheckpoint()}
                    className="cursor-pointer rounded bg-amber-700 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-amber-800 disabled:opacity-50"
                  >
                    {runningAction === 'ack-arc'
                      ? '更新中…'
                      : `已跑完巡检，推进至第 ${String(arcCheckpoint.status.latestChapter).padStart(2, '0')} 章`}
                  </button>
                )}
              </div>
            </div>

            {arcCheckpoint.status.due && (
              <div className="mt-1.5 text-[11px] leading-4 text-amber-700">
                {arcPolicy === 'auto-calibrate'
                  ? '幕间闸门为「自动续推」：批量连写会在下一章动笔前自动执行幕间五问并推进基线，无需手动操作。'
                  : arcPolicy === 'ignore'
                    ? '幕间闸门为「跳过校准」：连写不会自动执行幕间五问；如需核查，人工过目后点右侧按钮推进基线。'
                    : '幕间闸门为「到点暂停确认」：连写会在此停下等你复核；人工过完五问后点右侧按钮推进基线。'}
              </div>
            )}

            {showArcQuestions && (
              <ol className="mt-2.5 list-decimal space-y-1 border-t border-current/15 pt-2.5 pl-4 text-xs leading-5">
                {arcCheckpoint.questions.map((q) => (
                  <li key={q}>{q}</li>
                ))}
              </ol>
            )}
          </div>
        )}
      </section>

      {showPipelineRunner && (
        <PipelineRunnerPanel
          pipelineConfig={workspace?.pipelineConfig}
          onWorkspaceRefresh={onWorkspaceRefresh}
          onClose={() => setShowPipelineRunner(false)}
          onOpenSettings={onOpenSettings}
          onRunFinished={() => {
            void refreshChapterList();
            if (selectedNum) {
              void loadChapterDetail(selectedNum);
            }
            onWorkspaceRefresh?.();
          }}
        />
      )}

      {showNewChapter && (
        <section className="rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
          <div className="flex flex-col justify-between gap-3 border-b border-slate-200 pb-4 sm:flex-row sm:items-center">
            <div>
              <h2 className="text-base font-semibold text-slate-900">
                从{workspace?.volumeName ?? '本卷'}规划拍点初始化章节卡
              </h2>
              <p className="mt-1 text-xs text-slate-500">
                选择 1 个或多个情节拍点，生成标准章节卡并自动注入全书常驻废名防线。
              </p>
            </div>
            <button
              type="button"
              onClick={() => setShowNewChapter(false)}
              className="self-start cursor-pointer text-xs text-slate-500 hover:text-slate-800"
            >
              收起面板
            </button>
          </div>

          <form onSubmit={(e) => void handleCreateChapter(e)} className="mt-5 space-y-5">
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
              <div>
                <label
                  htmlFor="new-chapter-num"
                  className="block text-xs font-medium text-slate-700"
                >
                  目标章号（01–99）
                </label>
                <input
                  id="new-chapter-num"
                  type="text"
                  value={newNumInput}
                  onChange={(e) => setNewNumInput(e.target.value)}
                  placeholder="01"
                  maxLength={2}
                  className="mt-1.5 w-full rounded-lg border border-slate-200 px-3 py-2 font-mono text-sm text-slate-900 focus:border-[#1E40AF] focus:outline-none"
                />
              </div>
              <div className="sm:col-span-2">
                <label
                  htmlFor="new-chapter-title"
                  className="block text-xs font-medium text-slate-700"
                >
                  工作标题（留空则自动采用首个选中拍点标题）
                </label>
                <input
                  id="new-chapter-title"
                  type="text"
                  value={newTitleInput}
                  onChange={(e) => setNewTitleInput(e.target.value)}
                  placeholder="例如：回乡炸钩"
                  className="mt-1.5 w-full rounded-lg border border-slate-200 px-3 py-2 text-sm text-slate-900 focus:border-[#1E40AF] focus:outline-none"
                />
              </div>
            </div>

            <div className="space-y-4">
              <div className="flex items-center justify-between text-xs text-slate-600">
                <span>已选 {selectedBeatIds.length} 拍</span>
                {selectedBeatIds.length > 0 && (
                  <button
                    type="button"
                    onClick={() => setSelectedBeatIds([])}
                    className="cursor-pointer text-[#1E40AF] hover:underline"
                  >
                    清空已选
                  </button>
                )}
              </div>

              <div className="max-h-80 space-y-4 overflow-y-auto rounded-lg border border-slate-200 bg-slate-50/50 p-3 sm:p-4">
                {groupedBeats.map((group) => (
                  <div key={group.act} className="space-y-2">
                    <div className="text-xs font-semibold text-slate-800">
                      {group.act}
                    </div>
                    <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
                      {group.items.map((beat) => {
                        const checked = selectedBeatIds.includes(beat.beat);
                        return (
                          <button
                            key={beat.beat}
                            type="button"
                            onClick={() => handleToggleBeat(beat.beat)}
                            aria-pressed={checked}
                            className={`cursor-pointer rounded-lg border p-3 text-left transition-colors ${
                              checked
                                ? 'border-[#1E40AF] bg-blue-50/60'
                                : 'border-slate-200 bg-white hover:border-slate-300'
                            }`}
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-mono text-xs font-semibold text-[#1E40AF]">
                                拍 {beat.beat} · {beat.title}
                              </span>
                              <span className="text-[11px] text-slate-500">
                                {checked ? '已选' : '选择'}
                              </span>
                            </div>
                            <p className="mt-1 text-xs leading-5 text-slate-700">
                              {beat.summary}
                            </p>
                            <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-[11px] text-slate-500">
                              <span>{beat.engine}</span>
                              <span aria-hidden="true">·</span>
                              <span>{beat.clock}</span>
                              <span aria-hidden="true">·</span>
                              <span>{beat.weightPoint}</span>
                            </div>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="flex items-center justify-end gap-3">
              <button
                type="submit"
                disabled={runningAction === 'create'}
                className="inline-flex cursor-pointer items-center gap-2 rounded-lg bg-[#1E40AF] px-4 py-2 text-xs font-medium text-white transition-colors hover:bg-[#1E3A8A] disabled:bg-slate-300"
              >
                <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                <span>
                  {runningAction === 'create'
                    ? '正在生成并填充常量…'
                    : '生成并保存章节卡'}
                </span>
              </button>
            </div>
          </form>
        </section>
      )}

      {!selectedNum ? (
        <section className="rounded-xl border border-slate-200 bg-white p-10 text-center">
          <FileText
            className="mx-auto h-8 w-8 text-slate-400"
            aria-hidden="true"
          />
          <h2 className="mt-3 text-base font-semibold text-slate-900">
            工作台当前尚未建立新卷章节卡
          </h2>
          <p className="mx-auto mt-2 max-w-md text-xs leading-6 text-slate-500">
            请在上方选择{workspace?.volumeName ?? '本卷'}规划中的拍点，点击「生成并保存章节卡」开始编写新章节。
          </p>
        </section>
      ) : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
          <section className="space-y-4 rounded-xl border border-slate-200 bg-white p-5 lg:col-span-8">
            <div className="flex flex-col gap-3 border-b border-slate-200 pb-4 sm:flex-row sm:items-center sm:justify-between">
              <div className="space-y-1">
                <div className="font-mono text-xs text-slate-500">
                  {mode === 'card'
                    ? chapterDetail?.cardPath
                    : chapterDetail?.draftPath}
                </div>
                {mode === 'card' ? (
                  <div className="flex flex-wrap items-center gap-3 text-xs">
                    <span className="font-mono tabular-nums text-slate-700">
                      梗概 {cardLint.summaryChars} 字（
                      {SUMMARY_STATUS_LABEL[cardLint.summaryStatus]}）
                    </span>
                    <span aria-hidden="true" className="text-slate-300">
                      ·
                    </span>
                    <span
                      className={
                        cardLint.missingSections.length === 0
                          ? 'text-emerald-700'
                          : 'font-medium text-red-700'
                      }
                    >
                      {cardLint.missingSections.length === 0
                        ? '四节结构完整'
                        : `缺少：${cardLint.missingSections.join('、')}`}
                    </span>
                    <span aria-hidden="true" className="text-slate-300">
                      ·
                    </span>
                    <span
                      className={
                        cardLint.hasPlaceholders
                          ? 'font-medium text-amber-700'
                          : 'text-slate-600'
                      }
                    >
                      {cardLint.hasPlaceholders ? '含未填 〈占位符〉' : '无占位符'}
                    </span>
                  </div>
                ) : (
                  <div className="flex flex-wrap items-center gap-3 text-xs">
                    <span className="font-mono font-semibold tabular-nums text-slate-900">
                      去空白 {draftLint.charsNoWs} 字
                    </span>
                    <span className="font-mono tabular-nums text-slate-500">
                      目标 {charMin}–{charMax}（{DRAFT_LENGTH_LABEL[draftLint.lengthStatus]}）
                    </span>
                    <span aria-hidden="true" className="text-slate-300">
                      ·
                    </span>
                    <span className="font-mono tabular-nums text-slate-600">
                      汉字 {draftLint.hanzi}
                    </span>
                    <span aria-hidden="true" className="text-slate-300">
                      ·
                    </span>
                    <span
                      className={
                        draftLint.hits.length === 0
                          ? 'text-emerald-700'
                          : 'font-medium text-red-700'
                      }
                    >
                      禁词/废名命中 {draftLint.hits.length} 项
                    </span>
                  </div>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {mode === 'card' ? (
                  <>
                    <button
                      type="button"
                      onClick={() => void handlePrefillConstants()}
                      disabled={runningAction !== null}
                      className="inline-flex cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 transition-colors hover:border-slate-300 hover:bg-slate-50 disabled:text-slate-400"
                    >
                      <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>
                        {runningAction === 'prefill'
                          ? '填充中…'
                          : '填充全书常驻常量'}
                      </span>
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleRunCardCheck()}
                      disabled={runningAction !== null}
                      className="inline-flex cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border border-[#1E40AF] bg-blue-50 px-3 py-1.5 text-xs font-medium text-[#1E40AF] transition-colors hover:bg-blue-100 disabled:opacity-50"
                    >
                      <Play className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>
                        {runningAction === 'check-card'
                          ? '机检中…'
                          : '运行卡面机检'}
                      </span>
                    </button>
                  </>
                ) : (
                  <>
                    {draftText.trim() === '' && (
                      <button
                        type="button"
                        onClick={() => {
                          const heading =
                            cardText.match(/^#\s+(.+)$/m)?.[1] ?? '';
                          setDraftText(
                            buildDefaultDraftSkeleton(selectedNum, heading),
                          );
                        }}
                        className="inline-flex cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                      >
                        插入章节标题骨架
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => void handleRunDraftCheck()}
                      disabled={runningAction !== null}
                      className="inline-flex cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border border-[#1E40AF] bg-blue-50 px-3 py-1.5 text-xs font-medium text-[#1E40AF] transition-colors hover:bg-blue-100 disabled:opacity-50"
                    >
                      <Play className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>
                        {runningAction === 'check-draft'
                          ? '机检中…'
                          : '运行正文机检'}
                      </span>
                    </button>
                  </>
                )}
              </div>
            </div>

            {mode === 'card' && cardLint.forbidHitsOutsideRedline.length > 0 && (
              <div className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-2 text-xs text-red-800">
                红线节外检测到废名/旧名：{cardLint.forbidHitsOutsideRedline.join('、')}
              </div>
            )}

            {mode === 'draft' && draftLint.hits.length > 0 && (
              <div className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs text-red-800">
                <div className="font-medium">实时禁词 / 废名命中警告：</div>
                <ul className="mt-1 space-y-0.5 font-mono">
                  {draftLint.hits.map((h) => (
                    <li key={`${h.kind}-${h.word}`}>
                      「{h.word}」（{h.kind === 'banned' ? '禁词' : '废名'} ·{' '}
                      {h.count} 处 · 第 {h.lines.join(', ')} 行）
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {loadingChapter ? (
              <div className="h-[540px] animate-pulse rounded-lg bg-slate-50" />
            ) : mode === 'card' ? (
              <div>
                <label htmlFor="chapter-card-editor" className="sr-only">
                  章节卡 Markdown 编辑器
                </label>
                <textarea
                  id="chapter-card-editor"
                  value={cardText}
                  onChange={(e) => setCardText(e.target.value)}
                  spellCheck={false}
                  placeholder="请点击「从规划拍点新建」或直接编写标准章节卡 Markdown..."
                  className="min-h-[540px] w-full resize-y rounded-lg border border-slate-200 bg-white p-4 font-mono text-xs leading-6 text-slate-800 focus:border-[#1E40AF] focus:outline-none sm:text-[13px]"
                />
              </div>
            ) : (
              <div>
                <label htmlFor="chapter-draft-editor" className="sr-only">
                  正文草稿编辑器
                </label>
                <textarea
                  id="chapter-draft-editor"
                  value={draftText}
                  onChange={(e) => setDraftText(e.target.value)}
                  placeholder={`在此写作第 NN 章正文，支持 Ctrl/Cmd+S 直接保存至 ${workspace?.draftsDir ?? "manuscript/第一卷"}/...`}
                  className="min-h-[580px] w-full resize-y rounded-lg border border-slate-200 bg-[#FFFEFA] px-5 py-6 font-serif text-base leading-[1.9] text-slate-900 focus:border-[#1E40AF] focus:outline-none sm:px-8"
                />
              </div>
            )}
          </section>

          <aside className="space-y-6 lg:col-span-4">
            <section className="rounded-xl border border-slate-200 bg-white p-5">
              <div className="flex items-center justify-between gap-2 border-b border-slate-200 pb-3">
                <h3 className="text-sm font-semibold text-slate-900">
                  {mode === 'card' ? '卡面机检报告' : '正文机检与章末预览'}
                </h3>
                <span className="font-mono text-[11px] text-slate-500">
                  {mode === 'card' ? 'check_dispatch.py' : 'verify_chapter.py'}
                </span>
              </div>

              {mode === 'card' ? (
                cardCheck ? (
                  <div className="mt-4 space-y-3">
                    <div className="text-xs font-medium text-slate-800">
                      总状态：
                      <span
                        className={
                          cardCheck.exitCode === 0
                            ? 'text-emerald-700'
                            : 'text-red-700'
                        }
                      >
                        {cardCheck.exitCode === 0 ? '通过 (rc=0)' : `未通过 (rc=${cardCheck.exitCode})`}
                      </span>
                    </div>

                    {cardCheck.report?.checks && (
                      <ul className="space-y-2 text-xs">
                        {cardCheck.report.checks.map((item) => (
                          <li
                            key={item.check}
                            className="rounded-lg border border-slate-100 bg-slate-50/70 p-2.5"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-medium text-slate-800">
                                {item.check}
                              </span>
                              <span
                                className={`rounded border px-1.5 py-0.5 font-mono text-[11px] font-semibold ${
                                  VERDICT_STYLE[item.verdict] ??
                                  VERDICT_STYLE.SKIP
                                }`}
                              >
                                {item.verdict}
                              </span>
                            </div>
                            <p className="mt-1 leading-5 text-slate-600">
                              {item.msg}
                            </p>
                          </li>
                        ))}
                      </ul>
                    )}

                    {cardCheck.rawOutput && (
                      <details className="text-xs">
                        <summary className="cursor-pointer text-slate-500 hover:text-slate-800">
                          查看脚本原始输出
                        </summary>
                        <pre className="mt-2 max-h-48 overflow-auto rounded-lg bg-slate-50 p-3 font-mono text-[11px] leading-5 text-slate-700">
                          {cardCheck.rawOutput}
                        </pre>
                      </details>
                    )}
                  </div>
                ) : (
                  <p className="mt-4 text-xs leading-6 text-slate-500">
                    点击编辑器上方「运行卡面机检」，将自动保存当前章节卡并调用仓库脚本检验必备章节、梗概字数、规划依赖与常量版本。
                  </p>
                )
              ) : (
                <div className="mt-4 space-y-4">
                  {draftCheck ? (
                    <div className="space-y-3">
                      <div className="text-xs font-medium text-slate-800">
                        总状态：
                        <span
                          className={
                            draftCheck.exitCode === 0
                              ? 'text-emerald-700'
                              : 'text-red-700'
                          }
                        >
                          {draftCheck.exitCode === 0
                            ? '机检通过 (rc=0)'
                            : `未通过 (rc=${draftCheck.exitCode})`}
                        </span>
                      </div>

                      {draftCheck.metrics && (
                        <dl className="grid grid-cols-2 gap-2 rounded-lg border border-slate-100 bg-slate-50 p-3 text-xs">
                          <div>
                            <dt className="text-slate-500">去空白字数</dt>
                            <dd className="mt-0.5 font-mono font-semibold tabular-nums text-slate-900">
                              {draftCheck.metrics.chars_no_ws}
                            </dd>
                          </div>
                          <div>
                            <dt className="text-slate-500">汉字数</dt>
                            <dd className="mt-0.5 font-mono font-semibold tabular-nums text-slate-900">
                              {draftCheck.metrics.hanzi}
                            </dd>
                          </div>
                          <div>
                            <dt className="text-slate-500">区间判断</dt>
                            <dd className="mt-0.5 font-medium text-slate-800">
                              {draftCheck.metrics.in_range ? '合规' : '未达标'}
                            </dd>
                          </div>
                          <div>
                            <dt className="text-slate-500">硬边界字数</dt>
                            <dd className="mt-0.5 font-medium text-slate-800">
                              {!draftCheck.metrics.trim_required
                                ? '在硬边界内'
                                : draftCheck.metrics.chars_no_ws < charMin
                                  ? '须补足下限'
                                  : '须削减字数'}
                            </dd>
                          </div>
                        </dl>
                      )}

                      {draftCheck.rawOutput && (
                        <details className="text-xs" open>
                          <summary className="cursor-pointer text-slate-500 hover:text-slate-800">
                            脚本完整输出
                          </summary>
                          <pre className="mt-2 max-h-56 overflow-auto whitespace-pre-wrap rounded-lg bg-slate-50 p-3 font-mono text-[11px] leading-5 text-slate-700">
                            {draftCheck.rawOutput}
                          </pre>
                        </details>
                      )}
                    </div>
                  ) : (
                    <p className="text-xs leading-6 text-slate-500">
                      点击「运行正文机检」可调用仓库脚本校验去空白字数、禁词废名及输出章末断尾预览。
                    </p>
                  )}

                  <div className="border-t border-slate-200 pt-3">
                    <div className="text-xs font-medium text-slate-700">
                      章末 300 字钩子实时预览
                    </div>
                    <p className="mt-2 rounded-lg bg-slate-50 p-3 font-serif text-xs leading-6 text-slate-700">
                      {draftLint.hookPreview || '（正文尚无段落内容）'}
                    </p>
                  </div>
                </div>
              )}
            </section>

            {mode === 'draft' && (
              <section className="rounded-xl border border-slate-200 bg-white p-5">
                <button
                  type="button"
                  onClick={() => setShowCardReference((v) => !v)}
                  className="flex w-full cursor-pointer items-center justify-between text-left text-sm font-semibold text-slate-900"
                >
                  <span className="flex items-center gap-2">
                    <BookOpen className="h-4 w-4 text-slate-500" aria-hidden="true" />
                    <span>当前章节卡参考</span>
                  </span>
                  {showCardReference ? (
                    <ChevronDown className="h-4 w-4 text-slate-400" aria-hidden="true" />
                  ) : (
                    <ChevronRight className="h-4 w-4 text-slate-400" aria-hidden="true" />
                  )}
                </button>
                {showCardReference && (
                  <div className="mt-3 max-h-80 overflow-y-auto border-t border-slate-200 pt-3">
                    {cardText.trim() ? (
                      <MarkdownView content={cardText} />
                    ) : (
                      <p className="text-xs text-slate-500">
                        当前章节尚未编写章节卡。
                      </p>
                    )}
                  </div>
                )}
              </section>
            )}

            <section className="rounded-xl border border-slate-200 bg-white p-5">
              <div className="flex items-center justify-between gap-2 border-b border-slate-200 pb-3">
                <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                  <Users className="h-4 w-4 text-slate-500" aria-hidden="true" />
                  <span>本章出场人物速查</span>
                </h3>
                <span className="font-mono text-xs tabular-nums text-slate-500">
                  {presentCharacters.length} 位
                </span>
              </div>

              {presentCharacters.length === 0 ? (
                <p className="mt-3 text-xs leading-6 text-slate-500">
                  在章节卡「## 出场」栏列出人物姓名后，可在此直接点击展开对应全量人物档案。
                </p>
              ) : (
                <div className="mt-3 space-y-3">
                  <div className="flex flex-wrap gap-1.5">
                    {presentCharacters.map((char) => {
                      const active = activeCharacter?.id === char.id;
                      return (
                        <button
                          key={char.id}
                          type="button"
                          onClick={() => setActiveCharId(char.id)}
                          className={`cursor-pointer rounded-lg border px-2.5 py-1 text-xs font-medium transition-colors ${
                            active
                              ? 'border-[#1E40AF] bg-blue-50 text-[#1E40AF]'
                              : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
                          }`}
                        >
                          {char.name}
                        </button>
                      );
                    })}
                  </div>

                  {activeCharacter && (
                    <div className="max-h-72 overflow-y-auto rounded-lg border border-slate-200 bg-slate-50/50 p-3">
                      <div className="mb-2 flex items-center justify-between text-xs text-slate-500">
                        <span>{activeCharacter.tierLabel}</span>
                        <span className="font-mono">{activeCharacter.filename}</span>
                      </div>
                      <MarkdownView content={activeCharacter.content} />
                    </div>
                  )}
                </div>
              )}
            </section>
          </aside>
        </div>
      )}
    </div>
  );
};
