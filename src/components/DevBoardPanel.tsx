import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { formatLocalDateTime, TASK_STATUSES } from '../lib/devBoardLogic';
import {
  computeBoardDropMode,
  defaultBoardGroups,
  moveBoardSection,
  moveBoardSectionByNumber,
  normalizeBoardGroups,
  numberBoardSections,
  type BoardDropMode,
  type BoardSectionId,
} from '../lib/boardLayout';

// 开发面板：横移看板（皮骨均对标元枢企划书页）。
// 骨＝七区块（Overview/Tasks/Principles/Framework/QC/Plan/Risks）＋两级任务树＋状态图例＋页上改状态；
// 皮＝横移列卡（65vw × scroll-snap）＋米白纸感 token。真源＝ledger/dev_plan.json（git），状态写回该文件。

interface SubTask {
  id: string;
  title: string;
  detail: string;
  status: string;
  kind?: string;
  doneWhen?: string;
}
interface PlanTask {
  id: string;
  title: string;
  status: string;
  detail: string;
  kind?: string;
  doneWhen?: string;
  subtasks?: SubTask[];
}
interface PlanData {
  schema: number;
  updatedAt: string;
  overview: { purpose: string; scope: string; currentStatus: string };
  statusLegend: Array<{ status: string; meaning: string }>;
  tasks: PlanTask[];
  principles: Array<{ title: string; detail: string }>;
  framework: Array<{ layer: string; solution: string; usage: string; status: string }>;
  qc: {
    intro: string;
    preflight: Array<{ item: string; rule: string; fail: string }>;
    inline: Array<{ item: string; rule: string; record: string }>;
    validity: Array<{ item: string; rule: string; handle: string }>;
  };
  plan: {
    phases: Array<{ stage: string; title: string; time: string; detail: string }>;
    milestones: Array<{ id: string; deliverable: string; acceptance: string; status: string }>;
  };
  risks: { tech: string; deps: string; redlines: string };
  diary?: { entries: Array<{ date: string; paragraphs: string[]; meta?: string }> };
}
interface ProblemRow {
  kind: string;
  text: string;
  ref?: string;
}
interface DevBoardData {
  plan: PlanData | null;
  live: {
    activeWritingProfileId: string;
    profileName: string;
    mode: string;
    workMode: string;
    steps: Array<{
      stepId: string;
      modelId: string;
      temperature: number;
      maxTokens: number;
      thinking: string;
      allowThinkingFallback: boolean;
    }>;
    lastRun: { runId: string | null; status: string; currentStage: string } | null;
    recentRuns: Array<{ run_id?: string; chapter?: string; verdict?: string; ts?: string }>;
    pendingEmergences: number;
    problems: ProblemRow[];
  };
}

const PAPER = '#f5f5f3';
const MODE_LABEL: Record<string, string> = {
  full: '全闭环',
  'card-only': '只出卡',
  'draft-only': '按卡写正文',
};
const THINKING_LABEL: Record<string, string> = {
  LOW: '关',
  MEDIUM: '中',
  HIGH: '高',
  XHIGH: '极高',
};

const BOARD_LAYOUT_KEY = 'aiStudio.devBoard.groups.v1';
const SEARCH_HISTORY_KEY = 'aiStudio.devBoard.searchHistory.v1';
const SEARCH_HISTORY_MAX = 10;
function loadSearchHistory(): string[] {
  try {
    const raw: unknown = JSON.parse(window.localStorage.getItem(SEARCH_HISTORY_KEY) ?? '[]');
    if (!Array.isArray(raw)) return [];
    return raw.filter((x): x is string => typeof x === 'string' && x.trim().length > 0).slice(0, SEARCH_HISTORY_MAX);
  } catch {
    return [];
  }
}
const DROP_SNAP_PX = 64;
const SECTION_TITLES: Record<BoardSectionId, string> = {
  overview: 'Overview',
  tasks: 'Tasks',
  principles: 'Principles',
  framework: 'Framework',
  qc: 'QC',
  plan: 'Plan',
  risks: 'Risks',
  diary: 'Diary',
};

interface DropFeedback {
  targetId: BoardSectionId;
  mode: BoardDropMode;
  hint: string;
  line: { left: number; top: number; width: number; height: number };
}

function describeBoardDrop(label: string, mode: BoardDropMode): string {
  if (mode === 'group-before') return `放到 ${label} 左边`;
  if (mode === 'group-after') return `放到 ${label} 右边`;
  if (mode === 'before') return `放到 ${label} 上面`;
  return `放到 ${label} 下面`;
}

function StatusPill({ status }: { status: string }) {
  const map: Record<string, string> = {
    待做: 'background:#f1f1ee;color:#5d5e63;',
    在做: 'background:#e3edef;color:#3a6570;',
    待验证: 'background:#eef0fb;color:#3f4f9a;',
    阻塞: 'background:#fdf0e7;color:#a35418;',
    已完成: 'background:#e7f0e7;color:#2e6b3a;',
    PASS: 'background:#e7f0e7;color:#2e6b3a;',
    WARN: 'background:#fdf0e7;color:#a35418;',
    FAIL: 'background:#fbe9e7;color:#a83a2a;',
    待复核: 'background:#fdf0e7;color:#a35418;',
    机检失败: 'background:#fbe9e7;color:#a83a2a;',
    已暂停: 'background:#f1f1ee;color:#5d5e63;',
    运行告警: 'background:#fdf0e7;color:#a35418;',
  };
  return (
    <span
      style={{
        display: 'inline-block',
        padding: '2px 10px',
        borderRadius: 999,
        fontSize: 12,
        fontWeight: 600,
        whiteSpace: 'nowrap',
        ...(map[status] ? { ...(Object.fromEntries(map[status].split(';').filter(Boolean).map((p) => p.split(':') as [string, string])) as Record<string, string>) } : {}),
      }}
    >
      {status}
    </span>
  );
}

function StatusSelect({
  id,
  status,
  onWrite,
}: {
  id: string;
  status: string;
  onWrite: (id: string, status: string) => void;
}) {
  return (
    <select
      aria-label={`任务状态：${id}`}
      value={status}
      onChange={(e) => onWrite(id, e.target.value)}
      onClick={(e) => e.stopPropagation()}
      style={{
        fontFamily: 'inherit',
        height: 30,
        border: '1px solid #c6c6c0',
        borderRadius: 8,
        background: '#fff',
        padding: '0 8px',
        fontSize: 12,
        color: '#17181b',
        cursor: 'pointer',
      }}
    >
      {TASK_STATUSES.map((s) => (
        <option key={s} value={s}>
          {s}
        </option>
      ))}
    </select>
  );
}

function ColumnCard({ children }: { children: React.ReactNode }) {
  return <div className="ydb-list">{children}</div>;
}

