import { boardApiParams, buildBoardQuery, filterByGame, emptyKind, orderPicks, parseBoardState } from './streakBoardState';
import type { StreakPick } from './api/streaks';

const TODAY = '2026-11-30';
const p = (id: number, event_id: string, withdrawn_reason: string | null = null) =>
  ({ id, event_id, withdrawn_reason }) as StreakPick;

describe('streakBoardState', () => {
  it('parses defaults and ignores junk', () => {
    const s = parseBoardState(new URLSearchParams('date=nope&side=sideways&pick=abc&min_price=x'), TODAY);
    expect(s).toEqual({ date: TODAY, tab: 'qualified', market: '', game: '', side: '', minPrice: null, pick: null });
  });

  it('round-trips a full view and omits defaults', () => {
    const q = '?date=2026-11-29&tab=near_miss&market=points&game=g1&side=under&min_price=-150&pick=101';
    const s = parseBoardState(new URLSearchParams(q), TODAY);
    expect(s).toMatchObject({ date: '2026-11-29', tab: 'near_miss', side: 'under', minPrice: -150, pick: 101 });
    expect(buildBoardQuery(s, TODAY)).toBe(q);
    expect(buildBoardQuery(parseBoardState(new URLSearchParams(''), TODAY), TODAY)).toBe('');
  });

  it('maps server params but leaves game client-side', () => {
    const s = parseBoardState(new URLSearchParams('tab=near_miss&game=g1&market=assists'), TODAY);
    expect(boardApiParams(s)).toEqual({
      date: TODAY, tier: 'near_miss', market: 'assists', side: undefined, minPrice: undefined,
    });
  });

  it('puts withdrawn picks after live ones, stable otherwise', () => {
    const out = orderPicks([p(1, 'a', 'line_moved'), p(2, 'a'), p(3, 'b'), p(4, 'b', 'ruled_out')]);
    expect(out.map((x) => x.id)).toEqual([2, 3, 1, 4]);
  });

  it('filters by game client-side', () => {
    const rows = [p(1, 'a'), p(2, 'b'), p(3, 'a')];
    expect(filterByGame(rows, 'a').map((x) => x.id)).toEqual([1, 3]);
    expect(filterByGame(rows, '')).toHaveLength(3);
  });
});

describe('emptyKind', () => {
  const base = parseBoardState({ get: () => null }, '2026-11-30');
  it('board-empty only when no rows and no active filters', () => {
    expect(emptyKind(3, base)).toBe('none');
    expect(emptyKind(0, base)).toBe('board');
    expect(emptyKind(0, { ...base, side: 'under' })).toBe('filtered');
    expect(emptyKind(0, { ...base, minPrice: -150 })).toBe('filtered');
    expect(emptyKind(0, { ...base, market: 'points' })).toBe('filtered');
    expect(emptyKind(0, { ...base, game: 'g1' })).toBe('filtered');
  });
});
