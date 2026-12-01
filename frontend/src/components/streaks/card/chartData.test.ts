import { streakPickDetailFixture as d } from '../../../../tests/fixtures/streak-finder';
import type { StreakGameLogEntry } from '@/lib/api/streaks';
import { seasonFilterOptions, last10Rows, seasonRows, highlightCount, ladderRows } from './chartData';

const log = d.game_log as unknown as StreakGameLogEntry[];

describe('chartData', () => {
  it('last10 takes the last 10 counted games', () => {
    const rows = last10Rows(log);
    const counted = log.filter((g) => g.counted);
    expect(rows).toHaveLength(Math.min(10, counted.length));
    expect(rows[rows.length - 1].key).toBe(String(counted[counted.length - 1].game_id));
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
    expect(o[0].count).toBe(log.filter((g) => g.counted).length);
    expect(o[2].count).toBe(log.filter((g) => g.counted && g.in.venue).length);
  });
});
