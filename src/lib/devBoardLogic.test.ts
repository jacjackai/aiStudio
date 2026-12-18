import test from 'node:test';
import assert from 'node:assert/strict';
import {
  evidenceProblem,
  formatLocalDateTime,
  latestEvidencePerChapter,
} from './devBoardLogic';

function warnEvidence(over: Record<string, unknown> = {}) {
  return {
    run_id: 'run-test-ch16',
    chapter: 16,
    verdict: 'WARN',
    checks: {
      verify_chapter_rc: 0,
      blind_review_verdict: 'PASS',
      blind_review_parse_ok: true,
      emergence_sync_rc: 0,
      emergence_check_rc: 0,
      state_change_check_rc: 0,
      state_change_error: null,
      object_ledger_error: null,
      state_snapshot_rc: 0,
      names_rc: 0,
      ghost_reference_hits: 2,
      ghost_reference_rc: 1,
      ghost_reference_parsed: true,
      terms_rc: 0,
      word_gravity_rc: 0,
      cross_chapter_12gram_hits: 2,
    },
    diagnostics: [],
    ...over,
  };
}

test('verdict=PASS 的证据包不算问题', () => {
  assert.equal(evidenceProblem(warnEvidence({ verdict: 'PASS' })), null);
  assert.equal(evidenceProblem(null), null);
});

test('落盘证据 WARN 会被译成待复核问题（原页面重启后看不到这一条）', () => {
  const p = evidenceProblem(warnEvidence());
  assert.ok(p);
  assert.equal(p.kind, '待复核');
  assert.equal(p.ref, 'run-test-ch16');
  assert.match(p.text, /第 16 章/);
  assert.match(p.text, /verdict=WARN/);
  assert.match(p.text, /幽灵回指 2 处/);
  assert.match(p.text, /ghost_reference_rc=1/);
});

test('正文机检 rc 非零归为机检失败，其余 rc 也算具体未过项', () => {
  const p = evidenceProblem(
    warnEvidence({
      checks: {
        verify_chapter_rc: 1,
        names_rc: 2,
        terms_rc: 1,
        emergence_sync_rc: 1,
        emergence_check_rc: 1,
        state_change_check_rc: 1,
        state_snapshot_rc: 1,
        word_gravity_rc: 1,
        blind_review_verdict: 'F_REWORK',
        blind_review_parse_ok: false,
        ghost_reference_hits: 1,
        ghost_reference_rc: 1,
        ghost_reference_parsed: false,
        state_change_error: 'boom',
        object_ledger_error: '账本写失败',
      },
    }),
  );
  assert.ok(p);
  assert.equal(p.kind, '机检失败');
  assert.match(p.text, /正文机检未过（verify_chapter_rc=1）/);
  assert.match(p.text, /废名检查未过（names_rc=2）/);
  assert.match(p.text, /术语漂移检查未过（terms_rc=1）/);
  assert.match(p.text, /幽灵回指检查解析失败/);
  assert.match(p.text, /涌现索引同步未过（emergence_sync_rc=1）/);
  assert.match(p.text, /状态变化生成失败（state_change_error）/);
  assert.match(p.text, /物件账更新失败：账本写失败/);
  assert.match(p.text, /盲审判词解析失败（未审）/);
});

test('WARN 但 check 里没有已知未过项时，仍给出兜底问题行而不是沉默', () => {
  const p = evidenceProblem(
    warnEvidence({
      checks: { verify_chapter_rc: 0, blind_review_verdict: 'WARN', blind_review_parse_ok: true },
    }),
  );
  assert.ok(p);
  assert.equal(p.kind, '待复核');
  assert.match(p.text, /证据包未列出具体未过项/);
});

test('每章只看最新一份证据：旧 WARN 被后来的 PASS 盖掉', () => {
  const list = [
    { chapter: 16, verdict: 'PASS', run_id: 'new' },
    { chapter: 16, verdict: 'WARN', run_id: 'old' },
    { chapter: 15, verdict: 'PASS', run_id: 'ch15' },
  ];
  const latest = latestEvidencePerChapter(list);
  assert.deepEqual(
    latest.map((e) => e.run_id),
    ['new', 'ch15'],
  );
  assert.deepEqual(evidenceProblem(latest[0] as never), null);
});

test('formatLocalDateTime 显示本地时间而不是 UTC 原串', () => {
  const iso = '2026-12-18T06:17:59.193Z';
  const got = formatLocalDateTime(iso);
  assert.match(got, /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/);
  const d = new Date(iso);
  const p = (n: number) => String(n).padStart(2, '0');
  assert.equal(
    got,
    `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`,
  );
  assert.equal(formatLocalDateTime('not-a-date'), 'not-a-date');
});