import React from 'react';
import { ArrowRight, BookOpen, FileText, GitBranch, Users } from 'lucide-react';
import type { TabKey, WorkspaceSummary } from '../types';
import { MarkdownView } from './MarkdownView';

interface OverviewPanelProps {
  workspace: WorkspaceSummary;
  onNavigate: (tab: TabKey, docPath?: string) => void;
}

export const OverviewPanel: React.FC<OverviewPanelProps> = ({
  workspace,
  onNavigate,
}) => {
  const { pipelineConfig, counts } = workspace;

  return (
    <div className="space-y-8">
      <section className="rounded-xl border border-slate-200 bg-white p-6 sm:p-8">
        <div className="flex flex-col justify-between gap-6 lg:flex-row lg:items-end">
          <div className="max-w-2xl space-y-3">
            <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
              <span>项目 {workspace.projectCode}</span>
              <span aria-hidden="true">·</span>
              <span>{workspace.genre}</span>
              <span aria-hidden="true">·</span>
              <span>{workspace.era}</span>
            </div>
            <h1 className="text-balance text-2xl font-bold tracking-tight text-slate-900 sm:text-3xl">
              {workspace.projectTitle} 创作与审阅工作台
            </h1>
            <p className="text-sm leading-6 text-slate-600">
              直接读取本地仓库的权威项目状态、核心人物档案、第一卷现行正文章节与协作流程文档，所有数据与仓库文件实时保持一致。
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={() => onNavigate('studio')}
              className="inline-flex cursor-pointer items-center gap-2 whitespace-nowrap rounded-lg bg-[#1E40AF] px-4 py-2.5 text-sm font-medium text-white transition-colors duration-150 hover:bg-[#1E3A8A] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#1E40AF]"
            >
              <FileText className="h-4 w-4" aria-hidden="true" />
              <span>打开创作工作台</span>
            </button>
            <button
              type="button"
              onClick={() => onNavigate('reader')}
              className="inline-flex cursor-pointer items-center gap-2 whitespace-nowrap rounded-lg border border-slate-200 bg-white px-4 py-2.5 text-sm font-medium text-slate-700 transition-colors duration-150 hover:border-slate-300 hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#1E40AF]"
            >
              <BookOpen className="h-4 w-4" aria-hidden="true" />
              <span>逐章审阅台</span>
            </button>
            <button
              type="button"
              onClick={() => onNavigate('characters')}
              className="inline-flex cursor-pointer items-center gap-2 whitespace-nowrap rounded-lg border border-slate-200 bg-white px-4 py-2.5 text-sm font-medium text-slate-700 transition-colors duration-150 hover:border-slate-300 hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#1E40AF]"
            >
              <Users className="h-4 w-4" aria-hidden="true" />
              <span>人物档案</span>
            </button>
          </div>
        </div>

        <div className="mt-8 grid grid-cols-2 gap-4 border-t border-slate-200 pt-6 lg:grid-cols-4">
          <div className="space-y-1">
            <div className="text-xs text-slate-500">人物全量卡</div>
            <div className="font-mono text-2xl font-semibold tabular-nums text-slate-900">
              {counts.characters}
            </div>
          </div>
          <div className="space-y-1">
            <div className="text-xs text-slate-500">现行正文章节</div>
            <div className="font-mono text-2xl font-semibold tabular-nums text-slate-900">
              {counts.archivedChapters}
            </div>
          </div>
          <div className="space-y-1">
            <div className="text-xs text-slate-500">系统写作与协作技能</div>
            <div className="font-mono text-2xl font-semibold tabular-nums text-slate-900">
              {counts.skills}
            </div>
          </div>
          <div className="space-y-1">
            <div className="text-xs text-slate-500">单章字数机检范围</div>
            <div className="font-mono text-2xl font-semibold tabular-nums text-slate-900">
              {pipelineConfig.char_min ?? 2000}–{pipelineConfig.char_max ?? 5200}
            </div>
          </div>
        </div>
      </section>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <section className="rounded-xl border border-slate-200 bg-white p-6 lg:col-span-2">
          <div className="mb-4 flex items-center justify-between gap-4 border-b border-slate-200 pb-3">
            <h2 className="text-base font-semibold text-slate-900">
              项目权威状态声明 (STATUS.md)
            </h2>
            <button
              type="button"
              onClick={() =>
                onNavigate('docs', 'projects/001_空心纪元/outline/第一卷规划.md')
              }
              className="inline-flex shrink-0 cursor-pointer items-center gap-1 whitespace-nowrap text-xs font-medium text-[#1E40AF] hover:underline"
            >
              <span>查看第一卷规划</span>
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </div>
          <MarkdownView content={workspace.statusMarkdown} />
        </section>

        <aside className="space-y-6">
          <section className="rounded-xl border border-slate-200 bg-white p-6">
            <h2 className="mb-4 text-base font-semibold text-slate-900">
              管线配置约束
            </h2>
            <dl className="space-y-3 text-xs">
              <div>
                <dt className="text-slate-500">正文目录</dt>
                <dd className="mt-0.5 font-mono text-slate-800">
                  {pipelineConfig.manuscript_dir ?? 'manuscript/第一卷'}
                </dd>
              </div>
              <div>
                <dt className="text-slate-500">章节卡目录</dt>
                <dd className="mt-0.5 font-mono text-slate-800">
                  {pipelineConfig.card_dir ?? 'outline/章节卡'}
                </dd>
              </div>
              <div>
                <dt className="text-slate-500">POV 人物表</dt>
                <dd className="mt-0.5 leading-5 text-slate-800">
                  {pipelineConfig.pov_names ?? '—'}
                </dd>
              </div>
              <div>
                <dt className="text-slate-500">全局禁词</dt>
                <dd className="mt-0.5 font-mono text-slate-800">
                  {pipelineConfig.banned_words
                    ? pipelineConfig.banned_words
                    : '已清空（无普通词禁令）'}
                </dd>
              </div>
            </dl>
          </section>

          <section className="rounded-xl border border-slate-200 bg-white p-6">
            <h2 className="mb-4 text-base font-semibold text-slate-900">
              工作流架构图与快捷入口
            </h2>
            <div className="space-y-2.5">
              {workspace.diagrams.map((diagram) => (
                <a
                  key={diagram.id}
                  href={diagram.url}
                  target="_blank"
                  rel="noreferrer"
                  className="flex items-center justify-between gap-3 rounded-lg border border-slate-200 px-3.5 py-2.5 text-xs font-medium text-slate-700 transition-colors hover:border-[#1E40AF] hover:text-[#1E40AF]"
                >
                  <span className="flex items-center gap-2">
                    <GitBranch className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                    <span>{diagram.title}</span>
                  </span>
                  <ArrowRight className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                </a>
              ))}
              <button
                type="button"
                onClick={() =>
                  onNavigate('docs', 'projects/001_空心纪元/worldbuilding/世界观.md')
                }
                className="flex w-full cursor-pointer items-center justify-between gap-3 rounded-lg border border-slate-200 px-3.5 py-2.5 text-left text-xs font-medium text-slate-700 transition-colors hover:border-[#1E40AF] hover:text-[#1E40AF]"
              >
                <span className="flex items-center gap-2">
                  <FileText className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  <span>打开世界观与三层底盘表</span>
                </span>
                <ArrowRight className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              </button>
            </div>
          </section>
        </aside>
      </div>
    </div>
  );
};
