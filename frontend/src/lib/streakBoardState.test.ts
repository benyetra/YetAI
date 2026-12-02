import { boardApiParams, buildBoardQuery, filterByEdge, filterByGame, filterByPlayer, emptyKind, orderPicks, parseBoardState, sortPicks } from './streakBoardState';
import type { StreakPick } from './api/streaks';

const TODAY = '2026-11-30';
const p = (id: number, event_id: string, withdrawn_reason: string | null = null) =>
  ({ id, event_id, withdrawn_reason }) as StreakPick;

describe('streakBoardState', () => {
  it('parses defaults and ignores junk', () => {
    const s = parseBoardState(new URLSearchParams('date=nope&side=sideways&pick=abc&min_price=x'), TODAY);
    expect(s).toEqual({ date: TODAY, tab: 'qualified', q: '', market: '', game: '', side: '', minPrice: null, minEdge: null, sort: 'rank', pick: null });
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

  it('keeps the player search and the All props tab in the URL', () => {
    const s = parseBoardState(new URLSearchParams('tab=all&q=tatum'), TODAY);
    expect(s).toMatchObject({ tab: 'all', q: 'tatum' });
    expect(buildBoardQuery(s, TODAY)).toBe('?tab=all&q=tatum');
    expect(boardApiParams(s).tier).toBe('all');
    const rows = [{ player_name: 'Jayson Tatum' }, { player_name: 'Jalen Brunson' }] as StreakPick[];
    expect(filterByPlayer(rows, ' TAT ').map((x) => x.player_name)).toEqual(['Jayson Tatum']);
    expect(filterByPlayer(rows, '')).toHaveLength(2);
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

describe('edge filter and sort', () => {
  const pk = (id: number, edge: number | null, min_rate: number | null, price: number | null, withdrawn_reason: string | null = null) =>
    ({ id, edge, min_rate, price, withdrawn_reason }) as StreakPick;
  const rows = [pk(1, 0.05, 0.9, -200), pk(2, 0.3, 0.8, 120), pk(3, null, 0.95, null), pk(4, 0.2, 1, -110, 'line_moved'), pk(5, 0.1, 0.85, -150)];

  it('round-trips min_edge (in points) and sort through the URL; junk falls back', () => {
    const s = parseBoardState(new URLSearchParams('min_edge=10&sort=edge'), TODAY);
    expect(s).toMatchObject({ minEdge: 0.1, sort: 'edge' });
    expect(buildBoardQuery(s, TODAY)).toBe('?min_edge=10&sort=edge');
    expect(parseBoardState(new URLSearchParams('min_edge=x&sort=nope'), TODAY)).toMatchObject({ minEdge: null, sort: 'rank' });
    expect(buildBoardQuery({ ...s, minEdge: 0, sort: 'rank' }, TODAY)).toBe('?min_edge=0');
  });

  it('keeps edge and sort out of the API params', () => {
    const p = boardApiParams(parseBoardState(new URLSearchParams('min_edge=20&sort=price'), TODAY));
    expect(p).not.toHaveProperty('minEdge');
    expect(p).not.toHaveProperty('sort');
  });

  it('counts min edge as an active filter (empty state) but not the sort', () => {
    const base = parseBoardState({ get: () => null }, TODAY);
    expect(emptyKind(0, { ...base, minEdge: 0.1 })).toBe('filtered');
    expect(emptyKind(0, { ...base, sort: 'edge' })).toBe('board');
  });

  it('filters by minimum edge, dropping picks without one', () => {
    expect(filterByEdge(rows, null)).toHaveLength(5);
    expect(filterByEdge(rows, 0.1).map((x) => x.id)).toEqual([2, 4, 5]);
    expect(filterByEdge(rows, 0).map((x) => x.id)).toEqual([1, 2, 4, 5]);
    expect(filterByEdge([pk(9, 0.1 - 1e-9, 1, -110)], 0.1)).toHaveLength(1);
  });

  it('sorts high to low, missing values last, withdrawn always at the bottom', () => {
    expect(sortPicks(rows, 'rank').map((x) => x.id)).toEqual([1, 2, 3, 5, 4]);
    expect(sortPicks(rows, 'edge').map((x) => x.id)).toEqual([2, 5, 1, 3, 4]);
    expect(sortPicks(rows, 'hit_rate').map((x) => x.id)).toEqual([3, 1, 5, 2, 4]);
    expect(sortPicks(rows, 'price').map((x) => x.id)).toEqual([2, 5, 1, 3, 4]);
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
