import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { join } from 'node:path';

// 作者 2026-12-19 裁定：步骤不调用任何技能——技能文件可能变动，编排器不能依赖它。
// 这条测试守住：编排器代码与编排器自己的模板里，不许出现技能文件夹的路径。
// 谁再把技能文件路径写进步骤或模板，这里当场报出来。

const repoRoot = fileURLToPath(new URL('../../', import.meta.url));
const SKILL_PATH_RE = /system\/skills\b/;

// 编排器本体：接口、流水线、提示词、新建项目脚手架、规则、网页写手登记
const ORCHESTRATOR_CODE = [
  'server.ts',
  'src/lib/pipelineLogic.ts',
  'src/lib/serverPipelineRunner.ts',
  'src/lib/projectScaffold.ts',
  'src/lib/studioRules.ts',
  'src/lib/webWriter.ts',
];

// 已知且有意保留的例外（每条写明为什么不算「步骤使用技能文件」）
const ALLOWED: Record<string, RegExp[]> = {
  // 总览页数技能个数、列技能名给「文档与流程」看——只是展示，不是步骤；文件夹不在就当零个
  'server.ts': [/listDirSafe\('system\/skills'\)/],
};

const listTemplates = (dir: string, relDir: string, out: string[] = []): string[] => {
  for (const name of readdirSync(dir).sort()) {
    const abs = join(dir, name);
    const rel = `${relDir}/${name}`;
    if (statSync(abs).isDirectory()) listTemplates(abs, rel, out);
    else if (/\.(md|json|txt)$/.test(name)) out.push(rel);
  }
  return out;
};

test('编排器步骤不引用技能文件夹：代码里没有 system/skills 路径（总览页的展示列表除外）', () => {
  const hits: string[] = [];
  for (const rel of ORCHESTRATOR_CODE) {
    const lines = readFileSync(join(repoRoot, rel), 'utf-8').split(/\r?\n/);
    lines.forEach((line, idx) => {
      const text = line.trim();
      // 整行注释里提一提不算引用
      if (text.startsWith('//') || text.startsWith('*') || text.startsWith('/*')) return;
      if (!SKILL_PATH_RE.test(line)) return;
      const allowed = (ALLOWED[rel] ?? []).some((re) => re.test(line));
      if (!allowed) hits.push(`${rel}:${idx + 1}: ${text.slice(0, 120)}`);
    });
  }
  assert.deepEqual(hits, []);
});

test('编排器自己的模板（system/templates 全目录）不指向技能文件夹', () => {
  const hits = listTemplates(join(repoRoot, 'system/templates'), 'system/templates').filter((rel) =>
    SKILL_PATH_RE.test(readFileSync(join(repoRoot, rel), 'utf-8')),
  );
  assert.deepEqual(hits, []);
});

test('新建项目的三份初始文件指向编排器自己的脊柱模板，且那些模板文件都在', () => {
  // 2026-12-19 从脊柱技能拷进编排器模板目录（原件逐字一致），初始文件里的「起稿照…」改指自己这份
  const targets: Array<[string, string]> = [
    ['system/templates/project/outline/全书结构.md', 'system/templates/spine/spine-v2.md'],
    ['system/templates/project/outline/第一卷规划.md', 'system/templates/spine/beat-inventory.md'],
    ['system/templates/project/worldbuilding/世界观.md', 'system/templates/spine/three-layer-foundation.md'],
  ];
  for (const [scaffoldRel, templateRel] of targets) {
    assert.ok(readFileSync(join(repoRoot, scaffoldRel), 'utf-8').includes(`\`${templateRel}\``), `${scaffoldRel} 没指向 ${templateRel}`);
    assert.ok(existsSync(join(repoRoot, templateRel)), `${templateRel} 不在`);
  }
  // 脊椎模板里按相对路径提到的两份参考资料也要在（放在同一套里，原件不改）
  for (const rel of ['system/templates/spine/references/anti-patterns.md', 'system/templates/spine/references/genre-packs.md']) {
    assert.ok(existsSync(join(repoRoot, rel)), `${rel} 不在`);
  }
});
