import { apiRequest } from '@/lib/api-config';

export type ArbMarket = 'h2h' | 'spreads' | 'totals';
export type ArbOutcome = 'home' | 'away' | 'draw' | 'over' | 'under';

export interface ArbLeg {
  outcome: ArbOutcome;
  label: string;
  book: string;
  price_american: number;
  price_decimal: number;
  stake_pct: number;
  book_updated_at: string;
  /** Exchange taker fee rate already netted out of price_decimal; 0 for sportsbooks. */
  fee_rate: number;
}

export interface ArbOpportunity {
  id: number;
  sport_key: string;
  event_id: string;
  home_team: string;
  away_team: string;
  commence_time: string;
  market: ArbMarket;
  /** Spread is the HOME team's point; total is the number; null for h2h. */
  line: number | null;
  edge_pct: number;
  legs: ArbLeg[];
  first_seen_at: string;
  last_seen_at: string;
  closed_at: string | null;
}

export interface ArbResponse {
  scanned_at: string | null;
  opportunities: ArbOpportunity[];
}

export type ArbStatus = 'open' | 'recent';

export const ARB_SPORTS: Array<{ key: string; label: string }> = [
  { key: 'basketball_nba', label: 'NBA' },
  { key: 'americanfootball_nfl', label: 'NFL' },
  { key: 'icehockey_nhl', label: 'NHL' },
  { key: 'baseball_mlb', label: 'MLB' },
  { key: 'basketball_wnba', label: 'WNBA' },
  { key: 'americanfootball_ncaaf', label: 'NCAAF' },
  { key: 'basketball_ncaab', label: 'NCAAMB' },
];

/** Odds API bookmaker keys, sent as-is in `books=`. Pinnacle is reference-only and never a leg. */
export const ARB_BOOKS = [
  'draftkings', 'fanduel', 'betmgm', 'williamhill_us', 'espnbet', 'betrivers', 'hardrockbet', 'novig', 'kalshi',
  'polymarket_us',
];

export const BOOK_LABELS: Record<string, string> = {
  draftkings: 'DraftKings',
  fanduel: 'FanDuel',
  betmgm: 'BetMGM',
  williamhill_us: 'Caesars',
  espnbet: 'ESPN BET',
  betrivers: 'BetRivers',
  hardrockbet: 'Hard Rock Bet',
  novig: 'Novig',
  prophetx: 'ProphetX',
  kalshi: 'Kalshi',
  polymarket_us: 'Polymarket',
  polymarket: 'Polymarket (intl)',
};

export const bookLabel = (key: string): string => BOOK_LABELS[key] ?? key;

/** Exchange legs: the edge is after fees, but the quote is a resting order of unknown size. */
export const legNote = (leg: Pick<ArbLeg, 'fee_rate'>): string =>
  leg.fee_rate > 0 ? ' · after fees, check size' : '';

export const STALE_SECONDS = 300;

export function sportLabel(key: string): string {
  return ARB_SPORTS.find((s) => s.key === key)?.label ?? key;
}

/** Off unless NEXT_PUBLIC_ARBITRAGE_ENABLED is 1/true/yes/on. */
export function arbitrageEnabled(env: string | undefined = process.env.NEXT_PUBLIC_ARBITRAGE_ENABLED): boolean {
  return ['1', 'true', 'yes', 'on'].includes((env ?? '').trim().toLowerCase());
}

// ---- normalizer -----------------------------------------------------------

type Raw = Record<string, unknown>;
const num = (v: unknown, fallback = 0): number => {
  const n = typeof v === 'number' ? v : v == null || v === '' ? NaN : Number(v);
  return Number.isFinite(n) ? n : fallback;
};
const numOrNull = (v: unknown): number | null => {
  const n = typeof v === 'number' ? v : v == null || v === '' ? NaN : Number(v);
  return Number.isFinite(n) ? n : null;
};
const str = (v: unknown, fallback = ''): string => (v == null ? fallback : String(v));
const strOrNull = (v: unknown): string | null => (v == null || v === '' ? null : String(v));
const rec = (v: unknown): Raw => (v && typeof v === 'object' && !Array.isArray(v) ? (v as Raw) : {});
const arr = (v: unknown): Raw[] => (Array.isArray(v) ? v.map(rec) : []);

const OUTCOMES: ArbOutcome[] = ['home', 'away', 'draw', 'over', 'under'];
const MARKETS: ArbMarket[] = ['h2h', 'spreads', 'totals'];

function normalizeLeg(r: Raw): ArbLeg {
  return {
    outcome: OUTCOMES.includes(r.outcome as ArbOutcome) ? (r.outcome as ArbOutcome) : 'home',
    label: str(r.label),
    book: str(r.book),
    price_american: num(r.price_american),
    price_decimal: num(r.price_decimal),
    stake_pct: num(r.stake_pct),
    book_updated_at: str(r.book_updated_at),
    fee_rate: num(r.fee_rate),
  };
}

export function normalizeArbOpportunity(raw: unknown): ArbOpportunity {
  const r = rec(raw);
  return {
    id: num(r.id),
    sport_key: str(r.sport_key),
    event_id: str(r.event_id),
    home_team: str(r.home_team),
    away_team: str(r.away_team),
    commence_time: str(r.commence_time),
    market: MARKETS.includes(r.market as ArbMarket) ? (r.market as ArbMarket) : 'h2h',
    line: numOrNull(r.line),
    edge_pct: num(r.edge_pct),
    legs: arr(r.legs).map(normalizeLeg),
    first_seen_at: str(r.first_seen_at),
    last_seen_at: str(r.last_seen_at),
    closed_at: strOrNull(r.closed_at),
  };
}

