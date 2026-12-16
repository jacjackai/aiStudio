import { useRef, useState } from 'react';

export interface CellOption {
  value: string;
  label: string;
}

// 表格默认触发态：无边框透明融入单元格（13px，与单元格文字一致）。
const TABLE_TRIGGER =
  'flex w-full cursor-pointer items-center justify-between gap-1 border-0 bg-transparent px-0.5 py-1 text-left text-[13px] text-slate-900 hover:bg-slate-100 focus:bg-white focus:outline-none disabled:text-slate-400';

// Excel 式单元格下拉：弹层自绘，字号与单元格一致（原生 select 弹层由系统渲染，字号不受控）。
// 表格外使用时传 triggerClassName 换成带边框的表单态，弹层样式全站一致。
function CellSelect({
  id,
  value,
  options,
  onChange,
  ariaLabel,
  disabled,
  className,
  triggerClassName,
}: {
  // 触发按钮的 id：让 <label htmlFor> 点文字也能聚焦到控件
  id?: string;
  value: string;
  options: CellOption[];
  onChange: (v: string) => void;
  ariaLabel: string;
  disabled?: boolean;
  className?: string;
  triggerClassName?: string;
}) {
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState<{ top: number; left: number; width: number } | null>(null);
  const btnRef = useRef<HTMLButtonElement>(null);

  const toggle = () => {
    if (!open && btnRef.current) {
      const r = btnRef.current.getBoundingClientRect();
      const width = Math.max(r.width, 192);
      setPos({
        top: r.bottom + 4,
        left: Math.max(8, Math.min(r.left, window.innerWidth - width - 8)),
        width,
      });
    }
    setOpen((v) => !v);
  };

  const current = options.find((o) => o.value === value);
  return (
    <div className={className ?? 'w-full'}>
      <button
        ref={btnRef}
        id={id}
        type="button"
        aria-label={ariaLabel}
        aria-haspopup="listbox"
        aria-expanded={open}
        disabled={disabled}
        onClick={toggle}
        className={triggerClassName ?? TABLE_TRIGGER}
      >
        <span className="truncate">{current?.label ?? value}</span>
        <svg
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          className="h-3 w-3 shrink-0 text-slate-400"
          aria-hidden="true"
        >
          <path d="m6 9 6 6 6-6" />
        </svg>
      </button>
      {open && (
        <>
          <div className="fixed inset-0 z-40" onClick={() => setOpen(false)} />
          <ul
            role="listbox"
            aria-label={ariaLabel}
            style={
              pos
                ? { top: pos.top, left: pos.left, width: pos.width }
                : undefined
            }
            className="fixed z-50 max-h-60 overflow-y-auto rounded-lg border border-slate-200 bg-white py-1 shadow-lg"
          >
            {options.map((o) => {
              const picked = o.value === value;
              return (
                <li key={o.value || '__blank__'}>
                  <button
                    type="button"
                    role="option"
                    aria-selected={picked}
                    onClick={() => {
                      onChange(o.value);
                      setOpen(false);
                    }}
                    className={`flex w-full cursor-pointer items-center gap-1.5 px-3 py-1.5 text-left text-[13px] hover:bg-slate-100 ${
                      picked ? 'text-[#1E40AF]' : 'text-slate-700'
                    }`}
                  >
                    <span className="w-3 shrink-0">{picked ? '✓' : ''}</span>
                    <span className="truncate">{o.label}</span>
                  </button>
                </li>
              );
            })}
          </ul>
        </>
      )}
    </div>
  );
}

export { CellSelect };
