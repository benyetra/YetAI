import { apiRequest } from '@/lib/api-config';

export type StreakTier = 'qualified' | 'near_miss';
export type StreakSide = 'over' | 'under';
export type StreakFilterStatus =
  | 'pass'
  | 'near'
  | 'fail'
  | 'low_sample'
  | 'fallback'
  | 'off'
  | 'info';
export type StreakResult = 'hit' | 'miss' | 'push' | 'void';

export interface StreakFilter {
  key: string;
  label: string;
  hits: number;
  games: number;
  rate: number | null;
  min_games: number;
  status: StreakFilterStatus;
  note: string | null;
}

export interface StreakMatchupPlayer {
  id: number | null;
  name: string;
  source: string;
}

export interface StreakPick {
  id: number;
  player_id: number;
  player_name: string;
  team_abbr: string;
  opponent_abbr: string;
  is_home: boolean;
  event_id: string;
  matchup: string;
  tip_time: string | null;
  market: string;
  market_label: string;
  side: StreakSide;
  line: number;
  price: number | null;
  book: string | null;
  best_price: number | null;
  best_book: string | null;
  current_line: number | null;
  /** Latest price at the current line; null when unknown. Only differs from `price` after a move. */
  current_price: number | null;
  /** 'none' only appears on the All props tab (scored, below the bar). */
  tier: StreakTier | 'none';
  near_miss_reason: string | null;
  near_miss_detail: string | null;
  filters: StreakFilter[];
  min_rate: number | null;
  implied_prob: number | null;
  edge: number | null;
  total_games: number;
  rank: number | null;
  matchup_player: StreakMatchupPlayer | null;
  warnings: string[];
  withdrawn_reason: string | null;
  result: StreakResult | null;
  actual_value: number | null;
}

export interface StreakGame {
  event_id: string;
  matchup: string;
  away_abbr: string;
  home_abbr: string;
  tip_time: string | null;
}

export interface StreakTierRecord {
  picks: number;
  hits: number;
  misses: number;
  pushes: number;
  hit_rate: number | null;
  units: number;
  roi: number | null;
  avg_line_clv: number | null;
}

export interface StreakBoardRecord {
  days: number;
  qualified: StreakTierRecord;
  near_miss: StreakTierRecord;
}

export interface StreakBoard {
  date: string;
  run_at: string | null;
  lines_as_of: string | null;
  starters: string;
  position_filter_enabled: boolean;
  counts: { qualified: number; near_miss: number };
  markets: string[];
  games: StreakGame[];
  record: StreakBoardRecord | null;
  picks: StreakPick[];
}

export interface StreakGameLogEntry {
  game_id: number;
  date: string;
  season: string;
  opponent_abbr: string;
  is_home: boolean;
  days_rest: number | null;
  minutes: number | null;
  value: number;
  counted: boolean;
  excluded_reason: string | null;
  result: StreakResult | null;
  in: Record<string, boolean>;
}

export interface StreakLadderStep {
  offset: number;
  line: number;
  hits: number;
  games: number;
  rate: number | null;
  price: number | null;
  book: string | null;
}

export interface StreakMatchupGame {
  date: string;
  opponent_abbr: string;
  value: number;
  minutes: number | null;
  opponent_player_minutes: number | null;
  result: StreakResult | null;
}

export interface StreakPickDetail {
  pick: StreakPick;
  game_log: StreakGameLogEntry[];
  ladder: StreakLadderStep[];
  matchup_games: StreakMatchupGame[];
}

export interface StreakMarketRecord {
  tier: StreakTier;
  market: string;
  market_label: string;
  picks: number;
  hits: number;
  misses: number;
  pushes: number;
  hit_rate: number | null;
  units: number;
  roi: number | null;
}

export interface StreakRecord {
  days: number;
  from: string | null;
  to: string | null;
  tiers: { qualified: StreakTierRecord; near_miss: StreakTierRecord };
  by_market: StreakMarketRecord[];
}

/** Non-OK API response: `status` tells 403 (paywall) from 404 `streak_finder_disabled` from the rest. */
export class StreakApiError extends Error {
  status: number;
  detail: string;
  constructor(status: number, detail: string) {
    super(detail || `HTTP ${status}`);
    this.name = 'StreakApiError';
    this.status = status;
    this.detail = detail;
  }
}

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
const result = (v: unknown): StreakResult | null =>
  v === 'hit' || v === 'miss' || v === 'push' || v === 'void' ? v : null;

