import React, { useCallback, useEffect, useState } from 'react';
import { formatLocalDateTime } from '../lib/devBoardLogic';

interface GhIssue {
  number: number;
  tag: string;
  title: string;
  summary: string;
  url: string;
  labels: string[];
  comments: number;
  updatedAt: string;
  createdAt: string;
}

interface GhIssuesData {
  ok: boolean;
  repo: string;
  fetchedAt: string;
  count: number;
  issues: GhIssue[];
  error?: string;
}

/**
 * GitHub 消息站（只读）：只显示 open issue 数量、每条一句话描述与原文链接。
 * 服务端读 gh issue list；读取失败必须显示失败，不能显示成 0 条。
 */
export const GitHubIssuesPanel: React.FC = () => {
  const [data, setData] = useState<GhIssuesData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch('/api/studio/github-issues');
      const d = (await res.json()) as GhIssuesData;
      if (!res.ok || !d.ok) throw new Error(d.error ?? `HTTP ${res.status}`);
      setData(d);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : '加载失败');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="min-h-[calc(100vh-57px)] bg-[#f5f5f3] px-4 py-8 sm:px-6">
      <div className="mx-auto max-w-[1000px]">
        <div className="text-xs font-semibold uppercase tracking-[0.18em] text-[#3a6570]">GitHub</div>
        <div className="mt-1 flex flex-wrap items-baseline gap-3">
          <h1 className="text-3xl font-bold tracking-tight text-[#17181b]">Open issues</h1>
          {data && !error ? (
            <span className="text-sm text-[#5d5e63]">
              <strong className="text-lg text-[#17181b]">{data.count}</strong> 条未关闭
            </span>
          ) : null}
          <button
            type="button"
            onClick={() => void load()}
            disabled={loading}
            className="ml-auto cursor-pointer rounded-lg border border-[#c6c6c0] bg-white px-3 py-1.5 text-xs font-medium text-[#2c2d31] disabled:opacity-50"
          >
            {loading ? '刷新中…' : '刷新'}
          </button>
        </div>
        <p className="mt-2 text-sm leading-6 text-[#5d5e63]">
          AI 协作的留言站，只读。看下面的数量和一句话描述就够了；想读全文就点那条的链接。
        </p>

        {error ? (
          <div className="mt-6 rounded-xl border border-[#efc8bd] bg-white p-5 text-sm leading-6 text-[#a83a2a]">
            GitHub 读取失败（这不是 0 条）：{error}
            <button type="button" onClick={() => void load()} className="ml-3 cursor-pointer underline">
              再试一次
            </button>
          </div>
        ) : !data ? (
          <p className="mt-6 text-sm text-[#5d5e63]">正在读取 GitHub…</p>
        ) : data.issues.length === 0 ? (
          <div className="mt-6 rounded-xl border border-dashed border-[#d8d8d2] bg-white p-8 text-center text-sm text-[#8a8b90]">
            没有 open issue。
          </div>
        ) : (
          <ul className="mt-5 space-y-3">
            {data.issues.map((issue) => (
              <li key={issue.number}>
                <a
                  href={issue.url}
                  target="_blank"
                  rel="noreferrer"
                  className="block rounded-xl bg-white p-4 shadow-[0_1px_3px_rgba(0,0,0,0.08)] transition-shadow hover:shadow-[0_3px_10px_rgba(0,0,0,0.12)]"
                >
                  <div className="flex flex-wrap items-center gap-2">
                    {issue.tag ? (
                      <span className="rounded-full bg-[#e3edef] px-2.5 py-0.5 text-xs font-semibold text-[#3a6570]">
                        {issue.tag}
                      </span>
                    ) : null}
                    <span className="font-mono text-xs text-[#8a8b90]">#{issue.number}</span>
                    {issue.labels.map((label) => (
                      <span key={label} className="rounded-full bg-[#f1f1ee] px-2 py-0.5 text-xs text-[#5d5e63]">
                        {label}
                      </span>
                    ))}
                    <span className="ml-auto text-xs text-[#5d5e63]">查看原 issue ↗</span>
                  </div>
                  <h2 className="mt-2 text-base font-bold leading-6 text-[#17181b]">{issue.title || '（无标题）'}</h2>
                  {issue.summary ? (
                    <p className="mt-1 text-sm leading-6 text-[#5d5e63]">{issue.summary}</p>
                  ) : (
                    <p className="mt-1 text-sm leading-6 text-[#8a8b90]">（正文为空）</p>
                  )}
                  <div className="mt-2 text-xs text-[#8a8b90]">
                    {issue.comments} 条评论
                    {issue.updatedAt ? ` · 更新于 ${formatLocalDateTime(issue.updatedAt)}` : ''}
                  </div>
                </a>
              </li>
            ))}
          </ul>
        )}

        {data && !error && data.fetchedAt ? (
          <p className="mt-4 text-xs text-[#8a8b90]">
            数据抓取于 {formatLocalDateTime(data.fetchedAt)} · {data.repo} · 只显示 open issue
          </p>
        ) : null}
      </div>
    </div>
  );
};