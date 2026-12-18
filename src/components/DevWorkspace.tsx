import React, { useState } from 'react';
import { DevBoardPanel } from './DevBoardPanel';
import { DevIdeasPanel } from './DevIdeasPanel';
import { GitHubIssuesPanel } from './GitHubIssuesPanel';

type DevView = 'tasks' | 'ideas' | 'github';

const VIEWS: Array<{ key: DevView; label: string }> = [
  { key: 'tasks', label: '任务板' },
  { key: 'ideas', label: '想法池' },
  { key: 'github', label: 'GitHub' },
];

/**
 * 开发面板的三个子页：任务板（未完成 / 历史）、想法池、GitHub 消息站。
 * 顶层导航保持不变——「开发面板」进去再切。
 */
export const DevWorkspace: React.FC = () => {
  const [view, setView] = useState<DevView>('tasks');
  return (
    <div className="min-h-screen bg-[#f5f5f3]">
      <div className="border-b border-[#e1e1dd] bg-[#fafaf8]">
        <div className="mx-auto flex max-w-[1280px] items-center gap-1 overflow-x-auto px-4 sm:px-6">
          <span className="mr-3 shrink-0 text-xs font-semibold uppercase tracking-[0.16em] text-[#8a8b90]">开发</span>
          <div role="tablist" aria-label="开发面板子页" className="flex items-center gap-1">
            {VIEWS.map((it) => {
              const active = view === it.key;
              return (
                <button
                  key={it.key}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => setView(it.key)}
                  className={`shrink-0 cursor-pointer border-b-2 px-3 py-2.5 text-sm font-medium transition-colors ${
                    active
                      ? 'border-[#1E40AF] text-[#1E40AF]'
                      : 'border-transparent text-[#5d5e63] hover:text-[#17181b]'
                  }`}
                >
                  {it.label}
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {view === 'tasks' && <DevBoardPanel />}
      {view === 'ideas' && <DevIdeasPanel />}
      {view === 'github' && <GitHubIssuesPanel />}
    </div>
  );
};