const STATUSES: StreakFilterStatus[] = ['pass', 'near', 'fail', 'low_sample', 'fallback', 'off', 'info'];

function normalizeFilter(raw: Raw): StreakFilter {
  const status = STATUSES.includes(raw.status as StreakFilterStatus)
    ? (raw.status as StreakFilterStatus)
    : 'off';
  return {
    key: str(raw.key),
    label: str(raw.label),
    hits: num(raw.hits),
    games: num(raw.games),
    rate: numOrNull(raw.rate),
    min_games: num(raw.min_games),
    status,
    note: strOrNull(raw.note),
  };
}

function normalizePick(raw: Raw): StreakPick {
  const mp = raw.matchup_player ? rec(raw.matchup_player) : null;
  return {
    id: num(raw.id),
    player_id: num(raw.player_id),
    player_name: str(raw.player_name),
    team_abbr: str(raw.team_abbr),
    opponent_abbr: str(raw.opponent_abbr),
    is_home: Boolean(raw.is_home),
    event_id: str(raw.event_id),
    matchup: str(raw.matchup),
    tip_time: strOrNull(raw.tip_time),
    market: str(raw.market),
    market_label: str(raw.market_label, str(raw.market)),
    side: raw.side as StreakSide,
    line: num(raw.line),
    price: numOrNull(raw.price),
    book: strOrNull(raw.book),
    best_price: numOrNull(raw.best_price),
    best_book: strOrNull(raw.best_book),
    current_line: numOrNull(raw.current_line),
    current_price: numOrNull(raw.current_price),
    tier: raw.tier as StreakPick['tier'],
    near_miss_reason: strOrNull(raw.near_miss_reason),
    near_miss_detail: strOrNull(raw.near_miss_detail),
    filters: arr(raw.filters).map(normalizeFilter),
    min_rate: numOrNull(raw.min_rate),
    implied_prob: numOrNull(raw.implied_prob),
    edge: numOrNull(raw.edge),
    total_games: num(raw.total_games),
    rank: numOrNull(raw.rank),
    matchup_player: mp
      ? { id: numOrNull(mp.id), name: str(mp.name), source: str(mp.source) }
      : null,
    warnings: Array.isArray(raw.warnings) ? raw.warnings.map(String) : [],
    withdrawn_reason: strOrNull(raw.withdrawn_reason),
    result: result(raw.result),
    actual_value: numOrNull(raw.actual_value),
  };
}

function normalizeTierRecord(raw: unknown): StreakTierRecord {
  const r = rec(raw);
  return {
    picks: num(r.picks),
    hits: num(r.hits),
    misses: num(r.misses),
    pushes: num(r.pushes),
    hit_rate: numOrNull(r.hit_rate),
    units: num(r.units),
    roi: numOrNull(r.roi),
    avg_line_clv: numOrNull(r.avg_line_clv),
  };
}

export function normalizeStreakBoard(raw: unknown): StreakBoard {
  const r = rec(raw);
  const counts = rec(r.counts);
  const record = rec(r.record);
  return {
    date: str(r.date),
    run_at: strOrNull(r.run_at),
    lines_as_of: strOrNull(r.lines_as_of),
    starters: str(r.starters),
    position_filter_enabled: r.position_filter_enabled !== false,
    counts: { qualified: num(counts.qualified), near_miss: num(counts.near_miss) },
    markets: Array.isArray(r.markets) ? r.markets.map(String) : [],
    games: arr(r.games).map((g) => ({
      event_id: str(g.event_id),
      matchup: str(g.matchup),
      away_abbr: str(g.away_abbr),
      home_abbr: str(g.home_abbr),
      tip_time: strOrNull(g.tip_time),
    })),
    record: r.record && typeof r.record === 'object' && !Array.isArray(r.record)
      ? {
          days: num(record.days, 30),
          qualified: normalizeTierRecord(record.qualified),
          near_miss: normalizeTierRecord(record.near_miss),
        }
      : null,
    // Drop malformed picks (no id/name/market, unknown side or tier) rather than coerce them into fake ones.
    picks: arr(r.picks).filter(isValidPick).map(normalizePick),
  };
}

function isValidPick(r: Raw): boolean {
  return num(r.id) > 0 && !!str(r.player_name) && !!str(r.market)
    && (r.side === 'over' || r.side === 'under') && (r.tier === 'qualified' || r.tier === 'near_miss' || r.tier === 'none');
}