export function normalizeArbResponse(raw: unknown): ArbResponse {
  const r = rec(raw);
  return {
    scanned_at: strOrNull(r.scanned_at),
    opportunities: arr(r.opportunities).map(normalizeArbOpportunity),
  };
}

// ---- fetch ----------------------------------------------------------------

export class ArbApiError extends Error {
  status: number;
  detail: string;
  constructor(status: number, detail: string) {
    super(detail || `HTTP ${status}`);
    this.name = 'ArbApiError';
    this.status = status;
    this.detail = detail;
  }
}

export interface ArbQuery {
  sport?: string;
  minEdge?: number;
  books?: string[];
  status?: ArbStatus;
}

export function arbQueryString({ sport, minEdge, books, status = 'open' }: ArbQuery): string {
  const q = new URLSearchParams();
  if (sport) q.set('sport', sport);
  if (minEdge != null && Number.isFinite(minEdge) && minEdge > 0) q.set('min_edge', String(minEdge));
  if (books?.length) q.set('books', books.join(','));
  q.set('status', status);
  return q.toString();
}

export async function fetchArbitrage(query: ArbQuery = {}): Promise<ArbResponse> {
  const res = await apiRequest(`/api/v1/arbitrage?${arbQueryString(query)}`, { cache: 'no-store' });
  if (!res.ok) {
    let detail = '';
    try {
      const d = (await res.json())?.detail;
      detail = typeof d === 'string' ? d : d != null ? JSON.stringify(d) : '';
    } catch {
      /* non-JSON error body */
    }
    throw new ArbApiError(res.status, detail || res.statusText || `HTTP ${res.status}`);
  }
  return normalizeArbResponse(await res.json());
}

/** Does an opportunity pass the board's current filters (used for websocket prepends)? */
export function matchesFilters(opp: ArbOpportunity, f: { sport?: string; minEdge?: number; books?: string[] }): boolean {
  if (f.sport && opp.sport_key !== f.sport) return false;
  if (f.minEdge && opp.edge_pct < f.minEdge) return false;
  if (f.books?.length && !opp.legs.every((l) => f.books!.includes(l.book))) return false;
  return true;
}

// ---- stake math -----------------------------------------------------------

export type StakeRound = 0 | 1 | 5;

const cents = (n: number) => Math.round(n * 100) / 100;

/** Dollars per leg. round 0: cents of total*stake_pct/100; 1|5: nearest multiple of round. */
export function legStakes(total: number, legs: Pick<ArbLeg, 'stake_pct'>[], round: StakeRound = 0): number[] {
  return legs.map((l) => {
    const exact = (total * l.stake_pct) / 100;
    return round === 0 ? cents(exact) : Math.round(exact / round) * round;
  });
}

export interface StakeOutcome {
  totalStaked: number;
  payouts: number[];
  profits: number[];
  worstCaseProfit: number;
  worstCaseRoiPct: number;
}

export function stakeOutcome(stakes: number[], legs: Pick<ArbLeg, 'price_decimal'>[]): StakeOutcome {
  const totalStaked = cents(stakes.reduce((a, b) => a + b, 0));
  const payouts = stakes.map((s, i) => cents(s * legs[i].price_decimal));
  const profits = payouts.map((p) => cents(p - totalStaked));
  const worstCaseProfit = profits.length ? Math.min(...profits) : 0;
  const worstCaseRoiPct = totalStaked > 0 ? Math.round((worstCaseProfit / totalStaked) * 10000) / 100 : 0;
  return { totalStaked, payouts, profits, worstCaseProfit, worstCaseRoiPct };
}

// ---- staleness ------------------------------------------------------------

export function quoteAgeSeconds(opp: Pick<ArbOpportunity, 'legs'>, now: number = Date.now()): number {
  const times = opp.legs.map((l) => Date.parse(l.book_updated_at)).filter(Number.isFinite);
  if (!times.length) return Infinity;
  return Math.max(0, (now - Math.min(...times)) / 1000);
}

export function isStale(opp: Pick<ArbOpportunity, 'legs'>, now: number = Date.now()): boolean {
  return quoteAgeSeconds(opp, now) > STALE_SECONDS;
}

export function formatAge(seconds: number): string {
  if (!Number.isFinite(seconds)) return 'unknown';
  if (seconds < 60) return `${Math.floor(seconds)}s ago`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  return `${Math.floor(seconds / 3600)}h ago`;
}

// ---- labels ---------------------------------------------------------------

export const formatAmerican = (p: number): string => (p > 0 ? `+${p}` : String(p));
const signed = (n: number): string => (n > 0 ? `+${n}` : String(n));

/** "Total 221.5", "Spread Boston Celtics -3.5" (home point), "Moneyline". */
export function marketText(opp: Pick<ArbOpportunity, 'market' | 'line' | 'home_team'>): string {
  if (opp.market === 'totals') return opp.line == null ? 'Total' : `Total ${opp.line}`;
  if (opp.market === 'spreads') return opp.line == null ? 'Spread' : `Spread ${opp.home_team} ${signed(opp.line)}`;
  return 'Moneyline';
}

/** Per-leg outcome text; the away side of a spread is the negated home line. */
export function legText(opp: Pick<ArbOpportunity, 'market' | 'line'>, leg: Pick<ArbLeg, 'outcome' | 'label'>): string {
  if (opp.market === 'totals') {
    const side = leg.outcome === 'under' ? 'Under' : 'Over';
    return opp.line == null ? side : `${side} ${opp.line}`;
  }
  if (opp.market === 'spreads' && opp.line != null) {
    const pt = leg.outcome === 'away' ? -opp.line : opp.line;
    return `${leg.label} ${signed(pt === 0 ? 0 : pt)}`;
  }
  return leg.outcome === 'draw' ? 'Draw' : leg.label;
}
