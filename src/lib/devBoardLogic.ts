// 开发面板的纯逻辑：把落盘证据包（ledger/runs/*/evidence.json）翻译成「问题所在」。
//
// 背景（2026-12-18）：开发面板的 problems 原来只看 server 内存里的 runState.chapters
// 与诊断文本关键词。服务重启后 runState 归零，但磁盘上最新一份第 16 章证据是
// verdict=WARN、ghost_reference_hits=2 —— 页面却显示「当前无告警」。这里改为按
// 证据包的 checks 字段判（结构化、可机检），不靠诊断文本里有没有「失败」字样。

// 任务状态（2026-12-18 和作者定的）：代码/产物做完还差验收＝待验证；
// 只有验收通过才叫已完成、才进历史。阻塞保留为独立状态。
export const TASK_STATUSES = ['待做', '在做', '待验证', '阻塞', '已完成'] as const;
export type TaskStatus = (typeof TASK_STATUSES)[number];

export interface EvidenceProblem {
  kind: '待复核' | '机检失败';
  text: string;
  ref: string;
}

export interface EvidenceLike {
  run_id?: unknown;
  chapter?: unknown;
  verdict?: unknown;
  checks?: Record<string, unknown>;
  diagnostics?: unknown;
}

const rcFailed = (value: unknown): value is number =>
  typeof value === 'number' && Number.isFinite(value) && value !== 0;

function asCount(value: unknown): number {
  return typeof value === 'number' && Number.isFinite(value) ? value : 0;
}

/**
 * 一份证据包的问题行（没有已判定的问题＝null）。
 * 只认 verdict 非 PASS 的最近证据；check 字段给具体哪里没过，诊断文本不参与判定。
 */
export function evidenceProblem(ev: EvidenceLike | null | undefined): EvidenceProblem | null {
  if (!ev || typeof ev.verdict !== 'string' || !ev.verdict) return null;
  if (ev.verdict === 'PASS') return null;

  const c = ev.checks ?? {};
  const failures: string[] = [];

  const rcChecks: Array<[string, string]> = [
    ['verify_chapter_rc', '正文机检未过'],
    ['names_rc', '废名检查未过'],
    ['terms_rc', '术语漂移检查未过'],
    ['emergence_sync_rc', '涌现索引同步未过'],
    ['emergence_check_rc', '涌现登记检查未过'],
    ['state_change_check_rc', '状态变化记录未过'],
    ['state_snapshot_rc', '状态快照写入未过'],
    ['word_gravity_rc', '词汇引力检查未过'],
  ];
  for (const [field, label] of rcChecks) {
    if (rcFailed(c[field])) failures.push(`${label}（${field}=${c[field]}）`);
  }

  const ghostHits = asCount(c.ghost_reference_hits);
  if (c.ghost_reference_parsed === false) {
    failures.push('幽灵回指检查解析失败（ghost_reference_parsed=false）');
  } else if (ghostHits > 0 || rcFailed(c.ghost_reference_rc)) {
    if (ghostHits > 0) {
      failures.push(`幽灵回指 ${ghostHits} 处（ghost_reference_rc=${String(c.ghost_reference_rc ?? '?')}）`);
    } else {
      failures.push(`幽灵回指检查未过（ghost_reference_rc=${String(c.ghost_reference_rc)}）`);
    }
  }

  if (c.state_change_error) failures.push('状态变化生成失败（state_change_error）');
  if (c.object_ledger_error) {
    failures.push(`物件账更新失败：${String(c.object_ledger_error).slice(0, 160)}`);
  }
  if (c.blind_review_parse_ok === false) {
    failures.push('盲审判词解析失败（未审）');
  } else if (
    typeof c.blind_review_verdict === 'string' &&
    c.blind_review_verdict !== 'PASS' &&
    c.blind_review_verdict !== 'WARN'
  ) {
    failures.push(`盲审未过（${c.blind_review_verdict}）`);
  }

  const chapter = ev.chapter ?? '?';
  const detail = failures.length > 0 ? failures.join('；') : '证据包未列出具体未过项';
  return {
    kind: rcFailed(c.verify_chapter_rc) ? '机检失败' : '待复核',
    text: `第 ${chapter} 章最近一次运行 verdict=${ev.verdict}：${detail}`,
    ref: typeof ev.run_id === 'string' ? ev.run_id : '',
  };
}

/**
 * 每个章节只取最新的一份证据（入参须已按新→旧排好）。
 * 同章多次重跑时，旧 WARN 在后续 PASS 之后不该再算「当前问题」。
 */
export function latestEvidencePerChapter<T extends { chapter?: unknown }>(evidences: readonly T[]): T[] {
  const seen = new Set<string>();
  const out: T[] = [];
  for (const ev of evidences) {
    const key = String(ev.chapter ?? '');
    if (!key || seen.has(key)) continue;
    seen.add(key);
    out.push(ev);
  }
  return out;
}

/** ISO 时间按浏览器本地时区显示（YYYY-MM-DD HH:mm:ss）；非法值原样返回。 */
export function formatLocalDateTime(iso: string): string {
  const t = new Date(iso);
  if (Number.isNaN(t.getTime())) return iso;
  const p = (n: number) => String(n).padStart(2, '0');
  return `${t.getFullYear()}-${p(t.getMonth() + 1)}-${p(t.getDate())} ${p(t.getHours())}:${p(t.getMinutes())}:${p(t.getSeconds())}`;
}
