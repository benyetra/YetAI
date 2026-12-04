/**
 * Edge filter and sort for spread / total game projection cards (NBA, WNBA, NFL, NHL).
 *
 * The edge of a team bet is the pick's expected value at the best price (`pick_ev`, merged
 * onto the card as spread_pick_ev / total_pick_ev). The backend clears the projector's point
 * edge on a row it picks on price and on every row without a pick, so EV is the only edge
 * that ever accompanies a pick. Games without a pick have no edge. State lives in the page
 * URL (gp_* keys) so a link reproduces it.
 */

type Row = Record<string, unknown>;
type Query = { get(name: string): string | null };

export type GameEdgeMarket = 'all' | 'spread' | 'total';
export type GameSort = 'time' | 'edge';

export interface GameFilterState {
  market: GameEdgeMarket;
  /** Expected value in percent (2 = +2%); null = any. */
  minEdge: number | null;
  sort: GameSort;
}

export const DEFAULT_GAME_FILTERS: GameFilterState = { market: 'all', minEdge: null, sort: 'time' };

export const GAME_EDGE_MARKETS: Array<[GameEdgeMarket, string]> = [
  ['all', 'Edge on: Spread & total'],
  ['spread', 'Edge on: Spread'],
  ['total', 'Edge on: Total'],
];
export const GAME_MIN_EDGE_OPTIONS: Array<[number, string]> = [
  [1, 'Min EV: +1%'],
  [2, 'Min EV: +2%'],
  [3, 'Min EV: +3%'],
  [5, 'Min EV: +5%'],
];
export const GAME_SORTS: Array<[GameSort, string]> = [
  ['time', 'Sort: Game time'],
  ['edge', 'Sort: Edge'],
];

const KEYS = { market: 'gp_market', minEdge: 'gp_min_edge', sort: 'gp_sort' } as const;

function num(v: unknown): number | null {
  if (v == null || v === '') return null;
  const n = typeof v === 'number' ? v : parseFloat(String(v));
  return Number.isFinite(n) ? n : null;
}

export function parseGameFilters(sp: Query): GameFilterState {
  const market = sp.get(KEYS.market);
  const sort = sp.get(KEYS.sort);
  const min = num(sp.get(KEYS.minEdge));
  return {
    market: market === 'spread' || market === 'total' ? market : 'all',
    minEdge: min != null && min >= 0 ? min : null,
    sort: sort === 'edge' ? 'edge' : 'time',
  };
}

/** Writes the gp_* keys into a copy of `current`, dropping defaults; other params are kept. */
export function applyGameFiltersToQuery(current: string, s: GameFilterState): string {
  const q = new URLSearchParams(current);
  const set = (k: string, v: string | null) => (v == null ? q.delete(k) : q.set(k, v));
  set(KEYS.market, s.market === 'all' ? null : s.market);
  set(KEYS.minEdge, s.minEdge == null ? null : String(s.minEdge));
  set(KEYS.sort, s.sort === 'time' ? null : s.sort);
  const out = q.toString();
  return out ? `?${out}` : '';
}

export const hasActiveGameFilters = (s: GameFilterState): boolean => s.minEdge != null;

/** Expected value (percent) of the game's spread pick; null without a pick. */
export function spreadPickEdge(row: Row): number | null {
  const side = row.spread_recommendation;
  if (side !== 'HOME' && side !== 'AWAY') return null;
  const ev = num(row.spread_pick_ev);
  return ev == null ? null : ev * 100;
}

/** Expected value (percent) of the game's total pick; null without a pick. */
export function totalPickEdge(row: Row): number | null {
  const side = row.total_recommendation;
  if (side !== 'OVER' && side !== 'UNDER') return null;
  const ev = num(row.total_pick_ev);
  return ev == null ? null : ev * 100;
}

/** The edge that counts for this market: the larger of the two for 'all'. */
export function gameEdge(row: Row, market: GameEdgeMarket): number | null {
  const s = market === 'total' ? null : spreadPickEdge(row);
  const t = market === 'spread' ? null : totalPickEdge(row);
  if (s == null) return t;
  if (t == null) return s;
  return Math.max(s, t);
}

/**
 * Filters and orders rows that arrive in game-time order. 'edge' puts games with a pick
 * first, biggest edge first; ties and games without a pick keep game-time order.
 */
export function filterAndSortGames<T extends Row>(rows: T[], s: GameFilterState): T[] {
  const kept = s.minEdge == null
    ? rows
    : rows.filter((r) => {
        const e = gameEdge(r, s.market);
        // A twentieth of a point of slack so a card showing "+2.0%" passes a 2% bar.
        return e != null && e >= s.minEdge! - 0.05;
      });
  if (s.sort === 'time') return kept;
  const idx = new Map(kept.map((r, i) => [r, i]));
  return [...kept].sort((a, b) => {
    const ea = gameEdge(a, s.market);
    const eb = gameEdge(b, s.market);
    if ((ea == null) !== (eb == null)) return ea == null ? 1 : -1;
    if (ea != null && eb != null && ea !== eb) return eb - ea;
    return (idx.get(a) ?? 0) - (idx.get(b) ?? 0);
  });
}
