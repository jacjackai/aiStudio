import express from 'express';
import { execFile } from 'node:child_process';
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';
import {
  extractEmbeddedReviewData,
  parseCharacterMarkdown,
  resolveSafeRepoPath,
} from './src/lib/workspaceParser.ts';
import {
  ARC_CHECKPOINT_QUESTIONS,
  evaluateArcCheckpoint,
  extractWorldAnchorLine,
  normalizeChapterNum,
  parseVolumeOneBeats,
  stripAsciiWs,
  type CardProjectContext,
} from './src/lib/studioRules.ts';
import { ServerPipelineManager } from './src/lib/serverPipelineRunner.ts';
import {
  AUTHOR_REDLINES_DEFAULT_REL,
  isValidApiKeyEnvVar,
  MODEL_STEP_CATALOG,
  resolveStepLlm,
  VALID_WORD_RANGES,
} from './src/lib/pipelineLogic.ts';
import { createProject } from './src/lib/projectScaffold.ts';
import { evidenceProblem, latestEvidencePerChapter, TASK_STATUSES } from './src/lib/devBoardLogic.ts';
import { oneLineIssueSummary, splitIssueTag } from './src/lib/githubIssues.ts';
import {
  ActiveProjectError,
  loadActiveProjectPaths,
} from './src/lib/activeProject.ts';
import {
  parseProjectDirName,
  resolveBookIdentity,
  resolveProjectIdentity,
  type ProjectIdentity,
} from './src/lib/projectIdentity.ts';
import type { ProjectPaths } from './src/lib/projectIdentity.ts';
import {
  listProjects,
  nextFreeProjectCode,
  resolveCurrentProject,
  setCurrentProjectDir,
  type ResolvedCurrentProject,
} from './src/lib/projectRegistry.ts';
import type { PipelineRunnerConfig, TargetWordRange } from './src/types.ts';

const execFileAsync = promisify(execFile);

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = __dirname;
const PORT = Number(process.env.PORT) || 3000;
const ENV_FILE_PATH = path.join(REPO_ROOT, '.env');

// 启动时只读恢复本机 .env 中的 *_API_KEY 变量；已有环境/Secrets 优先，绝不回显或写回。
async function loadEnvSecrets(): Promise<void> {
  let content = '';
  try {
    content = await fs.readFile(ENV_FILE_PATH, 'utf-8');
  } catch {
    return;
  }
  for (const rawLine of content.split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line || line.startsWith('#')) continue;
    const eq = line.indexOf('=');
    if (eq <= 0) continue;
    const name = line.slice(0, eq).trim();
    if (!isValidApiKeyEnvVar(name) || process.env[name]) continue;
    const value = line
      .slice(eq + 1)
      .trim()
      .replace(/^["']|["']$/g, '');
    if (!value || /[\r\n]/.test(value)) continue;
    process.env[name] = value;
  }
}

// 把密钥写入本机 .env（保留其他行）；只落本地，不回显、不回传、不入库。
async function upsertEnvSecret(name: string, value: string): Promise<void> {
  let content = '';
  try {
    content = await fs.readFile(ENV_FILE_PATH, 'utf-8');
  } catch {
    content = '';
  }
  const line = `${name}=${value}`;
  const pattern = new RegExp(`^\\s*${name}\\s*=.*$`, 'm');
  if (pattern.test(content)) {
    content = content.replace(pattern, () => line);
  } else {
    if (content && !content.endsWith('\n')) content += '\n';
    content += `${line}\n`;
  }
  await fs.writeFile(ENV_FILE_PATH, content, { encoding: 'utf-8', mode: 0o600 });
}
const GITHUB_REPO = 'jacjackai/aiStudio';

// 当前项目每次用到时现解析（本机设置 → 项目发现），不在模块顶层定死：切换项目后各接口立刻读新项目，
// 服务的读写路径全部由项目目录名＋项目自己的 pipeline_config.json 派生。
interface ActiveProject {
  dir: string;
  paths: ProjectPaths;
  identity: ProjectIdentity;
  current: ResolvedCurrentProject;
  // 项目自己的 ledger/pipeline_config.json（字数、废名、正文目录等）；读不到或解析不了＝空配置
  pipelineCfg: Record<string, unknown>;
}

async function loadActiveProject(): Promise<ActiveProject> {
  // 与流水线共用同一个入口（src/lib/activeProject.ts）：谁先读到坏配置都是同一句话
  const { current, pipelineCfg, paths } = await loadActiveProjectPaths(REPO_ROOT);
  return {
    dir: current.project.dir,
    paths,
    identity: resolveProjectIdentity(current.project.dir, pipelineCfg),
    current,
    pipelineCfg,
  };
}

function sendProjectError(res: express.Response, error: unknown): boolean {
  if (error instanceof ActiveProjectError) {
    if (error.kind === 'unresolved') {
      // 认不出当前项目：不是服务坏了，是等作者在顶栏选一本——单独给状态码和代号，界面照这个显示「请选择项目」
      res.status(409).json({ ok: false, code: 'NO_CURRENT_PROJECT', error: error.message });
    } else {
      res.status(500).json({ error: error.message });
    }
    return true;
  }
  return false;
}

// 只管「认不出当前项目」那一种：凡是靠当前项目的接口，认不出时一律回同一个 409＋代号（同 sendProjectError）。
// 别的错不在这里处理，交回各路由照各自的原样回——给本来就带 { ok: false, error } 或按 400 回的路由用
function sendUnresolvedProject(res: express.Response, error: unknown): boolean {
  if (!(error instanceof ActiveProjectError) || error.kind !== 'unresolved') return false;
  sendProjectError(res, error);
  return true;
}

// projects/README.md 的「当前项目」清单跟上新项目；没有这份索引就不动，不影响创建
async function appendProjectIndexLine(projectDir: string): Promise<void> {
  try {
    const indexPath = path.join(REPO_ROOT, 'projects', 'README.md');
    const raw = await fs.readFile(indexPath, 'utf-8');
    const parsed = parseProjectDirName(projectDir);
    if (!parsed || !raw.includes('## 当前项目') || raw.includes(`(${projectDir}/README.md)`)) return;
    const updated = `${raw.replace(/\n*$/, '\n')}- [${parsed.code}《${parsed.title}》](${projectDir}/README.md)\n`;
    await fs.writeFile(indexPath, updated, 'utf-8');
  } catch {
    // 索引是给人看的附属品：读不到、写不了都不拦创建
  }
}

interface DocEntry {
  id: string;
  title: string;
  group: string;
  path: string;
  description: string;
}

const SYSTEM_DOCS: DocEntry[] = [
  {
    id: 'repo-overview',
    title: '仓库总览',
    group: '系统与协作规范',
    path: 'system/repository-overview.md',
    description: 'gpt-novel 仓库目录结构与维护原则',
  },
  {
    id: 'collab',
    title: '跨席协作契约 (COLLAB)',
    group: '系统与协作规范',
    path: 'system/COLLAB.md',
    description: '总线布局、任务票与回执协议',
  },
  {
    id: 'writing-rules',
    title: '通用写作总则',
    group: '系统与协作规范',
    path: 'system/writing-rules.md',
    description: '通用文学性要求与章节创作规范',
  },
  {
    id: 'seat-ops',
    title: '席位运维手册',
    group: '系统与协作规范',
    path: 'system/seat-operations-manual.md',
    description: '通道配方、环境事实与故障处置',
  },
];

// 项目权威文档跟着当前项目走；标题只带卷名，简介只说文件是什么——本书的内容简介属于作品资料，不写死在工作台里
function projectDocs(paths: ProjectPaths, identity: ProjectIdentity): DocEntry[] {
  const group = '项目权威文档';
  return [
    {
      id: 'status',
      title: '项目状态声明 (STATUS)',
      group,
      path: paths.statusRel,
      description: '本项目版本状态的唯一权威声明',
    },
    {
      id: 'volume-plan',
      title: `${identity.volumeName}规划与拍点蓝图`,
      group,
      path: paths.planRel,
      description: `${identity.volumeName}的拍点蓝图，工作台出卡的直接依据`,
    },
    {
      id: 'book-structure',
      title: '全书结构',
      group,
      path: `${paths.projectRel}/outline/全书结构.md`,
      description: '全书旅程与跨卷承诺',
    },
    {
      id: 'worldbuilding',
      title: '世界观',
      group,
      path: paths.worldRel,
      description: '世界规则、历史、势力与地理',
    },
    {
      id: 'author-rulings',
      title: '作者裁定录',
      group,
      path: `${paths.projectRel}/作者裁定录.md`,
      description: '作者原话与关键裁定记录',
    },
    {
      id: 'acceptance-vars',
      title: '验收变量与标尺',
      group,
      path: `${paths.projectRel}/验收变量.md`,
      description: '每章验收取值、字数与禁词规则',
    },
  ];
}

async function readTextSafe(relPath: string): Promise<string | null> {
  const safePath = resolveSafeRepoPath(REPO_ROOT, relPath);
  if (!safePath) return null;
  try {
    return await fs.readFile(safePath, 'utf-8');
  } catch {
    return null;
  }
}

async function listDirSafe(relDir: string): Promise<string[]> {
  const safePath = resolveSafeRepoPath(REPO_ROOT, relDir);
  if (!safePath) return [];
  try {
    return await fs.readdir(safePath);
  } catch {
    return [];
  }
}

interface DevIdea {
  id: string;
  text: string;
  createdAt: string;
}

interface DevIdeasFile {
  schema: number;
  updatedAt: string;
  note: string;
  ideas: DevIdea[];
}

function normalizeDevIdea(raw: unknown): DevIdea | null {
  if (!raw || typeof raw !== 'object') return null;
  const r = raw as Record<string, unknown>;
  if (typeof r.id !== 'string' || typeof r.text !== 'string') return null;
  return {
    id: r.id,
    text: r.text,
    createdAt: typeof r.createdAt === 'string' ? r.createdAt : '',
  };
}

async function readDevIdeasFile(devIdeasRel: string): Promise<DevIdeasFile> {
  const abs = path.join(REPO_ROOT, devIdeasRel);
  let raw: string;
  try {
    raw = await fs.readFile(abs, 'utf-8');
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'ENOENT') {
      return { schema: 1, updatedAt: '', note: '', ideas: [] };
    }
    throw error;
  }
  // JSON 坏了要让面板报错，不能静默当成「0 条想法」。
  const parsed = JSON.parse(raw) as Partial<DevIdeasFile> & { ideas?: unknown };
  const ideas = Array.isArray(parsed.ideas)
    ? parsed.ideas.map(normalizeDevIdea).filter((x): x is DevIdea => x !== null)
    : [];
  return {
    schema: typeof parsed.schema === 'number' ? parsed.schema : 1,
    updatedAt: typeof parsed.updatedAt === 'string' ? parsed.updatedAt : '',
    note: typeof parsed.note === 'string' ? parsed.note : '',
    ideas,
  };
}

