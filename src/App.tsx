import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { formatReviewNotesMarkdown } from './lib/workspaceParser';
import type {
  ChapterItem,
  CharacterItem,
  DocIndexItem,
  TabKey,
  WorkspaceSummary,
} from './types';
import { TopBar } from './components/TopBar';
import { OverviewPanel } from './components/OverviewPanel';
import { DevBoardPanel } from './components/DevBoardPanel';
import { DevIdeasPanel } from './components/DevIdeasPanel';
import { GitHubIssuesPanel } from './components/GitHubIssuesPanel';
import { StudioPanel } from './components/StudioPanel';
import { CharactersPanel } from './components/CharactersPanel';
import { ReaderPanel } from './components/ReaderPanel';
import { DocsPanel } from './components/DocsPanel';
import { SettingsPanel } from './components/SettingsPanel';

const NOTES_STORAGE_PREFIX = 'gpt_novel_note_v1_';

export function App() {
  const [activeTab, setActiveTab] = useState<TabKey>('overview');
  // 系统配置有未保存改动时置真：切走页签＝丢草稿，先拦下来问一声
  const [settingsDirty, setSettingsDirty] = useState(false);
  const [workspace, setWorkspace] = useState<WorkspaceSummary | null>(null);
  const [workspaceLoading, setWorkspaceLoading] = useState(true);
  const [workspaceError, setWorkspaceError] = useState<string | null>(null);

  const [characters, setCharacters] = useState<CharacterItem[]>([]);
  const [charactersLoading, setCharactersLoading] = useState(false);
  const [charactersError, setCharactersError] = useState<string | null>(null);

  const [chapters, setChapters] = useState<ChapterItem[]>([]);
  const [archivedNotice, setArchivedNotice] = useState('');
  const [chaptersLoading, setChaptersLoading] = useState(false);
  const [chaptersError, setChaptersError] = useState<string | null>(null);

  const [docs, setDocs] = useState<DocIndexItem[]>([]);
  const [selectedDocPath, setSelectedDocPath] = useState(
    'projects/001_空心纪元/outline/第一卷规划.md',
  );

  const [notes, setNotes] = useState<Record<string, string>>(() => {
    const initial: Record<string, string> = {};
    try {
      for (let i = 0; i < window.localStorage.length; i += 1) {
        const key = window.localStorage.key(i);
        if (key && key.startsWith(NOTES_STORAGE_PREFIX)) {
          const chId = key.slice(NOTES_STORAGE_PREFIX.length);
          initial[chId] = window.localStorage.getItem(key) ?? '';
        }
      }
    } catch {
      // ignore storage access issues
    }
    return initial;
  });

  const loadWorkspace = useCallback(async () => {
    setWorkspaceLoading(true);
    setWorkspaceError(null);
    try {
      const [wsRes, docsRes] = await Promise.all([
        fetch('/api/workspace'),
        fetch('/api/docs-index'),
      ]);
      if (!wsRes.ok) throw new Error('workspace failed');
      const wsData = (await wsRes.json()) as WorkspaceSummary;
      setWorkspace(wsData);
      if (docsRes.ok) {
        const docsData = (await docsRes.json()) as { docs: DocIndexItem[] };
        setDocs(docsData.docs);
      }
    } catch {
      setWorkspaceError('无法连接工作区服务，请刷新重试。');
    } finally {
      setWorkspaceLoading(false);
    }
  }, []);

  const loadCharacters = useCallback(async () => {
    setCharactersLoading(true);
    setCharactersError(null);
    try {
      const res = await fetch('/api/characters');
      if (!res.ok) throw new Error('characters failed');
      const data = (await res.json()) as { characters: CharacterItem[] };
      setCharacters(data.characters);
    } catch {
      setCharactersError('人物档案读取失败，请重试。');
    } finally {
      setCharactersLoading(false);
    }
  }, []);

  const loadChapters = useCallback(async () => {
    setChaptersLoading(true);
    setChaptersError(null);
    try {
      const res = await fetch('/api/chapters');
      if (!res.ok) throw new Error('chapters failed');
      const data = (await res.json()) as {
        chapters: ChapterItem[];
        archivedNotice: string;
      };
      setChapters(data.chapters);
      setArchivedNotice(data.archivedNotice);
    } catch {
      setChaptersError('章节列表读取失败，请重试。');
    } finally {
      setChaptersLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadWorkspace();
    void loadCharacters();
    void loadChapters();
  }, [loadWorkspace, loadCharacters, loadChapters]);

  const handleChangeNote = (chapterKey: string, value: string) => {
    setNotes((prev) => ({ ...prev, [chapterKey]: value }));
    try {
      if (value.trim() === '') {
        window.localStorage.removeItem(NOTES_STORAGE_PREFIX + chapterKey);
      } else {
        window.localStorage.setItem(NOTES_STORAGE_PREFIX + chapterKey, value);
      }
    } catch {
      // ignore storage errors
    }
  };

  const annotatedCount = useMemo(() => {
    return Object.values(notes).filter((v) => v.trim().length > 0).length;
  }, [notes]);

  const buildExportMarkdown = () => {
    const chapterMeta = chapters.map((ch) => ({
      id: String(ch.n),
      label: ch.label,
      title: ch.title,
    }));
    return formatReviewNotesMarkdown(
      workspace?.projectTitle ?? '《空心纪元》',
      chapterMeta,
      notes,
      new Date().toLocaleString('zh-CN'),
    );
  };

  const handleExportNotes = () => {
    const md = buildExportMarkdown();
    const blob = new Blob([md], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `空心纪元_审阅批注_${new Date().toISOString().slice(0, 10)}.md`;
    link.click();
    URL.revokeObjectURL(url);
  };

  const handleCopyAllNotes = async (): Promise<boolean> => {
    const md = buildExportMarkdown();
    try {
      await navigator.clipboard.writeText(md);
      return true;
    } catch {
      return false;
    }
  };

  // 从「系统配置」切往其他页签前的丢弃确认；返回 false 表示留在本页
  const guardLeaveSettings = (tab: TabKey): boolean => {
    if (activeTab === 'settings' && settingsDirty && tab !== 'settings') {
      if (!window.confirm('系统配置有未保存的改动，离开将丢弃这些改动。仍要离开吗？')) {
        return false;
      }
      setSettingsDirty(false);
    }
    return true;
  };

  const handleTab = (tab: TabKey) => {
    if (guardLeaveSettings(tab)) {
      setActiveTab(tab);
    }
  };

  const handleNavigate = (tab: TabKey, docPath?: string) => {
    if (!guardLeaveSettings(tab)) return;
    setActiveTab(tab);
    if (docPath) {
      setSelectedDocPath(docPath);
    }
  };

  return (
    <div className="min-h-screen bg-[#F8FAFC] text-[#0F172A]">
      <TopBar
        activeTab={activeTab}
        onSelectTab={handleTab}
        onExportNotes={handleExportNotes}
        annotatedCount={annotatedCount}
      />

      {/* 开发面板是横移看板，要全出血宽（自带纸感背景与内边距），不走常规内容容器 */}
      <main className={['dev', 'ideas', 'github'].includes(activeTab) ? '' : 'mx-auto max-w-[1280px] px-4 py-6 sm:px-6 sm:py-8'}>
        {activeTab === 'overview' && (
          <>
            {workspaceLoading ? (
              <div className="h-72 animate-pulse rounded-xl border border-slate-200 bg-white" />
            ) : workspaceError || !workspace ? (
              <div className="rounded-xl border border-red-200 bg-white p-8 text-center">
                <p className="text-sm text-red-700">
                  {workspaceError ?? '工作区状态加载失败'}
                </p>
                <button
                  type="button"
                  onClick={() => void loadWorkspace()}
                  className="mt-4 cursor-pointer rounded-lg border border-slate-200 px-4 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
                >
                  重试
                </button>
              </div>
            ) : (
              <OverviewPanel
                workspace={workspace}
                onNavigate={handleNavigate}
                onWorkspaceUpdated={() => void loadWorkspace()}
              />
            )}
          </>
        )}

        {activeTab === 'dev' && <DevBoardPanel />}
        {activeTab === 'ideas' && <DevIdeasPanel />}
        {activeTab === 'github' && <GitHubIssuesPanel />}
        {activeTab === 'studio' && (
          <StudioPanel
            workspace={workspace}
            characters={characters}
            onOpenSettings={() => handleTab('settings')}
            onWorkspaceRefresh={() => {
              void loadWorkspace();
              void loadChapters();
            }}
          />
        )}

        {activeTab === 'characters' && (
          <CharactersPanel
            characters={characters}
            loading={charactersLoading}
            error={charactersError}
            onRetry={() => void loadCharacters()}
          />
        )}

        {activeTab === 'reader' && (
          <ReaderPanel
            chapters={chapters}
            archivedNotice={archivedNotice}
            loading={chaptersLoading}
            error={chaptersError}
            onRetry={() => void loadChapters()}
            notes={notes}
            onChangeNote={handleChangeNote}
            onCopyAllNotes={handleCopyAllNotes}
          />
        )}

        {activeTab === 'docs' && (
          <DocsPanel
            docs={docs}
            diagrams={workspace?.diagrams ?? []}
            selectedDocPath={selectedDocPath}
            onSelectDocPath={setSelectedDocPath}
          />
        )}

        {activeTab === 'settings' && (
          <SettingsPanel onDirtyChange={setSettingsDirty} />
        )}
      </main>
    </div>
  );
}

export default App;
