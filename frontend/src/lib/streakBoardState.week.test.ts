import { boardApiParams, buildBoardQuery, parseBoardState } from './streakBoardState';

const TODAY = '2026-12-03';
const parse = (q: string) => parseBoardState(new URLSearchParams(q), TODAY, 'week');

describe('week URL state', () => {
  it('default week: no season/week in the URL or the API call, never a date', () => {
    const s = parse('date=2026-11-01');
    expect(s).toMatchObject({ season: null, week: null, date: TODAY });
    expect(buildBoardQuery(s, TODAY)).toBe('');
    expect(boardApiParams(s)).toEqual({ tier: 'qualified', market: undefined, side: undefined, minPrice: undefined });
  });
  it('round-trips an explicit week', () => {
    const s = parse('season=2026&week=12&tab=all&q=lamb');
    expect(s).toMatchObject({ season: 2026, week: 12, tab: 'all', q: 'lamb' });
    expect(buildBoardQuery(s, TODAY)).toBe('?season=2026&week=12&tab=all&q=lamb');
    expect(boardApiParams(s)).toMatchObject({ season: 2026, week: 12, tier: 'all' });
    expect(boardApiParams(s)).not.toHaveProperty('date');
  });
  it('needs both season and week; junk is the default week', () => {
    expect(parse('week=12')).toMatchObject({ season: null, week: null });
    expect(parse('season=x&week=-1')).toMatchObject({ season: null, week: null });
  });
  it('day leagues are untouched: no season/week keys', () => {
    const s = parseBoardState(new URLSearchParams('season=2026&week=12'), TODAY);
    expect(Object.keys(s)).not.toContain('week');
    expect(buildBoardQuery(s, TODAY)).toBe('');
  });
});