async function writeDevIdeasFile(devIdeasRel: string, file: DevIdeasFile): Promise<void> {
  const abs = path.join(REPO_ROOT, devIdeasRel);
  const tmp = `${abs}.tmp`;
  await fs.writeFile(tmp, `${JSON.stringify(file, null, 2)}\n`, 'utf-8');
  await fs.rename(tmp, abs);
}

async function startServer() {
  await loadEnvSecrets();
  const app = express();
  app.use(express.json());
  const pipelineManager = new ServerPipelineManager(REPO_ROOT);

  app.get('/api/health', (_req, res) => {
    res.json({ ok: true, workspace: 'gpt-novel', port: PORT });
  });

  // 当前项目正被占着的原因（切换中、批次启动中、在跑、暂停）：再要切换项目或新建后自动切换时，按原因说清楚怎么办
  const busyMessage = (reason: 'switching' | 'starting' | 'running' | 'paused'): string =>
    reason === 'switching'
      ? '正在切换项目，稍后再试'
      : reason === 'starting'
        ? '有批次正在启动，等它跑起来或启动失败后再切换项目'
        : reason === 'paused'
          ? '有批次暂停中，先停止再切换项目'
          : '有批次正在跑，先停止再切换项目';

  // 项目发现、当前项目与下一个空编号（顶栏项目选择器）
  app.get('/api/projects', async (_req, res) => {
    try {
      const projects = await listProjects(REPO_ROOT);
      const current = await resolveCurrentProject(REPO_ROOT);
      res.json({
        ok: true,
        projects,
        current: current.project,
        source: current.source,
        note: current.note,
        nextCode: nextFreeProjectCode(projects.map((p) => p.code)),
      });
    } catch (error) {
      res.status(500).json({ ok: false, error: error instanceof Error ? error.message : '读取项目列表失败' });
    }
  });

  // 切换当前项目：批次启动中、在跑或暂停时不许切（运行状态在内存里，跟着发起它的那个项目）。
  // 启动预检要等网络与文件，那几秒里状态还没变成 running——只认 running 的话，这一段就成了能切走的窗口。
  // 反过来也有窗口：这里查过「没批次在跑」之后，到本机设置落盘之间还有异步等待，那段时间里来的启动会认在旧书上。
  // 所以先占切换闸（第一个异步等待之前），占到才往下改设置；占不到就按原因拒
  app.post('/api/projects/switch', async (req, res) => {
    const dir = typeof req.body?.dir === 'string' ? req.body.dir.trim() : '';
    if (!dir) {
      res.status(400).json({ ok: false, error: '缺少项目目录名' });
      return;
    }
    if (!pipelineManager.beginProjectSwitch()) {
      res.status(409).json({ ok: false, error: busyMessage(pipelineManager.busyReason() ?? 'running') });
      return;
    }
    try {
      await setCurrentProjectDir(REPO_ROOT, dir);
      const projects = await listProjects(REPO_ROOT);
      res.json({ ok: true, projects, current: projects.find((p) => p.dir === dir) ?? null });
    } catch (error) {
      res.status(400).json({ ok: false, error: error instanceof Error ? error.message : '切换项目失败' });
    } finally {
      pipelineManager.endProjectSwitch();
    }
  });

  // 新建项目：先校验、全部内容在内存备齐，再一次落盘——校验不过盘上不留任何文件。
  // 建好记为当前项目；批次启动中、在跑或暂停时只建不切（理由同切换）。
  app.post('/api/projects', async (req, res) => {
    try {
      const body =
        req.body && typeof req.body === 'object'
          ? (req.body as Record<string, unknown>)
          : {};
      // 同一本书建两次是误操作：拦下并点出已有的那个，不靠换编号蒙混过去
      const known = await listProjects(REPO_ROOT);
      const title = typeof body.title === 'string' ? body.title : '';
      const duplicate = known.find((p) => p.title === title.trim());
      if (duplicate) {
        res.status(400).json({ ok: false, error: `已有同名项目：${duplicate.dir}` });
        return;
      }
      // 编号没给就取下一个空号，作者不用自己记
      const code =
        typeof body.code === 'string' && body.code.trim()
          ? body.code.trim()
          : nextFreeProjectCode(known.map((p) => p.code));
      // 编号被占着也不行（换了书名也一样）：一个编号只对应一本书
      const taken = known.find((p) => p.code === code);
      if (taken) {
        res.status(400).json({ ok: false, error: `编号已被占用：${taken.dir}` });
        return;
      }
      const created = await createProject(
        REPO_ROOT,
        {
          code,
          title,
          genre: typeof body.genre === 'string' ? body.genre : '',
          era: typeof body.era === 'string' ? body.era : '',
          repo: GITHUB_REPO,
        },
        { authorRedlinesDefaultRel: AUTHOR_REDLINES_DEFAULT_REL },
      );
      await appendProjectIndexLine(created.projectDir);
      // 建好记为当前项目：同样先占切换闸——占不到（有批次启动中／在跑／暂停，或另一次切换没落盘）就只建不切
      const switched = pipelineManager.beginProjectSwitch();
      if (switched) {
        try {
          await setCurrentProjectDir(REPO_ROOT, created.projectDir);
        } finally {
          pipelineManager.endProjectSwitch();
        }
      }
      const projects = await listProjects(REPO_ROOT);
      res.json({
        ok: true,
        projectDir: created.projectDir,
        files: created.files.length,
        switched,
        projects,
        current: (await resolveCurrentProject(REPO_ROOT)).project,
      });
    } catch (error) {
      res.status(400).json({ ok: false, error: error instanceof Error ? error.message : '新建项目失败' });
    }
  });

  app.get('/api/workspace', async (_req, res) => {
    try {
      const { paths, identity, current, pipelineCfg } = await loadActiveProject();
      const [
        pipelineRaw,
        statusRaw,
        worldRaw,
        charFiles,
        skillEntries,
        taskFiles,
        draftFiles,
      ] = await Promise.all([
        readTextSafe(paths.configRel),
        readTextSafe(paths.statusRel),
        readTextSafe(paths.worldRel),
        listDirSafe(paths.charsRel),
        listDirSafe('system/skills'),
        listDirSafe('.collab/tasks'),
        listDirSafe(paths.draftsRel),
      ]);

      let pipelineConfig: Record<string, unknown> = {};
      if (pipelineRaw) {
        try {
          pipelineConfig = JSON.parse(pipelineRaw);
        } catch {
          pipelineConfig = {};
        }
      }

      const characterCount = charFiles.filter(
        (f) => f.endsWith('.md') && f !== 'README.md',
      ).length;
      const skillCount = skillEntries.filter((f) => !f.startsWith('.')).length;
      const collabTaskCount = taskFiles.filter((f) => f.endsWith('.md')).length;
      const archivedChapters = draftFiles.filter((f) =>
        /^第\d{2}章\.md$/.test(f),
      ).length;

      res.json({
        projectDir: identity.dir,
        projectTitle: `《${identity.title}》`,
        projectCode: identity.code,
        volumeName: identity.volumeName,
        genre: identity.genre,
        era: identity.era,
        // 本机设置没直接定下当前项目时（认了唯一的那本书），说明它是怎么定下来的
        currentProjectNote: current.note,
        // 界面拼路径只认这几条，不在前端再按目录名推一遍
        volumePlanPath: paths.planRel,
        worldPath: paths.worldRel,
        draftsDir: paths.draftsRel,
        cardsDir: paths.cardsRel,
        // 初始化卡的本书信息：书目、人物档案目录、世界观一句话、视角人物表，都取自当前项目
        cardContext: {
          book: resolveBookIdentity(identity.dir, pipelineCfg),
          charactersDirRel: paths.charsRel,
          worldRel: paths.worldRel,
          povNames: String(pipelineCfg.pov_names ?? '')
            .split(',')
            .map((name) => name.trim())
            .filter(Boolean),
          worldAnchorLine: worldRaw ? extractWorldAnchorLine(worldRaw, identity.era) : '',
        } satisfies CardProjectContext,
        pipelineConfig,
        statusMarkdown: statusRaw ?? '',
        counts: {
          characters: characterCount,
          skills: skillCount,
          collabTasks: collabTaskCount,
          archivedChapters,
        },
        diagrams: [
          {
            id: 'chapter-pipeline',
            title: '章节编排器流程（章节生命周期）',
            url: '/diagrams/chapter-pipeline-flow.html',
          },
          {
            id: 'planner-readlist',
            title: '章节规划器读单流程',
            url: '/diagrams/planner-readlist-flow.html',
          },
        ],
      });
    } catch (error) {
      if (sendProjectError(res, error)) return;
      console.error('Failed to load workspace overview:', error);
      res.status(500).json({ error: '无法读取工作区概况' });
    }
  });

  app.put('/api/workspace/pipeline-config', async (req, res) => {
    try {
      const { paths } = await loadActiveProject();
      const safeCfgPath = resolveSafeRepoPath(REPO_ROOT, paths.configRel);
      if (!safeCfgPath) {
        res.status(400).json({ ok: false, error: '受限的项目配置路径' });
        return;
      }

      const body =
        req.body && typeof req.body === 'object'
          ? (req.body as Record<string, unknown>)
          : {};
      const existing = await loadPipelineConfig(paths);
      const updated: Record<string, unknown> = { ...existing };

      if (body.char_min !== undefined) {
        const val = Number(body.char_min);
        if (!Number.isInteger(val) || val < 500 || val > 10000) {
          res.status(400).json({
            ok: false,
            error: '字数下限 (char_min) 必须为 500 到 10000 之间的整数',
          });
          return;
        }
        updated.char_min = val;
      }

      const effectiveMin =
        typeof updated.char_min === 'number' ? updated.char_min : 2000;

      if (body.char_max !== undefined) {
        const val = Number(body.char_max);
        if (!Number.isInteger(val) || val < effectiveMin || val > 15000) {
          res.status(400).json({
            ok: false,
            error: `字数上限 (char_max) 必须为 ${effectiveMin} 到 15000 之间的整数`,
          });
          return;
        }
        updated.char_max = val;
      } else if (
        typeof updated.char_max === 'number' &&
        updated.char_max < effectiveMin
      ) {
        res.status(400).json({
          ok: false,
          error: '字数下限不能高于当前字数上限',
        });
        return;
      }

      if (body.target_word_range !== undefined) {
        const range = String(body.target_word_range).trim() as TargetWordRange;
        if (!VALID_WORD_RANGES.includes(range)) {
          res.status(400).json({
            ok: false,
            error: '字数软目标不在允许区间内',
          });
          return;
        }
        updated.target_word_range = range;
      }

      if (body.forbid_names !== undefined) {
        if (typeof body.forbid_names !== 'string' || body.forbid_names.length > 2000) {
          res.status(400).json({
            ok: false,
            error: '全书废名清单格式不正确或过长',
          });
          return;
        }
        updated.forbid_names = body.forbid_names.trim();
      }

      if (body.banned_words !== undefined) {
        if (typeof body.banned_words !== 'string' || body.banned_words.length > 2000) {
          res.status(400).json({
            ok: false,
            error: '全局禁词格式不正确或过长',
          });
          return;
        }
        updated.banned_words = body.banned_words.trim();
      }

      const tmpPath = `${safeCfgPath}.tmp`;
      await fs.mkdir(path.dirname(safeCfgPath), { recursive: true });
      await fs.writeFile(
        tmpPath,
        `${JSON.stringify(updated, null, 2)}\n`,
        'utf-8',
      );
      await fs.rename(tmpPath, safeCfgPath);

      res.json({ ok: true, pipelineConfig: updated });
    } catch (error) {
      if (sendProjectError(res, error)) return;
      console.error('Failed to update project pipeline config:', error);
      res.status(500).json({ ok: false, error: '保存项目管线配置失败' });
    }
  });

  app.get('/api/characters', async (_req, res) => {
    try {
      const { paths } = await loadActiveProject();
      const files = await listDirSafe(paths.charsRel);
      const mdFiles = files
        .filter((f) => f.endsWith('.md') && f !== 'README.md')
        .sort((a, b) => a.localeCompare(b, 'zh-CN'));

      const characters = await Promise.all(
        mdFiles.map(async (filename) => {
          const cardPath = `${paths.charsRel}/${filename}`;
          const raw = await readTextSafe(cardPath);
          return { ...parseCharacterMarkdown(filename, raw ?? ''), path: cardPath };
        }),
      );

      res.json({ characters });
    } catch (error) {
      if (sendProjectError(res, error)) return;
      console.error('Failed to load characters:', error);
      res.status(500).json({ error: '无法读取人物档案目录' });
    }
  });

  app.get('/api/chapters', async (_req, res) => {
    try {
      const { paths, identity } = await loadActiveProject();
      const draftFiles = (await listDirSafe(paths.draftsRel))
        .filter((f) => /^第\d{2}章\.md$/.test(f))
        .sort();

      const liveChapters = (
        await Promise.all(
          draftFiles.map(async (file) => {
            const m = file.match(/^第(\d{2})章\.md$/);
            if (!m) return null;
            const num = m[1];
            const draftPath = `${paths.draftsRel}/${file}`;
            const cardPath = `${paths.cardsRel}/第${num}章.md`;
            const [raw, cardRaw] = await Promise.all([
              readTextSafe(draftPath),
              readTextSafe(cardPath),
            ]);
            if (!raw) return null;
            // 「状态」＝这份正文文件最后一次落盘的日期（按文件实测，不写死某一天）
            const draftAbs = resolveSafeRepoPath(REPO_ROOT, draftPath);
            const modified = draftAbs
              ? (await fs.stat(draftAbs).catch(() => null))?.mtime
              : null;
            const verified = modified
              ? `${modified.toISOString().slice(0, 10)} 落盘`
              : '—';

            const lines = raw.split(/\r?\n/);
            const headingMatch = raw.match(/^#\s+(.+)$/m);
            const title = headingMatch
              ? headingMatch[1].trim()
              : `第${num}章`;
            const parasData = lines
              .map((text, idx) => ({ line: idx + 1, text: text.trim() }))
              .filter((p) => p.text.length > 0);
            const chars = stripAsciiWs(raw).length;

            return {
              n: Number(num),
              label: `CH-${num}`,
              title,
              chars,
              lines: lines.length,
              paras: parasData.length,
              paras_data: parasData,
              card: cardRaw ?? '（暂无对应章节卡）',
              author: `现行${identity.volumeName}定稿`,
              verified,
              path: draftPath,
              card_path: cardRaw ? cardPath : '—',
            };
          }),
        )
      ).filter((item): item is NonNullable<typeof item> => item !== null);

      res.json({
        archivedNotice: `当前展示${identity.volumeName}现行正文（已同步章节卡与逐行文本），可直接点击行号做逐句批注与导出。`,
        chapters: liveChapters,
      });
    } catch (error) {
      if (sendProjectError(res, error)) return;
      console.error('Failed to load chapters:', error);
      res.status(500).json({ error: '无法读取章节数据' });
    }
  });

  app.get('/api/docs-index', async (_req, res) => {
    try {
      const { paths, identity } = await loadActiveProject();
      const taskFiles = (await listDirSafe('.collab/tasks'))
        .filter((f) => f.endsWith('.md'))
        .sort();
      const collabEntries: DocEntry[] = taskFiles.map((file) => ({
        id: `task-${file}`,
        title: file.replace(/\.md$/, ''),
        group: '协作总线任务票 (.collab/tasks)',
        path: `.collab/tasks/${file}`,
        description: '双席协作任务与状态记录',
      }));

      res.json({
        docs: [...projectDocs(paths, identity), ...SYSTEM_DOCS, ...collabEntries],
      });
    } catch (error) {
      if (sendProjectError(res, error)) return;
      console.error('Failed to build docs index:', error);
      res.status(500).json({ error: '无法获取文档索引' });
    }
  });

  app.get('/api/docs', async (req, res) => {
    const requestedPath =
      typeof req.query.path === 'string' ? req.query.path : '';
    const safePath = resolveSafeRepoPath(REPO_ROOT, requestedPath);
    if (!safePath) {
      res.status(400).json({ error: '无效或受限的文件路径' });
      return;
    }
    try {
      const content = await fs.readFile(safePath, 'utf-8');
      res.json({ path: requestedPath, content });
    } catch {
      res.status(404).json({ error: '未找到目标文档' });
    }
  });

  async function loadPipelineConfig(paths: ProjectPaths) {
    const raw = await readTextSafe(paths.configRel);
    if (!raw) return {};
    try {
      return JSON.parse(raw) as Record<string, unknown>;
    } catch {
      return {};
    }
  }

  async function runPythonScript(args: string[]) {
    try {
      const { stdout, stderr } = await execFileAsync('python3', args, {
        cwd: REPO_ROOT,
        timeout: 15000,
        maxBuffer: 1024 * 1024,
      });
      return { exitCode: 0, stdout, stderr };
    } catch (err: unknown) {
      const e = err as {
        code?: number | string;
        stdout?: string;
        stderr?: string;
        message?: string;
      };
      return {
        exitCode: typeof e.code === 'number' ? e.code : 1,
        stdout: e.stdout ?? '',
        stderr: e.stderr ?? e.message ?? '',
      };
    }
  }

  async function computeArcCheckpointStatus(paths: ProjectPaths) {
    const [stateRaw, emergenceRaw, draftFiles, cardFiles] = await Promise.all([
      readTextSafe(paths.planningStateRel),
      readTextSafe(paths.emergenceRel),
      listDirSafe(paths.draftsRel),
      listDirSafe(paths.cardsRel),
    ]);

    let lastCheckpointChapter = 0;
    let interval = 4;
    if (stateRaw) {
      try {
        const parsed = JSON.parse(stateRaw) as Record<string, unknown>;
        if (typeof parsed.last_arc_checkpoint_chapter === 'number') {
          lastCheckpointChapter = parsed.last_arc_checkpoint_chapter;
        }
        if (
          typeof parsed.arc_checkpoint_interval === 'number' &&
          parsed.arc_checkpoint_interval > 0
        ) {
          interval = parsed.arc_checkpoint_interval;
        }
      } catch {
        // fallback defaults
      }
    }

    let pendingEmergences = 0;
    if (emergenceRaw) {
      try {
        const emData = JSON.parse(emergenceRaw) as {
          entries?: Array<Record<string, unknown>>;
        };
        if (Array.isArray(emData.entries)) {
          pendingEmergences = emData.entries.filter((e) => {
            const st = String(e.status ?? 'pending').toLowerCase();
            return !['accepted', 'rejected', 'resolved', 'closed'].includes(st);
          }).length;
        }
      } catch {
        pendingEmergences = 0;
      }
    }

    const nums = [...draftFiles, ...cardFiles]
      .map((f) => f.match(/^第(\d{2})章\.md$/)?.[1])
      .filter((n): n is string => Boolean(n))
      .map((n) => Number(n));
    const latestChapter = nums.length > 0 ? Math.max(...nums) : 0;

    return evaluateArcCheckpoint({
      latestChapter,
      lastCheckpointChapter,
      interval,
      pendingEmergences,
    });
  }

  app.get('/api/studio/arc-checkpoint', async (_req, res) => {
    try {
      const { paths } = await loadActiveProject();
      const status = await computeArcCheckpointStatus(paths);
      res.json({ status, questions: ARC_CHECKPOINT_QUESTIONS });
    } catch (error) {
      if (sendProjectError(res, error)) return;
      console.error('Failed to evaluate arc checkpoint:', error);
      res.status(500).json({ error: '无法评估幕间巡检状态' });
    }
  });

  app.post('/api/studio/arc-checkpoint/ack', async (req, res) => {
    try {
      const { paths } = await loadActiveProject();
      const safeStatePath = resolveSafeRepoPath(REPO_ROOT, paths.planningStateRel);
      if (!safeStatePath) {
        res.status(400).json({ error: '受限的文件路径' });
        return;
      }
      const currentStatus = await computeArcCheckpointStatus(paths);

      const rawTarget = req.body?.chapter;
      const targetChapter =
        typeof rawTarget === 'number' && Number.isInteger(rawTarget) && rawTarget >= 0 && rawTarget <= 99
          ? rawTarget
          : currentStatus.latestChapter;

      const stateRaw = await fs.readFile(safeStatePath, 'utf-8');
      const stateObj = JSON.parse(stateRaw) as Record<string, unknown>;
      stateObj.last_arc_checkpoint_chapter = targetChapter;
      await fs.writeFile(
        safeStatePath,
        `${JSON.stringify(stateObj, null, 2)}\n`,
        'utf-8',
      );

      const updatedStatus = await computeArcCheckpointStatus(paths);
      res.json({
        ok: true,
        status: updatedStatus,
        questions: ARC_CHECKPOINT_QUESTIONS,
      });
    } catch (error) {
      if (sendProjectError(res, error)) return;
      console.error('Failed to acknowledge arc checkpoint:', error);
      res.status(500).json({ error: '更新幕间巡检基准失败' });
    }
  });

  app.get('/api/studio/pipeline/config', async (_req, res) => {
    try {
      const config = await pipelineManager.loadConfig();
      res.json({
        config,
        providerConfigured: pipelineManager.isProviderConfigured(config.llm),
        geminiConfigured: pipelineManager.isGeminiConfigured(),
        modelLabel: pipelineManager.getModelLabel(config.llm),
        envStatuses: pipelineManager.getEnvStatuses(),
        runState: pipelineManager.getRunState(),
        progress: await pipelineManager.getProgress(),
      });
    } catch (error) {
      if (sendProjectError(res, error)) return;
      console.error('Failed to load pipeline config:', error);
      res.status(500).json({ error: '无法读取自动流水线配置' });
    }
  });

  app.put('/api/studio/pipeline/config', async (req, res) => {
    try {
      const saved = await pipelineManager.saveConfig(req.body ?? {});
      res.json({
        ok: true,
        config: saved,
        providerConfigured: pipelineManager.isProviderConfigured(saved.llm),
        geminiConfigured: pipelineManager.isGeminiConfigured(),
        modelLabel: pipelineManager.getModelLabel(saved.llm),
        envStatuses: pipelineManager.getEnvStatuses(),
        runState: pipelineManager.getRunState(),
      });
    } catch (error) {
      if (sendProjectError(res, error)) return;
      const msg = error instanceof Error ? error.message : '保存自动流水线配置失败';
      const isValidationError =
        msg.includes('接口') ||
        msg.includes('模型') ||
        msg.includes('档案') ||
        msg.includes('https://') ||
        msg.includes('公网域名');
      if (isValidationError) {
        res.status(400).json({ ok: false, error: msg });
        return;
      }
      console.error('Failed to save pipeline config:', error);
      res.status(500).json({ ok: false, error: msg });
    }
  });

  app.get('/api/studio/pipeline/status', async (_req, res) => {
    const config = await pipelineManager.loadConfig().catch(() => null);
    res.json({
      providerConfigured: config ? pipelineManager.isProviderConfigured(config.llm) : false,
      geminiConfigured: pipelineManager.isGeminiConfigured(),
      modelLabel: pipelineManager.getModelLabel(config?.llm),
      envStatuses: pipelineManager.getEnvStatuses(),
      runState: pipelineManager.getRunState(),
    });
  });

  // 开发面板：dev_plan.json 真源 + 活运行数据；任务状态在页上改、写回真源文件
  app.get('/api/studio/dev-board', async (_req, res) => {
    try {
      const { paths } = await loadActiveProject();
      const config = await pipelineManager.loadConfig();
      const profile = config.writingProfiles.find((w) => w.id === config.activeWritingProfileId) ?? null;
      const steps = MODEL_STEP_CATALOG.map((step) => {
        const resolved = resolveStepLlm(config, step.id);
        return resolved
          ? {
              stepId: step.id,
              modelId: resolved.llm.modelId,
              temperature: resolved.temperature,
              maxTokens: resolved.maxTokens,
              thinking: resolved.thinking,
              allowThinkingFallback: resolved.allowThinkingFallback,
            }
          : null;
      }).filter(Boolean);
      const runState = pipelineManager.getRunState();
      const runsDir = path.join(REPO_ROOT, paths.runsRel);
      const runEntries = (await fs.readdir(runsDir).catch(() => [] as string[])).sort().reverse().slice(0, 8);
      const evidences = [];
      for (const name of runEntries) {
        try {
          evidences.push(JSON.parse(await fs.readFile(path.join(runsDir, name, 'evidence.json'), 'utf-8')));
        } catch { /* 旧 run 证据缺失跳过 */ }
      }
      let pendingEmergences = 0;
      try {
        const em = JSON.parse(await fs.readFile(path.join(REPO_ROOT, paths.emergenceRel), 'utf-8')) as {
          entries?: Array<{ status?: string }>;
        };
        pendingEmergences = (em.entries ?? []).filter((e2) =>
          !['accepted', 'rejected', 'resolved', 'closed'].includes(String(e2.status ?? 'pending').toLowerCase()),
        ).length;
      } catch { /* 无登记文件＝0 */ }
      let plan: Record<string, unknown> | null = null;
      try {
        plan = JSON.parse(await fs.readFile(path.join(REPO_ROOT, paths.devPlanRel), 'utf-8'));
      } catch { /* 真源缺失时面板显示空态 */ }
      // 问题所在：章节非正常态＋证据包结论（更早的证据属历史，不翻）。
      // 证据包是落盘真源——服务重启后 runState.chapters 归零，仍要看得到上次 WARN
      // （2026-12-18：最新第 16 章证据 ghost_reference_hits=2，而原页面显示「当前无告警」）。
      const problems: Array<{ kind: string; text: string; ref?: string }> = [];
      const durableChapters = new Set<string>();
      for (const ev of latestEvidencePerChapter(evidences)) {
        const problem = evidenceProblem(ev);
        if (!problem) continue;
        durableChapters.add(String(ev.chapter));
        problems.push(problem);
      }
      for (const ch of runState.chapters ?? []) {
        // 同一章已有证据包结论时不重复列（不重复计入「待复核章」计数）
        if (
          (ch.status === 'needs_review' || ch.status === 'failed') &&
          durableChapters.has(String(ch.chapterNum))
        ) {
          continue;
        }
        if (ch.status === 'needs_review') problems.push({ kind: '待复核', text: `第 ${ch.chapterNum} 章：${ch.stage}`, ref: '运行状态' });
        if (ch.status === 'failed') problems.push({ kind: '机检失败', text: `第 ${ch.chapterNum} 章：rc=${ch.draftCheckRc ?? '?'}`, ref: '运行状态' });
        if (ch.status === 'paused') problems.push({ kind: '已暂停', text: `第 ${ch.chapterNum} 章：${ch.stage}`, ref: '运行状态' });
      }
      for (const ev of evidences.slice(0, 1)) {
        for (const d of ev.diagnostics ?? []) {
          if (d.startsWith('调用实测')) continue;
          if (/失败|降级|未审|WARN|待复核|拦停/.test(d)) {
            problems.push({ kind: '运行告警', text: d.slice(0, 180), ref: ev.run_id ?? '' });
          }
        }
      }
      res.json({
        plan,
        live: {
          activeWritingProfileId: config.activeWritingProfileId,
          profileName: profile?.name ?? '',
          mode: config.mode,
          workMode: config.workMode,
          startChapter: config.startChapter,
          endChapter: config.endChapter,
          steps,
          lastRun: runState ? { runId: runState.runId, status: runState.status, currentStage: runState.currentStage } : null,
          recentRuns: evidences.map((e) => ({ run_id: e.run_id, chapter: e.chapter, verdict: e.verdict, ts: e.ts })),
          pendingEmergences,
          problems,
        },
      });
    } catch (error) {
      if (sendUnresolvedProject(res, error)) return;
      res.status(500).json({ ok: false, error: error instanceof Error ? error.message : '开发面板聚合失败' });
    }
  });

  // 任务状态写回：页上下拉 → dev_plan.json（真源在 git，提交由席位收口）
  app.post('/api/studio/dev-board/task-status', async (req, res) => {
    try {
      const body = req.body as { id?: string; status?: string };
      const id = String(body.id ?? '');
      const status = String(body.status ?? '');
      if (!id || !status) throw new Error('缺少 id 或 status');
      const { paths } = await loadActiveProject();
      const planPath = path.join(REPO_ROOT, paths.devPlanRel);
      const plan = JSON.parse(await fs.readFile(planPath, 'utf-8')) as {
        updatedAt?: string;
        tasks?: Array<{ id: string; status: string; subtasks?: Array<{ id: string; status: string }> }>;
      };
      if (!(TASK_STATUSES as readonly string[]).includes(status)) {
        throw new Error(`非法状态：${status}`);
      }
      let hit = false;
      for (const t of plan.tasks ?? []) {
        if (t.id === id) { t.status = status; hit = true; }
        for (const st of t.subtasks ?? []) {
          if (st.id === id) { st.status = status; hit = true; }
        }
      }
      if (!hit) throw new Error(`未找到任务：${id}`);
      plan.updatedAt = new Date().toISOString();
      await fs.writeFile(planPath, `${JSON.stringify(plan, null, 2)}\n`, 'utf-8');
      res.json({ ok: true, updatedAt: plan.updatedAt });
    } catch (error) {
      if (sendUnresolvedProject(res, error)) return;
      res.status(400).json({ ok: false, error: error instanceof Error ? error.message : '状态写回失败' });
    }
  });

  // 想法池：写不出「完成后是什么样」的事项先放这里，不占任务列表。
  app.get('/api/studio/dev-ideas', async (_req, res) => {
    try {
      const { paths } = await loadActiveProject();
      const file = await readDevIdeasFile(paths.devIdeasRel);
      res.json({ ok: true, updatedAt: file.updatedAt, note: file.note, ideas: file.ideas });
    } catch (error) {
      if (sendUnresolvedProject(res, error)) return;
      res.status(500).json({ ok: false, error: error instanceof Error ? error.message : '想法池读取失败' });
    }
  });

  app.post('/api/studio/dev-ideas', async (req, res) => {
    try {
      const body = req.body as { text?: unknown };
      const text = typeof body.text === 'string' ? body.text.trim() : '';
      if (!text) throw new Error('先写点东西再添加');
      if (text.length > 500) throw new Error('想法先写成一句（≤500 字）');
      const { paths } = await loadActiveProject();
      const file = await readDevIdeasFile(paths.devIdeasRel);
      const maxSeq = file.ideas.reduce((max, item) => {
        const m = /(\d+)$/.exec(item.id);
        return m ? Math.max(max, Number(m[1])) : max;
      }, 0);
      const now = new Date().toISOString();
      const idea: DevIdea = {
        id: `ID-${String(maxSeq + 1).padStart(3, '0')}`,
        text,
        createdAt: now,
      };
      await writeDevIdeasFile(paths.devIdeasRel, { ...file, updatedAt: now, ideas: [...file.ideas, idea] });
      res.status(201).json({ ok: true, idea, updatedAt: now });
    } catch (error) {
      if (sendUnresolvedProject(res, error)) return;
      res.status(400).json({ ok: false, error: error instanceof Error ? error.message : '想法添加失败' });
    }
  });

  // GitHub 消息站（只读）：open issue 数量 + 每条一句话描述 + 原文链接。
  // 失败返回 502，页面必须显示「读取失败」而不是「0 条」。
  app.get('/api/studio/github-issues', async (_req, res) => {
    try {
      const { stdout } = await execFileAsync(
        'gh',
        [
          'issue', 'list', '--repo', GITHUB_REPO, '--state', 'open', '--limit', '200',
          '--json', 'number,title,body,url,labels,updatedAt,createdAt,comments',
        ],
        { timeout: 20_000, maxBuffer: 16 * 1024 * 1024 },
      );
      const raw = JSON.parse(stdout) as Array<{
        number?: number;
        title?: string;
        body?: string | null;
        url?: string;
        labels?: Array<{ name?: string }>;
        updatedAt?: string;
        createdAt?: string;
        comments?: unknown[];
      }>;
      if (!Array.isArray(raw)) throw new Error('gh 返回不是数组');
      const issues = raw.map((it) => {
        const parts = splitIssueTag(String(it.title ?? ''));
        return {
          number: Number(it.number ?? 0),
          tag: parts.tag,
          title: parts.title,
          summary: oneLineIssueSummary(it.body),
          url: String(it.url ?? ''),
          labels: (it.labels ?? []).map((l) => String(l.name ?? '')).filter(Boolean),
          comments: Array.isArray(it.comments) ? it.comments.length : 0,
          updatedAt: String(it.updatedAt ?? ''),
          createdAt: String(it.createdAt ?? ''),
        };
      });
      res.json({
        ok: true,
        repo: GITHUB_REPO,
        fetchedAt: new Date().toISOString(),
        count: issues.length,
        issues,
      });
    } catch (error) {
      const msg = error instanceof Error ? error.message : String(error);
      res.status(502).json({ ok: false, error: `读取 GitHub open issues 失败：${msg.slice(0, 300)}` });
    }
  });

  app.post('/api/studio/pipeline/test-connection', async (req, res) => {
    try {
      // 请求体里的 apiKey（面板密钥框直填值）优先于环境变量密钥，未填时回退 env。
      const body = (req.body ?? {}) as Partial<PipelineRunnerConfig> & {
        profileId?: string;
        apiKey?: unknown;
      };
      const typedKey =
        typeof body.apiKey === 'string' && body.apiKey.trim()
          ? body.apiKey.trim()
          : undefined;
      const result = await pipelineManager.testConnection(
        body,
        typedKey ? { apiKey: typedKey } : undefined,
      );
      res.json(result);
    } catch (error) {
      const { formatLlmErrorMessage } = await import('./src/lib/pipelineLogic.ts');
      // 服务端日志记原始错误（状态码+供应商返回文本），不落密钥。
      console.error(
        '[test-connection] raw error:',
        error instanceof Error ? error.message : String(error ?? ''),
      );
      res.status(400).json({
        ok: false,
        error: formatLlmErrorMessage(error),
      });
    }
  });

  app.post('/api/studio/providers/models', async (req, res) => {
    try {
      const { formatLlmErrorMessage } = await import('./src/lib/pipelineLogic.ts');
      const { provider, baseUrl, apiKeyEnvVar } = (req.body ?? {}) as {
        provider?: unknown;
        baseUrl?: unknown;
        apiKeyEnvVar?: unknown;
      };
      const validProviders = ['gemini', 'openai-compatible', 'anthropic'] as const;
      if (
        typeof provider !== 'string' ||
        !validProviders.includes(provider as (typeof validProviders)[number])
      ) {
        res.status(400).json({ ok: false, error: '不支持的模型调用协议' });
        return;
      }
      if (!isValidApiKeyEnvVar(apiKeyEnvVar)) {
        res.status(400).json({ ok: false, error: '不允许的密钥环境变量名称' });
        return;
      }
      try {
        const models = await pipelineManager.listProviderModels({
          provider: provider as 'gemini' | 'openai-compatible' | 'anthropic',
          baseUrl: typeof baseUrl === 'string' ? baseUrl : '',
          apiKeyEnvVar,
        });
        res.json({ ok: true, models });
      } catch (innerErr) {
        res.status(400).json({ ok: false, error: formatLlmErrorMessage(innerErr) });
      }
    } catch (error) {
      res.status(500).json({
        ok: false,
        error: error instanceof Error ? error.message : '获取模型列表失败',
      });
    }
  });

  app.post('/api/studio/secrets', async (req, res) => {
    try {
      const { name, value } = (req.body ?? {}) as {
        name?: unknown;
        value?: unknown;
      };
      if (!isValidApiKeyEnvVar(name)) {
        res.status(400).json({ ok: false, error: '不允许的密钥变量名' });
        return;
      }
      const trimmed = typeof value === 'string' ? value.trim() : '';
      if (!trimmed || /[\r\n]/.test(trimmed)) {
        res.status(400).json({ ok: false, error: '密钥值不能为空或包含换行' });
        return;
      }
      await upsertEnvSecret(name, trimmed);
      process.env[name] = trimmed;
      res.json({ ok: true, envStatuses: pipelineManager.getEnvStatuses() });
    } catch (error) {
      console.error('Failed to save API key:', error);
      res.status(500).json({ ok: false, error: '保存密钥失败' });
    }
  });

  app.post('/api/studio/pipeline/start', async (req, res) => {
    try {
      const runState = await pipelineManager.startRun(req.body);
      res.json({ ok: true, runState });
    } catch (error) {
      res.status(400).json({
        ok: false,
        error: error instanceof Error ? error.message : '启动流水线失败',
        runState: pipelineManager.getRunState(),
      });
    }
  });

  app.post('/api/studio/pipeline/cancel', (_req, res) => {
    const runState = pipelineManager.cancelRun();
    res.json({ ok: true, runState });
  });

  // 网页写手交稿口：流水线停在「等待网页交稿」时，外部（本地代理席或作者手工）取料包、交稿件。
  // 目标不符一律拒绝且不写任何文件——运行目录按 runId＋章号隔离，旧运行的稿件不可能被误认。
  app.get('/api/studio/pipeline/web/request', async (req, res) => {
    try {
      const result = await pipelineManager.readWebWriterRequest({
        runId: req.query.runId,
        chapter: req.query.chapter,
        stepId: req.query.stepId,
      });
      if (!result.ok) {
        res.status(result.status).json({ ok: false, error: result.error });
        return;
      }
      res.json(result);
    } catch (error) {
      console.error('Failed to read web writer request:', error);
      res.status(500).json({ ok: false, error: '读取网页写手料包失败' });
    }
  });

  app.post('/api/studio/pipeline/web/deliver', async (req, res) => {
    try {
      const result = await pipelineManager.deliverWebWriterResponse(req.body ?? {});
      if (!result.ok) {
        res.status(result.status).json({ ok: false, error: result.error });
        return;
      }
      res.json(result);
    } catch (error) {
      console.error('Failed to deliver web writer response:', error);
      res.status(500).json({ ok: false, error: '交稿失败' });
    }
  });

  app.get('/api/studio/beats', async (_req, res) => {
    try {
      const { paths } = await loadActiveProject();
      const planRaw = await readTextSafe(paths.planRel);
      const beats = planRaw ? parseVolumeOneBeats(planRaw) : [];
      res.json({ beats });
    } catch (error) {
      if (sendProjectError(res, error)) return;
      console.error('Failed to parse beats:', error);
      res.status(500).json({ error: '无法解析卷规划拍点' });
    }
  });

  app.get('/api/studio/chapters', async (_req, res) => {
    try {
      const { paths } = await loadActiveProject();
      const [cardFiles, draftFiles] = await Promise.all([
        listDirSafe(paths.cardsRel),
        listDirSafe(paths.draftsRel),
      ]);

      const chapterNums = new Set<string>();
      for (const f of [...cardFiles, ...draftFiles]) {
        const m = f.match(/^第(\d{2})章\.md$/);
        if (m) chapterNums.add(m[1]);
      }

      const items = await Promise.all(
        Array.from(chapterNums)
          .sort()
          .map(async (num) => {
            const cardPath = `${paths.cardsRel}/第${num}章.md`;
            const draftPath = `${paths.draftsRel}/第${num}章.md`;
            const [cardRaw, draftRaw] = await Promise.all([
              readTextSafe(cardPath),
              readTextSafe(draftPath),
            ]);

            const headingSource = draftRaw ?? cardRaw ?? '';
            const headingMatch = headingSource.match(/^#\s+(.+)$/m);
            const title = headingMatch
              ? headingMatch[1].trim()
              : `第${num}章`;

            return {
              chapterNum: num,
              title,
              hasCard: cardRaw !== null,
              hasDraft: draftRaw !== null,
              draftChars: draftRaw ? stripAsciiWs(draftRaw).length : 0,
            };
          }),
      );

      res.json({ chapters: items });
    } catch (error) {
      if (sendProjectError(res, error)) return;
      console.error('Failed to list studio chapters:', error);
      res.status(500).json({ error: '无法列出工作台章节' });
    }
  });

  app.get('/api/studio/chapter/:num', async (req, res) => {
    try {
      const { paths } = await loadActiveProject();
      const num = normalizeChapterNum(req.params.num);
      if (!num) {
        res.status(400).json({ error: '章号必须为 01 到 99 之间的数字' });
        return;
      }
      const cardPath = `${paths.cardsRel}/第${num}章.md`;
      const draftPath = `${paths.draftsRel}/第${num}章.md`;
      const [cardContent, draftContent] = await Promise.all([
        readTextSafe(cardPath),
        readTextSafe(draftPath),
      ]);
      res.json({
        chapterNum: num,
        cardPath,
        draftPath,
        hasCard: cardContent !== null,
        hasDraft: draftContent !== null,
        cardContent: cardContent ?? '',
        draftContent: draftContent ?? '',
      });
    } catch (error) {
      if (sendProjectError(res, error)) return;
      throw error;
    }
  });

  app.put('/api/studio/chapter/:num/card', async (req, res) => {
    try {
      const { paths } = await loadActiveProject();
      const num = normalizeChapterNum(req.params.num);
      if (!num) {
        res.status(400).json({ error: '章号必须为 01 到 99 之间的数字' });
        return;
      }
      const content = req.body?.content;
      const autoPrefill = Boolean(req.body?.autoPrefill);
      if (typeof content !== 'string' || content.length > 200_000) {
        res.status(400).json({ error: '无效的章节卡文本内容' });
        return;
      }

      const cardRel = `${paths.cardsRel}/第${num}章.md`;
      const safeCardPath = resolveSafeRepoPath(REPO_ROOT, cardRel);
      if (!safeCardPath) {
        res.status(400).json({ error: '受限的文件路径' });
        return;
      }

      try {
        await fs.mkdir(path.dirname(safeCardPath), { recursive: true });
        await fs.writeFile(safeCardPath, content, 'utf-8');

        let finalContent = content;
        let prefillNote = '';
        if (autoPrefill) {
          const prefillRes = await runPythonScript([
            'system/review/prefill_card_constants.py',
            cardRel,
            '--config',
            paths.configRel,
          ]);
          prefillNote = (prefillRes.stdout || prefillRes.stderr).trim();
          finalContent = await fs.readFile(safeCardPath, 'utf-8');
        }

        res.json({
          ok: true,
          chapterNum: num,
          path: cardRel,
          content: finalContent,
          prefillNote,
        });
      } catch (error) {
        console.error('Failed to save chapter card:', error);
        res.status(500).json({ error: '保存章节卡文件失败' });
      }
    } catch (error) {
      if (sendProjectError(res, error)) return;
      throw error;
    }
  });

  app.put('/api/studio/chapter/:num/draft', async (req, res) => {
    try {
      const { paths } = await loadActiveProject();
      const num = normalizeChapterNum(req.params.num);
      if (!num) {
        res.status(400).json({ error: '章号必须为 01 到 99 之间的数字' });
        return;
      }
      const content = req.body?.content;
      if (typeof content !== 'string' || content.length > 500_000) {
        res.status(400).json({ error: '无效的正文草稿内容' });
        return;
      }

      const draftRel = `${paths.draftsRel}/第${num}章.md`;
      const safeDraftPath = resolveSafeRepoPath(REPO_ROOT, draftRel);
      if (!safeDraftPath) {
        res.status(400).json({ error: '受限的文件路径' });
        return;
      }

      try {
        await fs.mkdir(path.dirname(safeDraftPath), { recursive: true });
        await fs.writeFile(safeDraftPath, content, 'utf-8');
        res.json({
          ok: true,
          chapterNum: num,
          path: draftRel,
          charsNoWs: stripAsciiWs(content).length,
        });
      } catch (error) {
        console.error('Failed to save chapter draft:', error);
        res.status(500).json({ error: '保存正文草稿文件失败' });
      }
    } catch (error) {
      if (sendProjectError(res, error)) return;
      throw error;
    }
  });

  app.post('/api/studio/chapter/:num/prefill-constants', async (req, res) => {
    try {
      const { paths } = await loadActiveProject();
      const num = normalizeChapterNum(req.params.num);
      if (!num) {
        res.status(400).json({ error: '章号必须为 01 到 99' });
        return;
      }
      const cardRel = `${paths.cardsRel}/第${num}章.md`;
      const safeCardPath = resolveSafeRepoPath(REPO_ROOT, cardRel);
      if (!safeCardPath) {
        res.status(400).json({ error: '受限的路径' });
        return;
      }
      try {
        await fs.access(safeCardPath);
      } catch {
        res.status(404).json({ error: '请先保存章节卡后再填充常量' });
        return;
      }

      const runRes = await runPythonScript([
        'system/review/prefill_card_constants.py',
        cardRel,
        '--config',
        paths.configRel,
      ]);
      const updatedContent = await fs.readFile(safeCardPath, 'utf-8');
      res.json({
        exitCode: runRes.exitCode,
        output: (runRes.stdout || runRes.stderr).trim(),
        content: updatedContent,
      });
    } catch (error) {
      if (sendProjectError(res, error)) return;
      throw error;
    }
  });

  app.post('/api/studio/chapter/:num/check-card', async (req, res) => {
    try {
      const { paths } = await loadActiveProject();
      const num = normalizeChapterNum(req.params.num);
      if (!num) {
        res.status(400).json({ error: '章号必须为 01 到 99' });
        return;
      }
      const cardRel = `${paths.cardsRel}/第${num}章.md`;
      const safeCardPath = resolveSafeRepoPath(REPO_ROOT, cardRel);
      if (!safeCardPath) {
        res.status(400).json({ error: '受限的路径' });
        return;
      }
      try {
        await fs.access(safeCardPath);
      } catch {
        res.status(404).json({ error: '请先保存章节卡后再运行卡面机检' });
        return;
      }

      const cfg = await loadPipelineConfig(paths);
      const retired =
        typeof cfg.forbid_names === 'string' ? cfg.forbid_names : '';
      const runRes = await runPythonScript([
        'system/review/check_dispatch.py',
        cardRel,
        '--retired',
        retired,
        '--config',
        paths.configRel,
        '--json',
      ]);

      let parsed: Record<string, unknown> | null = null;
      try {
        parsed = JSON.parse(runRes.stdout) as Record<string, unknown>;
      } catch {
        parsed = null;
      }
      res.json({
        exitCode: runRes.exitCode,
        report: parsed,
        rawOutput: (runRes.stdout || runRes.stderr).trim(),
      });
    } catch (error) {
      if (sendProjectError(res, error)) return;
      throw error;
    }
  });

  app.post('/api/studio/chapter/:num/check-draft', async (req, res) => {
    try {
      const { paths } = await loadActiveProject();
      const num = normalizeChapterNum(req.params.num);
      if (!num) {
        res.status(400).json({ error: '章号必须为 01 到 99' });
        return;
      }
      const draftRel = `${paths.draftsRel}/第${num}章.md`;
      const safeDraftPath = resolveSafeRepoPath(REPO_ROOT, draftRel);
      if (!safeDraftPath) {
        res.status(400).json({ error: '受限的路径' });
        return;
      }
      try {
        await fs.access(safeDraftPath);
      } catch {
        res.status(404).json({ error: '请先保存正文草稿后再运行正文机检' });
        return;
      }

      const cfg = await loadPipelineConfig(paths);
      const minChars = typeof cfg.char_min === 'number' ? cfg.char_min : 2000;
      const maxChars = typeof cfg.char_max === 'number' ? cfg.char_max : 5200;
      const forbid =
        typeof cfg.forbid_names === 'string' ? cfg.forbid_names : '';
      const banned =
        typeof cfg.banned_words === 'string' ? cfg.banned_words : '';
      const keywords = [forbid, banned].filter(Boolean).join(',');

      const runRes = await runPythonScript([
        'system/review/verify_chapter.py',
        draftRel,
        '--min',
        String(minChars),
        '--max',
        String(maxChars),
        '--keywords',
        keywords,
      ]);

      const lines = runRes.stdout.trim().split(/\r?\n/);
      let metrics: Record<string, unknown> | null = null;
      const lastLine = lines[lines.length - 1] ?? '';
      if (lastLine.startsWith('{')) {
        try {
          metrics = JSON.parse(lastLine) as Record<string, unknown>;
        } catch {
          metrics = null;
        }
      }

      res.json({
        exitCode: runRes.exitCode,
        metrics,
        rawOutput: runRes.stdout.trim() || runRes.stderr.trim(),
      });
    } catch (error) {
      if (sendProjectError(res, error)) return;
      throw error;
    }
  });

  // Serve existing interactive HTML diagrams
  app.use(
    '/diagrams',
    express.static(path.join(REPO_ROOT, 'system/development/design/diagrams')),
  );

  if (process.env.NODE_ENV !== 'production') {
    const { createServer: createViteServer } = await import('vite');
    const vite = await createViteServer({
      server: { middlewareMode: true, hmr: false },
      appType: 'spa',
    });
    app.use(vite.middlewares);
  } else {
    const distDir = path.join(REPO_ROOT, 'dist');
    app.use(express.static(distDir));
    app.get('/{*splat}', (_req, res) => {
      res.sendFile(path.join(distDir, 'index.html'));
    });
  }

  app.listen(PORT, '0.0.0.0', () => {
    console.log(`GPT Novel Studio listening on http://0.0.0.0:${PORT}`);
  });
}

startServer().catch((err) => {
  console.error('Failed to start server:', err);
  process.exit(1);
});
