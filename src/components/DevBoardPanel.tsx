import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { formatLocalDateTime, TASK_STATUSES } from '../lib/devBoardLogic';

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

function ColumnHead({ num, en, title }: { num: string; en: string; title: string }) {
  return (
    <div style={{ marginBottom: 20 }}>
      <div
        style={{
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

  const load = useCallback(async () => {
    try {
      const res = await fetch('/api/studio/dev-board');
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setData((await res.json()) as DevBoardData);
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

  return (
    <div className="ydb-root">
      <style>{`
        .ydb-root { background: ${PAPER}; min-height: calc(100vh - 57px); padding: 24px 0 0; color: #17181b; }
        .ydb-board { display: flex; gap: 24px; overflow-x: auto; padding: 24px 17.5vw 40px; align-items: flex-start; scroll-snap-type: x mandatory; }
        .ydb-col { flex: 0 0 65vw; display: flex; flex-direction: column; gap: 24px; scroll-snap-align: center; }
        .ydb-list { background: #fff; border-radius: 12px; box-shadow: 0 1px 3px rgba(0,0,0,.08); padding: 24px; }
        .ydb-counters { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 12px; }
        .ydb-list h4 { margin: 0 0 10px; font-size: 14px; font-weight: 700; color: #17181b; }
        .ydb-list p { margin: 0 0 8px; font-size: 13px; line-height: 1.7; color: #2c2d31; }
        .ydb-table { width: 100%; border-collapse: collapse; font-size: 13px; text-align: left; }
        .ydb-table th { border-bottom: 1px solid #e1e1dd; padding: 6px 8px; color: #5d5e63; font-weight: 600; white-space: nowrap; }
        .ydb-table td { border-bottom: 1px solid #ebebe8; padding: 8px; vertical-align: top; color: #2c2d31; line-height: 1.6; }
        .ydb-hint { position: fixed; top: 60px; left: 50%; transform: translateX(-50%); z-index: 40; background: #17181b; color: #f5f5f3; padding: 6px 14px; border-radius: 999px; font-size: 12px; }
        @media (max-width: 900px) { .ydb-counters { grid-template-columns: repeat(4, minmax(0, 1fr)); } .ydb-col { flex-basis: 88vw; } .ydb-board { padding: 24px 5vw 40px; } }
      `}</style>
      <div className="ydb-hint">左右滑动或按 ← → 翻看板 · 任务状态可直接改（写回 ledger/dev_plan.json）</div>

      <div className="ydb-board" ref={boardRef}>
        {/* 01 Overview */}
        <div className="ydb-col">
          <ColumnCard>
            <ColumnHead num="01" en="Overview" title="系统开发状态" />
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
        </div>

        {/* 02 Tasks */}
        <div className="ydb-col">
          <ColumnCard>
            <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 12 }}>
              <ColumnHead num="02" en="Tasks" title="任务树" />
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
        </div>

        {/* 03 Principles */}
        <div className="ydb-col">
          <ColumnCard>
            <ColumnHead num="03" en="Principles" title="写作系统红线" />
            <p style={{ color: '#5d5e63', fontSize: 12 }}>这些原则优先于任何模型配置与迭代速度。</p>
            {plan.principles.map((p) => (
              <div key={p.title} style={{ marginTop: 14, paddingTop: 12, borderTop: '1px solid #ebebe8' }}>
                <strong style={{ fontSize: 13, color: '#17181b' }}>{p.title}</strong>
                <p style={{ marginTop: 4 }}>{p.detail}</p>
              </div>
            ))}
          </ColumnCard>
        </div>

        {/* 04 Framework */}
        <div className="ydb-col">
          <ColumnCard>
            <ColumnHead num="04" en="Framework" title="技术选型" />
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
        </div>

        {/* 05 QC */}
        <div className="ydb-col">
          <ColumnCard>
            <ColumnHead num="05" en="QC" title="验收与质控" />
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
        </div>

        {/* 06 Plan */}
        <div className="ydb-col">
          <ColumnCard>
            <ColumnHead num="06" en="Plan" title="阶段与里程碑" />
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
        </div>

        {/* 07 Risks */}
        <div className="ydb-col">
          <ColumnCard>
            <ColumnHead num="07" en="Risks" title="风险与红线" />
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
        </div>
      </div>
    </div>
  );
};
