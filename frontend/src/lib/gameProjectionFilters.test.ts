import {
  applyGameFiltersToQuery,
  filterAndSortGames,
  gameEdge,
  parseGameFilters,
  type GameFilterState,
} from './gameProjectionFilters';
import { mergeSpreadTotalsGameProjections } from './mergeSpreadTotalsGameProjections';

const g = (
  id: string,
  spread: [string | null, number | null],
  total: [string, number | null],
) => ({
  id,
  spread_recommendation: spread[0],
  spread_pick_ev: spread[1],
  total_recommendation: total[0],
  total_pick_ev: total[1],
});

// In game-time order, as gameProjectionRows returns them. EV is a fraction (0.024 = +2.4%).
const rows = [
  g('a', ['HOME', 0.024], ['NO_PLAY', 0.09]), // an EV without a pick side does not count
  g('b', [null, 0.09], ['OVER', 0.031]),
  g('c', ['AWAY', 0.012], ['UNDER', 0.015]),
  g('d', [null, null], ['NO_PLAY', null]),
  g('e', ['HOME', 0.052], ['OVER', 0.018]),
];
const S = (p: Partial<GameFilterState>): GameFilterState => ({ market: 'all', minEdge: null, sort: 'time', ...p });
const ids = (r: Array<{ id: string }>) => r.map((x) => x.id);

describe('gameProjectionFilters', () => {
  it('parses the URL, ignores junk and keeps other params when writing', () => {
    expect(parseGameFilters(new URLSearchParams('gp_market=total&gp_min_edge=2&gp_sort=edge'))).toEqual({
      market: 'total', minEdge: 2, sort: 'edge',
    });
    expect(parseGameFilters(new URLSearchParams('gp_market=x&gp_min_edge=-1&gp_sort=y'))).toEqual(S({}));
    expect(applyGameFiltersToQuery('date=2026-12-03', S({ minEdge: 3, sort: 'edge' }))).toBe(
      '?date=2026-12-03&gp_min_edge=3&gp_sort=edge',
    );
    expect(applyGameFiltersToQuery('date=2026-12-03&gp_min_edge=3&gp_sort=edge', S({}))).toBe('?date=2026-12-03');
    expect(applyGameFiltersToQuery('', S({}))).toBe('');
  });

  it('counts EV (in percent) only alongside a pick side', () => {
    expect(gameEdge(rows[0], 'all')).toBeCloseTo(2.4);
    expect(gameEdge(rows[0], 'total')).toBeNull();
    expect(gameEdge(rows[1], 'spread')).toBeNull();
    expect(gameEdge(rows[2], 'all')).toBeCloseTo(1.5);
    expect(gameEdge(rows[3], 'all')).toBeNull();
    expect(gameEdge(rows[4], 'all')).toBeCloseTo(5.2);
  });

  it('filters by minimum EV for the chosen market', () => {
    expect(ids(filterAndSortGames(rows, S({})))).toEqual(['a', 'b', 'c', 'd', 'e']);
    expect(ids(filterAndSortGames(rows, S({ minEdge: 2 })))).toEqual(['a', 'b', 'e']);
    expect(ids(filterAndSortGames(rows, S({ minEdge: 2, market: 'total' })))).toEqual(['b']);
    expect(ids(filterAndSortGames(rows, S({ minEdge: 5, market: 'spread' })))).toEqual(['e']);
    // "+2.0%" on the card passes a 2% bar despite float noise.
    expect(ids(filterAndSortGames([g('x', ['HOME', 0.01999], ['NO_PLAY', null])], S({ minEdge: 2 })))).toEqual(['x']);
  });

  it('sorts by EV with games lacking a pick last, in time order', () => {
    expect(ids(filterAndSortGames(rows, S({ sort: 'edge' })))).toEqual(['e', 'b', 'a', 'c', 'd']);
    expect(ids(filterAndSortGames(rows, S({ sort: 'edge', market: 'spread' })))).toEqual(['e', 'a', 'c', 'b', 'd']);
  });

  it('works on merged API rows; a withheld or unpicked market has no edge', () => {
    const merged = mergeSpreadTotalsGameProjections(
      [
        { id: 1, home_team_name: 'Miami Heat', away_team_name: 'Washington Wizards', recommendation: 'HOME', edge: null, pick_ev: 0.024 },
        { id: 2, home_team_name: 'Chicago Bulls', away_team_name: 'Cleveland Cavaliers', recommendation: null, edge: null, pick_withheld: 'unproven_record' },
        { id: 3, home_team_name: 'Portland Trail Blazers', away_team_name: 'Utah Jazz', recommendation: null, edge: null },
      ],
      [{ id: 1, home_team_name: 'Miami Heat', away_team_name: 'Washington Wizards', recommendation: 'UNDER', edge: null, pick_ev: 0.031 }],
    );
    expect(merged.map((r) => gameEdge(r, 'all'))).toEqual([expect.closeTo(3.1), null, null]);
    expect(ids(filterAndSortGames(merged as Array<{ id: string }>, S({ minEdge: 3 })))).toHaveLength(1);
  });
});
