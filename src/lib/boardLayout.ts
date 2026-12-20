// 开发面板的区块布局：外层数组＝列组，内层数组＝该列从上到下的区块顺序。
// 编号不是存的，是算的：一组一张 => 02；一组多张 => 02.1、02.2。
// 纯函数；React 侧（DevBoardPanel）只负责画和把拖拽/改号结果写回来。

export const BOARD_SECTION_IDS = [
  'overview',
  'tasks',
  'principles',
  'framework',
  'qc',
  'plan',
  'risks',
  'diary',
] as const;

export type BoardSectionId = (typeof BOARD_SECTION_IDS)[number];
export type BoardDropMode = 'before' | 'after' | 'group-before' | 'group-after';

export function defaultBoardGroups(): BoardSectionId[][] {
  return BOARD_SECTION_IDS.map((id) => [id]);
}

function isBoardSectionId(value: unknown): value is BoardSectionId {
  return typeof value === 'string' && (BOARD_SECTION_IDS as readonly string[]).includes(value);
}

function cloneGroups(groups: readonly (readonly BoardSectionId[])[]): BoardSectionId[][] {
  return groups.map((group) => [...group]);
}

function locate(groups: readonly (readonly BoardSectionId[])[], id: BoardSectionId): { gi: number; ci: number } | null {
  for (let gi = 0; gi < groups.length; gi += 1) {
    const ci = groups[gi].indexOf(id);
    if (ci >= 0) return { gi, ci };
  }
  return null;
}

/**
 * 读 localStorage 出来的未知输入 → 可用的布局：
 *  - 过滤不认识的 id、跨组重复的 id、空组；
 *  - 漏掉的区块补到末尾（新增区块不会丢）；
 *  - 完全坏掉就回默认（每个区块独立一列）。
 */
export function normalizeBoardGroups(raw: unknown): BoardSectionId[][] {
  const seen = new Set<BoardSectionId>();
  const out: BoardSectionId[][] = [];
  const pushGroup = (candidate: readonly unknown[]) => {
    const clean: BoardSectionId[] = [];
    for (const value of candidate) {
      if (isBoardSectionId(value) && !seen.has(value)) {
        seen.add(value);
        clean.push(value);
      }
    }
    if (clean.length) out.push(clean);
  };

  if (Array.isArray(raw)) {
    if (raw.length > 0 && raw.every((x) => typeof x === 'string')) {
      for (const item of raw) pushGroup([item]);
    } else {
      for (const group of raw) {
        if (Array.isArray(group)) pushGroup(group);
      }
    }
  }

  for (const id of BOARD_SECTION_IDS) {
    if (!seen.has(id)) out.push([id]);
  }
  return out;
}

/** 给每个区块算出显示编号（不写回原始数据）。 */
export function numberBoardSections(groups: readonly (readonly string[])[]): Record<string, string> {
  const numbers: Record<string, string> = {};
  groups.forEach((group, gi) => {
    const base = String(gi + 1).padStart(2, '0');
    group.forEach((id, ci) => {
      numbers[id] = group.length === 1 ? base : `${base}.${ci + 1}`;
    });
  });
  return numbers;
}

/** 拖拽落定：把 dragged 放到 target 的 before/after（同组）或 group-before/group-after（另起一列）。 */
export function moveBoardSection(
  groups: readonly (readonly BoardSectionId[])[],
  draggedId: BoardSectionId,
  targetId: BoardSectionId,
  mode: BoardDropMode,
): BoardSectionId[][] {
  const next = cloneGroups(groups);
  if (draggedId === targetId) return next;
  const from = locate(next, draggedId);
  if (!from) return next;
  next[from.gi].splice(from.ci, 1);
  if (next[from.gi].length === 0) next.splice(from.gi, 1);
  const to = locate(next, targetId);
  if (!to) return cloneGroups(groups);

  if (mode === 'group-before') next.splice(to.gi, 0, [draggedId]);
  else if (mode === 'group-after') next.splice(to.gi + 1, 0, [draggedId]);
  else if (mode === 'before') next[to.gi].splice(to.ci, 0, draggedId);
  else next[to.gi].splice(to.ci + 1, 0, draggedId);
  return next;
}

/** 把 "3" / "2.1" 这种手输编号解析成 [组号]/[组号,列内位]。非法返回 null。 */
export function parseBoardNumberInput(raw: string): number[] | null {
  const parts = raw.trim().split('.');
  if (parts.length < 1 || parts.length > 2) return null;
  if (parts.some((p) => !/^\d+$/.test(p.trim()))) return null;
  const nums = parts.map((p) => Number(p));
  if (nums.some((n) => !Number.isInteger(n) || n < 1)) return null;
  return nums;
}

/**
 * 双击编号改号：输入 "3" → 单独成一列放到第 3 列；输入 "2.1" → 插进第 2 列第 1 位。
 * 超出范围：单号夹到末尾；组号不存在的 "N.M" 视为非法（不改布局）。
 */
export function moveBoardSectionByNumber(
  groups: readonly (readonly BoardSectionId[])[],
  id: BoardSectionId,
  raw: string,
): BoardSectionId[][] {
  const parts = parseBoardNumberInput(raw);
  if (!parts) return cloneGroups(groups);
  const next = cloneGroups(groups);
  const from = locate(next, id);
  if (!from) return next;
  next[from.gi].splice(from.ci, 1);
  if (next[from.gi].length === 0) next.splice(from.gi, 1);

  if (parts.length === 1) {
    const idx = Math.min(parts[0] - 1, next.length);
    next.splice(idx, 0, [id]);
    return next;
  }
  const gi = parts[0] - 1;
  if (gi < 0 || gi >= next.length) return cloneGroups(groups);
  const ci = Math.min(parts[1] - 1, next[gi].length);
  next[gi].splice(ci, 0, id);
  return next;
}

/** 落点三段：左右边缘 → 另起一组；中间上半 → 前，下半 → 后。 */
export function computeBoardDropMode(relX: number, relY: number, width: number, height: number): BoardDropMode {
  const edgeX = Math.min(120, width * 0.15);
  if (relX < edgeX) return 'group-before';
  if (relX > width - edgeX) return 'group-after';
  return relY < height / 2 ? 'before' : 'after';
}