function ColumnHead({
  num,
  en,
  title,
  onPointerDown,
  onNumberDoubleClick,
}: {
  num: React.ReactNode;
  en: string;
  title: string;
  onPointerDown?: React.PointerEventHandler<HTMLDivElement>;
  onNumberDoubleClick?: () => void;
}) {
  return (
    <div
      style={{
        marginBottom: 20,
        cursor: onPointerDown ? 'grab' : undefined,
        userSelect: onPointerDown ? 'none' : undefined,
      }}
      onPointerDown={onPointerDown}
      title={onPointerDown ? '拖动标题：排序 / 成组' : undefined}
    >
      <div
        data-section-num=""
        onDoubleClick={
          onNumberDoubleClick
            ? (e) => {
                e.preventDefault();
                onNumberDoubleClick();
              }
            : undefined
        }
        style={{
          display: 'inline-block',
          fontSize: 34,
          fontWeight: 700,
          letterSpacing: '-0.02em',
          color: '#c6c6c0',
          lineHeight: 1,
        }}
      >
        {num}
      </div>
      <div
        style={{
          fontSize: 12,
          fontWeight: 600,
          letterSpacing: '0.08em',
          color: '#3a6570',
          marginTop: 6,
          textTransform: 'uppercase',
        }}
      >
        {en}
      </div>
      <div style={{ fontSize: 22, fontWeight: 700, color: '#17181b', marginTop: 4 }}>{title}</div>
    </div>
  );
}

