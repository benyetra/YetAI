import { defenseText, fmtKickoff, filterChip, ordinal } from './streakDisplay';
import { weekIsPast, weekNav } from './streakBoardState';
import fixture from '../../tests/fixtures/nfl-streak-api.json';

const defense = { abbr: 'PHI', tier: 'soft' as const, rank: 28, of: 32, stat_label: 'pass yds allowed/g', value: 251.3, basis: '2026 to date' };
const filter = { key: 'position', label: 'Def', hits: 5, games: 5, rate: 1, min_games: 4, status: 'pass' as const, note: 'vs soft pass D (PHI 28th)' };

describe('fmtKickoff', () => {
  it('shows ET day and time', () => {
    expect(fmtKickoff('2026-12-07T18:00:00Z')).toBe('Mon 1:00 PM ET'); // Dec 7 2026 is a Monday
    expect(fmtKickoff('2026-12-06T18:00:00Z')).toBe('Sun 1:00 PM ET');
    expect(fmtKickoff('2026-12-08T01:20:00Z')).toBe('Mon 8:20 PM ET'); // crosses UTC midnight
  });
  it('is a dash when unknown', () => { expect(fmtKickoff(null)).toBe('—'); });
});

describe('defenseText / Def chip', () => {
  it('ordinals', () => { expect([1, 2, 3, 4, 11, 12, 13, 21, 28].map(ordinal)).toEqual(['1st', '2nd', '3rd', '4th', '11th', '12th', '13th', '21st', '28th']); });
  it('builds the full sentence', () => {
    expect(defenseText(filter.note, defense)).toBe('vs soft pass D · PHI 28th of 32 · 251.3 pass yds allowed/g · 2026 to date');
  });
  it('degrades without defense or note', () => {
    expect(defenseText(filter.note, null)).toBe('vs soft pass D (PHI 28th)');
    expect(defenseText(null, defense)).toBe('PHI 28th of 32 · 251.3 pass yds allowed/g · 2026 to date');
    expect(defenseText(null, null)).toBe('');
  });
  it('lands in the chip title and aria text, only on the position filter', () => {
    const c = filterChip(filter, defense);
    expect(c.title).toContain('(vs soft pass D · PHI 28th of 32 · 251.3 pass yds allowed/g · 2026 to date)');
    expect(c.ariaLabel).toContain('PHI 28th of 32');
    expect(filterChip({ ...filter, key: 'l10' }, defense).title).toContain('vs soft pass D (PHI 28th)');
    expect(filterChip(filter).title).toContain('(vs soft pass D (PHI 28th))');
  });
});

describe('weekNav', () => {
  const weeks = [13, 12, 11].map((week) => ({ season: 2026, week }));
  it('walks the list', () => {
    expect(weekNav(weeks, { season: 2026, week: 12 }, null)).toEqual({ prev: weeks[2], next: weeks[0] });
    expect(weekNav(weeks, weeks[2], null).prev).toBeNull();
    expect(weekNav(weeks, weeks[0], null).next).toBeNull();
  });
  it('includes a default week the list omits', () => {
    const def = { season: 2026, week: 14 };
    expect(weekNav(weeks, def, def)).toEqual({ prev: weeks[0], next: null });
    expect(weekNav(weeks, weeks[0], def).next).toEqual(def);
  });
  it('crosses seasons', () => {
    const w = [{ season: 2027, week: 1 }, { season: 2026, week: 18 }];
    expect(weekNav(w, w[0], null).prev).toEqual(w[1]);
  });
  it('no current week = no navigation', () => { expect(weekNav(weeks, null, null)).toEqual({ prev: null, next: null }); });
});

describe('weekIsPast', () => {
  const games = (b: { games: Array<{ tip_time: string | null }> }) => b.games;
  const sun = Date.parse('2026-12-07T12:00:00Z');
  it('is false while any game is ahead (default week board)', () => { expect(weekIsPast(games(fixture.board), sun)).toBe(false); });
  it('is true once every game kicked off', () => {
    expect(weekIsPast(games(fixture.board), Date.parse('2026-12-10T00:00:00Z'))).toBe(true);
    expect(weekIsPast(games(fixture.board_past), sun)).toBe(true);
  });
  it('is false for an empty slate', () => { expect(weekIsPast(games(fixture.board_empty_current), Date.parse('2030-01-01'))).toBe(false); });
});
