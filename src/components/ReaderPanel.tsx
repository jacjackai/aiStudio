import React, { useEffect, useState } from 'react';
import {
  ChevronLeft,
  ChevronRight,
  Copy,
  Check,
  Trash2,
} from 'lucide-react';
import type { ChapterItem } from '../types';
import { MarkdownView } from './MarkdownView';

interface ReaderPanelProps {
  chapters: ChapterItem[];
  archivedNotice: string;
  loading: boolean;
  error: string | null;
  onRetry: () => void;
  notes: Record<string, string>;
  onChangeNote: (chapterKey: string, value: string) => void;
  onCopyAllNotes: () => Promise<boolean>;
}

export const ReaderPanel: React.FC<ReaderPanelProps> = ({
  chapters,
  archivedNotice,
  loading,
  error,
  onRetry,
  notes,
  onChangeNote,
  onCopyAllNotes,
}) => {
  const [currentIndex, setCurrentIndex] = useState(0);
  const [autoInsertLine, setAutoInsertLine] = useState(true);
  const [confirmClear, setConfirmClear] = useState(false);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    setConfirmClear(false);
  }, [currentIndex]);

  useEffect(() => {
    const handleKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (
        target &&
        ['TEXTAREA', 'INPUT', 'SELECT'].includes(target.tagName)
      ) {
        return;
      }
      if (e.key === 'ArrowLeft') {
        setCurrentIndex((prev) => Math.max(0, prev - 1));
      } else if (e.key === 'ArrowRight') {
        setCurrentIndex((prev) =>
          Math.min(Math.max(0, chapters.length - 1), prev + 1),
        );
      }
    };
    window.addEventListener('keydown', handleKey);
    return () => window.removeEventListener('keydown', handleKey);
  }, [chapters.length]);

  if (loading) {
    return (
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="h-[520px] animate-pulse rounded-xl border border-slate-200 bg-white lg:col-span-8" />
        <div className="h-[360px] animate-pulse rounded-xl border border-slate-200 bg-white lg:col-span-4" />
      </div>
    );
  }

  if (error) {
    return (
      <div className="rounded-xl border border-red-200 bg-white p-8 text-center">
        <p className="text-sm font-medium text-red-700">{error}</p>
        <button
          type="button"
          onClick={onRetry}
          className="mt-4 cursor-pointer rounded-lg border border-slate-200 px-4 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
        >
          重新加载章节
        </button>
      </div>
    );
  }

  if (chapters.length === 0) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-12 text-center text-sm text-slate-600">
        当前工作区未检测到可审阅的章节数据。
      </div>
    );
  }

  const chapter = chapters[currentIndex] ?? chapters[0];
  const noteKey = String(chapter.n);
  const currentNote = notes[noteKey] ?? '';

  const handleLineClick = (lineNumber: number) => {
    if (!autoInsertLine) return;
    const trimmed = currentNote.replace(/\s*$/, '');
    const nextValue = (trimmed ? `${trimmed}\n` : '') + `L${lineNumber}　`;
    onChangeNote(noteKey, nextValue);
  };

  const handleCopy = async () => {
    const ok = await onCopyAllNotes();
    if (ok) {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    }
  };

  return (
    <div className="space-y-6">
      {archivedNotice && (
        <div className="rounded-xl border border-amber-200 bg-amber-50/70 px-4 py-3 text-xs leading-6 text-amber-900">
          {archivedNotice}
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3">
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={currentIndex === 0}
            onClick={() => setCurrentIndex((i) => Math.max(0, i - 1))}
            aria-label="上一章"
            className="inline-flex cursor-pointer items-center gap-1 whitespace-nowrap rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40"
          >
            <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
            <span>上一章</span>
          </button>

          <label htmlFor="chapter-select" className="sr-only">
            选择要阅读的章节
          </label>
          <select
            id="chapter-select"
            value={currentIndex}
            onChange={(e) => setCurrentIndex(Number(e.target.value))}
            className="max-w-xs rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-800 focus:border-[#1E40AF] focus:bg-white focus:outline-none"
          >
            {chapters.map((ch, idx) => (
              <option key={ch.n} value={idx}>
                {ch.label} · {ch.title}
                {notes[String(ch.n)]?.trim() ? ' [已批注]' : ''}
              </option>
            ))}
          </select>

          <button
            type="button"
            disabled={currentIndex >= chapters.length - 1}
            onClick={() =>
              setCurrentIndex((i) => Math.min(chapters.length - 1, i + 1))
            }
            aria-label="下一章"
            className="inline-flex cursor-pointer items-center gap-1 whitespace-nowrap rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40"
          >
            <span>下一章</span>
            <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </div>

        <div className="flex items-center gap-3 text-xs text-slate-500">
          <span className="font-mono tabular-nums">
            第 {currentIndex + 1} / {chapters.length} 篇
          </span>
          <button
            type="button"
            onClick={handleCopy}
            className="inline-flex cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            {copied ? (
              <>
                <Check className="h-3.5 w-3.5 text-emerald-600" aria-hidden="true" />
                <span>已复制全部批注</span>
              </>
            ) : (
              <>
                <Copy className="h-3.5 w-3.5" aria-hidden="true" />
                <span>复制全部批注</span>
              </>
            )}
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-12">
        <article className="rounded-xl border border-slate-200 bg-white p-6 sm:p-10 lg:col-span-8">
          <header className="mb-8 border-b border-slate-200 pb-5">
            <h1 className="font-serif text-2xl font-bold tracking-tight text-slate-900">
              {chapter.title}
            </h1>
            <div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-slate-500">
              <span className="font-mono tabular-nums">
                去空白 {chapter.chars} 字
              </span>
              <span aria-hidden="true">·</span>
              <span className="font-mono tabular-nums">
                {chapter.paras} 段 / {chapter.lines} 行
              </span>
              <span aria-hidden="true">·</span>
              <span>来源 {chapter.author}</span>
              <span aria-hidden="true">·</span>
              <span>状态 {chapter.verified}</span>
            </div>
          </header>

          <div className="space-y-4 font-serif text-[16.5px] leading-[1.95] text-slate-800">
            {chapter.paras_data.map((para) => (
              <div
                key={para.line}
                className="group relative flex items-baseline gap-3"
              >
                <button
                  type="button"
                  onClick={() => handleLineClick(para.line)}
                  title={`点击插入 L${para.line} 到本章批注`}
                  aria-label={`插入行号 L${para.line} 到批注`}
                  className="w-10 shrink-0 cursor-pointer text-right font-mono text-[11px] tabular-nums text-slate-400 transition-colors hover:text-[#1E40AF] hover:underline"
                >
                  L{para.line}
                </button>
                <p className="flex-1">
                  {para.line === 1
                    ? para.text.replace(/^#\s+/, '')
                    : para.text}
                </p>
              </div>
            ))}
          </div>
        </article>

        <aside className="space-y-5 lg:sticky lg:top-6 lg:col-span-4">
          <section className="rounded-xl border border-slate-200 bg-white p-5">
            <div className="mb-3 flex items-center justify-between">
              <label
                htmlFor="chapter-note-input"
                className="text-sm font-semibold text-slate-900"
              >
                本章批注
              </label>
              <span className="font-mono text-xs tabular-nums text-slate-400">
                {currentNote.trim().length} 字
              </span>
            </div>

            <textarea
              id="chapter-note-input"
              rows={8}
              value={currentNote}
              onChange={(e) => onChangeNote(noteKey, e.target.value)}
              placeholder="写下这一章的审读意见。点击左侧行号（如 L15）可自动插入定位前缀..."
              className="w-full resize-y rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm leading-6 text-slate-900 placeholder:text-slate-400 focus:border-[#1E40AF] focus:bg-white focus:outline-none"
            />

            <div className="mt-3 flex items-center justify-between gap-2">
              <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-600">
                <input
                  type="checkbox"
                  checked={autoInsertLine}
                  onChange={(e) => setAutoInsertLine(e.target.checked)}
                  className="h-3.5 w-3.5 accent-[#1E40AF]"
                />
                <span>点击行号自动插入</span>
              </label>

              {currentNote.length > 0 && !confirmClear && (
                <button
                  type="button"
                  onClick={() => setConfirmClear(true)}
                  className="inline-flex cursor-pointer items-center gap-1 text-xs text-slate-500 hover:text-red-600"
                >
                  <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>清空本章</span>
                </button>
              )}

              {confirmClear && (
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      onChangeNote(noteKey, '');
                      setConfirmClear(false);
                    }}
                    className="cursor-pointer rounded bg-red-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-red-700"
                  >
                    确认清空
                  </button>
                  <button
                    type="button"
                    onClick={() => setConfirmClear(false)}
                    className="cursor-pointer rounded border border-slate-200 px-2.5 py-1 text-xs text-slate-600 hover:bg-slate-50"
                  >
                    取消
                  </button>
                </div>
              )}
            </div>

            <p className="mt-3 text-xs leading-5 text-slate-500">
              批注保存在当前浏览器的本地存储中，可随时通过顶部“导出批注”保存为 Markdown 文件。
            </p>
          </section>

          <section className="rounded-xl border border-slate-200 bg-white p-5">
            <details>
              <summary className="cursor-pointer text-sm font-semibold text-slate-900">
                章节卡与规划依据对照
              </summary>
              <div className="mt-4 max-h-96 overflow-y-auto border-t border-slate-200 pt-4">
                <MarkdownView content={chapter.card} />
              </div>
            </details>
          </section>

          <section className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-xs leading-5 text-slate-600">
            <div>
              文本路径：<span className="font-mono">{chapter.path}</span>
            </div>
            <div className="mt-1">
              卡面路径：<span className="font-mono">{chapter.card_path}</span>
            </div>
          </section>
        </aside>
      </div>
    </div>
  );
};
