import React, { useCallback, useEffect, useState } from 'react';

// 开发面板：写作系统自身的开发状态与问题所在（活数据；未决问题真源＝ledger/dev_issues.json）。
// 版式参考元枢企划书页（编号区块＋计数卡＋状态 pill），配色随工作台 slate。

interface StepRow {
  stepId: string;
  modelId: string;
  provider: string;
  temperature: number;
  maxTokens: number;
  thinking: string;
  allowThinkingFallback: boolean;
}

interface ProblemRow {
  kind: string;
  text: string;
  ref?: string;
}

interface IssueRow {
  id: string;
  title: string;
  detail: string;
  status: string;
  severity: string;
  owner: string;
  source: string;
}

interface RunRow {
  run_id?: string;
  chapter?: string;
  verdict?: string;
  ts?: string;
  checks?: Record<string, unknown>;
}

interface DevBoardData {
  config: {
    activeWritingProfileId: string;
    profileName: string;
    mode: string;
    workMode: string;
    startChapter: number;
    endChapter: number;
    steps: StepRow[];
  };
  lastRun: { runId: string | null; status: string; currentStage: string; finishedAt: string | null } | null;
  recentRuns: RunRow[];
  pendingEmergences: number;
  problems: ProblemRow[];
  issues: IssueRow[];
  openIssueCount: number;
}

const MODE_LABEL: Record<string, string> = {
  full: '全闭环',
  'card-only': '只出卡',
  'draft-only': '按卡写正文',
};

const SEVERITY_STYLE: Record<string, string> = {
  high: 'bg-red-50 text-red-700 border-red-200',
  medium: 'bg-amber-50 text-amber-700 border-amber-200',
  low: 'bg-slate-50 text-slate-600 border-slate-200',
};

const PROBLEM_STYLE: Record<string, string> = {
  待复核: 'bg-amber-50 text-amber-700 border-amber-200',
  机检失败: 'bg-red-50 text-red-700 border-red-200',
  已暂停: 'bg-amber-50 text-amber-700 border-amber-200',
  运行告警: 'bg-slate-50 text-slate-600 border-slate-200',
};

const VERDICT_STYLE: Record<string, string> = {
  PASS: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  WARN: 'bg-amber-50 text-amber-700 border-amber-200',
  FAIL: 'bg-red-50 text-red-700 border-red-200',
};

const THINKING_LABEL: Record<string, string> = {
  LOW: '关',
  MEDIUM: '中',
  HIGH: '高',
  XHIGH: '极高',
};

