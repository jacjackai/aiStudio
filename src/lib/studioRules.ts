import type { BookIdentity } from './projectIdentity.ts';

export interface BeatItem {
  beat: number;
  act: string;
  title: string;
  summary: string;
  engine: string;
  clock: string;
  weightPoint: string;
}

export interface LiveHit {
  word: string;
  kind: 'banned' | 'forbid';
  count: number;
  lines: number[];
}

export interface DraftLintResult {
  charsNoWs: number;
  totalChars: number;
  hanzi: number;
  charMin: number;
  charMax: number;
  hardMax: number;
  lengthStatus: 'too_short' | 'ok' | 'over_tolerance' | 'over_hard';
  hits: LiveHit[];
  hookPreview: string;
}

export interface CardLintResult {
  summaryChars: number;
  summaryStatus: 'too_short' | 'soft_low' | 'ok' | 'soft_high' | 'too_long';
  hasPlaceholders: boolean;
  missingSections: string[];
  forbidHitsOutsideRedline: string[];
}

export function normalizeChapterNum(raw: string | number): string | null {
  const str = String(raw).trim();
  if (!/^\d{1,2}$/.test(str)) return null;
  const n = Number(str);
  if (!Number.isInteger(n) || n < 1 || n > 99) return null;
  return String(n).padStart(2, '0');
}

