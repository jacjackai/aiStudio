import React, { useEffect, useRef, useState } from 'react';

interface NewProjectDialogProps {
  // 自动取的下一个空编号；编号不让人填，免得重号
  nextCode: string;
  onClose: () => void;
}

const INPUT_CLASS =
  'w-full rounded-lg border border-slate-200 px-3 py-2 text-sm text-slate-900 focus:border-[#1E40AF] focus:outline-none disabled:bg-slate-50';
const LABEL_CLASS = 'text-xs font-medium text-slate-700';

// 新建小说项目：填书名，类型与故事年代可不填；校验与落盘都在服务端——不过就整体拒绝，盘上不留文件。
// 建好后服务端已切到新项目，这里整页重读，各页按新项目重新取数。
export const NewProjectDialog: React.FC<NewProjectDialogProps> = ({ nextCode, onClose }) => {
  const [title, setTitle] = useState('');
  const [genre, setGenre] = useState('');
  const [era, setEra] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const titleRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    titleRef.current?.focus();
  }, []);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !creating) onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [creating, onClose]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim() || creating) return;
    setCreating(true);
    setError(null);
    try {
      const res = await fetch('/api/projects', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title, genre, era }),
      });
      const data = (await res.json()) as { ok?: boolean; error?: string };
      if (!res.ok || !data.ok) {
        setError(data.error ?? '新建项目失败');
        setCreating(false);
        return;
      }
      window.location.reload();
    } catch {
      setError('无法连接工作区服务，新建项目失败');
      setCreating(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-900/40 p-4 sm:p-8"
      onClick={(e) => {
        if (e.target === e.currentTarget && !creating) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="new-project-title"
        className="w-full max-w-lg rounded-xl border border-slate-200 bg-white p-5 shadow-xl sm:p-6"
      >
        <form onSubmit={(e) => void handleSubmit(e)}>
          <div className="border-b border-slate-200 pb-3">
            <h3 id="new-project-title" className="text-sm font-semibold text-slate-900">
              新建小说项目
            </h3>
            <p className="mt-1 text-xs leading-5 text-slate-500">
              建好即铺齐标准目录与默认文件，不用手写任何文件；世界观、卷规划和第一张人物卡由你来写。
            </p>
          </div>

          <div className="mt-4 space-y-4">
            <div>
              <label htmlFor="new-project-code" className={LABEL_CLASS}>
                项目编号
              </label>
              <input
                id="new-project-code"
                value={nextCode}
                readOnly
                className={`${INPUT_CLASS} mt-1 font-mono`}
              />
            </div>
            <div>
              <label htmlFor="new-project-title-input" className={LABEL_CLASS}>
                书名
              </label>
              <input
                ref={titleRef}
                id="new-project-title-input"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                maxLength={40}
                placeholder="例如：雪线之外"
                className={`${INPUT_CLASS} mt-1`}
              />
            </div>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label htmlFor="new-project-genre" className={LABEL_CLASS}>
                  类型（选填）
                </label>
                <input
                  id="new-project-genre"
                  value={genre}
                  onChange={(e) => setGenre(e.target.value)}
                  maxLength={60}
                  placeholder="例如：科幻悬疑"
                  className={`${INPUT_CLASS} mt-1`}
                />
              </div>
              <div>
                <label htmlFor="new-project-era" className={LABEL_CLASS}>
                  故事年代（选填）
                </label>
                <input
                  id="new-project-era"
                  value={era}
                  onChange={(e) => setEra(e.target.value)}
                  maxLength={60}
                  placeholder="例如：2526 年"
                  className={`${INPUT_CLASS} mt-1`}
                />
              </div>
            </div>
            {error && (
              <p role="alert" className="text-xs font-medium text-red-700">
                {error}
              </p>
            )}
          </div>

          <div className="mt-5 flex justify-end gap-2 border-t border-slate-200 pt-4">
            <button
              type="button"
              onClick={onClose}
              disabled={creating}
              className="cursor-pointer rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            >
              取消
            </button>
            <button
              type="submit"
              disabled={!title.trim() || creating}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-[#1E40AF] px-4 py-2 text-xs font-medium text-white hover:bg-[#1E3A8A] disabled:opacity-50"
            >
              {creating ? '创建中…' : '创建项目'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
