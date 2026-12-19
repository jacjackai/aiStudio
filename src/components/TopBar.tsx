import React from 'react';
import { Download } from 'lucide-react';
import type { ProjectSummary, TabKey } from '../types';
import { CellSelect } from './CellSelect';

// 选择器末项「新建项目」的值：与 App.tsx 同一个约定
export const NEW_PROJECT_OPTION = '__new_project__';

interface TopBarProps {
  activeTab: TabKey;
  onSelectTab: (tab: TabKey) => void;
  onExportNotes: () => void;
  annotatedCount: number;
  projects: ProjectSummary[];
  currentProjectDir: string | null;
  onSwitchProject: (dir: string) => void;
}

const NAV_ITEMS: Array<{ key: TabKey; label: string }> = [
  { key: 'overview', label: '项目总览' },
  { key: 'dev', label: '开发面板' },
  { key: 'ideas', label: '想法池' },
  { key: 'github', label: 'GitHub' },
  { key: 'studio', label: '创作工作台' },
  { key: 'characters', label: '人物档案' },
  { key: 'reader', label: '逐章审阅' },
  { key: 'docs', label: '文档与流程' },
  { key: 'settings', label: '系统配置' },
];

export const TopBar: React.FC<TopBarProps> = ({
  activeTab,
  onSelectTab,
  onExportNotes,
  annotatedCount,
  projects,
  currentProjectDir,
  onSwitchProject,
}) => {
  return (
    <header className="border-b border-slate-200 bg-white">
      <div className="mx-auto flex max-w-[1280px] items-center justify-between gap-4 px-4 py-3 sm:gap-8 sm:px-6">
        <a
          href="#overview"
          onClick={(e) => {
            e.preventDefault();
            onSelectTab('overview');
          }}
          className="shrink-0 whitespace-nowrap text-lg font-bold tracking-tight text-slate-900 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#1E40AF]"
        >
          GPT Novel
        </a>

        <nav
          aria-label="主导航"
          className="hidden items-center gap-4 lg:flex xl:gap-6"
        >
          {NAV_ITEMS.map((item) => {
            const isActive = activeTab === item.key;
            return (
              <button
                key={item.key}
                type="button"
                onClick={() => onSelectTab(item.key)}
                aria-current={isActive ? 'page' : undefined}
                className={`shrink-0 cursor-pointer whitespace-nowrap border-b-2 py-1 text-sm font-medium transition-colors duration-150 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#1E40AF] ${
                  isActive
                    ? 'border-[#1E40AF] text-[#1E40AF]'
                    : 'border-transparent text-slate-600 hover:text-slate-900'
                }`}
              >
                {item.label}
              </button>
            );
          })}
        </nav>

        <div className="flex shrink-0 items-center gap-2">
          {/* 当前项目：顶栏常驻，切到哪一页都看得见现在是哪本书。
              认不出当前项目时（盘上不止一本书、本机设置缺失或指向已删的书）选择器照常在、显示「请选择项目…」并描蓝边——作者在这里选一本 */}
          {projects.length > 0 && (
            <CellSelect
              ariaLabel="当前项目"
              value={currentProjectDir ?? ''}
              options={[
                ...(currentProjectDir ? [] : [{ value: '', label: '请选择项目…' }]),
                ...projects.map((p) => ({ value: p.dir, label: `${p.code} ${p.title}` })),
                { value: NEW_PROJECT_OPTION, label: '＋ 新建项目…' },
              ]}
              onChange={onSwitchProject}
              className="w-44 shrink-0 sm:w-52"
              triggerClassName={`flex w-full cursor-pointer items-center justify-between gap-1 rounded-lg border bg-white px-2.5 py-1.5 text-left text-xs hover:bg-slate-50 focus:outline-none focus:border-[#1E40AF] ${
                currentProjectDir ? 'border-slate-200 text-slate-900' : 'border-[#1E40AF] font-medium text-[#1E40AF]'
              }`}
            />
          )}
          <button
            type="button"
            onClick={onExportNotes}
            aria-label={`导出审阅批注（已批注 ${annotatedCount} 章）`}
            className="inline-flex shrink-0 cursor-pointer items-center gap-2 whitespace-nowrap rounded-lg bg-[#1E40AF] px-4 py-2 text-xs font-medium text-white transition-colors duration-150 hover:bg-[#1E3A8A] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#1E40AF]"
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            <span>导出批注</span>
          </button>
        </div>
      </div>

      <nav
        aria-label="移动端主导航"
        className="flex items-center justify-between gap-1 overflow-x-auto border-t border-slate-100 px-3 py-1.5 lg:hidden"
      >
        {NAV_ITEMS.map((item) => {
          const isActive = activeTab === item.key;
          return (
            <button
              key={item.key}
              type="button"
              onClick={() => onSelectTab(item.key)}
              aria-current={isActive ? 'page' : undefined}
              className={`shrink-0 cursor-pointer whitespace-nowrap border-b-2 px-1 py-1 text-[11px] font-medium transition-colors duration-150 ${
                isActive
                  ? 'border-[#1E40AF] text-[#1E40AF]'
                  : 'border-transparent text-slate-600 hover:text-slate-900'
              }`}
            >
              {item.label}
            </button>
          );
        })}
      </nav>
    </header>
  );
};
