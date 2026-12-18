import test from 'node:test';
import assert from 'node:assert/strict';
import type { LlmModelProfile, PipelineRunnerConfig } from '../types';
import {
  deriveWebWriterProfile,
  ensureWebWriterProfiles,
  findWebWriter,
  isWebWriterProfile,
  selectableStepProfiles,
  stripWebWrapper,
  WEB_WRITER_REGISTRY,
  webWriterThinkingOn,
} from './webWriter';

function apiProfile(id: string, modelId = id): LlmModelProfile {
  return {
    id,
    name: `档案 ${id}`,
    provider: 'openai-compatible',
    presetId: id,
    modelId,
    baseUrl: 'https://api.example.com/v1',
    apiKeyEnvVar: 'EXAMPLE_API_KEY',
    temperature: 0.4,
    maxTokens: 2048,
  };
}

function runnerConfig(llmProfiles: LlmModelProfile[]): Pick<PipelineRunnerConfig, 'llmProfiles'> {
  return { llmProfiles };
}

test('登记表顺序、内容固定，按 modelId 查找', () => {
  assert.deepEqual(
    WEB_WRITER_REGISTRY.map(({ id, name, site, ready }) => [id, name, site, ready]),
    [
      ['chatgpt', '网页 ChatGPT', 'https://chatgpt.com/', true],
      ['gemini', '网页 Gemini', 'https://gemini.google.com/', false],
      ['deepseek', '网页 DeepSeek', 'https://chat.deepseek.com/', false],
      ['zhipu', '网页智谱', 'https://chatglm.cn/', false],
    ],
  );
  assert.equal(findWebWriter('chatgpt')?.name, '网页 ChatGPT');
  assert.equal(findWebWriter('missing'), undefined);
});

test('自动上架只补 ready 写手，重复归一化幂等且不修改入参', () => {
  const original = [apiProfile('api-a'), apiProfile('api-b')];
  const before = structuredClone(original);
  const first = ensureWebWriterProfiles(original);
  const second = ensureWebWriterProfiles(first);
  assert.deepEqual(first, [...original, deriveWebWriterProfile(WEB_WRITER_REGISTRY[0])]);
  assert.deepEqual(second, first);
  assert.deepEqual(original, before);
  assert.equal(first.filter((profile) => isWebWriterProfile(profile)).length, 1);
  assert.equal(
    first.some((profile) => isWebWriterProfile(profile) && profile.modelId === 'gemini'),
    false,
  );
  assert.equal(
    first.some((profile) => isWebWriterProfile(profile) && profile.modelId === 'deepseek'),
    false,
  );
  assert.equal(
    first.some((profile) => isWebWriterProfile(profile) && profile.modelId === 'zhipu'),
    false,
  );
});

test('已有网页档案对象与内容原样保留，不重复追加', () => {
  const existing = {
    ...deriveWebWriterProfile(WEB_WRITER_REGISTRY[0]),
    name: '用户自定义网页写手名',
    temperature: 0.7,
  };
  const input = [apiProfile('api'), existing];
  const snapshot = structuredClone(input);
  const output = ensureWebWriterProfiles(input);
  assert.equal(output.length, 2);
  assert.equal(output[0], input[0]);
  assert.equal(output[1], existing);
  assert.deepEqual(existing, snapshot[1]);
  assert.deepEqual(input, snapshot);
});

test('deriveWebWriterProfile 按登记项派生完整档案', () => {
  assert.deepEqual(deriveWebWriterProfile(WEB_WRITER_REGISTRY[0]), {
    id: 'web-chatgpt',
    name: '网页 ChatGPT',
    provider: 'web',
    presetId: 'web-chatgpt',
    modelId: 'chatgpt',
    baseUrl: 'https://chatgpt.com/',
    apiKeyEnvVar: '',
    temperature: 0,
    maxTokens: 0,
  });
});

test('selectableStepProfiles 保持 API 顺序，并补齐缺失的 ready 写手档案', () => {
  const apiA = apiProfile('api-a');
  const apiB = apiProfile('api-b');
  const config = runnerConfig([apiA, apiB]);
  const choices = selectableStepProfiles(config);
  assert.equal(choices[0], apiA);
  assert.equal(choices[1], apiB);
  assert.deepEqual(
    choices.slice(2).map((profile) => [profile.id, profile.modelId, profile.provider]),
    [['web-chatgpt', 'chatgpt', 'web']],
  );
});

test('selectableStepProfiles 复用配置中的 ready 写手档案并排除未 ready 与其他 web 档案', () => {
  const api = apiProfile('api');
  const savedWriter = { ...deriveWebWriterProfile(WEB_WRITER_REGISTRY[0]), name: '已保存名称' };
  const unready = deriveWebWriterProfile(WEB_WRITER_REGISTRY[1]);
  const choices = selectableStepProfiles(runnerConfig([api, savedWriter, unready]));
  assert.equal(choices.length, 2);
  assert.equal(choices[0], api);
  assert.equal(choices[1], savedWriter);
});

test('webWriterThinkingOn 将 LOW 关闭，其余三档开启', () => {
  assert.equal(webWriterThinkingOn('LOW'), false);
  assert.equal(webWriterThinkingOn('MEDIUM'), true);
  assert.equal(webWriterThinkingOn('HIGH'), true);
  assert.equal(webWriterThinkingOn('XHIGH'), true);
});

test('stripWebWrapper 去除带语言标记与不带语言标记的整段围栏', () => {
  assert.equal(stripWebWrapper('```markdown\n正文\n```'), '正文');
  assert.equal(stripWebWrapper('```\n正文\n```'), '正文');
});

test('stripWebWrapper 去除全角与半角冒号结尾的短引导语', () => {
  assert.equal(stripWebWrapper('以下是第 16 章正文：\n正文第一行'), '正文第一行');
  assert.equal(stripWebWrapper('Here is the chapter:\n正文第一行'), '正文第一行');
});

test('stripWebWrapper 保留纯正文、章节标题、对白首行与结尾内容', () => {
  const plain = '# 第16章　斗\n正文\n——完——';
  assert.equal(stripWebWrapper(plain), plain);
  const dialogue = '“你去哪？”\n他没有回答。';
  assert.equal(stripWebWrapper(dialogue), dialogue);
});

test('stripWebWrapper 规范 CRLF，保留超长引导行并剥除 56 字短引导语', () => {
  assert.equal(stripWebWrapper('  正文第一行\r\n正文第二行  '), '正文第一行\n正文第二行');
  const longLead = `${'很长的说明'.repeat(13)}：\n正文`;
  assert.equal(longLead.split('\n')[0].length, 66);
  assert.equal(stripWebWrapper(longLead), longLead);

  const boundaryLead = `${'很长的说明'.repeat(11)}：\n正文`;
  assert.equal(boundaryLead.split('\n')[0].length, 56);
  assert.equal(stripWebWrapper(boundaryLead), '正文');
});

test('stripWebWrapper 删除引导语后紧随的空行，确保正文首行位于第 1 行', () => {
  assert.equal(stripWebWrapper('以下是正文：\n\n正文第一段'), '正文第一段');
  assert.equal(stripWebWrapper('以下是正文：'), '');
  assert.equal(stripWebWrapper('以下是正文：\n'), '');
  assert.equal(stripWebWrapper('以下是正文：\n\n'), '');
  assert.equal(stripWebWrapper('好的，以下是正文：\n```\n正文\n```'), '正文');
  assert.equal(stripWebWrapper('Here is the chapter:\n```markdown\n正文\n```'), '正文');
});
