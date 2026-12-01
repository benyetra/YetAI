import { normalizeStreakBoard, normalizeStreakPickDetail, impliedFromPrice } from '@/lib/api/streaks';
import { edgeBreakdown, edgeSentence, fmtEdge, fmtRate, filterChip } from './streakDisplay';
import { buildBoardQuery, fallsBackToAll, parseBoardState, weekBefore } from './streakBoardState';
import { seasonFilterOptions } from '@/components/streaks/card/chartData';
import card13of23 from '../../tests/fixtures/nfl-streak-real/card-w12-td-13of23-3116.json';
import cardNeutral from '../../tests/fixtures/nfl-streak-real/card-neutral-498.json';
import boardAll from '../../tests/fixtures/nfl-streak-real/board-w13-all.json';
import record from '../../tests/fixtures/nfl-streak-real/record-30.json';

const TODAY = '2026-12-03';

describe('percentages come from hits/games (real NFL data)', () => {
  const pick = normalizeStreakPickDetail(card13of23).pick;
  const rest = pick.filters.find((f) => f.hits === 13 && f.games === 23)!;
  it('13/23 shows 57%, not 56% from the 3-decimal rate (0.565)', () => {
    expect(rest).toBeTruthy();
    expect((card13of23 as { pick: { filters: Array<{ hits: number; rate: number }> } }).pick.filters.find((f) => f.hits === 13)!.rate).toBe(0.565);
    expect(fmtRate(rest.rate)).toBe('57%');
    expect(filterChip(rest).rateText).toBe('57%');
    expect(filterChip(rest).title).toContain('57%');
  });
  it("min_rate is the weakest filter's exact rate, so row, card sentence and chip agree", () => {
    // Real card, with the 13/23 filter made the weakest (the API sends min_rate 0.565 for it).
    const raw = JSON.parse(JSON.stringify(card13of23));
    raw.pick.filters.forEach((f: { hits: number; games: number; rate: number }) => { if (f.hits !== 13) Object.assign(f, { hits: 9, games: 9, rate: 1 }); });
    Object.assign(raw.pick, { min_rate: 0.565 });
    const p = normalizeStreakPickDetail(raw).pick;
    expect(p.min_rate).toBeCloseTo(13 / 23, 10);
    expect(edgeBreakdown({ ...p, edge: 0.1 })).toMatch(/^57% hit/);
    expect(edgeSentence({ ...p, edge: 0.1 })).toContain('(57%)');
  });
  it('implied probability comes from the price; the edge is their difference', () => {
    expect(impliedFromPrice(-110)).toBeCloseTo(0.5238, 4);
    expect(impliedFromPrice(150)).toBeCloseTo(0.4, 6);
    const b = normalizeStreakBoard(boardAll);
    const p = b.picks.find((x) => x.price != null && x.edge != null)!;
    expect(p.implied_prob).toBeCloseTo(impliedFromPrice(p.price as number), 10);
    expect(p.edge).toBeCloseTo((p.min_rate as number) - (p.implied_prob as number), 10);
    expect(fmtEdge(p.edge)).toMatch(/%$/);
  });
  it('record hit rate is hits / (hits + misses)', () => {
    const r = normalizeStreakBoard({ ...boardAll, record: { days: 30, qualified: { picks: 23, hits: 13, misses: 10, pushes: 0, hit_rate: 0.565, units: 1, roi: 0.1, avg_line_clv: null }, near_miss: {} } });
    expect(fmtRate(r.record!.qualified.hit_rate)).toBe('57%');
    expect(record.tiers.qualified.picks).toBe(0);
  });
});

describe('All props fallback and URL', () => {
  const none = { qualified: 0, near_miss: 0 };
  const parse = (q: string) => parseBoardState(new URLSearchParams(q), TODAY, 'week');
  it('only with no tab in the URL and 0 Qualified, 0 Near Miss', () => {
    expect(fallsBackToAll(parse(''), none)).toBe(true);
    expect(fallsBackToAll(parse(''), { qualified: 1, near_miss: 0 })).toBe(false);
    expect(fallsBackToAll(parse(''), { qualified: 0, near_miss: 2 })).toBe(false);
    expect(fallsBackToAll(parse(''), undefined)).toBe(false);
    expect(fallsBackToAll(parse('tab=qualified'), none)).toBe(false);
    expect(fallsBackToAll(parse('tab=near_miss'), none)).toBe(false);
    expect(fallsBackToAll(parse('tab=all'), none)).toBe(false);
  });
  it('an explicit tab=qualified survives a round trip; the plain URL stays plain', () => {
    expect(buildBoardQuery(parse('tab=qualified'), TODAY)).toBe('?tab=qualified');
    expect(buildBoardQuery(parse(''), TODAY)).toBe('');
    expect(buildBoardQuery({ ...parse('tab=qualified'), tab: 'all', explicitQualified: false }, TODAY)).toBe('?tab=all');
  });
  it('weekBefore', () => {
    expect(weekBefore({ season: 2026, week: 12 }, { season: 2026, week: 13 })).toBe(true);
    expect(weekBefore({ season: 2026, week: 13 }, { season: 2026, week: 13 })).toBe(false);
    expect(weekBefore({ season: 2025, week: 18 }, { season: 2026, week: 1 })).toBe(true);
    expect(weekBefore({ season: 2026, week: 12 }, null)).toBe(false);
  });
});

describe('season-log pills', () => {
  it('no pill for a filter that is off (neutral-site venue)', () => {
    const d = normalizeStreakPickDetail(cardNeutral);
    expect(d.pick.filters.find((f) => f.key === 'venue')!.status).toBe('off');
    const labels = seasonFilterOptions(d.pick, []).map((o) => o.key);
    expect(labels).toEqual(expect.not.arrayContaining(['venue']));
    expect(labels).toContain('all');
  });
});
