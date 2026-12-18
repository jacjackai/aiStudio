import type { LlmModelProfile, PipelineRunnerConfig, PipelineThinkingLevel } from '../types';

export interface WebWriterEntry {
  id: string;
  name: string;
  site: string;
  ready: boolean;
}

// 网页写手登记表是唯一真源；未验证的入口只登记，不自动上架。
export const WEB_WRITER_REGISTRY: readonly WebWriterEntry[] = [
  { id: 'chatgpt', name: '网页 ChatGPT', site: 'https://chatgpt.com/', ready: true },
  { id: 'gemini', name: '网页 Gemini', site: 'https://gemini.google.com/', ready: false },
  { id: 'deepseek', name: '网页 DeepSeek', site: 'https://chat.deepseek.com/', ready: false },
  { id: 'zhipu', name: '网页智谱', site: 'https://chatglm.cn/', ready: false },
];

export function isWebWriterProfile(
  profile: Pick<LlmModelProfile, 'provider'>,
): boolean {
  // 与本地席稍后扩展 LlmProviderType 的提交兼容；本文件在接线前也可独立编译。
  return String(profile.provider) === 'web';
}

export function findWebWriter(modelId: string): WebWriterEntry | undefined {
  return WEB_WRITER_REGISTRY.find((entry) => entry.id === modelId);
}

export function deriveWebWriterProfile(entry: WebWriterEntry): LlmModelProfile {
  return {
    id: `web-${entry.id}`,
    name: entry.name,
    provider: 'web' as LlmModelProfile['provider'],
    presetId: `web-${entry.id}`,
    modelId: entry.id,
    baseUrl: entry.site,
    apiKeyEnvVar: '',
    temperature: 0,
    maxTokens: 0,
  };
}

// 只追加缺失的 ready 档案；原有对象、内容和顺序均保持不变。
export function ensureWebWriterProfiles<T extends LlmModelProfile>(
  profiles: readonly T[],
): (T | LlmModelProfile)[] {
  const result: (T | LlmModelProfile)[] = [...profiles];
  for (const entry of WEB_WRITER_REGISTRY) {
    if (!entry.ready) continue;
    const exists = profiles.some(
      (profile) => isWebWriterProfile(profile) && profile.modelId === entry.id,
    );
    if (!exists) result.push(deriveWebWriterProfile(entry));
  }
  return result;
}

// API 档案保持原顺序；ready 写手排在其后，优先复用已保存的对应档案。
export function selectableStepProfiles(
  config: Pick<PipelineRunnerConfig, 'llmProfiles'>,
): LlmModelProfile[] {
  const apiProfiles = config.llmProfiles.filter(
    (profile) => !isWebWriterProfile(profile),
  );
  const webProfiles = WEB_WRITER_REGISTRY.filter((entry) => entry.ready).map(
    (entry) =>
      config.llmProfiles.find(
        (profile) => isWebWriterProfile(profile) && profile.modelId === entry.id,
      ) ?? deriveWebWriterProfile(entry),
  );
  return [...apiProfiles, ...webProfiles];
}

export function webWriterThinkingOn(thinking: PipelineThinkingLevel): boolean {
  return thinking !== 'LOW';
}

// 只识别明确的整段包装，避免误删正文中的标题、对白或尾注。
export function stripWebWrapper(text: string): string {
  let result = text.trim().replace(/\r\n/g, '\n');

  // 围栏与引导语可能嵌套（引导语后才出现围栏），最多处理三轮并在稳定时提前停止。
  for (let pass = 0; pass < 3; pass += 1) {
    const before = result;
    const lines = result.split('\n');

    // 仅剥除包住全文的单一围栏。
    if (
      lines.length >= 2 &&
      /^```[^\n]*$/.test(lines[0]) &&
      lines[lines.length - 1].trim() === '```'
    ) {
      result = lines.slice(1, -1).join('\n').trim();
    }

    const bodyLines = result.split('\n');
    const firstLine = bodyLines[0] ?? '';
    const isShortLeadIn =
      firstLine.length <= 60 &&
      /^[^「」『』“”]*[：:]$/.test(firstLine);

    if (isShortLeadIn) {
      const remainingLines = bodyLines.slice(1);
      // 无正文时也必须剥掉引导语；有正文时同时清除其后的空行。
      while (remainingLines.length > 0 && remainingLines[0].trim().length === 0) {
        remainingLines.shift();
      }
      result = remainingLines.join('\n');
    }

    if (result === before) break;
  }

  return result;
}