export function parseVolumeOneBeats(markdown: string): BeatItem[] {
  const lines = markdown.split(/\r?\n/);
  const beats: BeatItem[] = [];
  let currentAct = '';

  for (const rawLine of lines) {
    const line = rawLine.trim();
    const actMatch = line.match(/^###\s+(第[一二三四五]幕[：:].+)$/);
    if (actMatch) {
      currentAct = actMatch[1].trim();
      continue;
    }
    if (!currentAct || !line.startsWith('|')) continue;
    const cells = line
      .split('|')
      .slice(1, -1)
      .map((c) => c.trim());
    if (cells.length < 5) continue;
    const beatNum = Number(cells[0]);
    if (!Number.isInteger(beatNum) || beatNum < 1 || beatNum > 99) continue;

    const cleanContent = cells[1].replace(/\*\*/g, '');
    const titleMatch = cells[1].match(/^\*\*([^*]+)\*\*/);
    const title = titleMatch
      ? titleMatch[1].trim()
      : cleanContent.split(/[—－]/)[0].trim();

    beats.push({
      beat: beatNum,
      act: currentAct,
      title,
      summary: cleanContent,
      engine: cells[2],
      clock: cells[3],
      weightPoint: cells[4],
    });
  }

  return beats;
}

export function stripAsciiWs(text: string): string {
  return text.replace(/[ \t\r\n\f\v]/g, '');
}

// 机检没过时把脚本的原话摘出来：只取判死的行（[BLOCKED]／[FAIL]／[ERROR]），警告不算；
// 一行判死的都没有，就退回第一段非 PASS 的话（脚本报错、文件读不了这类）。
// 卡检诊断行以前只留一个数字，人工复核时无从下手（2026-12-19 副本真跑实证：deps=2，查不到是哪一条在拦）。
export function summarizeCheckFailure(output: string, maxChars = 240): string {
  const lines = output
    .split(/\r?\n/)
    .map((s) => s.trim())
    .filter(Boolean);
  const fatal = lines.filter((s) => /^\[(BLOCKED|FAIL|ERROR)\]/.test(s));
  const picked =
    fatal.length > 0
      ? fatal
      : lines.filter((s) => !s.startsWith('[WARN]') && !/^PASS\b/.test(s) && s !== 'BLOCKED' && s !== 'FAIL');
  const joined = picked.join('；');
  return joined.length > maxChars ? `${joined.slice(0, maxChars)}…` : joined;
}

export function lintChapterDraft(params: {
  text: string;
  charMin: number;
  charMax: number;
  forbidNames: string[];
  bannedWords: string[];
}): DraftLintResult {
  const { text, charMin, charMax, forbidNames, bannedWords } = params;
  const charsNoWsStr = stripAsciiWs(text);
  const charsNoWs = charsNoWsStr.length;
  const hanziMatches = charsNoWsStr.match(/[\u4e00-\u9fff]/g);
  const hanzi = hanziMatches ? hanziMatches.length : 0;
  const hardMax = Math.floor(charMax * 2);

  let lengthStatus: DraftLintResult['lengthStatus'] = 'ok';
  if (charsNoWs < charMin) {
    lengthStatus = 'too_short';
  } else if (charsNoWs <= charMax) {
    lengthStatus = 'ok';
  } else if (charsNoWs <= hardMax) {
    lengthStatus = 'over_tolerance';
  } else {
    lengthStatus = 'over_hard';
  }

  const lines = text.split(/\r?\n/);
  const hits: LiveHit[] = [];

  const scanList = (words: string[], kind: 'banned' | 'forbid') => {
    for (const rawWord of words) {
      const word = rawWord.trim();
      if (!word) continue;
      let count = 0;
      const hitLines: number[] = [];
      for (let i = 0; i < lines.length; i += 1) {
        const line = lines[i];
        if (line.includes(word)) {
          hitLines.push(i + 1);
          count += line.split(word).length - 1;
        }
      }
      if (count > 0) {
        hits.push({ word, kind, count, lines: hitLines });
      }
    }
  };

  scanList(bannedWords, 'banned');
  scanList(forbidNames, 'forbid');

  let bodyStart = 0;
  while (bodyStart < lines.length && !lines[bodyStart].trim().startsWith('#')) {
    bodyStart += 1;
  }
  const bodyText = lines.slice(bodyStart + 1).join('\n');
  const hookPreview = stripAsciiWs(bodyText).slice(-300);

  return {
    charsNoWs,
    totalChars: text.length,
    hanzi,
    charMin,
    charMax,
    hardMax,
    lengthStatus,
    hits,
    hookPreview,
  };
}

export function lintChapterCard(
  markdown: string,
  forbidNames: string[],
): CardLintResult {
  const withoutComments = markdown.replace(/<!--[\s\S]*?-->/g, '');
  const lines = withoutComments.split(/\r?\n/);
  const sections: Record<string, string[]> = {};
  let current = '_preamble';

  for (const line of lines) {
    const m = line.match(/^##\s+(.+?)\s*$/);
    if (m) {
      current = m[1].replace(/\s*[（(][^）)]*[）)]\s*$/, '').trim();
      if (!sections[current]) sections[current] = [];
    } else {
      if (!sections[current]) sections[current] = [];
      sections[current].push(line);
    }
  }

  const required = ['梗概', '出场', '红线', '执行边界与创作自由'];
  const missingSections = required.filter(
    (name) => !sections[name] || !sections[name].join('').trim(),
  );

  const summaryText = (sections['梗概'] ?? []).join('\n');
  const summaryChars = summaryText.replace(/\s+/g, '').length;

  let summaryStatus: CardLintResult['summaryStatus'] = 'ok';
  if (summaryChars < 80) summaryStatus = 'too_short';
  else if (summaryChars < 150) summaryStatus = 'soft_low';
  else if (summaryChars <= 250) summaryStatus = 'ok';
  else if (summaryChars <= 600) summaryStatus = 'soft_high';
  else summaryStatus = 'too_long';

  const outsideRedline = Object.entries(sections)
    .filter(([sec]) => sec !== '红线')
    .flatMap(([, secLines]) => secLines.map((l) => l.replace(/\s+/g, '')));

  const forbidHitsOutsideRedline = forbidNames
    .map((w) => w.trim())
    .filter((w) => w && outsideRedline.some((l) => l.includes(w)));

  return {
    summaryChars,
    summaryStatus,
    hasPlaceholders: withoutComments.includes('〈'),
    missingSections,
    forbidHitsOutsideRedline,
  };
}

// 出场段解析与 system/review/check_keywords_vs_card.py 的 parse_cast 同口径：
// 只认「- 」列表项；出场名＝名字头（截断于破折号/（）；不出场声明＝整项去掉「不出场」后按 、，, 切名。
// 名字匹配一律等值比较——子串包含会把短名误命中长名（GPT 验收 #7 P1：名册同时有「阿」「阿蔓」时
// 「- 阿蔓」会把「阿」也当成在场）。
const CAST_ABSENT_MODIFIER_RE = /^(不命名|不命名者|无名|待定)$/;
// 出场行里带这个标记＝规划师判定的过场路人，第 21 步不给他立卡
export const CHARACTER_CARD_SKIP_MARK = '不立卡';
const CAST_DASH_SPLIT_RE = /[—–-]{1,2}|（/;

function cardCastSection(cardMarkdown: string): string {
  const m = cardMarkdown.match(/##\s+出场[\s\S]*?(?=\n##\s+|$)/);
  return m ? m[0] : cardMarkdown;
}

function parseCastSection(sectionText: string): { cast: string[]; absent: string[] } {
  const cast: string[] = [];
  const absent: string[] = [];

  for (const rawLine of sectionText.split(/\r?\n/)) {
    const s = rawLine.trim();
    if (!s.startsWith('-')) continue;
    const item = s.replace(/^-+/, '').trim();
    if (item.includes('不出场')) {
      // 全局去「不出场」与 parse_cast 的 str.replace 全替换语义一致（一审 #7 附注：单次替换会让
      // 「- 张三不出场、李四不出场」的第二个名字残留「不出场」无法等值命中）
      for (const part of item.replaceAll('不出场', '').split(/[、，,]/)) {
        const name = part.trim();
        // 过滤修饰性尾注（如「头目不出场，不命名」切出的「不命名」），与 parse_cast 一致
        if (name && !CAST_ABSENT_MODIFIER_RE.test(name)) absent.push(name);
      }
      continue;
    }
    const name = item
      .split(CAST_DASH_SPLIT_RE)[0]
      .trim()
      .replace(/[（(][\s\S]*$/, '')
      .trim();
    if (name) cast.push(name);
  }
  return { cast, absent };
}

function rosterMatchesExtracted(
  characterNames: string[],
  extracted: string[],
): string[] {
  return characterNames.filter((name) => {
    const clean = name.replace(/[“”「」]/g, '');
    return extracted.some((n) => n === name || (clean !== '' && n === clean));
  });
}

export function extractPresentCharacters(
  cardMarkdown: string,
  characterNames: string[],
): string[] {
  const { cast } = parseCastSection(cardCastSection(cardMarkdown));
  return rosterMatchesExtracted(characterNames, cast);
}

// 行 14 出卡时本章卡还没生成：在场人物取「上一章卡的出场栏 ∪ 本章拍点里点到名的人」。
// 上一章卡是卡，走严格认出场行的提取器。上一章正文不是卡（没有出场栏、没有列表项），
// 喂给提取器一个人也认不出，曾因此回退成全量人物卡都喂。
export function extractPlannerCast(
  prevCardMarkdown: string,
  beatHint: string,
  characterNames: string[],
): string[] {
  const fromCard = new Set(extractPresentCharacters(prevCardMarkdown, characterNames));
  // 拍点是子串匹配：名字若只是另一个更长在册名字的一部分（如「阿」之于「阿蔓」），不算点到名
  const fromBeat = characterNames.filter((name) => {
    if (!beatHint.includes(name)) return false;
    return !characterNames.some(
      (other) => other !== name && other.includes(name) && beatHint.includes(other),
    );
  });
  return characterNames.filter((name) => fromCard.has(name) || fromBeat.includes(name));
}

export function extractAbsentCharacters(
  cardMarkdown: string,
  characterNames: string[],
): string[] {
  const { absent } = parseCastSection(cardCastSection(cardMarkdown));
  return rosterMatchesExtracted(characterNames, absent);
}

// 第 21 步「新人物立卡」的查漏（纯代码、零模型调用）：出场栏里点了名、人物卡目录里却没有的人。
// 名字清理口径与 parseCastSection 一致；卡面那一行标了「不立卡」的（规划师判定的过场路人）不算。
// 返回的 raw 是卡面原行，立卡时作材料喂给模型。
export function extractUncardedCast(
  cardMarkdown: string,
  roster: string[],
): Array<{ name: string; raw: string }> {
  const out: Array<{ name: string; raw: string }> = [];
  for (const rawLine of cardCastSection(cardMarkdown).split(/\r?\n/)) {
    const s = rawLine.trim();
    if (!s.startsWith('-')) continue;
    const item = s.replace(/^-+/, '').trim();
    // 「视角安排」是出场栏的栏目行，不是人：出卡模型把它写成了列表项（带「-」）时不能当新人物送去立卡
    if (/^视角安排[:：]/.test(item)) continue;
    if (item.includes('不出场') || item.includes(CHARACTER_CARD_SKIP_MARK)) continue;
    const name = item
      .split(CAST_DASH_SPLIT_RE)[0]
      .trim()
      .replace(/[（(][\s\S]*$/, '')
      .trim();
    if (!name || name.length > 12) continue;
    if (rosterMatchesExtracted(roster, [name]).length > 0) continue;
    if (out.some((x) => x.name === name)) continue;
    out.push({ name, raw: s });
  }
  return out;
}

// 卡检第四道（出场点名自洽）：声明不出场的人不得同时被提取为在场——
// 卡面自相矛盾即冲突；提取器若退化忽略「不出场」行，这里当场抓住（回归即拦）
export function summarizeCardCast(
  cardMarkdown: string,
  characterNames: string[],
): { present: string[]; absent: string[]; conflicts: string[] } {
  const present = extractPresentCharacters(cardMarkdown, characterNames);
  const absent = extractAbsentCharacters(cardMarkdown, characterNames);
  const presentSet = new Set(present);
  return {
    present,
    absent,
    conflicts: absent.filter((n) => presentSet.has(n)),
  };
}

// 初始化卡要用的本书信息：由工作台按当前项目备齐，哪本书都从它自己的文件与配置里取
export interface CardProjectContext {
  book: BookIdentity;
  charactersDirRel: string; // projects/<项目>/characters
  worldRel: string; // projects/<项目>/worldbuilding/世界观.md
  povNames: string[]; // 项目配置的「POV 人物表」
  worldAnchorLine: string; // 世界观文件里摘出的一句话；还没写世界观就是空
}

// 世界观锚点：优先取「一句话世界观」那一行，没有就取正文第一句实句；年代有就冠在前面。
// 只有指引和「待填」的空世界观返回空串——不让占位话进卡。
export function extractWorldAnchorLine(worldText: string, era: string): string {
  const lines = worldText.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  let text = '';
  const oneLiner = lines.find((l) => /^[-*]?\s*\*\*一句话世界观\*\*\s*[:：]/.test(l));
  if (oneLiner) {
    text = oneLiner.replace(/^[-*]?\s*\*\*一句话世界观\*\*\s*[:：]\s*/, '').replace(/\*\*/g, '').trim();
  } else {
    const isBoilerplate = (l: string): boolean =>
      l.startsWith('#') || l.startsWith('>') || l.startsWith('```') || l.startsWith('|') ||
      /^[-*]?\s*\*\*/.test(l) || /^[-*]?\s*\*[^*]+\*[:：]/.test(l) ||
      /^(（?\(?待填\)?）?|UNKNOWN|待作者确认|工作台|起稿)/.test(l);
    text = lines.find((l) => !isBoilerplate(l) && Array.from(l).length >= 8) ?? '';
  }
  text = text.replace(/[。；;]\s*$/, '').trim();
  if (!text) return '';
  const chars = Array.from(text);
  const clipped = chars.length > 110 ? `${chars.slice(0, 110).join('')}…` : text;
  return era ? `${era}：${clipped}` : clipped;
}

export function buildChapterCardFromBeats(params: {
  chapterNum: string;
  workingTitle: string;
  selectedBeats: BeatItem[];
  prevChapterSummary?: string;
  project: CardProjectContext;
}): string {
  const { chapterNum, workingTitle, selectedBeats, prevChapterSummary, project } = params;
  const volumeName = project.book.volumeName;
  const title = workingTitle.trim() || `第${chapterNum}章工作标题`;
  const beatLabels = selectedBeats.map((b) => `拍 ${b.beat}（${b.title}）`);
  const beatRange =
    beatLabels.length > 0 ? beatLabels.join(' ＋ ') : `${volumeName}规划待指定拍`;

  const combinedBeatSummary =
    selectedBeats.length > 0
      ? selectedBeats.map((b) => b.summary).join('；')
      : `待结合${volumeName}规划补充本章核心事件骨头。`;
  const combinedWeight =
    selectedBeats.length > 0
      ? selectedBeats.map((b) => b.weightPoint).join('；')
      : '章末局面形成可观察的不可逆推进。';
  const combinedEngines =
    selectedBeats.length > 0
      ? Array.from(new Set(selectedBeats.map((b) => b.engine))).join(' / ')
      : '关系与观察';

  const prevPointer = prevChapterSummary
    ? `承接上一章末状态（${prevChapterSummary}）`
    : '本卷起始或承接上一章末的现场局面';

  const overviewDraft =
    `${combinedBeatSummary.replace(/。$/, '')}。本章围绕${beatRange}推进，过程兼顾生活现场的烟火气、主角主动撬动眼前筹码的选择，以及自然刺入日常的世界异常细节，章末形成「${combinedWeight}」的局面落点。`.slice(
      0,
      248,
    );

  const metaJson = JSON.stringify({
    artifact_id: `chapter-card-${chapterNum}`,
    chapter: chapterNum,
    plan_version: 1,
    dependencies_complete: false,
    fact_dependencies: [],
    dependency_audit: {
      start_state: false,
      core_events: false,
      redlines: false,
      end_state: false,
      reviewed_by: 'novel-chapter-planner',
      source_ref: `${project.book.volumePlanRel} ${beatRange}`,
    },
  });

  return `# 第${chapterNum}章　${title}

<!-- planning-dependencies: ${metaJson} -->

> 规划依据：${prevPointer}→对应${beatRange}，推进至「${combinedWeight}」；须与前章拉开叙事档位与章末收尾形态，禁止连续用夜间独思收尾，深层真相在本章保持零透。
> 场景发动机：主视角围绕眼前阻力作出主动改写现场筹码的选择（发动机：${combinedEngines}），承受可见代价，并由日常细节刺出一处世界异常；章末停在局面刚变或余波未平处。

## 梗概

${overviewDraft}

## 出场

- ${project.povNames[0] ?? '〈视角人物〉'}——本章核心在场视角人物（请按实际拍点增补或调整在场人物）。
- ${project.povNames[1] ?? '〈其余在场人物〉'}——（请补一句身份；按实际拍点增删或增补其余在场人物）。

## 红线（≤4 行）

1. 全书常驻：〈废名旧名清单〉
2. 保持类型基调由细节与逻辑推进，不作空洞设定说教。
3. 本章专属：不提前泄露后续幕级真相与核心谜底。

## 执行边界与创作自由

本卡约束分三类：**必须满足**＝红线、固定字段及明确事实；**只规定结果**＝规划依据与场景发动机规定的推进结果，不规定台词、动作顺序或具体场景；**背景参考**＝样例只解释语境，不要求照抄动作、台词或场景。除此之外由写手自定。

**世界观锚点**
- ${project.worldAnchorLine || '（待补：世界观写成后，这里自动带一句话）'}

**资料指针**
- 人物档案集＝${project.charactersDirRel}/；一人一卡、全量档案；写手只读「出场」栏实际出场者的人物卡
- 写破/不写破＝由本卡红线／规划依据逐章裁定
- 世界观读单＝${project.worldRel}
- 勿引旧版＝严禁沿用已废弃的旧设定、旧版线索与退役废名`;
}

export function buildDefaultDraftSkeleton(
  chapterNum: string,
  title: string,
): string {
  const cleanTitle = title.replace(/^第\d+章[\s　]*/, '').trim() || '未命名章节';
  return `# 第${chapterNum}章　${cleanTitle}\n\n`;
}

export const ARC_CHECKPOINT_QUESTIONS: string[] = [
  '节奏换挡：最近 3–5 章有没有连着紧绷不喘气，或连着只过日子？场景结构与收尾有起伏吗？',
  '破局多样：主角团是不是连续靠同一把钥匙破局，还是交错动用了肉搏、诈唬、人情与代价换时间？',
  '人物轮转：有谁连着几章沦为工具人？关键关系弧线与反派压迫感真正往前推了吗？',
  '悬念兑现：最老的悬念线在这批章里有局部兑现或扭转深化吗（既不干吊，也不一口气泄光）？',
  '代价折旧：前几章留下的伤痛、物资缺口或信任裂缝，是否真实限制了后续行动（防满血重启）？',
];

export function evaluateArcCheckpoint(params: {
  latestChapter: number;
  lastCheckpointChapter: number;
  interval?: number;
  pendingEmergences?: number;
}) {
  const latestChapter = Math.max(0, Math.floor(params.latestChapter));
  const lastCheckpointChapter = Math.max(
    0,
    Math.floor(params.lastCheckpointChapter),
  );
  const interval =
    params.interval && params.interval > 0 ? Math.floor(params.interval) : 4;
  const pendingEmergences = Math.max(
    0,
    Math.floor(params.pendingEmergences ?? 0),
  );

  const chaptersSince = Math.max(0, latestChapter - lastCheckpointChapter);
  const reasons: Array<'interval' | 'emergence'> = [];
  if (chaptersSince >= interval) reasons.push('interval');
  if (pendingEmergences > 0) reasons.push('emergence');

  const due = reasons.length > 0;
  let message = `幕间巡检基线：第 ${String(lastCheckpointChapter).padStart(2, '0')} 章（已推进 ${chaptersSince}/${interval} 章）`;
  if (due) {
    const parts: string[] = [];
    if (reasons.includes('interval')) {
      parts.push(`距上次巡检（第 ${String(lastCheckpointChapter).padStart(2, '0')} 章）已推进 ${chaptersSince} 章`);
    }
    if (reasons.includes('emergence')) {
      parts.push(`存在 ${pendingEmergences} 条待处理重大涌现`);
    }
    message = `建议先跑「幕间五问巡检」：${parts.join('，')}。`;
  }

  return {
    due,
    reasons,
    latestChapter,
    lastCheckpointChapter,
    chaptersSince,
    interval,
    pendingEmergences,
    message,
  };
}
