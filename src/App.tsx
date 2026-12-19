import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { formatReviewNotesMarkdown } from './lib/workspaceParser';
import type {
  ChapterItem,
  CharacterItem,
  DocIndexItem,
  ProjectSummary,
  TabKey,
  WorkspaceSummary,
} from './types';
import { NEW_PROJECT_OPTION, TopBar } from './components/TopBar';
import { OverviewPanel } from './components/OverviewPanel';
import { DevBoardPanel } from './components/DevBoardPanel';
import { DevIdeasPanel } from './components/DevIdeasPanel';
import { GitHubIssuesPanel } from './components/GitHubIssuesPanel';
import { StudioPanel } from './components/StudioPanel';
import { CharactersPanel } from './components/CharactersPanel';
import { ReaderPanel } from './components/ReaderPanel';
import { DocsPanel } from './components/DocsPanel';
import { SettingsPanel } from './components/SettingsPanel';
import { NewProjectDialog } from './components/NewProjectDialog';

// 逐章批注存在浏览器里，键里带项目目录——换一本书不串批注
const NOTES_STORAGE_PREFIX = 'gpt_novel_note_v2_';
// 第一版的键只有章号（那时只有一本书）：首次加载时把它们归到当时的项目名下，旧键原样保留
const LEGACY_NOTES_PREFIX = 'gpt_novel_note_v1_';
const NOTES_MIGRATED_FLAG = 'gpt_novel_note_v2_migrated';

const noteStorageKey = (projectDir: string, chapterKey: string): string =>
  `${NOTES_STORAGE_PREFIX}${projectDir}_${chapterKey}`;
// 服务端认不出当前项目时回的错误前缀（见 lib/activeProject.ts）；后面跟的是原因
const UNRESOLVED_PREFIX = '还没认出当前项目：';