/** A pick without an id, player and market is a malformed payload, not a pick. */
function validPick(raw: unknown): StreakPick {
  const r = rec(raw);
  const p = normalizePick(r);
  if (!isValidPick(r)) {
    throw new StreakApiError(502, 'Malformed pick payload');
  }
  return p;
}

export function normalizeStreakPick(raw: unknown): StreakPick {
  return validPick(raw);
}

export function normalizeStreakPickDetail(raw: unknown): StreakPickDetail {
  const r = rec(raw);
  return {
    pick: validPick(r.pick),
    game_log: arr(r.game_log).map((g) => ({
      game_id: num(g.game_id),
      date: str(g.date),
      season: str(g.season),
      opponent_abbr: str(g.opponent_abbr),
      is_home: Boolean(g.is_home),
      days_rest: numOrNull(g.days_rest),
      minutes: numOrNull(g.minutes),
      value: num(g.value),
      counted: g.counted !== false,
      excluded_reason: strOrNull(g.excluded_reason),
      result: result(g.result),
      in: Object.fromEntries(
        Object.entries(rec(g.in)).map(([k, v]) => [k, Boolean(v)]),
      ),
    })),
    ladder: arr(r.ladder).map((l) => ({
      offset: num(l.offset),
      line: num(l.line),
      hits: num(l.hits),
      games: num(l.games),
      rate: numOrNull(l.rate),
      price: numOrNull(l.price),
      book: strOrNull(l.book),
    })),
    matchup_games: arr(r.matchup_games).map((m) => ({
      date: str(m.date),
      opponent_abbr: str(m.opponent_abbr),
      value: num(m.value),
      minutes: numOrNull(m.minutes),
      opponent_player_minutes: numOrNull(m.opponent_player_minutes),
      result: result(m.result),
    })),
  };
}

export function normalizeStreakRecord(raw: unknown): StreakRecord {
  const r = rec(raw);
  const tiers = rec(r.tiers);
  return {
    days: num(r.days, 30),
    from: strOrNull(r.from),
    to: strOrNull(r.to),
    tiers: {
      qualified: normalizeTierRecord(tiers.qualified),
      near_miss: normalizeTierRecord(tiers.near_miss),
    },
    by_market: arr(r.by_market).map((m) => ({
      tier: m.tier === 'near_miss' ? 'near_miss' : 'qualified',
      market: str(m.market),
      market_label: str(m.market_label, str(m.market)),
      picks: num(m.picks),
      hits: num(m.hits),
      misses: num(m.misses),
      pushes: num(m.pushes),
      hit_rate: numOrNull(m.hit_rate),
      units: num(m.units),
      roi: numOrNull(m.roi),
    })),
  };
}

export interface StreakBoardParams {
  date?: string;
  tier?: StreakTier | 'all';
  market?: string;
  side?: StreakSide;
  minPrice?: number;
}

export function streakBoardQuery(params: StreakBoardParams = {}): string {
  const q = new URLSearchParams();
  if (params.date) q.set('date', params.date);
  if (params.tier) q.set('tier', params.tier);
  if (params.market) q.set('market', params.market);
  if (params.side) q.set('side', params.side);
  if (params.minPrice != null && Number.isFinite(params.minPrice)) {
    q.set('min_price', String(params.minPrice));
  }
  const s = q.toString();
  return s ? `?${s}` : '';
}

async function getJson(path: string): Promise<unknown> {
  const res = await apiRequest(path, { cache: 'no-store' });
  if (!res.ok) {
    let detail = '';
    try {
      const body = await res.json();
      const d = body?.detail;
      detail = typeof d === 'string' ? d : d != null ? JSON.stringify(d) : '';
    } catch {
      /* non-JSON error body */
    }
    throw new StreakApiError(res.status, detail || res.statusText || `HTTP ${res.status}`);
  }
  return res.json();
}

export async function fetchStreakBoard(params: StreakBoardParams = {}): Promise<StreakBoard> {
  return normalizeStreakBoard(await getJson(`/api/v1/nba/streaks${streakBoardQuery(params)}`));
}

export async function fetchStreakPick(id: number): Promise<StreakPickDetail> {
  return normalizeStreakPickDetail(await getJson(`/api/v1/nba/streaks/${encodeURIComponent(String(id))}`));
}

export async function fetchStreakRecord(days = 30): Promise<StreakRecord> {
  return normalizeStreakRecord(await getJson(`/api/v1/nba/streaks/record?days=${encodeURIComponent(String(days))}`));
}