function MiniTable({
  head,
  rows,
}: {
  head: string[];
  rows: Array<Array<React.ReactNode>>;
}) {
  return (
    <table className="ydb-table">
      <thead>
        <tr>
          {head.map((h) => (
            <th key={h}>{h}</th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((r, i) => (
          <tr key={i}>
            {r.map((cell, j) => (
              <td key={j}>{cell}</td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export const DevBoardPanel: React.FC = () => {
  const [data, setData] = useState<DevBoardData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [writeErr, setWriteErr] = useState<string | null>(null);
  const [taskView, setTaskView] = useState<'active' | 'history'>('active');
  const boardRef = useRef<HTMLDivElement>(null);
  const [boardGroups, setBoardGroups] = useState<BoardSectionId[][]>(() => {
    try {
      const raw = window.localStorage.getItem(BOARD_LAYOUT_KEY);
      return raw ? normalizeBoardGroups(JSON.parse(raw)) : defaultBoardGroups();
    } catch {
      return defaultBoardGroups();
    }
  });
  const [overviewTransform, setOverviewTransform] = useState<{ width: number; height: number; scale: number } | null>(null);
  const [dragId, setDragId] = useState<BoardSectionId | null>(null);
  const [dropFeedback, setDropFeedback] = useState<DropFeedback | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [editingNumId, setEditingNumId] = useState<BoardSectionId | null>(null);
  const [numDraft, setNumDraft] = useState('');
  const [searchDraft, setSearchDraft] = useState('');
  const [searchApplied, setSearchApplied] = useState('');
  const [searchHits, setSearchHits] = useState<Set<BoardSectionId> | null>(null);
  const [searchHistory, setSearchHistory] = useState<string[]>(() => loadSearchHistory());
  const wasOverviewRef = useRef(false);
  const pendingCenterRef = useRef<BoardSectionId | null>(null);
  const scrollBeforeOverviewRef = useRef(0);
  const editCancelRef = useRef(false);
  const dragCleanupRef = useRef<(() => void) | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await fetch('/api/studio/dev-board');
      const d = (await res.json().catch(() => null)) as (DevBoardData & { error?: string }) | null;
      // 失败时带上服务端给的原因（如「还没认出当前项目：…」），没有原因才退回状态码
      if (!res.ok) throw new Error(d?.error ?? `HTTP ${res.status}`);
      setData(d as DevBoardData);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : '加载失败');
    }
  }, []);

  useEffect(() => {
    void load();
    const t = setInterval(() => void load(), 15_000);
    return () => clearInterval(t);
  }, [load]);

  useEffect(() => {
    try {
      window.localStorage.setItem(BOARD_LAYOUT_KEY, JSON.stringify(boardGroups));
    } catch {
      /* localStorage 不可用就只在本次会话里生效 */
    }
  }, [boardGroups]);

  // 拖拽中切走页签会 unmount：把 window 上的 pointer 监听和 body 的 userSelect 收干净。
  useEffect(() => {
    return () => {
      dragCleanupRef.current?.();
      dragCleanupRef.current = null;
    };
  }, []);

  useEffect(() => {
    if (!toast) return;
    const t = window.setTimeout(() => setToast(null), 1900);
    return () => window.clearTimeout(t);
  }, [toast]);

  // 搜索：只在 Enter 后才过滤（输入中不实时）。只隐藏卡/空列；boardGroups、编号与持久 id 不动。
  useEffect(() => {
    if (!searchApplied) {
      setSearchHits(null);
      return;
    }
    const root = boardRef.current;
    const tokens = searchApplied.toLowerCase().split(/\s+/).filter(Boolean);
    const hits = new Set<BoardSectionId>();
    if (root) {
      root.querySelectorAll<HTMLElement>('[data-board-section]').forEach((el) => {
        const text = (el.textContent ?? '').toLowerCase();
        if (tokens.every((t) => text.includes(t))) {
          hits.add(el.dataset.boardSection as BoardSectionId);
        }
      });
    }
    setSearchHits(hits);
  }, [searchApplied, data, boardGroups]);

  // 退出全览后：指定了区块就居中它，否则恢复进入前的滚动位置。
  useEffect(() => {
    if (overviewTransform || !wasOverviewRef.current) return;
    wasOverviewRef.current = false;
    const board = boardRef.current;
    if (!board) return;
    const pending = pendingCenterRef.current;
    pendingCenterRef.current = null;
    if (!pending) {
      board.scrollLeft = scrollBeforeOverviewRef.current;
      return;
    }
    const raf = window.requestAnimationFrame(() => {
      const target = board.querySelector<HTMLElement>(`[data-board-section="${pending}"]`);
      if (!target) return;
      const br = board.getBoundingClientRect();
      const tr = target.getBoundingClientRect();
      const delta = tr.left - br.left - (board.clientWidth - tr.width) / 2;
      board.scrollTo({ left: Math.max(0, board.scrollLeft + delta), behavior: 'smooth' });
    });
    return () => window.cancelAnimationFrame(raf);
  }, [overviewTransform]);

  useEffect(() => {
    if (!overviewTransform) return;
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key !== 'Escape') return;
      pendingCenterRef.current = null;
      setOverviewTransform(null);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [overviewTransform]);

  useEffect(() => {
    if (!overviewTransform) return;
    const onResize = () => {
      setOverviewTransform((cur) => {
        if (!cur) return cur;
        const availW = Math.max(200, window.innerWidth - 16);
        const availH = Math.max(160, window.innerHeight - 57 - 16);
        return { ...cur, scale: Math.min(1, availW / cur.width, availH / cur.height) };
      });
    };
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, [overviewTransform]);

  // 键盘左右键翻列（输入控件聚焦时不抢）
  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => {
      const tag = (ev.target as HTMLElement)?.tagName ?? '';
      if (['INPUT', 'SELECT', 'TEXTAREA'].includes(tag)) return;
      if (ev.key !== 'ArrowLeft' && ev.key !== 'ArrowRight') return;
      const board = boardRef.current;
      if (!board) return;
      ev.preventDefault();
      board.scrollBy({ left: ev.key === 'ArrowRight' ? window.innerWidth * 0.65 : -window.innerWidth * 0.65, behavior: 'smooth' });
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const writeStatus = useCallback(
    async (id: string, status: string) => {
      setWriteErr(null);
      // 乐观更新
      setData((prev) => {
        if (!prev?.plan) return prev;
        const plan = JSON.parse(JSON.stringify(prev.plan)) as PlanData;
        for (const t of plan.tasks) {
          if (t.id === id) t.status = status;
          for (const st of t.subtasks ?? []) if (st.id === id) st.status = status;
        }
        return { ...prev, plan };
      });
      try {
        const res = await fetch('/api/studio/dev-board/task-status', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ id, status }),
        });
        const d = (await res.json()) as { ok?: boolean; error?: string; updatedAt?: string };
        if (!res.ok || !d.ok) throw new Error(d.error ?? `HTTP ${res.status}`);
        const updatedAt = d.updatedAt;
        if (updatedAt) {
          setData((prev) => (prev?.plan ? { ...prev, plan: { ...prev.plan, updatedAt } } : prev));
        }
      } catch (err) {
        setWriteErr(err instanceof Error ? err.message : '状态写回失败');
        void load(); // 失败回滚到真源
      }
    },
    [load],
  );

  const counters = useMemo(() => {
    const plan = data?.plan;
    const tasks = plan?.tasks ?? [];
    const all: Array<{ status: string }> = [];
    for (const t of tasks) {
      all.push({ status: t.status });
      for (const st of t.subtasks ?? []) all.push({ status: st.status });
    }
    const live = data?.live;
    const problems = live?.problems ?? [];
    return {
      待做: all.filter((t) => t.status === '待做').length,
      在做: all.filter((t) => t.status === '在做').length,
      待验证: all.filter((t) => t.status === '待验证').length,
      阻塞: all.filter((t) => t.status === '阻塞').length,
      已完成: all.filter((t) => t.status === '已完成').length,
      待复核章: problems.filter((p) => p.kind === '待复核').length,
      未处理涌现: live?.pendingEmergences ?? 0,
    };
  }, [data]);
  const sectionNumbers = useMemo(() => numberBoardSections(boardGroups), [boardGroups]);

  const saveSearchHistory = (next: string[]) => {
    setSearchHistory(next);
    try {
      window.localStorage.setItem(SEARCH_HISTORY_KEY, JSON.stringify(next));
    } catch {
      /* localStorage 不可用只在本次会话生效 */
    }
  };
  const rememberSearch = (term: string) => {
    const low = term.toLowerCase();
    const next = [term, ...searchHistory.filter((x) => x.toLowerCase() !== low)].slice(0, SEARCH_HISTORY_MAX);
    saveSearchHistory(next);
  };
  const submitSearch = () => {
    const term = searchDraft.trim();
    if (!term) {
      setSearchApplied('');
      setSearchHits(null);
      return;
    }
    rememberSearch(term);
    setSearchApplied(term);
  };
  const removeSearchHistory = (term: string) => {
    const low = term.toLowerCase();
    saveSearchHistory(searchHistory.filter((x) => x.toLowerCase() !== low));
  };
  const clearSearchHistory = () => {
    saveSearchHistory([]);
    try {
      window.localStorage.removeItem(SEARCH_HISTORY_KEY);
    } catch {
      /* ignore */
    }
  };
  const totalSections = boardGroups.reduce((n, g) => n + g.length, 0);

  if (error) {
    return (
      <div style={{ background: PAPER, padding: 40 }}>
        <div className="ydb-list" style={{ maxWidth: 560, margin: '0 auto' }}>
          <p style={{ color: '#a83a2a', fontSize: 14 }}>开发面板加载失败：{error}</p>
        </div>
      </div>
    );
  }
  if (!data || !data.plan) {
    return (
      <div style={{ background: PAPER, padding: 40 }}>
        <div className="ydb-list" style={{ maxWidth: 560, margin: '0 auto' }}>
          <p style={{ color: '#5d5e63', fontSize: 14 }}>开发面板真源（ledger/dev_plan.json）加载中或缺失…</p>
        </div>
      </div>
    );
  }

  const plan = data.plan;
  const live = data.live;
  // 主列表只放未完成：已完成的整块移进「历史」；子任务完成的不再挂在父任务下面。
  const activeTasks = plan.tasks
    .filter((task) => task.status !== '已完成')
    .map((task) => {
      const subs = task.subtasks ?? [];
      return {
        ...task,
        subtasks: subs.filter((st) => st.status !== '已完成'),
        doneSubtaskCount: subs.filter((st) => st.status === '已完成').length,
      };
    });
  const historyTasks = plan.tasks.filter((task) => task.status === '已完成');
  const historySubtasks = plan.tasks
    .filter((task) => task.status !== '已完成')
    .flatMap((task) =>
      (task.subtasks ?? [])
        .filter((st) => st.status === '已完成')
        .map((st) => ({ parent: task, sub: st })),
    );
  const historyCount = historyTasks.length + historySubtasks.length;
  const taskCounts = {
    active: activeTasks.reduce((n, task) => n + 1 + (task.subtasks?.length ?? 0), 0),
    history: historyCount,
  };

  const renderTaskCard = (task: PlanTask & { doneSubtaskCount?: number }) => (
    <div key={task.id} className="ydb-list" style={{ boxShadow: 'none', border: '1px solid #e1e1dd', padding: 18, marginTop: 12 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
        <span style={{ fontFamily: 'monospace', fontSize: 12, color: '#5d5e63' }}>{task.id}</span>
        {task.kind ? (
          <span style={{ fontSize: 11, color: '#8a8b90', border: '1px solid #e1e1dd', borderRadius: 4, padding: '1px 5px' }}>
            {task.kind}
          </span>
        ) : null}
        <strong style={{ fontSize: 14, color: '#17181b', flex: 1 }}>{task.title}</strong>
        <StatusSelect id={task.id} status={task.status} onWrite={writeStatus} />
      </div>
      <p style={{ marginTop: 8, fontSize: 12, color: '#5d5e63' }}>{task.detail}</p>
      {task.doneWhen ? (
        <p style={{ marginTop: 4, fontSize: 12, color: '#2c2d31' }}>
          <strong>完成标准：</strong>
          {task.doneWhen}
        </p>
      ) : null}
      {(task.subtasks ?? []).map((st) => (
        <div
          key={st.id}
          style={{ marginLeft: 28, marginTop: 10, padding: 14, background: '#f9f9f7', borderRadius: 10 }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <span style={{ fontFamily: 'monospace', fontSize: 12, color: '#5d5e63' }}>{st.id}</span>
            {st.kind ? (
              <span style={{ fontSize: 11, color: '#8a8b90', border: '1px solid #e1e1dd', borderRadius: 4, padding: '1px 5px' }}>
                {st.kind}
              </span>
            ) : null}
            <span style={{ fontSize: 13, color: '#17181b', flex: 1 }}>{st.title}</span>
            <StatusSelect id={st.id} status={st.status} onWrite={writeStatus} />
          </div>
          <p style={{ marginTop: 6, fontSize: 12, color: '#5d5e63' }}>{st.detail}</p>
          {st.doneWhen ? (
            <p style={{ marginTop: 4, fontSize: 12, color: '#2c2d31' }}>
              <strong>完成标准：</strong>
              {st.doneWhen}
            </p>
          ) : null}
        </div>
      ))}
      {task.doneSubtaskCount ? (
        <p style={{ marginTop: 10, fontSize: 12, color: '#2e6b3a' }}>
          ✓ 已有 {task.doneSubtaskCount} 个子任务完成，已收进「历史」。
        </p>
      ) : null}
    </div>
  );

  const labelFor = (id: BoardSectionId) => `${sectionNumbers[id] ?? ''} ${SECTION_TITLES[id]}`.trim();
  const headHandlers = (id: BoardSectionId) => ({
    onPointerDown: (e: React.PointerEvent<HTMLDivElement>) => beginSectionDrag(id, e),
    onNumberDoubleClick: () => startNumberEdit(id),
  });

  const enterOverview = () => {
    const board = boardRef.current;
    if (!board) return;
    const width = board.scrollWidth;
    const height = board.scrollHeight;
    const availW = Math.max(200, window.innerWidth - 16);
    const availH = Math.max(160, window.innerHeight - 57 - 16);
    const scale = Math.min(1, availW / Math.max(1, width), availH / Math.max(1, height));
    scrollBeforeOverviewRef.current = board.scrollLeft;
    wasOverviewRef.current = true;
    pendingCenterRef.current = null;
    setOverviewTransform({ width, height, scale });
    board.scrollLeft = 0;
  };

  const exitOverview = (centerId?: BoardSectionId) => {
    pendingCenterRef.current = centerId ?? null;
    setOverviewTransform(null);
  };

  const startNumberEdit = (id: BoardSectionId) => {
    editCancelRef.current = false;
    setNumDraft(sectionNumbers[id] ?? '');
    setEditingNumId(id);
  };

  const finishNumberEdit = (id: BoardSectionId) => {
    if (editCancelRef.current) {
      editCancelRef.current = false;
      setEditingNumId(null);
      return;
    }
    const raw = numDraft;
    setEditingNumId(null);
    if (!raw.trim() || raw.trim() === (sectionNumbers[id] ?? '')) return;
    const nextGroups = moveBoardSectionByNumber(boardGroups, id, raw);
    if (JSON.stringify(nextGroups) === JSON.stringify(boardGroups)) {
      setToast('编号无效或超出范围（可用：3 或 2.1）');
      return;
    }
    setBoardGroups(nextGroups);
    setToast(`已按编号移动：${labelFor(id)}`);
  };

  const numberNodeFor = (id: BoardSectionId): React.ReactNode =>
    editingNumId === id ? (
      <input
        aria-label={`区块编号 ${id}`}
        autoFocus
        value={numDraft}
        onChange={(e) => setNumDraft(e.target.value)}
        onFocus={(e) => e.currentTarget.select()}
        onBlur={() => finishNumberEdit(id)}
        onPointerDown={(e) => e.stopPropagation()}
        onKeyDown={(e) => {
          if (e.key === 'Enter') {
            e.preventDefault();
            e.currentTarget.blur();
          } else if (e.key === 'Escape') {
            e.preventDefault();
            editCancelRef.current = true;
            e.currentTarget.blur();
          }
        }}
        style={{
          width: 88,
          fontSize: 26,
          fontWeight: 700,
          color: '#17181b',
          border: '1px solid #c6c6c0',
          borderRadius: 6,
          padding: '0 4px',
        }}
      />
    ) : (
      sectionNumbers[id]
    );

  const computeDropFeedback = (
    clientX: number,
    clientY: number,
    draggedId: BoardSectionId,
  ): DropFeedback | null => {
    const candidates = Array.from(document.querySelectorAll<HTMLElement>('[data-board-section]')).filter(
      (el) => el.dataset.boardSection && el.dataset.boardSection !== draggedId,
    );
    let targetEl: HTMLElement | null = null;
    let targetRect: DOMRect | null = null;
    let best = Infinity;
    let insideFound = false;
    for (const el of candidates) {
      const r = el.getBoundingClientRect();
      if (clientX >= r.left && clientX <= r.right && clientY >= r.top && clientY <= r.bottom) {
        targetEl = el;
        targetRect = r;
        insideFound = true;
        break;
      }
      const dx = Math.max(r.left - clientX, 0, clientX - r.right);
      const dy = Math.max(r.top - clientY, 0, clientY - r.bottom);
      const dist = Math.hypot(dx, dy);
      if (dist < best) {
        best = dist;
        targetEl = el;
        targetRect = r;
      }
    }
    if (!targetEl || !targetRect) return null;
    // 不在任何区块矩形里：只在贴近边缘时吸附（列间 24px 空隙也接得住），远处松手＝取消。
    if (!insideFound && best > DROP_SNAP_PX) return null;

    const targetId = targetEl.dataset.boardSection as BoardSectionId;
    const mode = computeBoardDropMode(
      clientX - targetRect.left,
      clientY - targetRect.top,
      targetRect.width,
      targetRect.height,
    );
    let line: DropFeedback['line'];
    if (mode === 'group-before' || mode === 'group-after') {
      const col = targetEl.closest<HTMLElement>('.ydb-col');
      const cr = (col ?? targetEl).getBoundingClientRect();
      line = {
        left: mode === 'group-before' ? cr.left - 14 : cr.right + 10,
        top: cr.top,
        width: 4,
        height: cr.height,
      };
    } else if (mode === 'before') {
      line = { left: targetRect.left, top: targetRect.top - 14, width: targetRect.width, height: 4 };
    } else {
      line = { left: targetRect.left, top: targetRect.bottom + 10, width: targetRect.width, height: 4 };
    }

    const targetLabel = `${sectionNumbers[targetId] ?? ''} ${SECTION_TITLES[targetId]}`.trim();
    const hint = `松开：${labelFor(draggedId)} ${describeBoardDrop(targetLabel, mode)}`;
    return { targetId, mode, hint, line };
  };

  const beginSectionDrag = (id: BoardSectionId, e: React.PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    const origin = e.target as HTMLElement;
    if (origin.closest('[data-section-num], button, input, select, textarea, a, label')) return;
    const startX = e.clientX;
    const startY = e.clientY;
    let started = false;
    // 上一次拖拽若还挂着监听（例如抬手事件丢了），先把它清掉。
    dragCleanupRef.current?.();

    const cleanup = () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
      window.removeEventListener('pointercancel', onCancel);
      document.body.style.userSelect = '';
      setDragId(null);
      setDropFeedback(null);
      if (dragCleanupRef.current === cleanup) dragCleanupRef.current = null;
    };
    const onMove = (ev: PointerEvent) => {
      if (!started) {
        if (Math.hypot(ev.clientX - startX, ev.clientY - startY) < 6) return;
        started = true;
        document.body.style.userSelect = 'none';
        setDragId(id);
      }
      ev.preventDefault();
      setDropFeedback(computeDropFeedback(ev.clientX, ev.clientY, id));
    };
    const onUp = (ev: PointerEvent) => {
      const fb = started ? computeDropFeedback(ev.clientX, ev.clientY, id) : null;
      cleanup();
      if (!fb) {
        if (started) setToast('已取消：没有拖到区块上');
        return;
      }
      setBoardGroups((prev) => moveBoardSection(prev, id, fb.targetId, fb.mode));
      setToast(`已移动：${labelFor(id)} ${describeBoardDrop(
        `${sectionNumbers[fb.targetId] ?? ''} ${SECTION_TITLES[fb.targetId]}`.trim(),
        fb.mode,
      )}`);
    };
    const onCancel = () => cleanup();

    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
    window.addEventListener('pointercancel', onCancel);
    dragCleanupRef.current = cleanup;
  };

  const handleBoardDoubleClick = (e: React.MouseEvent<HTMLDivElement>) => {
    if ((e.target as HTMLElement).closest('[data-board-section]')) return;
    if (overviewTransform) exitOverview();
    else enterOverview();
  };

  const handleBoardClick = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!overviewTransform) return;
    const sectionEl = (e.target as HTMLElement).closest<HTMLElement>('[data-board-section]');
    if (!sectionEl) return;
    exitOverview(sectionEl.dataset.boardSection as BoardSectionId);
  };

  const resetBoardLayout = () => {
    if (overviewTransform) setOverviewTransform(null);
    setBoardGroups(defaultBoardGroups());
    setToast('区块布局已恢复默认');
  };

  const sectionBody = (id: BoardSectionId): React.ReactNode => {
    switch (id) {
      case 'overview':
        return (
          <>
            <ColumnCard>
              <ColumnHead num={numberNodeFor('overview')} en="Overview" title="系统开发状态" {...headHandlers('overview')} />
              <p>
                <strong>用途：</strong>
                {plan.overview.purpose}
              </p>
              <p>
                <strong>范围：</strong>
                {plan.overview.scope}
              </p>
              <p>
                <strong>当前状态：</strong>
                {plan.overview.currentStatus}
              </p>
              <p style={{ color: '#5d5e63', fontSize: 12 }}>
                更新时间：{formatLocalDateTime(plan.updatedAt)} · 内部决策参考 · 以机检与作者验收为准
              </p>
            </ColumnCard>
            <ColumnCard>
              <div className="ydb-counters">
                {Object.entries(counters).map(([label, value]) => (
                  <div key={label} style={{ textAlign: 'center', minWidth: 72 }}>
                    <div style={{ fontSize: 26, fontWeight: 700, color: '#17181b', lineHeight: 1.1 }}>{value}</div>
                    <div style={{ fontSize: 12, color: '#5d5e63', marginTop: 2 }}>{label}</div>
                  </div>
                ))}
              </div>
              <div style={{ marginTop: 14, display: 'flex', flexWrap: 'wrap', gap: 10 }}>
                {plan.statusLegend.map((l) => (
                  <span key={l.status} style={{ fontSize: 12, color: '#5d5e63' }}>
                    <StatusPill status={l.status} />＝{l.meaning}
                  </span>
                ))}
              </div>
            </ColumnCard>
            <ColumnCard>
              <h4>运行监控（活数据）</h4>
              <p style={{ color: '#5d5e63', fontSize: 12 }}>
                当前阵容：{live.profileName}（{MODE_LABEL[live.mode] ?? live.mode}·{live.workMode === 'standalone' ? '独立' : '协作'}）｜上次运行：
                {live.lastRun?.runId
                  ? `${live.lastRun.runId}（${live.lastRun.status}）`
                  : live.recentRuns[0]?.run_id
                    ? `${live.recentRuns[0].run_id}（${live.recentRuns[0].verdict ?? '—'}，最近证据包）`
                    : '无记录'}
              </p>
              {live.problems.length === 0 ? (
                <p style={{ color: '#2e6b3a' }}>当前无告警：最近运行无失败、无降级、无待复核。</p>
              ) : (
                live.problems.map((p, i) => (
                  <p key={i} style={{ marginBottom: 6 }}>
                    <StatusPill status={p.kind} /> <span style={{ color: '#2c2d31' }}>{p.text}</span>
                    {p.ref ? <span style={{ color: '#9a9a9f', fontSize: 12 }}>（{p.ref}）</span> : null}
                  </p>
                ))
              )}
              <div style={{ marginTop: 10 }}>
                {live.recentRuns.map((r) => (
                  <div key={r.run_id} style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4, fontSize: 12, color: '#5d5e63' }}>
                    <StatusPill status={r.verdict ?? '—'} />
                    <span style={{ fontFamily: 'monospace' }}>{r.run_id}</span>
                    <span>第 {r.chapter} 章</span>
                  </div>
                ))}
              </div>
            </ColumnCard>
          </>
        );
      case 'tasks':
        return (
          <>
            <ColumnCard>
              <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 12 }}>
                <ColumnHead num={numberNodeFor('tasks')} en="Tasks" title="任务树" {...headHandlers('tasks')} />
                <div
                  role="tablist"
                  aria-label="任务范围"
                  style={{ display: 'inline-flex', gap: 4, padding: 3, background: '#f5f5f3', borderRadius: 9, border: '1px solid #e1e1dd', flexShrink: 0 }}
                >
                  {([
                    { key: 'active' as const, label: `未完成 ${taskCounts.active}` },
                    { key: 'history' as const, label: `历史 ${taskCounts.history}` },
                  ]).map((it) => (
                    <button
                      key={it.key}
                      type="button"
                      role="tab"
                      aria-selected={taskView === it.key}
                      onClick={() => setTaskView(it.key)}
                      style={{
                        cursor: 'pointer',
                        border: 'none',
                        borderRadius: 6,
                        padding: '5px 10px',
                        fontSize: 12,
                        fontWeight: 600,
                        background: taskView === it.key ? '#17181b' : 'transparent',
                        color: taskView === it.key ? '#fff' : '#5d5e63',
                      }}
                    >
                      {it.label}
                    </button>
                  ))}
                </div>
              </div>
              <p style={{ color: '#5d5e63', fontSize: 12 }}>
                状态在页上直接改，写回真源 ledger/dev_plan.json。待验证＝代码/产物已出、还差验收；只有「已完成」才进历史。
              </p>
              {taskView === 'active' ? (
                activeTasks.length === 0 ? (
                  <p style={{ color: '#5d5e63', fontSize: 13 }}>没有未完成任务。</p>
                ) : (
                  activeTasks.map(renderTaskCard)
                )
              ) : historyCount === 0 ? (
                <p style={{ color: '#5d5e63', fontSize: 13 }}>还没有已完成任务。验收通过后，把状态改成「已完成」就会收进这里。</p>
              ) : (
                <>
                  {historyTasks.map(renderTaskCard)}
                  {historySubtasks.length > 0 ? (
                    <p style={{ marginTop: 16, fontSize: 12, color: '#5d5e63' }}>已完成子任务</p>
                  ) : null}
                  {historySubtasks.map(({ parent, sub }) => (
                    <div
                      key={sub.id}
                      className="ydb-list"
                      style={{ boxShadow: 'none', border: '1px solid #e1e1dd', padding: 18, marginTop: 12 }}
                    >
                      <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                        <span style={{ fontFamily: 'monospace', fontSize: 12, color: '#5d5e63' }}>{sub.id}</span>
                        <span style={{ fontSize: 13, color: '#17181b', flex: 1 }}>{sub.title}</span>
                        <StatusSelect id={sub.id} status={sub.status} onWrite={writeStatus} />
                      </div>
                      <p style={{ marginTop: 6, fontSize: 12, color: '#5d5e63' }}>{sub.detail}</p>
                      <p style={{ marginTop: 4, fontSize: 11, color: '#8a8b90' }}>
                        {parent.id} {parent.title}
                      </p>
                    </div>
                  ))}
                </>
              )}
              {writeErr ? <p style={{ color: '#a83a2a', fontSize: 13 }}>写回失败：{writeErr}</p> : null}
            </ColumnCard>
          </>
        );
      case 'principles':
        return (
          <>
            <ColumnCard>
              <ColumnHead num={numberNodeFor('principles')} en="Principles" title="写作系统红线" {...headHandlers('principles')} />
              <p style={{ color: '#5d5e63', fontSize: 12 }}>这些原则优先于任何模型配置与迭代速度。</p>
              {plan.principles.map((p) => (
                <div key={p.title} style={{ marginTop: 14, paddingTop: 12, borderTop: '1px solid #ebebe8' }}>
                  <strong style={{ fontSize: 13, color: '#17181b' }}>{p.title}</strong>
                  <p style={{ marginTop: 4 }}>{p.detail}</p>
                </div>
              ))}
            </ColumnCard>
          </>
        );
      case 'framework':
        return (
          <>
            <ColumnCard>
              <ColumnHead num={numberNodeFor('framework')} en="Framework" title="技术选型" {...headHandlers('framework')} />
              <p style={{ color: '#5d5e63', fontSize: 12 }}>优先复用已验证组件，不为单点需求引新栈。</p>
              <MiniTable
                head={['层级', '方案', '用途', '状态']}
                rows={plan.framework.map((f) => [
                  <strong key="l" style={{ whiteSpace: 'nowrap' }}>{f.layer}</strong>,
                  f.solution,
                  f.usage,
                  <StatusPill key="s" status={f.status} />,
                ])}
              />
            </ColumnCard>
          </>
        );
      case 'qc':
        return (
          <>
            <ColumnCard>
              <ColumnHead num={numberNodeFor('qc')} en="QC" title="验收与质控" {...headHandlers('qc')} />
              <p style={{ color: '#5d5e63', fontSize: 12 }}>{plan.qc.intro}</p>
              <h4 style={{ marginTop: 16 }}>验收前检查</h4>
              <MiniTable
                head={['检查项', '规则', '未通过时']}
                rows={plan.qc.preflight.map((q) => [q.item, q.rule, <span key="f" style={{ color: '#a35418' }}>{q.fail}</span>])}
              />
              <h4 style={{ marginTop: 16 }}>交付纪律</h4>
              <MiniTable head={['纪律项', '规则', '留证']} rows={plan.qc.inline.map((q) => [q.item, q.rule, q.record])} />
              <h4 style={{ marginTop: 16 }}>有效性判定</h4>
              <MiniTable head={['判定项', '规则', '处理']} rows={plan.qc.validity.map((q) => [q.item, q.rule, q.handle])} />
            </ColumnCard>
          </>
        );
      case 'plan':
        return (
          <>
            <ColumnCard>
              <ColumnHead num={numberNodeFor('plan')} en="Plan" title="阶段与里程碑" {...headHandlers('plan')} />
              <p style={{ color: '#5d5e63', fontSize: 12 }}>先定写手阵容，再谈连写；每一步以小说产出为准绳。</p>
              <MiniTable
                head={['阶段', '内容', '时间']}
                rows={plan.plan.phases.map((p) => [
                  <strong key="s" style={{ whiteSpace: 'nowrap' }}>{p.stage}</strong>,
                  <span key="t">
                    <strong style={{ color: '#17181b' }}>{p.title}</strong>
                    <span style={{ display: 'block', color: '#5d5e63', fontSize: 12, marginTop: 2 }}>{p.detail}</span>
                  </span>,
                  <span key="m" style={{ whiteSpace: 'nowrap', color: '#5d5e63' }}>{p.time}</span>,
                ])}
              />
              <h4 style={{ marginTop: 16 }}>里程碑</h4>
              <MiniTable
                head={['里程碑', '交付物', '验收标准', '状态']}
                rows={plan.plan.milestones.map((m) => [
                  <strong key="i" style={{ fontFamily: 'monospace', fontSize: 12 }}>{m.id}</strong>,
                  m.deliverable,
                  m.acceptance,
                  <StatusPill key="s" status={m.status} />,
                ])}
              />
            </ColumnCard>
          </>
        );
      case 'risks':
        return (
          <>
            <ColumnCard>
              <ColumnHead num={numberNodeFor('risks')} en="Risks" title="风险与红线" {...headHandlers('risks')} />
              <p>
                <strong>技术风险：</strong>
                {plan.risks.tech}
              </p>
              <p>
                <strong>依赖风险：</strong>
                {plan.risks.deps}
              </p>
              <p>
                <strong>红线提醒：</strong>
                {plan.risks.redlines}
              </p>
            </ColumnCard>
          </>
        );
      case 'diary':
        return (
          <ColumnCard>
            <ColumnHead num={numberNodeFor('diary')} en="Diary" title="开发日记" {...headHandlers('diary')} />
            <p className="ydb-diary-motto">写给自己看的。</p>
            <div className="ydb-diary-list">
              {(plan.diary?.entries ?? []).map((entry, i) => (
                <article key={i} className="ydb-diary-entry">
                  <div className="ydb-diary-date">{entry.date}</div>
                  {entry.paragraphs.map((paragraph, j) => (
                    <p key={j} className="ydb-diary-text">{paragraph}</p>
                  ))}
                  {entry.meta ? <div className="ydb-diary-meta">{entry.meta}</div> : null}
                </article>
              ))}
              {(plan.diary?.entries ?? []).length === 0 ? (
                <p style={{ color: '#8a8a86', fontSize: 13 }}>还没有日记。</p>
              ) : null}
            </div>
          </ColumnCard>
        );
      default:
        return null;
    }
  };

  return (
    <div className={`ydb-root${overviewTransform ? ' ydb-overview' : ''}`}>
      <style>{`
        /* diary（照元枢开发板的 Day One 式时间线：暖纸、衬线、一条淡竖线） */
        .ydb-diary-motto { font-style: italic; font-family: "Iowan Old Style", "Songti SC", "STSong", "Noto Serif SC", Georgia, serif; color: #8a8a86; margin: 2px 0 4px; }
        .ydb-diary-list { position: relative; margin: 14px 2px 2px; padding-left: 20px; }
        .ydb-diary-list::before { content: ""; position: absolute; left: 5px; top: 8px; bottom: 8px; width: 1px; background: #c9c4b8; opacity: .7; }
        .ydb-diary-entry { position: relative; padding-bottom: 24px; }
        .ydb-diary-entry:last-child { padding-bottom: 2px; }
        .ydb-diary-entry::before { content: ""; position: absolute; left: -19px; top: 5px; width: 9px; height: 9px; border-radius: 50%; background: #17181b; box-shadow: 0 0 0 3px #fbf8f1; }
        .ydb-diary-entry + .ydb-diary-entry::before { background: #fbf8f1; border: 1px solid #c9c4b8; box-sizing: border-box; }
        .ydb-diary-date { font-size: 12.5px; letter-spacing: .06em; color: #8a8a86; font-variant-numeric: tabular-nums; margin-bottom: 8px; }
        .ydb-diary-text { font-family: "Iowan Old Style", "Songti SC", "STSong", "Noto Serif SC", Georgia, serif; font-size: 15px; line-height: 1.9; color: #2a2b2e; }
        .ydb-diary-text + .ydb-diary-text { margin-top: 8px; }
        .ydb-diary-meta { margin-top: 10px; text-align: right; font-size: 11.5px; color: #a5a29a; letter-spacing: .04em; }
        .ydb-root { background: ${PAPER}; min-height: calc(100vh - 57px); padding: 24px 0 0; color: #17181b; }
        .ydb-root.ydb-overview { overflow-x: hidden; }
        .ydb-board { display: flex; gap: 24px; overflow-x: auto; padding: 24px 17.5vw 40px; align-items: flex-start; scroll-snap-type: x mandatory; }
        .ydb-col { flex: 0 0 65vw; display: flex; flex-direction: column; gap: 24px; scroll-snap-align: center; }
        .ydb-sec { display: flex; flex-direction: column; gap: 24px; }
        .ydb-sec.ydb-sec-dragging { opacity: .6; outline: 2px solid #17181b; border-radius: 12px; }
        .ydb-sec.ydb-sec-drop-target { outline: 3px dashed #3a6570; outline-offset: -3px; border-radius: 12px; }
        .ydb-overview .ydb-sec { cursor: pointer; outline: 1px solid #d5d5d0; border-radius: 12px; }
        .ydb-overview .ydb-sec > * { pointer-events: none; }
        .ydb-list { background: #fff; border-radius: 12px; box-shadow: 0 1px 3px rgba(0,0,0,.08); padding: 24px; }
        .ydb-counters { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 12px; }
        .ydb-list h4 { margin: 0 0 10px; font-size: 14px; font-weight: 700; color: #17181b; }
        .ydb-list p { margin: 0 0 8px; font-size: 13px; line-height: 1.7; color: #2c2d31; }
        .ydb-table { width: 100%; border-collapse: collapse; font-size: 13px; text-align: left; }
        .ydb-table th { border-bottom: 1px solid #e1e1dd; padding: 6px 8px; color: #5d5e63; font-weight: 600; white-space: nowrap; }
        .ydb-table td { border-bottom: 1px solid #ebebe8; padding: 8px; vertical-align: top; color: #2c2d31; line-height: 1.6; }
        .ydb-drop-line { position: fixed; background: #17181b; border-radius: 2px; z-index: 9998; pointer-events: none; box-shadow: 0 0 0 2px rgba(255,255,255,.8); }
        .ydb-drag-hint { position: fixed; top: 64px; left: 50%; transform: translateX(-50%); z-index: 9999; background: #17181b; color: #f5f5f3; padding: 8px 14px; border-radius: 999px; font-size: 12.5px; font-weight: 500; box-shadow: 0 6px 20px rgba(0,0,0,.2); pointer-events: none; white-space: nowrap; }
        .ydb-toast { position: fixed; left: 50%; bottom: 28px; transform: translateX(-50%); z-index: 9999; background: #17181b; color: #f5f5f3; padding: 9px 16px; border-radius: 999px; font-size: 13px; font-weight: 500; pointer-events: none; }
        .ydb-overview-note { position: fixed; top: 64px; left: 50%; transform: translateX(-50%); z-index: 60; background: #17181b; color: #f5f5f3; padding: 6px 14px; border-radius: 999px; font-size: 12px; pointer-events: none; }
                .ydb-toolbar { display: flex; justify-content: flex-end; gap: 6px; padding: 16px 17.5vw 0; }
        @media (max-width: 900px) { .ydb-toolbar { padding: 12px 5vw 0; } }
        .ydb-board { position: relative; }
        .ydb-search { position: absolute; left: 24px; top: 24px; z-index: 2; width: clamp(140px, 14vw, 220px); font-size: 13px; line-height: 1.6; color: #5d5e63; }
        .ydb-search-count { margin: 0 0 7px; font-size: 12.5px; line-height: 1.6; color: #5d5e63; }
        .ydb-search-form { display: flex; align-items: stretch; }
        .ydb-search-input { flex: 1 1 auto; min-width: 0; width: 100%; height: 32px; padding: 0 8px; border: 1px solid #c6c6c0; border-radius: 8px; background: #fff; color: #17181b; font: inherit; font-size: 12.5px; }
        .ydb-search-input::placeholder { color: #5d5e63; opacity: .72; }
        .ydb-search-input:focus, .ydb-search-input:focus-visible { outline: none; border-color: #c6c6c0; }
        .ydb-search-hist { margin-top: 10px; padding-top: 8px; border-top: 1px solid #e1e1dd; }
        .ydb-search-hist-head { display: flex; justify-content: flex-end; align-items: center; font-size: 12px; color: #5d5e63; }
        .ydb-search-clearh { border: 0; background: none; padding: 0; font: inherit; font-size: 11.5px; color: #5d5e63; text-decoration: underline; text-underline-offset: 2px; cursor: pointer; }
        .ydb-search-chips { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 7px; }
        .ydb-search-chipwrap { position: relative; display: inline-flex; max-width: 100%; }
        .ydb-search-chip { max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; border: 1px solid #e1e1dd; border-radius: 999px; padding: 3px 9px; background: rgba(58,101,112,.07); color: #3a6570; font: inherit; font-size: 12px; text-align: left; cursor: pointer; }
        .ydb-search-chip:hover { background: rgba(58,101,112,.16); }
        .ydb-search-chipx { position: absolute; top: -9px; right: -6px; z-index: 1; width: 16px; height: 16px; padding: 0; line-height: 16px; border: 0; border-radius: 0; background: transparent; box-shadow: none; color: #5d5e63; font: inherit; font-size: 14px; text-align: center; cursor: pointer; opacity: 0; visibility: hidden; transition: opacity .12s ease; }
        .ydb-search-chipwrap:hover .ydb-search-chipx, .ydb-search-chipwrap:focus-within .ydb-search-chipx { opacity: 1; visibility: visible; }
        .ydb-search-chipx:hover { color: #a83a2a; }
        .ydb-search-chipx:focus-visible, .ydb-search-chip:focus-visible, .ydb-search-clearh:focus-visible { outline: 2px solid #3a6570; outline-offset: 2px; }
        .ydb-search-none { font-size: 12px; color: #5d5e63; }
        .ydb-nohit { flex: 0 0 65vw; padding: 24px 26px; margin: 0; border: 1px dashed #c6c6c0; border-radius: 12px; background: rgba(255,255,255,.56); font-size: 15px; line-height: 1.8; color: #5d5e63; }
        .ydb-board.ydb-no-hits { overflow: visible; min-height: 320px; }
        @media (max-width: 960px) { .ydb-board { scroll-snap-type: none; padding-left: 5vw; padding-right: 5vw; } .ydb-search { position: static; width: auto; margin: 0 0 18px; } .ydb-board > .ydb-search { flex: 0 0 88vw; } .ydb-nohit { flex-basis: 88vw; } }
        @media (max-width: 900px) { .ydb-counters { grid-template-columns: repeat(4, minmax(0, 1fr)); } .ydb-col { flex-basis: 88vw; } .ydb-board { padding: 24px 5vw 40px; } }
      `}</style>

      <div className="ydb-toolbar">
        <button
          type="button"
          onClick={() => (overviewTransform ? exitOverview() : enterOverview())}
          style={{ cursor: 'pointer', border: '1px solid #c6c6c0', borderRadius: 8, background: '#fff', padding: '5px 10px', fontSize: 12, color: '#2c2d31' }}
        >
          {overviewTransform ? '退出全览' : '全览'}
        </button>
        <button
          type="button"
          onClick={resetBoardLayout}
          style={{ cursor: 'pointer', border: '1px solid #c6c6c0', borderRadius: 8, background: '#fff', padding: '5px 10px', fontSize: 12, color: '#5d5e63' }}
        >
          恢复默认
        </button>
      </div>
      {overviewTransform ? <div className="ydb-overview-note">全览 · 点任一区块回到它 · Esc 退出</div> : null}

      <div
        className={`ydb-board${searchApplied && searchHits && searchHits.size === 0 ? ' ydb-no-hits' : ''}`}
        ref={boardRef}
        onDoubleClick={handleBoardDoubleClick}
        onClick={handleBoardClick}
        style={
          overviewTransform
            ? {
                width: overviewTransform.width,
                height: overviewTransform.height * overviewTransform.scale,
                transform: `scale(${overviewTransform.scale})`,
                transformOrigin: 'top left',
                overflow: 'visible',
                scrollSnapType: 'none',
              }
            : undefined
        }
      >
        <aside className="ydb-search" role="search" aria-label="过滤开发面板">
          <p className="ydb-search-count" aria-live="polite">命中 {searchHits ? searchHits.size : totalSections} / {totalSections} 张卡</p>
          <form className="ydb-search-form" onSubmit={(e) => { e.preventDefault(); submitSearch(); }}>
            <input
              className="ydb-search-input"
              type="search"
              autoComplete="off"
              aria-label="搜索开发面板内容"
              placeholder="关键词，如 M1 / 许可 / FAIL"
              value={searchDraft}
              onChange={(e) => setSearchDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Escape' && e.currentTarget.value) {
                  e.preventDefault();
                  e.stopPropagation();
                  setSearchDraft('');
                  setSearchApplied('');
                  setSearchHits(null);
                }
              }}
            />
          </form>
          <div className="ydb-search-hist">
            <div className="ydb-search-hist-head">
              {searchHistory.length > 0 ? (
                <button type="button" className="ydb-search-clearh" onClick={clearSearchHistory}>清空</button>
              ) : null}
            </div>
            <div className="ydb-search-chips">
              {searchHistory.length === 0 ? <span className="ydb-search-none">搜索会留在这儿，点一下再过滤。</span> : null}
              {searchHistory.map((term) => (
                <span className="ydb-search-chipwrap" key={term}>
                  <button
                    type="button"
                    className="ydb-search-chip"
                    title={`用「${term}」过滤`}
                    onClick={() => { setSearchDraft(term); setSearchApplied(term); }}
                  >
                    {term}
                  </button>
                  <button
                    type="button"
                    className="ydb-search-chipx"
                    title="删掉这条搜索历史"
                    aria-label={`删掉搜索词「${term}」`}
                    onClick={(e) => { e.stopPropagation(); removeSearchHistory(term); }}
                  >
                    ×
                  </button>
                </span>
              ))}
            </div>
          </div>
        </aside>
        {boardGroups.map((group, gi) => {
          const visibleInGroup = searchHits ? group.filter((id) => searchHits.has(id)) : group;
          return (
            <div className="ydb-col" key={gi} style={visibleInGroup.length === 0 ? { display: 'none' } : undefined}>
              {group.map((id) => {
                const hidden = !!searchHits && !searchHits.has(id);
                return (
                  <div
                    key={id}
                    data-board-section={id}
                    className={`ydb-sec${dragId === id ? ' ydb-sec-dragging' : ''}${dropFeedback?.targetId === id ? ' ydb-sec-drop-target' : ''}`}
                    style={hidden ? { display: 'none' } : undefined}
                  >
                    {sectionBody(id)}
                  </div>
                );
              })}
            </div>
          );
        })}
        {searchApplied && searchHits && searchHits.size === 0 ? (
          <div className="ydb-nohit">没有匹配的面板。换一个关键词，或清掉输入框里的词。</div>
        ) : null}
      </div>
      {dropFeedback ? (
        <div
          className="ydb-drop-line"
          style={{
            left: dropFeedback.line.left,
            top: dropFeedback.line.top,
            width: dropFeedback.line.width,
            height: dropFeedback.line.height,
          }}
        />
      ) : null}
      {dragId && dropFeedback ? <div className="ydb-drag-hint">{dropFeedback.hint}</div> : null}
      {toast ? <div className="ydb-toast">{toast}</div> : null}
    </div>
  );
};