export function App() {
  const [activeTab, setActiveTab] = useState<TabKey>('overview');
  // 系统配置有未保存改动时置真：切走页签＝丢草稿，先拦下来问一声
  const [settingsDirty, setSettingsDirty] = useState(false);
  const [workspace, setWorkspace] = useState<WorkspaceSummary | null>(null);
  const [workspaceLoading, setWorkspaceLoading] = useState(true);
  const [workspaceError, setWorkspaceError] = useState<string | null>(null);
  // 非空＝服务端认不出当前项目（盘上不止一本书，本机设置缺失、损坏或指向已删的书），存的是原因：
  // 提示只出在「项目总览」页，其他页照常打开；作者在顶栏选一本书后整页按它重读
  const [projectUnresolved, setProjectUnresolved] = useState<string | null>(null);
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [nextCode, setNextCode] = useState('');
  const [newProjectOpen, setNewProjectOpen] = useState(false);

  const [characters, setCharacters] = useState<CharacterItem[]>([]);
  const [charactersLoading, setCharactersLoading] = useState(false);
  const [charactersError, setCharactersError] = useState<string | null>(null);

  const [chapters, setChapters] = useState<ChapterItem[]>([]);
  const [archivedNotice, setArchivedNotice] = useState('');
  const [chaptersLoading, setChaptersLoading] = useState(false);
  const [chaptersError, setChaptersError] = useState<string | null>(null);

  const [docs, setDocs] = useState<DocIndexItem[]>([]);
  const [selectedDocPath, setSelectedDocPath] = useState('');

  // 浏览器里存着的全部批注（按存储键），当前项目的批注由此派生
  const [notesByStorageKey, setNotesByStorageKey] = useState<Record<string, string>>(() => {
    const initial: Record<string, string> = {};
    try {
      for (let i = 0; i < window.localStorage.length; i += 1) {
        const key = window.localStorage.key(i);
        if (key && (key.startsWith(NOTES_STORAGE_PREFIX) || key.startsWith(LEGACY_NOTES_PREFIX))) {
          initial[key] = window.localStorage.getItem(key) ?? '';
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
      const [wsRes, docsRes, projectsRes] = await Promise.all([
        fetch('/api/workspace'),
        fetch('/api/docs-index'),
        fetch('/api/projects'),
      ]);
      // 认不出当前项目不是服务连不上：项目清单照常读、顶栏选择器照常可用，项目页换成原因——作者选一本书后整页按它重读
      if (wsRes.status === 409) {
        const failure = (await wsRes.json().catch(() => null)) as { code?: string; error?: string } | null;
        if (failure?.code === 'NO_CURRENT_PROJECT') {
          setWorkspace(null);
          setDocs([]);
          setProjectUnresolved(failure.error?.startsWith(UNRESOLVED_PREFIX) ? failure.error.slice(UNRESOLVED_PREFIX.length) : failure.error ?? '');
          if (projectsRes.ok) {
            const list = (await projectsRes.json()) as { projects: ProjectSummary[]; nextCode: string };
            setProjects(list.projects);
            setNextCode(list.nextCode ?? '');
          }
          return;
        }
      }
      if (!wsRes.ok) throw new Error('workspace failed');
      setProjectUnresolved(null);
      const wsData = (await wsRes.json()) as WorkspaceSummary;
      setWorkspace(wsData);
      setSelectedDocPath((prev) => prev || wsData.volumePlanPath);
      if (docsRes.ok) {
        const docsData = (await docsRes.json()) as { docs: DocIndexItem[] };
        setDocs(docsData.docs);
      }
      if (projectsRes.ok) {
        const list = (await projectsRes.json()) as { projects: ProjectSummary[]; nextCode: string };
        setProjects(list.projects);
        setNextCode(list.nextCode ?? '');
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

  // 一次性迁移：第一版批注（键里只有章号）归到首次加载时的当前项目名下，旧键原样保留
  useEffect(() => {
    if (!workspace) return;
    try {
      if (window.localStorage.getItem(NOTES_MIGRATED_FLAG) !== null) return;
      const moved: Record<string, string> = {};
      for (const [key, value] of Object.entries(notesByStorageKey)) {
        if (!key.startsWith(LEGACY_NOTES_PREFIX)) continue;
        const nextKey = noteStorageKey(workspace.projectDir, key.slice(LEGACY_NOTES_PREFIX.length));
        if (window.localStorage.getItem(nextKey) === null) {
          window.localStorage.setItem(nextKey, value);
          moved[nextKey] = value;
        }
      }
      window.localStorage.setItem(NOTES_MIGRATED_FLAG, workspace.projectDir);
      if (Object.keys(moved).length > 0) {
        setNotesByStorageKey((prev) => ({ ...prev, ...moved }));
      }
    } catch {
      // ignore storage access issues
    }
  }, [workspace, notesByStorageKey]);

  const notes = useMemo(() => {
    const out: Record<string, string> = {};
    if (!workspace) return out;
    const prefix = `${NOTES_STORAGE_PREFIX}${workspace.projectDir}_`;
    for (const [key, value] of Object.entries(notesByStorageKey)) {
      if (key.startsWith(prefix)) out[key.slice(prefix.length)] = value;
    }
    return out;
  }, [notesByStorageKey, workspace]);

  const handleChangeNote = (chapterKey: string, value: string) => {
    if (!workspace) return;
    const key = noteStorageKey(workspace.projectDir, chapterKey);
    setNotesByStorageKey((prev) => ({ ...prev, [key]: value }));
    try {
      if (value.trim() === '') {
        window.localStorage.removeItem(key);
      } else {
        window.localStorage.setItem(key, value);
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
      workspace?.projectTitle ?? '未命名项目',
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
    const bookName = (workspace?.projectTitle ?? '项目').replace(/[《》]/g, '');
    link.download = `${bookName}_审阅批注_${new Date().toISOString().slice(0, 10)}.md`;
    link.click();
    URL.revokeObjectURL(url);
  };

  // 切换项目：服务端落下本机设置后整页重读——各页、流水线、开发面板都按新项目重新取数。
  // 认不出当前项目时（workspace 是空的）也走这里：选一本书就是重新认
  const handleSwitchProject = async (dir: string) => {
    if (dir === NEW_PROJECT_OPTION) {
      setNewProjectOpen(true);
      return;
    }
    if (!dir) return; // 占位项「请选择项目…」
    if (workspace && dir === workspace.projectDir) return;
    if (activeTab === 'settings' && settingsDirty) {
      if (!window.confirm('系统配置有未保存的改动，切换项目将丢弃这些改动。仍要切换吗？')) {
        return;
      }
      setSettingsDirty(false);
    }
    try {
      const res = await fetch('/api/projects/switch', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ dir }),
      });
      const data = (await res.json()) as { ok?: boolean; error?: string };
      if (!res.ok || !data.ok) {
        window.alert(data.error ?? '切换项目失败');
        return;
      }
      window.location.reload();
    } catch {
      window.alert('无法连接工作区服务，切换项目失败');
    }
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
        projects={projects}
        currentProjectDir={workspace?.projectDir ?? null}
        onSwitchProject={handleSwitchProject}
      />

      {/* 开发面板是横移看板，要全出血宽（自带纸感背景与内边距），不走常规内容容器 */}
      <main className={['dev', 'ideas', 'github'].includes(activeTab) ? '' : 'mx-auto max-w-[1280px] px-4 py-6 sm:px-6 sm:py-8'}>
        {activeTab === 'overview' && (
          <>
            {projectUnresolved ? (
              <div className="rounded-xl border border-red-200 bg-white p-8 text-center">
                <p className="text-sm font-medium text-red-700">还没认出当前项目</p>
                <p className="mt-2 text-sm text-slate-700">{projectUnresolved}</p>
              </div>
            ) : workspaceLoading ? (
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

      {newProjectOpen && (
        <NewProjectDialog nextCode={nextCode} onClose={() => setNewProjectOpen(false)} />
      )}
    </div>
  );
}

export default App;
