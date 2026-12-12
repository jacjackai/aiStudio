import React, { useEffect, useMemo, useState } from 'react';
import { ExternalLink, FileText, GitBranch } from 'lucide-react';
import type { DiagramEntry, DocIndexItem } from '../types';
import { MarkdownView } from './MarkdownView';

interface DocsPanelProps {
  docs: DocIndexItem[];
  diagrams: DiagramEntry[];
  selectedDocPath: string;
  onSelectDocPath: (path: string) => void;
}

export const DocsPanel: React.FC<DocsPanelProps> = ({
  docs,
  diagrams,
  selectedDocPath,
  onSelectDocPath,
}) => {
  const [mode, setMode] = useState<'doc' | 'diagram'>('doc');
  const [activeDiagramUrl, setActiveDiagramUrl] = useState<string>(
    diagrams[0]?.url ?? '/diagrams/chapter-pipeline-flow.html',
  );
  const [content, setContent] = useState<string>('');
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const groupedDocs = useMemo(() => {
    const groups = new Map<string, DocIndexItem[]>();
    for (const doc of docs) {
      const existing = groups.get(doc.group) ?? [];
      existing.push(doc);
      groups.set(doc.group, existing);
    }
    return Array.from(groups.entries());
  }, [docs]);

  useEffect(() => {
    if (mode !== 'doc' || !selectedDocPath) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    fetch(`/api/docs?path=${encodeURIComponent(selectedDocPath)}`)
      .then(async (res) => {
        if (!res.ok) {
          throw new Error('文档读取失败');
        }
        return res.json() as Promise<{ path: string; content: string }>;
      })
      .then((data) => {
        if (!cancelled) {
          setContent(data.content);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setError('无法加载所选文档，请重试。');
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [mode, selectedDocPath]);

  const activeDocMeta = docs.find((d) => d.path === selectedDocPath);

  return (
    <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-12">
      <aside className="space-y-4 rounded-xl border border-slate-200 bg-white p-4 lg:col-span-4">
        <div>
          <h2 className="mb-2 px-2 text-xs font-semibold text-slate-500">
            工作流交互图谱
          </h2>
          <div className="space-y-1">
            {diagrams.map((diagram) => {
              const active =
                mode === 'diagram' && activeDiagramUrl === diagram.url;
              return (
                <button
                  key={diagram.id}
                  type="button"
                  onClick={() => {
                    setMode('diagram');
                    setActiveDiagramUrl(diagram.url);
                  }}
                  className={`flex w-full cursor-pointer items-center gap-2 rounded-lg px-2.5 py-2 text-left text-xs font-medium transition-colors ${
                    active
                      ? 'bg-slate-100 text-[#1E40AF]'
                      : 'text-slate-700 hover:bg-slate-50'
                  }`}
                >
                  <GitBranch className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  <span className="truncate">{diagram.title}</span>
                </button>
              );
            })}
          </div>
        </div>

        {groupedDocs.map(([groupName, items]) => (
          <div key={groupName} className="border-t border-slate-100 pt-3">
            <h2 className="mb-2 px-2 text-xs font-semibold text-slate-500">
              {groupName}
            </h2>
            <ul className="space-y-1">
              {items.map((item) => {
                const active =
                  mode === 'doc' && selectedDocPath === item.path;
                return (
                  <li key={item.id}>
                    <button
                      type="button"
                      onClick={() => {
                        setMode('doc');
                        onSelectDocPath(item.path);
                      }}
                      className={`flex w-full cursor-pointer items-start gap-2 rounded-lg px-2.5 py-2 text-left transition-colors ${
                        active
                          ? 'bg-slate-100 text-[#1E40AF]'
                          : 'text-slate-700 hover:bg-slate-50'
                      }`}
                    >
                      <FileText
                        className="mt-0.5 h-3.5 w-3.5 shrink-0"
                        aria-hidden="true"
                      />
                      <span className="min-w-0">
                        <span className="block truncate text-xs font-medium">
                          {item.title}
                        </span>
                        <span className="block truncate text-[11px] text-slate-500">
                          {item.description}
                        </span>
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </aside>

      <section className="rounded-xl border border-slate-200 bg-white p-6 sm:p-8 lg:col-span-8">
        {mode === 'diagram' ? (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3">
              <h2 className="text-base font-semibold text-slate-900">
                {diagrams.find((d) => d.url === activeDiagramUrl)?.title ??
                  '工作流图谱'}
              </h2>
              <a
                href={activeDiagramUrl}
                target="_blank"
                rel="noreferrer"
                className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-lg bg-[#1E40AF] px-3.5 py-2 text-xs font-medium text-white transition-colors hover:bg-[#1E3A8A]"
              >
                <span>打开交互式流程图</span>
                <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
              </a>
            </div>
            <p className="text-xs leading-6 text-slate-600">
              下方为仓库内自带的浅色视图校验快照；点击右上角按钮可在独立页面交互浏览节点细节与缩放路径。
            </p>
            <div className="overflow-hidden rounded-lg border border-slate-200 bg-white">
              <img
                src={activeDiagramUrl.replace(
                  '.html',
                  '.visual-check.1440x900.light.png',
                )}
                alt={
                  diagrams.find((d) => d.url === activeDiagramUrl)?.title ??
                  '工作流图谱'
                }
                referrerPolicy="no-referrer"
                className="h-auto w-full object-contain"
              />
            </div>
          </div>
        ) : loading ? (
          <div className="h-96 animate-pulse rounded-lg bg-slate-100" />
        ) : error ? (
          <div className="py-12 text-center text-sm text-red-700">{error}</div>
        ) : (
          <div>
            <div className="mb-6 border-b border-slate-200 pb-4">
              <div className="text-xs text-slate-500">
                {activeDocMeta?.group ?? '仓库文档'}
              </div>
              <div className="mt-1 font-mono text-xs text-slate-600">
                {selectedDocPath}
              </div>
            </div>
            <MarkdownView content={content} />
          </div>
        )}
      </section>
    </div>
  );
};
