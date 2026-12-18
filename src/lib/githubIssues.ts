// GitHub open issue 的展示文本：纯函数，不发请求。
// 面板只给作者看「有几条、每条一句话、链接去原文」——原始 issue 标题里 [验收]
// 这类方括号前缀拆出来当标签，正文抹掉 Markdown 后取开头一句。

export interface IssueTitleParts {
  tag: string;
  title: string;
}

/** 把 issue 标题开头的 [验收] / 【咨询】 拆成 tag；没有就留空。 */
export function splitIssueTag(rawTitle: string): IssueTitleParts {
  const title = String(rawTitle ?? '').trim();
  const m = title.match(/^[\[【]([^\]】]{1,24})[\]】]\s*(.*)$/);
  if (!m) return { tag: '', title };
  const rest = m[2].trim();
  return { tag: m[1].trim(), title: rest || title };
}

/** 正文 → 一句话摘要（去掉代码块/链接语法/标题记号，只取开头）。 */
export function oneLineIssueSummary(body: string | null | undefined, maxLength = 120): string {
  const text = String(body ?? '')
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/!\[[^\]]*\]\([^)]*\)/g, ' ')
    .replace(/\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/<[^>]+>/g, ' ')
    .replace(/^#{1,6}\s*/gm, '')
    .replace(/^\s*[-*+]\s+/gm, '')
    .replace(/\*\*|__|[*_`~]/g, '')
    .replace(/\s+/g, ' ')
    .trim();
  if (!text) return '';
  return text.length > maxLength ? `${text.slice(0, maxLength)}…` : text;
}