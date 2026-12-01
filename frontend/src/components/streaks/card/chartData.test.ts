import { streakPickDetailFixture as d } from '../../../../tests/fixtures/streak-finder';
import type { StreakGameLogEntry } from '@/lib/api/streaks';
import push961 from '../../../../tests/fixtures/streak-real/card-push-l10-961.json';
import zero835 from '../../../../tests/fixtures/streak-real/card-zero-undermin-835.json';
import single963 from '../../../../tests/fixtures/streak-real/card-single-season-963.json';
import { seasonSummary, seasonFilterOptions, last10Rows, seasonRows, highlightCount, ladderRows, seasonBoundaries, currentSeason, MIN_BAR_PX } from './chartData';

const real = (d: unknown) => (d as { game_log: StreakGameLogEntry[] }).game_log;

const log = d.game_log as unknown as StreakGameLogEntry[];

describe('chartData', () => {
  it('last10 = the games behind in.l10 (plus not-counted games between them)', () => {
    const rows = last10Rows(log);
    const l10 = log.filter((g) => g.in.l10);
    expect(rows.filter((r) => !r.notCounted)).toHaveLength(l10.filter((g) => g.counted && g.result !== 'push').length);
    expect(rows[rows.length - 1].key).toBe(String(l10[l10.length - 1].game_id));
  });
  it('real push in L10: the push is drawn, marked not counted; the 10 counted games stay 10', () => {
    const rows = last10Rows(real(push961));
    expect(rows).toHaveLength(11);
    const push = rows.filter((r) => r.result === 'push');
    expect(push).toHaveLength(1);
    expect(push[0].notCounted).toBe(true);
    expect(push[0].text).toContain('push, not counted');
    expect(rows.filter((r) => !r.notCounted)).toHaveLength(10);
    // pushes older than the window are not dragged in
    expect(real(push961).filter((g) => g.result === 'push')).toHaveLength(3);
  });
  it('last10 falls back to the last 10 counted games when the log has no l10 flags', () => {
    const noFlags = log.map((g) => ({ ...g, in: {} }));
    expect(last10Rows(noFlags)).toHaveLength(Math.min(10, noFlags.filter((g) => g.counted).length));
  });
  it('season log defaults to the current season only; a toggle brings earlier-season games in with years and a boundary', () => {
    const l = real(push961);
    expect(currentSeason(l)).toBe('2026-27');
    const def = seasonRows(l, 'all');
    expect(new Set(def.map((r) => r.season))).toEqual(new Set(['2026-27']));
    expect(def.length).toBeLessThan(l.length);
    expect(seasonBoundaries(def)).toEqual([]);
    const pos = seasonRows(l, 'position');
    const behind = l.filter((g) => g.season !== '2026-27' && g.in.position).length;
    expect(behind).toBeGreaterThan(0);
    expect(pos.length).toBe(def.length + behind);
    const b = seasonBoundaries(pos);
    expect(b.length).toBeGreaterThan(0);
    expect(b[b.length - 1].to).toBe('2026-27');
    expect(pos[0].date).toMatch(/^[A-Z][a-z]{2} \d+ '\d{2}$/);
    expect(pos[0].text).toContain(pos[0].date);
    expect(def[0].date).toMatch(/^\d+\/\d+$/);
  });
  it('real log with only the current season has no boundary on any toggle', () => {
    for (const f of ['all', 'position', 'l10'] as const) expect(seasonBoundaries(seasonRows(real(single963), f))).toEqual([]);
  });
  it('zero and under-minutes games are real rows with an exact 0 in the text (bars draw a min stub)', () => {
    const rows = seasonRows(real(zero835), 'all');
    const zero = rows.filter((r) => r.value === 0);
    expect(zero.length).toBeGreaterThan(0);
    expect(zero.some((r) => r.excluded)).toBe(true);
    zero.forEach((r) => expect(r.text).toContain(': 0 '));
    expect(MIN_BAR_PX).toBeGreaterThanOrEqual(6);
  });
  it('last10 skips uncounted games', () => {
    const extra = [{ ...log[0], game_id: 9999, counted: false, excluded_reason: 'under_minutes' }, ...log];
    expect(last10Rows(extra as StreakGameLogEntry[]).some((r) => r.key === '9999')).toBe(false);
  });
  it('season rows keep every game and highlight by filter', () => {
    expect(seasonRows(log, 'all')).toHaveLength(log.length);
    expect(seasonRows(log, 'all').every((r) => r.highlighted)).toBe(true);
    const v = seasonRows(log, 'venue');
    expect(v.filter((r) => r.highlighted)).toHaveLength(log.filter((g) => g.in.venue).length);
    expect(highlightCount(v)).toBeLessThanOrEqual(v.length);
  });
  it('flags under-minutes games', () => {
    const rows = seasonRows([{ ...log[0], excluded_reason: 'under_minutes', counted: false }], 'all');
    expect(rows[0].excluded).toBe(true);
    expect(rows[0].text).toContain('under 10 min');
  });
  it('ladder rows sorted, today flagged, tone by rate', () => {
    const rows = ladderRows([...d.ladder].reverse() as never);
    expect(rows.map((r) => r.key)).toEqual(['-3', '-2', '-1', '0', '1', '2', '3']);
    expect(rows.filter((r) => r.today)).toHaveLength(1);
    rows.forEach((r) => expect(r.tone).toBe((r.rate ?? 0) >= 0.9 ? 'pass' : (r.rate ?? 0) >= 0.8 ? 'near' : 'neutral'));
  });
  it('ladder rate null reads "—", not 0%', () => {
    const [r] = ladderRows([{ offset: 0, line: 24.5, hits: 0, games: 0, rate: null, price: null, book: null }]);
    expect(r.rate).toBeNull();
    expect(r.text).toContain('—');
    expect(r.text).not.toContain('0%');
  });
  it('season toggles use the pick\'s own filter labels and counts', () => {
    const pick = d.pick as never as Parameters<typeof seasonFilterOptions>[0];
    const o = seasonFilterOptions(pick, log);
    expect(o.map((x) => x.label)).toEqual(['All', 'vs J. Brunson', 'Away', 'Rested', 'L10']);
    expect(o[0].count).toBe(log.filter((g) => g.counted && g.season === currentSeason(log)).length);
    expect(o[2].count).toBe(log.filter((g) => g.counted && g.in.venue).length);
  });
  it('every pill counts the counted games it highlights; widening to earlier seasons says so', () => {
    const l = real(push961);
    const pick = (push961 as unknown as { pick: Parameters<typeof seasonFilterOptions>[0] }).pick;
    const o = seasonFilterOptions(pick, l);
    const byKey = Object.fromEntries(o.map((x) => [x.key, x]));
    const counted = (f: (g: StreakGameLogEntry) => boolean) => l.filter((g) => g.counted && g.result !== 'push' && f(g)).length;
    expect(byKey.all.count).toBe(counted((g) => g.season === '2026-27'));
    expect(byKey.l10.count).toBe(counted((g) => g.in.l10));
    expect(byKey.l10.count).toBe(10); // the L10 filter's own games, push excluded
    expect(byKey.position.count).toBe(counted((g) => g.in.position));
    expect(byKey.position.seasons).toBeGreaterThan(1);
    expect(byKey.all.seasons).toBe(1);
    // a subset is never larger than the games drawn for it
    for (const x of o) expect(x.count).toBeLessThanOrEqual(seasonRows(l, x.key).length);
  });
  it('summary under the pills: drawn / counted / under 10 min / push, zero parts omitted', () => {
    const z = seasonRows(real(zero835), 'all');
    const text = seasonSummary(z);
    expect(text).toBe(`${z.length} games · ${z.filter((r) => !r.notCounted).length} counted · ${z.filter((r) => r.underMin).length} under 10 min`);
    const p = seasonRows(real(push961), 'all');
    expect(seasonSummary(p)).toMatch(/ · \d+ pushes?$/);
    expect(seasonSummary(p)).not.toContain('under 10');
    expect(seasonSummary(seasonRows(real(single963), 'all'))).toMatch(/^\d+ games · \d+ counted/);
  });
  it('an under-10 zero is a hatched (excluded) row, a counted zero is a normal row', () => {
    const rows = seasonRows(real(zero835), 'all');
    expect(rows.filter((r) => r.value === 0 && r.underMin).every((r) => r.excluded)).toBe(true);
    expect(rows.filter((r) => r.value === 0 && !r.excluded).every((r) => !r.underMin)).toBe(true);
  });
});

describe('NFL excluded games', () => {
  it('under_snaps rows are excluded, flagged, and read in snaps', () => {
    const g = { ...log[0], excluded_reason: 'under_snaps', counted: false, minutes: null, snap_pct: 0.18 } as typeof log[0];
    const [r] = seasonRows([g], 'all');
    expect(r).toMatchObject({ excluded: true, underMin: true, notCounted: true });
    expect(r.text).toContain('under 25% snaps, not counted');
    expect(r.text).toContain('(18% snaps)');
    expect(seasonSummary([r], 'under 25% snaps')).toBe('1 games · 0 counted · 1 under 25% snaps');
  });
});
