import React, { useCallback, useEffect, useState } from 'react';
import { formatLocalDateTime } from '../lib/devBoardLogic';

interface Idea {
  id: string;
  text: string;
  createdAt: string;
}

interface IdeasData {
  ok: boolean;
  updatedAt: string;
  note: string;
  ideas: Idea[];
}

/**
 * 想法池：写不出「完成后是什么样」的事项先放这里，不占任务列表。
 * 真源＝ledger/dev_ideas.json；API：GET/POST /api/studio/dev-ideas。
 */
export const DevIdeasPanel: React.FC = () => {
  const [data, setData] = useState<IdeasData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [text, setText] = useState('');
  const [saving, setSaving] = useState(false);
  const [saveErr, setSaveErr] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await fetch('/api/studio/dev-ideas');
      const d = (await res.json()) as IdeasData & { error?: string };
      if (!res.ok || !d.ok) throw new Error(d.error ?? `HTTP ${res.status}`);
      setData(d);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : '加载失败');
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const submit = useCallback(async () => {
    const value = text.trim();
    if (!value || saving) return;
    setSaving(true);
    setSaveErr(null);
    try {
      const res = await fetch('/api/studio/dev-ideas', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: value }),
      });
      const d = (await res.json()) as { ok?: boolean; error?: string };
      if (!res.ok || !d.ok) throw new Error(d.error ?? `HTTP ${res.status}`);
      setText('');
      await load();
    } catch (err) {
      setSaveErr(err instanceof Error ? err.message : '添加失败');
    } finally {
      setSaving(false);
    }
  }, [text, saving, load]);

  return (
    <div className="min-h-[calc(100vh-57px)] bg-[#f5f5f3] px-4 py-8 sm:px-6">
      <div className="mx-auto max-w-[900px]">
        <div className="text-xs font-semibold uppercase tracking-[0.18em] text-[#3a6570]">Ideas</div>
        <div className="mt-1 flex flex-wrap items-baseline gap-3">
          <h1 className="text-3xl font-bold tracking-tight text-[#17181b]">想法池</h1>
          {data ? (
            <span className="rounded-full bg-[#e3edef] px-2.5 py-0.5 text-xs font-semibold text-[#3a6570]">
              {data.ideas.length} 条
            </span>
          ) : null}
        </div>
        <p className="mt-2 text-sm leading-6 text-[#5d5e63]">
          写不出「完成后是什么样」的事，先放这里。等想清楚完成标准，再把它升格成任务 → 任务板。
        </p>
        {data?.note ? <p className="mt-1 text-xs leading-5 text-[#8a8b90]">{data.note}</p> : null}

        <form
          className="mt-6 rounded-xl bg-white p-4 shadow-[0_1px_3px_rgba(0,0,0,0.08)]"
          onSubmit={(e) => {
            e.preventDefault();
            void submit();
          }}
        >
          <label htmlFor="idea-input" className="mb-2 block text-sm font-semibold text-[#17181b]">
            记一个想法
          </label>
          <textarea
            id="idea-input"
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') {
                e.preventDefault();
                void submit();
              }
            }}
            rows={2}
            maxLength={500}
            placeholder="例：要不要给面板加个「复制给 AI 的一句话」按钮？"
            className="w-full resize-y rounded-lg border border-[#c6c6c0] bg-[#fafaf8] px-3 py-2 text-sm leading-6 text-[#17181b] outline-none focus:border-[#3a6570]"
          />
          <div className="mt-2 flex items-center justify-between gap-3">
            <span className="text-xs text-[#8a8b90]">Ctrl / ⌘ + Enter 添加 · 最多 500 字</span>
            <button
              type="submit"
              disabled={!text.trim() || saving}
              className="cursor-pointer rounded-lg bg-[#17181b] px-4 py-2 text-xs font-semibold text-white disabled:cursor-not-allowed disabled:opacity-40"
            >
              {saving ? '添加中…' : '添加到想法池'}
            </button>
          </div>
          {saveErr ? <p className="mt-2 text-xs text-[#a83a2a]">添加失败：{saveErr}</p> : null}
        </form>

        {error ? (
          <div className="mt-5 rounded-xl bg-white p-5 text-sm text-[#a83a2a] shadow-[0_1px_3px_rgba(0,0,0,0.08)]">
            想法池加载失败：{error}
            <button
              type="button"
              onClick={() => void load()}
              className="ml-3 cursor-pointer underline"
            >
              重试
            </button>
          </div>
        ) : !data ? (
          <p className="mt-6 text-sm text-[#5d5e63]">正在加载想法池…</p>
        ) : data.ideas.length === 0 ? (
          <div className="mt-5 rounded-xl border border-dashed border-[#d8d8d2] p-8 text-center text-sm text-[#8a8b90]">
            还没有想法。突然冒出来但还不成形的念头，就写在上面的框里。
          </div>
        ) : (
          <ul className="mt-5 space-y-3">
            {data.ideas.map((idea) => (
              <li key={idea.id} className="rounded-xl bg-white p-4 shadow-[0_1px_3px_rgba(0,0,0,0.08)]">
                <div className="flex items-center gap-2 text-xs text-[#8a8b90]">
                  <span className="font-mono">{idea.id}</span>
                  {idea.createdAt ? <span>· {formatLocalDateTime(idea.createdAt)}</span> : null}
                </div>
                <p className="mt-1 whitespace-pre-wrap text-sm leading-6 text-[#17181b]">{idea.text}</p>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
};