export const DevBoardPanel: React.FC = () => {
  const [data, setData] = useState<DevBoardData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [issuesOpen, setIssuesOpen] = useState<Set<string>>(new Set());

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
    const t = setInterval(() => void load(), 10_000);
    return () => clearInterval(t);
  }, [load]);

  const toggleIssue = (id: string) => {
    setIssuesOpen((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  if (error) {
    return (
      <div className="rounded-xl border border-red-200 bg-white p-8 text-center">
        <p className="text-sm text-red-700">开发面板加载失败：{error}</p>
      </div>
    );
  }
  if (!data) {
    return <div className="h-72 animate-pulse rounded-xl border border-slate-200 bg-white" />;
  }

  const needsReviewCount = data.problems.filter((p) => p.kind === '待复核').length;
  const failCount = data.problems.filter((p) => p.kind === '机检失败').length;
  const lastVerdict = data.recentRuns[0]?.verdict ?? '—';

  return (
    <div className="space-y-5">
      {/* 01 计数卡 */}
      <section className="rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
        <h2 className="border-b border-slate-200 pb-3 text-sm font-semibold text-slate-900">
          01 系统状态
        </h2>
        <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-5">
          {[
            { label: '未决问题', value: data.openIssueCount, cls: 'text-slate-900' },
            { label: '待复核章', value: needsReviewCount, cls: needsReviewCount > 0 ? 'text-amber-700' : 'text-emerald-700' },
            { label: '机检失败章', value: failCount, cls: failCount > 0 ? 'text-red-700' : 'text-emerald-700' },
            { label: '未处理涌现', value: data.pendingEmergences, cls: data.pendingEmergences > 0 ? 'text-amber-700' : 'text-emerald-700' },
            { label: '上次运行', value: lastVerdict, cls: lastVerdict === 'PASS' ? 'text-emerald-700' : 'text-amber-700' },
          ].map((card) => (
            <div key={card.label} className="rounded-lg border border-slate-100 bg-slate-50 px-4 py-3">
              <div className={`text-xl font-semibold tabular-nums ${card.cls}`}>{card.value}</div>
              <div className="mt-0.5 text-xs text-slate-500">{card.label}</div>
            </div>
          ))}
        </div>
        <p className="mt-3 text-xs leading-5 text-slate-500">
          当前阵容：<span className="font-medium text-slate-700">{data.config.profileName}</span>（{MODE_LABEL[data.config.mode] ?? data.config.mode}·{data.config.workMode === 'standalone' ? '独立' : '协作'}）
          ｜上次运行：{data.lastRun?.runId ?? '无记录'}（{data.lastRun?.status ?? '—'}）
        </p>
      </section>

      {/* 03 问题所在（灵魂区块，排前） */}
      <section className="rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
        <h2 className="border-b border-slate-200 pb-3 text-sm font-semibold text-slate-900">
          02 问题所在
        </h2>
        {data.problems.length === 0 ? (
          <p className="mt-4 text-sm text-emerald-700">当前无告警：最近运行无失败、无降级、无待复核。</p>
        ) : (
          <ul className="mt-4 space-y-2">
            {data.problems.map((p, i) => (
              <li key={i} className="flex items-start gap-2 text-[13px] leading-5">
                <span className={`mt-0.5 shrink-0 rounded border px-1.5 py-0.5 text-xs ${PROBLEM_STYLE[p.kind] ?? 'border-slate-200 bg-slate-50 text-slate-600'}`}>
                  {p.kind}
                </span>
                <span className="min-w-0 flex-1 text-slate-700">
                  {p.text}
                  {p.ref ? <span className="ml-1 text-xs text-slate-400">（{p.ref}）</span> : null}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* 04 未决问题与已知边界 */}
      <section className="rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
        <h2 className="border-b border-slate-200 pb-3 text-sm font-semibold text-slate-900">
          03 未决问题与已知边界
        </h2>
        <div className="mt-4 overflow-x-auto">
          <table className="w-full border-collapse text-left text-[13px]">
            <thead>
              <tr className="border-b border-slate-200 text-slate-500">
                <th className="w-14 py-2 pr-2 font-medium">编号</th>
                <th className="py-2 pr-2 font-medium">问题</th>
                <th className="w-16 py-2 pr-2 font-medium">严重度</th>
                <th className="w-20 py-2 pr-2 font-medium">归属</th>
                <th className="w-40 py-2 font-medium">出处</th>
              </tr>
            </thead>
            <tbody>
              {data.issues.map((issue) => {
                const open = issuesOpen.has(issue.id);
                return (
                  <tr key={issue.id} className="border-b border-slate-100 align-top">
                    <td className="py-2.5 pr-2 font-mono text-xs text-slate-500">{issue.id}</td>
                    <td className="py-2.5 pr-2 text-slate-700">
                      <button
                        type="button"
                        onClick={() => toggleIssue(issue.id)}
                        className="cursor-pointer text-left hover:text-[#1E40AF]"
                      >
                        {issue.title}
                        {open ? <span className="mt-1 block text-xs leading-5 text-slate-500">{issue.detail}</span> : null}
                      </button>
                    </td>
                    <td className="py-2.5 pr-2">
                      <span className={`rounded border px-1.5 py-0.5 text-xs ${SEVERITY_STYLE[issue.severity] ?? SEVERITY_STYLE.low}`}>
                        {issue.severity === 'high' ? '高' : issue.severity === 'medium' ? '中' : '低'}
                      </span>
                    </td>
                    <td className="py-2.5 pr-2 text-slate-600">{issue.owner}</td>
                    <td className="py-2.5 text-xs text-slate-400">{issue.source}</td>
                  </tr>
                );
              })}
              {data.issues.length === 0 && (
                <tr>
                  <td colSpan={5} className="py-3 text-slate-400">无记录</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* 02 开发状态：阵容与最近运行 */}
      <section className="rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
        <h2 className="border-b border-slate-200 pb-3 text-sm font-semibold text-slate-900">
          04 当前阵容（{data.config.profileName}）
        </h2>
        <div className="mt-4 overflow-x-auto">
          <table className="w-full border-collapse text-left text-[13px]">
            <thead>
              <tr className="border-b border-slate-200 text-slate-500">
                <th className="w-44 py-2 pr-2 font-medium">步骤</th>
                <th className="w-40 py-2 pr-2 font-medium">模型</th>
                <th className="w-16 py-2 pr-2 font-medium">温度</th>
                <th className="w-20 py-2 pr-2 font-medium">预算</th>
                <th className="w-16 py-2 pr-2 font-medium">深度</th>
                <th className="py-2 font-medium">降级重试</th>
              </tr>
            </thead>
            <tbody>
              {data.config.steps.map((s) => (
                <tr key={s.stepId} className="border-b border-slate-100">
                  <td className="py-2 pr-2 font-mono text-xs text-slate-600">{s.stepId}</td>
                  <td className="py-2 pr-2 text-slate-700">{s.modelId}</td>
                  <td className="py-2 pr-2 font-mono tabular-nums text-slate-600">{s.temperature}</td>
                  <td className="py-2 pr-2 font-mono tabular-nums text-slate-600">{s.maxTokens}</td>
                  <td className="py-2 pr-2 text-slate-600">{THINKING_LABEL[s.thinking] ?? s.thinking}</td>
                  <td className={`py-2 ${s.allowThinkingFallback ? 'text-slate-500' : 'text-amber-700'}`}>
                    {s.allowThinkingFallback ? '允许' : '禁止'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <h3 className="mt-5 text-sm font-semibold text-slate-900">最近运行</h3>
        <ul className="mt-2 space-y-1.5">
          {data.recentRuns.map((r) => (
            <li key={r.run_id} className="flex items-center gap-2 text-[13px]">
              <span className={`rounded border px-1.5 py-0.5 text-xs ${VERDICT_STYLE[r.verdict ?? ''] ?? 'border-slate-200 bg-slate-50 text-slate-600'}`}>
                {r.verdict ?? '—'}
              </span>
              <span className="font-mono text-xs text-slate-500">{r.run_id}</span>
              <span className="text-slate-600">第 {r.chapter} 章</span>
              <span className="text-xs text-slate-400">{(r.ts ?? '').replace('T', ' ').slice(0, 19)}</span>
            </li>
          ))}
          {data.recentRuns.length === 0 && <li className="text-slate-400">无记录</li>}
        </ul>
      </section>
    </div>
  );
};
