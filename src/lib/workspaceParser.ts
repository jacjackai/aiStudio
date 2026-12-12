import path from 'node:path';

export type CharacterTier =
  | 'core'
  | 'stage-a'
  | 'stage-b'
  | 'stage-c'
  | 'stage-d'
  | 'stage-e'
  | 'other';

export interface ParsedCharacter {
  id: string;
  name: string;
  filename: string;
  tier: CharacterTier;
  tierLabel: string;
  summary: string;
  lineCount: number;
  content: string;
}

export interface EmbeddedChapterPara {
  line: number;
  text: string;
}

export interface EmbeddedChapter {
  n: number;
  label: string;
  title: string;
  chars: number;
  lines: number;
  paras: number;
  paras_data: EmbeddedChapterPara[];
  card: string;
  author: string;
  verified: string;
  path: string;
  card_path: string;
}

const ALLOWED_ROOT_FILES = new Set(['README.md', 'AGENTS.md']);
const ALLOWED_ROOT_DIRS = new Set(['projects', 'system', 'archive', '.collab']);

export function resolveSafeRepoPath(
  repoRoot: string,
  requestedPath: string,
): string | null {
  if (!requestedPath || typeof requestedPath !== 'string') {
    return null;
  }
  const normalizedInput = requestedPath.replace(/\\/g, '/').replace(/^\/+/, '');
  if (!normalizedInput || normalizedInput.includes('\0')) {
    return null;
  }
  const resolvedRoot = path.resolve(repoRoot);
  const resolvedTarget = path.resolve(resolvedRoot, normalizedInput);
  if (
    resolvedTarget !== resolvedRoot &&
    !resolvedTarget.startsWith(resolvedRoot + path.sep)
  ) {
    return null;
  }
  const relative = path.relative(resolvedRoot, resolvedTarget);
  const topSegment = relative.split(path.sep)[0];
  if (ALLOWED_ROOT_FILES.has(relative)) {
    return resolvedTarget;
  }
  if (ALLOWED_ROOT_DIRS.has(topSegment)) {
    return resolvedTarget;
  }
  return null;
}

export function parseCharacterMarkdown(
  filename: string,
  content: string,
): ParsedCharacter {
  const name = filename.replace(/\.md$/i, '');
  const lines = content.split(/\r?\n/);

  let tier: CharacterTier = 'other';
  let tierLabel = '其他配角';

  const headerSlice = lines.slice(0, 8).join('\n');
  if (headerSlice.includes('卷一在场')) {
    tier = 'core';
    tierLabel = '第一卷核心 · 在场';
  } else if (headerSlice.includes('阶段 A')) {
    tier = 'stage-a';
    tierLabel = '阶段 A · 白水镇';
  } else if (headerSlice.includes('阶段 B')) {
    tier = 'stage-b';
    tierLabel = '阶段 B · 盐道营地';
  } else if (headerSlice.includes('阶段 C')) {
    tier = 'stage-c';
    tierLabel = '阶段 C · 镜湖城';
  } else if (headerSlice.includes('阶段 D')) {
    tier = 'stage-d';
    tierLabel = '阶段 D · 地下档案城';
  } else if (headerSlice.includes('阶段 E')) {
    tier = 'stage-e';
    tierLabel = '阶段 E · 北部能源环';
  }

  let summary = '';
  for (const rawLine of lines) {
    const trimmed = rawLine.trim();
    if (!trimmed) continue;
    if (trimmed.startsWith('- **身份与动机**：')) {
      summary = trimmed.replace('- **身份与动机**：', '').trim();
      break;
    }
    if (trimmed.startsWith('①**想要')) {
      summary = trimmed.replace(/^①\*\*想要[^*]*\*\*：?/, '').trim();
      break;
    }
  }
  if (!summary) {
    const firstBullet = lines.find(
      (l) => l.trim().startsWith('- ') && !l.trim().startsWith('- **外观'),
    );
    summary = firstBullet
      ? firstBullet.trim().replace(/^-\s*/, '').replace(/\*\*/g, '')
      : '人物全量档案';
  }

  return {
    id: name,
    name,
    filename,
    tier,
    tierLabel,
    summary,
    lineCount: lines.length,
    content,
  };
}

export function extractEmbeddedReviewData(
  htmlContent: string,
): EmbeddedChapter[] {
  const marker = 'const DATA = ';
  const startIdx = htmlContent.indexOf(marker);
  if (startIdx === -1) {
    return [];
  }
  const arrayStart = htmlContent.indexOf('[', startIdx + marker.length);
  if (arrayStart === -1) {
    return [];
  }

  let depth = 0;
  let inString = false;
  let escaped = false;
  let arrayEnd = -1;

  for (let i = arrayStart; i < htmlContent.length; i += 1) {
    const ch = htmlContent[i];
    if (inString) {
      if (escaped) {
        escaped = false;
      } else if (ch === '\\') {
        escaped = true;
      } else if (ch === '"') {
        inString = false;
      }
      continue;
    }
    if (ch === '"') {
      inString = true;
    } else if (ch === '[') {
      depth += 1;
    } else if (ch === ']') {
      depth -= 1;
      if (depth === 0) {
        arrayEnd = i + 1;
        break;
      }
    }
  }

  if (arrayEnd === -1) {
    return [];
  }

  const jsonLiteral = htmlContent.slice(arrayStart, arrayEnd);
  try {
    const parsed = JSON.parse(jsonLiteral);
    return Array.isArray(parsed) ? (parsed as EmbeddedChapter[]) : [];
  } catch {
    return [];
  }
}

export function formatReviewNotesMarkdown(
  title: string,
  chapters: Array<{ id: string; label: string; title: string }>,
  notes: Record<string, string>,
  exportedAt: string,
): string {
  const out = [`# ${title} · 逐章审阅批注`, '', `导出时间：${exportedAt}`, ''];
  let count = 0;
  for (const ch of chapters) {
    const note = (notes[ch.id] ?? '').trim();
    if (!note) continue;
    count += 1;
    out.push(`## ${ch.label} ${ch.title}`, '', note, '');
  }
  if (count === 0) {
    out.push('（暂无批注记录）', '');
  }
  return out.join('\n');
}
