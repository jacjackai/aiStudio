import React, { useMemo, useState } from 'react';
import { Search, X } from 'lucide-react';
import type { CharacterItem } from '../types';
import { MarkdownView } from './MarkdownView';

interface CharactersPanelProps {
  characters: CharacterItem[];
  loading: boolean;
  error: string | null;
  onRetry: () => void;
}

type TierFilter = 'all' | 'core' | 'stage-a' | 'later';

const FILTER_OPTIONS: Array<{ key: TierFilter; label: string }> = [
  { key: 'all', label: '全部档案' },
  { key: 'core', label: '第一卷核心' },
  { key: 'stage-a', label: '白水镇阶段池' },
  { key: 'later', label: '后续卷规划池' },
];

export const CharactersPanel: React.FC<CharactersPanelProps> = ({
  characters,
  loading,
  error,
  onRetry,
}) => {
  const [query, setQuery] = useState('');
  const [tierFilter, setTierFilter] = useState<TierFilter>('all');
  const [selectedId, setSelectedId] = useState<string>('孙可可');

  const availableFilters = useMemo(() => {
    const hasCore = characters.some((c) => c.tier === 'core');
    const hasStageA = characters.some((c) => c.tier === 'stage-a');
    const hasLater = characters.some((c) =>
      ['stage-b', 'stage-c', 'stage-d', 'stage-e', 'other'].includes(c.tier),
    );
    return FILTER_OPTIONS.filter((opt) => {
      if (opt.key === 'all') return true;
      if (opt.key === 'core') return hasCore;
      if (opt.key === 'stage-a') return hasStageA;
      return hasLater;
    });
  }, [characters]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return characters.filter((item) => {
      if (tierFilter === 'core' && item.tier !== 'core') return false;
      if (tierFilter === 'stage-a' && item.tier !== 'stage-a') return false;
      if (
        tierFilter === 'later' &&
        !['stage-b', 'stage-c', 'stage-d', 'stage-e', 'other'].includes(
          item.tier,
        )
      ) {
        return false;
      }
      if (!q) return true;
      return (
        item.name.toLowerCase().includes(q) ||
        item.summary.toLowerCase().includes(q) ||
        item.tierLabel.toLowerCase().includes(q)
      );
    });
  }, [characters, query, tierFilter]);

  const activeCharacter = useMemo(() => {
    return (
      filtered.find((c) => c.id === selectedId) ??
      characters.find((c) => c.id === selectedId) ??
      filtered[0] ??
      null
    );
  }, [filtered, characters, selectedId]);

  if (loading) {
    return (
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="h-96 animate-pulse rounded-xl border border-slate-200 bg-white lg:col-span-4" />
        <div className="h-96 animate-pulse rounded-xl border border-slate-200 bg-white lg:col-span-8" />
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
          重新加载人物档案
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 rounded-xl border border-slate-200 bg-white p-4 sm:flex-row sm:items-center sm:p-5">
        <div className="relative w-full sm:max-w-xs">
          <label htmlFor="character-search" className="sr-only">
            搜索人物姓名或设定关键词
          </label>
          <Search
            className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400"
            aria-hidden="true"
          />
          <input
            id="character-search"
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="搜索人物姓名、身份或阶段..."
            className="w-full rounded-lg border border-slate-200 bg-slate-50 py-2 pr-8 pl-9 text-sm text-slate-900 placeholder:text-slate-400 focus:border-[#1E40AF] focus:bg-white focus:outline-none"
          />
          {query && (
            <button
              type="button"
              onClick={() => setQuery('')}
              aria-label="清空人物搜索词"
              className="absolute top-1/2 right-2.5 -translate-y-1/2 cursor-pointer text-slate-400 hover:text-slate-700"
            >
              <X className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          )}
        </div>

        <div
          role="group"
          aria-label="人物分层筛选"
          className="flex flex-wrap items-center gap-1 rounded-lg bg-slate-100 p-1"
        >
          {availableFilters.map((opt) => {
            const active = tierFilter === opt.key;
            return (
              <button
                key={opt.key}
                type="button"
                onClick={() => setTierFilter(opt.key)}
                className={`cursor-pointer whitespace-nowrap rounded-md px-3 py-1.5 text-xs font-medium transition-colors duration-150 ${
                  active
                    ? 'bg-white text-slate-900 shadow-sm'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                {opt.label}
              </button>
            );
          })}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <aside className="rounded-xl border border-slate-200 bg-white lg:col-span-4">
          <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3 text-xs text-slate-500">
            <span>人物列表</span>
            <span className="font-mono tabular-nums">
              {filtered.length} / {characters.length}
            </span>
          </div>

          {filtered.length === 0 ? (
            <div className="p-8 text-center">
              <p className="text-sm text-slate-600">
                没有匹配“{query}”的人物档案
              </p>
              <button
                type="button"
                onClick={() => {
                  setQuery('');
                  setTierFilter('all');
                }}
                className="mt-3 cursor-pointer rounded-lg border border-slate-200 px-3.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                重置筛选条件
              </button>
            </div>
          ) : (
            <ul className="max-h-[68vh] divide-y divide-slate-100 overflow-y-auto">
              {filtered.map((char) => {
                const isSelected = activeCharacter?.id === char.id;
                return (
                  <li key={char.id}>
                    <button
                      type="button"
                      onClick={() => setSelectedId(char.id)}
                      aria-label={`查看人物 ${char.name}`}
                      className={`w-full cursor-pointer px-4 py-3 text-left transition-colors duration-150 ${
                        isSelected
                          ? 'bg-slate-50'
                          : 'bg-white hover:bg-slate-50/70'
                      }`}
                    >
                      <div className="flex items-baseline justify-between gap-2">
                        <span
                          className={`text-sm font-semibold ${
                            isSelected ? 'text-[#1E40AF]' : 'text-slate-900'
                          }`}
                        >
                          {char.name}
                        </span>
                        <span className="shrink-0 font-mono text-[11px] tabular-nums text-slate-400">
                          {char.lineCount} 行
                        </span>
                      </div>
                      <div className="mt-1 flex items-center gap-1.5 text-xs text-slate-500">
                        <span>{char.tierLabel}</span>
                      </div>
                      <p className="mt-1 line-clamp-1 text-xs text-slate-600">
                        {char.summary}
                      </p>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </aside>

        <section className="rounded-xl border border-slate-200 bg-white p-6 sm:p-8 lg:col-span-8">
          {activeCharacter ? (
            <div>
              <div className="mb-6 flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-4">
                <div>
                  <div className="flex items-center gap-2 text-xs text-slate-500">
                    <span>{activeCharacter.tierLabel}</span>
                    <span aria-hidden="true">·</span>
                    <span className="font-mono">
                      projects/001_空心纪元/characters/{activeCharacter.filename}
                    </span>
                  </div>
                </div>
                <span className="font-mono text-xs tabular-nums text-slate-500">
                  {activeCharacter.lineCount} 行
                </span>
              </div>
              <MarkdownView content={activeCharacter.content} />
            </div>
          ) : (
            <div className="py-16 text-center text-sm text-slate-500">
              从左侧选择人物以查看全量档案
            </div>
          )}
        </section>
      </div>
    </div>
  );
};
