import React, { useEffect, useState } from 'react';
import {
  ArrowRight,
  BookOpen,
  FileText,
  GitBranch,
  Pencil,
  Save,
  Users,
} from 'lucide-react';
import type { TabKey, TargetWordRange, WorkspaceSummary } from '../types';
import { resolveProjectWordRange } from '../lib/pipelineLogic';
import { CellSelect } from './CellSelect';
import { MarkdownView } from './MarkdownView';

interface OverviewPanelProps {
  workspace: WorkspaceSummary;
  onNavigate: (tab: TabKey, docPath?: string) => void;
  onWorkspaceUpdated?: () => void;
}

export const OverviewPanel: React.FC<OverviewPanelProps> = ({
  workspace,
  onNavigate,
  onWorkspaceUpdated,
}) => {
  const { pipelineConfig, counts } = workspace;
  const currentWordRange = resolveProjectWordRange(
    pipelineConfig.target_word_range,
    '2800-3800',
  );
  const currentMin = pipelineConfig.char_min ?? 2000;
  const currentMax = pipelineConfig.char_max ?? 5200;

  const [editingSpec, setEditingSpec] = useState(false);
  const [draftRange, setDraftRange] = useState<TargetWordRange>(currentWordRange);
  const [draftMin, setDraftMin] = useState(String(currentMin));
  const [draftMax, setDraftMax] = useState(String(currentMax));
  const [draftForbid, setDraftForbid] = useState(
    pipelineConfig.forbid_names ?? '',
  );
  const [draftBanned, setDraftBanned] = useState(
    pipelineConfig.banned_words ?? '',
  );
  const [savingSpec, setSavingSpec] = useState(false);
  const [specNotice, setSpecNotice] = useState<{
    kind: 'ok' | 'err';
    text: string;
  } | null>(null);

  useEffect(() => {
    if (!editingSpec) {
      setDraftRange(
        resolveProjectWordRange(pipelineConfig.target_word_range, '2800-3800'),
      );
      setDraftMin(String(pipelineConfig.char_min ?? 2000));
      setDraftMax(String(pipelineConfig.char_max ?? 5200));
      setDraftForbid(pipelineConfig.forbid_names ?? '');
      setDraftBanned(pipelineConfig.banned_words ?? '');
    }
  }, [editingSpec, pipelineConfig]);

  const handleSaveSpec = async (e: React.FormEvent) => {
    e.preventDefault();
    const minVal = Number(draftMin);
    const maxVal = Number(draftMax);
    if (!Number.isInteger(minVal) || minVal < 500 || minVal > 10000) {
      setSpecNotice({
        kind: 'err',
        text: '字数下限需为 500–10000 之间的整数。',
      });
      return;
    }
    if (!Number.isInteger(maxVal) || maxVal < minVal || maxVal > 15000) {
      setSpecNotice({
        kind: 'err',
        text: `字数上限需为 ${minVal}–15000 之间的整数。`,
      });
      return;
    }
    setSavingSpec(true);
    setSpecNotice(null);
    try {
      const res = await fetch('/api/workspace/pipeline-config', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          target_word_range: draftRange,
          char_min: minVal,
          char_max: maxVal,
          forbid_names: draftForbid.trim(),
          banned_words: draftBanned.trim(),
        }),
      });
      const data = (await res.json()) as { ok?: boolean; error?: string };
      if (!res.ok || !data.ok) {
        throw new Error(data.error ?? '保存失败');
      }
      setEditingSpec(false);
      setSpecNotice({ kind: 'ok', text: '项目字数与审校规格已更新。' });
      onWorkspaceUpdated?.();
    } catch (err) {
      setSpecNotice({
        kind: 'err',
        text: err instanceof Error ? err.message : '保存项目规格失败',
      });
    } finally {
      setSavingSpec(false);
    }
  };

  return (
    <div className="space-y-8">
      <section className="rounded-xl border border-slate-200 bg-white p-6 sm:p-8">
        <div className="flex flex-col justify-between gap-6 lg:flex-row lg:items-end">
          <div className="max-w-2xl space-y-3">
            <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
              <span>项目 {workspace.projectCode}</span>
              <span aria-hidden="true">·</span>
              <span>{workspace.genre || '—'}</span>
              <span aria-hidden="true">·</span>
              <span>{workspace.era || '—'}</span>
            </div>
            <h1 className="text-balance text-2xl font-bold tracking-tight text-slate-900 sm:text-3xl">
              {workspace.projectTitle} 创作与审阅工作台
            </h1>
            <p className="text-sm leading-6 text-slate-600">
              直接读取本地仓库的权威项目状态、核心人物档案、{workspace.volumeName}现行正文章节与协作流程文档，所有数据与仓库文件实时保持一致。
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
              {currentMin}–{currentMax}
            </div>
            <div className="text-xs text-slate-500">
              软目标 {currentWordRange} 字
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
                onNavigate('docs', workspace.volumePlanPath)
              }
              className="inline-flex shrink-0 cursor-pointer items-center gap-1 whitespace-nowrap text-xs font-medium text-[#1E40AF] hover:underline"
            >
              <span>查看{workspace.volumeName}规划</span>
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </div>
          <MarkdownView content={workspace.statusMarkdown} />
        </section>

        <aside className="space-y-6">
          <section className="rounded-xl border border-slate-200 bg-white p-6">
            <div className="mb-4 flex items-center justify-between gap-2">
              <h2 className="text-base font-semibold text-slate-900">
                项目创作规格与约束
              </h2>
              {!editingSpec && (
                <button
                  type="button"
                  onClick={() => {
                    setSpecNotice(null);
                    setEditingSpec(true);
                  }}
                  className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                >
                  <Pencil className="h-3 w-3" aria-hidden="true" />
                  <span>编辑规格</span>
                </button>
              )}
            </div>

            {specNotice && (
              <div
                role="status"
                className={`mb-3 rounded-lg border px-3 py-2 text-xs ${
                  specNotice.kind === 'ok'
                    ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                    : 'border-red-200 bg-red-50 text-red-800'
                }`}
              >
                {specNotice.text}
              </div>
            )}

            {editingSpec ? (
              <form onSubmit={(e) => void handleSaveSpec(e)} className="space-y-3 text-xs">
                <div>
                  <label className="block font-medium text-slate-700">
                    字数软目标
                  </label>
                  <CellSelect
                    ariaLabel="项目字数软目标"
                    className="mt-1 w-full"
                    value={draftRange}
                    onChange={(v) => setDraftRange(v as TargetWordRange)}
                    options={[
                      { value: '2400-3600', label: '2400–3600 字' },
                      { value: '2800-3800', label: '2800–3800 字' },
                      { value: '3500-4800', label: '3500–4800 字' },
                    ]}
                    triggerClassName="flex w-full cursor-pointer items-center justify-between gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-left text-xs text-slate-900 hover:bg-slate-50 focus:border-[#1E40AF] focus:outline-none"
                  />
                </div>
                <div className="grid grid-cols-2 gap-2.5">
                  <div>
                    <label
                      htmlFor="spec-char-min"
                      className="block font-medium text-slate-700"
                    >
                      机检字数下限
                    </label>
                    <input
                      id="spec-char-min"
                      type="number"
                      min={500}
                      max={10000}
                      value={draftMin}
                      onChange={(e) => setDraftMin(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-slate-200 px-2.5 py-1.5 font-mono text-xs text-slate-900 focus:border-[#1E40AF] focus:outline-none"
                    />
                  </div>
                  <div>
                    <label
                      htmlFor="spec-char-max"
                      className="block font-medium text-slate-700"
                    >
                      机检字数上限
                    </label>
                    <input
                      id="spec-char-max"
                      type="number"
                      min={500}
                      max={15000}
                      value={draftMax}
                      onChange={(e) => setDraftMax(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-slate-200 px-2.5 py-1.5 font-mono text-xs text-slate-900 focus:border-[#1E40AF] focus:outline-none"
                    />
                  </div>
                </div>
                <div>
                  <label
                    htmlFor="spec-forbid-names"
                    className="block font-medium text-slate-700"
                  >
                    全书废名清单（英文逗号分隔）
                  </label>
                  <input
                    id="spec-forbid-names"
                    type="text"
                    value={draftForbid}
                    onChange={(e) => setDraftForbid(e.target.value)}
                    placeholder="如：伊莲,小陆"
                    className="mt-1 w-full rounded-lg border border-slate-200 px-2.5 py-1.5 font-mono text-xs text-slate-900 focus:border-[#1E40AF] focus:outline-none"
                  />
                </div>
                <div>
                  <label
                    htmlFor="spec-banned-words"
                    className="block font-medium text-slate-700"
                  >
                    全局禁词（英文逗号分隔，留空表示无禁词）
                  </label>
                  <input
                    id="spec-banned-words"
                    type="text"
                    value={draftBanned}
                    onChange={(e) => setDraftBanned(e.target.value)}
                    placeholder="留空即不拦截普通词"
                    className="mt-1 w-full rounded-lg border border-slate-200 px-2.5 py-1.5 font-mono text-xs text-slate-900 focus:border-[#1E40AF] focus:outline-none"
                  />
                </div>
                <div className="flex items-center justify-end gap-2 pt-1">
                  <button
                    type="button"
                    disabled={savingSpec}
                    onClick={() => {
                      setEditingSpec(false);
                      setSpecNotice(null);
                    }}
                    className="cursor-pointer rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                  >
                    取消
                  </button>
                  <button
                    type="submit"
                    disabled={savingSpec}
                    className="inline-flex cursor-pointer items-center gap-1 rounded-lg bg-[#1E40AF] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#1E3A8A] disabled:opacity-50"
                  >
                    <Save className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>{savingSpec ? '保存中…' : '保存项目规格'}</span>
                  </button>
                </div>
              </form>
            ) : (
              <dl className="space-y-3 text-xs">
                <div>
                  <dt className="text-slate-500">字数软目标 / 机检硬区间</dt>
                  <dd className="mt-0.5 font-mono text-slate-800">
                    软目标 {currentWordRange} 字 · 硬区间 {currentMin}–{currentMax} 字
                  </dd>
                </div>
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
                  <dt className="text-slate-500">全书废名防线</dt>
                  <dd className="mt-0.5 font-mono text-slate-800">
                    {pipelineConfig.forbid_names || '—'}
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
            )}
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
                  onNavigate('docs', workspace.worldPath)
                }
                className="flex w-full cursor-pointer items-center justify-between gap-3 rounded-lg border border-slate-200 px-3.5 py-2.5 text-left text-xs font-medium text-slate-700 transition-colors hover:border-[#1E40AF] hover:text-[#1E40AF]"
              >
                <span className="flex items-center gap-2">
                  <FileText className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  <span>打开世界观</span>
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
