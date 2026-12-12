export type TabKey = 'overview' | 'studio' | 'characters' | 'reader' | 'docs';

export interface DiagramEntry {
  id: string;
  title: string;
  url: string;
}

export interface PipelineConfig {
  project?: string;
  manuscript_dir?: string;
  card_dir?: string;
  char_min?: number;
  char_max?: number;
  forbid_names?: string;
  banned_words?: string;
  pov_names?: string;
}

export interface WorkspaceSummary {
  projectTitle: string;
  projectCode: string;
  genre: string;
  era: string;
  pipelineConfig: PipelineConfig;
  statusMarkdown: string;
  counts: {
    characters: number;
    skills: number;
    collabTasks: number;
    archivedChapters: number;
  };
  diagrams: DiagramEntry[];
}

export interface CharacterItem {
  id: string;
  name: string;
  filename: string;
  tier:
    | 'core'
    | 'stage-a'
    | 'stage-b'
    | 'stage-c'
    | 'stage-d'
    | 'stage-e'
    | 'other';
  tierLabel: string;
  summary: string;
  lineCount: number;
  content: string;
}

export interface ChapterPara {
  line: number;
  text: string;
}

export interface ChapterItem {
  n: number;
  label: string;
  title: string;
  chars: number;
  lines: number;
  paras: number;
  paras_data: ChapterPara[];
  card: string;
  author: string;
  verified: string;
  path: string;
  card_path: string;
}

export interface DocIndexItem {
  id: string;
  title: string;
  group: string;
  path: string;
  description: string;
}

export interface StudioChapterSummary {
  chapterNum: string;
  title: string;
  hasCard: boolean;
  hasDraft: boolean;
  draftChars: number;
}

export interface StudioChapterDetail {
  chapterNum: string;
  cardPath: string;
  draftPath: string;
  hasCard: boolean;
  hasDraft: boolean;
  cardContent: string;
  draftContent: string;
}

export interface CardCheckItem {
  check: string;
  verdict: 'PASS' | 'FAIL' | 'WARN' | 'SKIP';
  msg: string;
}

export interface CardCheckResult {
  exitCode: number;
  report: {
    file: string;
    rc: number;
    checks: CardCheckItem[];
  } | null;
  rawOutput: string;
}

export interface DraftCheckResult {
  exitCode: number;
  metrics: {
    rc: number;
    chars_no_ws: number;
    total_chars: number;
    hanzi: number;
    hits: Record<string, number>;
    in_range: boolean;
    over_target: boolean;
    target_max: number;
    hard_max: number;
    trim_required: boolean;
  } | null;
  rawOutput: string;
}

export interface ArcCheckpointStatus {
  due: boolean;
  reasons: Array<'interval' | 'emergence'>;
  latestChapter: number;
  lastCheckpointChapter: number;
  chaptersSince: number;
  interval: number;
  pendingEmergences: number;
  message: string;
}

export interface ArcCheckpointResponse {
  status: ArcCheckpointStatus;
  questions: string[];
}
