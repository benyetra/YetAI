/** Realistic /api/v1/nba/streaks payloads (STREAK-COMMON.md "API contract").
 *  Plain data, no jest imports: used by jest and by Playwright route mocks. */

type FilterStatus = 'pass' | 'near' | 'fail' | 'low_sample' | 'fallback' | 'off';
const MIN_GAMES: Record<string, number> = { l10: 10, position: 3, season: 10, venue: 5, rest: 5 };
const LABELS: Record<string, string> = { l10: 'L10', position: 'Pos', season: 'Szn', rest: 'Rested' };

/** One filter; status follows the PRD: >=90% pass, 80-90% near, <80% fail, games < min => low_sample. */
const f = (key: string, label: string, hits: number, games: number, min_games: number, status: string, note: string | null = null) => ({
  key, label, hits, games,
  rate: games > 0 ? Math.round((hits / games) * 1000) / 1000 : null,
  min_games, status, note,
});
type H = [number, number];
const auto = (key: string, label: string, [hits, games]: H, note: string | null = null, force?: FilterStatus) => {
  const min = MIN_GAMES[key];
  const rate = games > 0 ? hits / games : 0;
  const status = force ?? (games < min ? 'low_sample' : rate >= 0.9 ? 'pass' : rate >= 0.8 ? 'near' : 'fail');
  return f(key, label, hits, games, min, status, note);
};
/** The five filters from [L10, Pos, Szn, Venue, Rested] hits/games. `posNote` = matchup starter, `pos` override. */
const five = (home: boolean, l10: H, pos: H, szn: H, venue: H, rest: H, o: { posNote?: string; pos?: FilterStatus } = {}) => [
  auto('l10', LABELS.l10, l10),
  auto('position', LABELS.position, pos, o.pos === 'fallback' ? 'vs team' : o.posNote ?? null, o.pos),
  auto('season', LABELS.season, szn),
  auto('venue', home ? 'Home' : 'Away', venue),
  auto('rest', LABELS.rest, rest),
];
const infoFilters = [f('position_all', 'vs PG', 15, 17, 0, 'info', 'all opposing starting PGs this season')];

/** Implied probability of an American price, and the edge the PRD defines: weakest counted rate - implied. */
const implied = (price: number) => (price < 0 ? -price / (-price + 100) : 100 / (price + 100));
const r3 = (n: number) => Math.round(n * 1000) / 1000;

const GAMES = [
  { event_id: 'g1', matchup: 'BOS @ NYK', away_abbr: 'BOS', home_abbr: 'NYK', tip_time: '2026-12-01T00:30:00Z' },
  { event_id: 'g2', matchup: 'LAL @ DEN', away_abbr: 'LAL', home_abbr: 'DEN', tip_time: '2026-12-01T02:00:00Z' },
  { event_id: 'g3', matchup: 'MIL @ PHI', away_abbr: 'MIL', home_abbr: 'PHI', tip_time: '2026-12-01T00:00:00Z' },
  { event_id: 'g4', matchup: 'DAL @ GSW', away_abbr: 'DAL', home_abbr: 'GSW', tip_time: '2026-12-01T03:00:00Z' },
];

type Seed = {
  id: number; pid: number; name: string; team: string; opp: string; home: boolean; ev: string;
  market: string; label: string; side: 'over' | 'under'; line: number; price: number; book: string;
  best?: [number, string]; tier: 'qualified' | 'near_miss'; filters: Record<string, unknown>[];
  miss?: [string, string]; warnings?: string[]; withdrawn?: string | null; rank: number;
};

const gameOf = (ev: string) => GAMES.find((g) => g.event_id === ev)!;
const COUNTED = new Set(['pass', 'near', 'fail']);

function pick(s: Seed) {
  const g = gameOf(s.ev);
  const rates = s.filters.filter((x) => COUNTED.has(x.status as string)).map((x) => x.rate as number);
  const minRate = rates.length ? Math.min(...rates) : null;
  const imp = r3(implied(s.price));
  return {
    id: s.id, player_id: s.pid, player_name: s.name, team_abbr: s.team, opponent_abbr: s.opp,
    is_home: s.home, event_id: s.ev, matchup: g.matchup, tip_time: g.tip_time,
    market: s.market, market_label: s.label, side: s.side, line: s.line,
    price: s.price, book: s.book,
    best_price: s.best ? s.best[0] : s.price, best_book: s.best ? s.best[1] : s.book,
    current_line: s.line,
    tier: s.tier, near_miss_reason: s.miss ? s.miss[0] : null, near_miss_detail: s.miss ? s.miss[1] : null,
    filters: s.filters, info_filters: s.pid >= 900000000 ? [] : infoFilters,
    min_rate: minRate, implied_prob: imp, edge: minRate == null ? null : r3(minRate - imp),
    total_games: 55, rank: s.rank,
    matchup_player: s.pid >= 900000000 ? null : { id: 1628973, name: 'Jalen Brunson', source: 'projected' },
    warnings: s.warnings ?? [], withdrawn_reason: s.withdrawn ?? null, result: null, actual_value: null,
  };
}

type Base = Omit<Seed, 'tier' | 'miss'>;
const q = (o: Base): Seed => ({ ...o, tier: 'qualified' });
const nm = (o: Base, miss: [string, string]): Seed => ({ ...o, tier: 'near_miss', miss });

const seeds: Seed[] = [
  // Qualified: all five filters pass, enough games, a direct matchup (never fallback/off/low sample).
  q({ id: 101, pid: 1628369, name: 'Jayson Tatum', team: 'BOS', opp: 'NYK', home: false, ev: 'g1', market: 'points', label: 'PTS', side: 'over', line: 24.5, price: -140, book: 'fanduel', best: [-135, 'draftkings'], rank: 1, warnings: ['questionable'], filters: five(false, [9, 10], [3, 3], [17, 18], [9, 9], [14, 15], { posNote: 'vs J. Brunson' }) }),
  q({ id: 102, pid: 203999, name: 'Nikola Jokic', team: 'DEN', opp: 'LAL', home: true, ev: 'g2', market: 'rebounds', label: 'REB', side: 'over', line: 11.5, price: -125, book: 'betmgm', rank: 2, filters: five(true, [10, 10], [4, 4], [22, 23], [11, 11], [15, 16], { posNote: 'vs A. Davis' }) }),
  q({ id: 103, pid: 1630178, name: 'Tyrese Maxey', team: 'PHI', opp: 'MIL', home: true, ev: 'g3', market: 'assists', label: 'AST', side: 'over', line: 5.5, price: -160, book: 'fanduel', best: [-150, 'caesars'], rank: 3, filters: five(true, [9, 10], [3, 3], [19, 21], [8, 8], [12, 13], { posNote: 'vs D. Lillard' }) }),
  q({ id: 104, pid: 201939, name: 'Stephen Curry', team: 'GSW', opp: 'DAL', home: true, ev: 'g4', market: 'three_pt_made', label: '3PM', side: 'over', line: 3.5, price: 105, book: 'draftkings', rank: 4, warnings: ['minutes_restriction'], filters: five(true, [10, 10], [5, 5], [26, 28], [10, 10], [13, 14], { posNote: 'vs K. Irving' }) }),
  q({ id: 105, pid: 1629029, name: 'Luka Doncic', team: 'DAL', opp: 'GSW', home: false, ev: 'g4', market: 'pra', label: 'PRA', side: 'under', line: 49.5, price: -115, book: 'fanduel', rank: 5, filters: five(false, [10, 10], [4, 4], [16, 17], [8, 8], [12, 13], { posNote: 'vs S. Curry' }) }),
  // Near Miss: exactly one shortfall each (one filter 80-90%, one low sample, position fallback, or no matchup).
  nm({ id: 201, pid: 1628369, name: 'Jayson Tatum', team: 'BOS', opp: 'NYK', home: false, ev: 'g1', market: 'rebounds', label: 'REB', side: 'over', line: 7.5, price: -130, book: 'fanduel', rank: 6, filters: five(false, [9, 10], [3, 3], [17, 18], [8, 9], [14, 15], { posNote: 'vs J. Brunson' }) }, ['rate_short', 'Away 8/9 (89%)']),
  nm({ id: 202, pid: 203999, name: 'Nikola Jokic', team: 'DEN', opp: 'LAL', home: true, ev: 'g2', market: 'assists', label: 'AST', side: 'over', line: 9.5, price: -145, book: 'draftkings', rank: 7, filters: five(true, [8, 10], [3, 3], [19, 21], [9, 9], [12, 13], { posNote: 'vs A. Davis' }) }, ['rate_short', 'L10 8/10 (80%)']),
  nm({ id: 203, pid: 2544, name: 'LeBron James', team: 'LAL', opp: 'DEN', home: false, ev: 'g2', market: 'points', label: 'PTS', side: 'over', line: 24.5, price: -120, book: 'fanduel', rank: 8, filters: five(false, [9, 10], [2, 2], [14, 15], [6, 6], [10, 11], { posNote: 'vs N. Jokic' }) }, ['low_sample', 'Pos 2 games (needs 3)']),
  nm({ id: 204, pid: 1630178, name: 'Tyrese Maxey', team: 'PHI', opp: 'MIL', home: true, ev: 'g3', market: 'points', label: 'PTS', side: 'over', line: 26.5, price: -110, book: 'betmgm', rank: 9, filters: five(true, [9, 10], [3, 3], [15, 17], [8, 8], [11, 12], { posNote: 'vs D. Lillard' }) }, ['rate_short', 'Szn 15/17 (88%)']),
  nm({ id: 205, pid: 201939, name: 'Stephen Curry', team: 'GSW', opp: 'DAL', home: true, ev: 'g4', market: 'points', label: 'PTS', side: 'under', line: 31.5, price: -105, book: 'draftkings', best: [100, 'fanduel'], rank: 10, filters: five(true, [9, 10], [8, 9], [16, 17], [7, 7], [11, 12], { pos: 'fallback' }) }, ['position_fallback', 'Pos vs team only (no direct matchup)']),
  nm({ id: 206, pid: 1629029, name: 'Luka Doncic', team: 'DAL', opp: 'GSW', home: false, ev: 'g4', market: 'assists', label: 'AST', side: 'over', line: 8.5, price: -150, book: 'fanduel', rank: 11, filters: five(false, [10, 10], [4, 4], [16, 17], [8, 8], [7, 8], { posNote: 'vs S. Curry' }) }, ['rate_short', 'Rested 7/8 (88%)']),
  nm({ id: 207, pid: 1628973, name: 'Jalen Brunson', team: 'NYK', opp: 'BOS', home: true, ev: 'g1', market: 'three_pt_made', label: '3PM', side: 'over', line: 2.5, price: -135, book: 'caesars', rank: 12, filters: five(true, [9, 10], [3, 3], [16, 17], [7, 8], [11, 12], { posNote: 'vs J. White' }) }, ['rate_short', 'Home 7/8 (88%)']),
  nm({ id: 208, pid: 900000123, name: 'Two-Way Rookie', team: 'MIL', opp: 'PHI', home: false, ev: 'g3', market: 'points', label: 'PTS', side: 'over', line: 8.5, price: -190, book: 'betmgm', rank: 13, warnings: ['early_season'], filters: five(false, [9, 10], [0, 0], [9, 10], [5, 5], [8, 9], { pos: 'off' }) }, ['position_off', 'Pos off (no matchup starter)']),
  nm({ id: 209, pid: 203507, name: 'Giannis Antetokounmpo', team: 'MIL', opp: 'PHI', home: false, ev: 'g3', market: 'rebounds', label: 'REB', side: 'over', line: 11.5, price: -118, book: 'betmgm', rank: 14, warnings: ['doubtful'], filters: five(false, [9, 10], [3, 3], [16, 17], [6, 6], [8, 10], { posNote: 'vs J. Embiid' }) }, ['rate_short', 'Rested 8/10 (80%)']),
];

// Live picks first (qualified then near_miss by rank), then the withdrawn one: the contract returns withdrawn picks in the same list.
const sorted = seeds.map(pick).sort((a, b) => Number(a.tier === 'near_miss') - Number(b.tier === 'near_miss') || a.rank - b.rank);
const withdrawnQualified = pick(q({ id: 107, pid: 1630162, name: 'Anthony Edwards', team: 'MIN', opp: 'LAL', home: true, ev: 'g2', market: 'points', label: 'PTS', side: 'over', line: 27.5, price: -135, book: 'fanduel', rank: 15, withdrawn: 'ruled_out', filters: five(true, [10, 10], [3, 3], [20, 22], [9, 9], [13, 14], { posNote: 'vs A. Davis' }) }));

const tierRecord = (picks: number, hits: number, misses: number, pushes: number, units: number) => ({
  picks, hits, misses, pushes,
  hit_rate: hits + misses ? Math.round((hits / (hits + misses)) * 1000) / 1000 : null,
  units, roi: picks ? Math.round((units / (hits + misses + pushes || 1)) * 1000) / 1000 : null,
  avg_line_clv: picks ? 0.2 : null,
});

export const streakRecordFixture = {
  days: 30, from: '2026-10-31', to: '2026-11-29',
  tiers: { qualified: tierRecord(41, 30, 10, 1, 2.1), near_miss: tierRecord(0, 0, 0, 0, 0) },
  by_market: [
    { tier: 'qualified', market: 'points', market_label: 'PTS', picks: 12, hits: 9, misses: 3, pushes: 0, hit_rate: 0.75, units: 0.4, roi: 0.033 },
    { tier: 'qualified', market: 'rebounds', market_label: 'REB', picks: 10, hits: 8, misses: 2, pushes: 0, hit_rate: 0.8, units: 0.9, roi: 0.09 },
    { tier: 'qualified', market: 'assists', market_label: 'AST', picks: 9, hits: 6, misses: 2, pushes: 1, hit_rate: 0.75, units: 0.5, roi: 0.056 },
  ],
};

export const streakBoardFixture = {
  date: '2026-11-30', run_at: '2026-11-30T17:02:11Z', lines_as_of: '2026-11-30T15:42:00Z',
  starters: 'projected', position_filter_enabled: true,
  counts: { qualified: 5, near_miss: 9 }, // live picks; the withdrawn one is listed but not counted
  markets: ['points', 'rebounds', 'assists', 'three_pt_made', 'pra'],
  games: GAMES,
  record: {
    days: 30,
    qualified: { ...streakRecordFixture.tiers.qualified },
    near_miss: { ...streakRecordFixture.tiers.near_miss },
  },
  picks: [...sorted, withdrawnQualified],
};

export const streakEmptyBoardFixture = {
  ...streakBoardFixture,
  counts: { qualified: 0, near_miss: 0 }, games: [], picks: [],
};

/** Past date: same shape with graded results (hit/miss/push) filled. */
export const streakGradedBoardFixture = {
  ...streakBoardFixture,
  date: '2026-11-29',
  picks: streakBoardFixture.picks.map((p, i) => {
    const result = (['hit', 'hit', 'miss', 'push', 'hit', 'miss'] as const)[i % 6];
    return { ...p, result, actual_value: result === 'hit' ? p.line + 3 : result === 'push' ? p.line : p.line - 4, withdrawn_reason: null };
  }),
};

// --- Pick detail: Jayson Tatum PTS Over 24.5 -------------------------------------------
// Built to reproduce the pick's filters exactly: 18 counted games, 17 over the line (Szn 17/18), the one miss
// is in the last 10 (L10 9/10), a home game (Away 9/9) and a rested game (Rested 14/15); 3 games vs the
// projected starter (3/3); 3 extra games under 10 minutes are logged but not counted.
const tatumLine = 24.5;
const COUNTED_VALUES = [31, 28, 33, 35, 27, 26, 30, 29, 25, 38, 27, 31, 26, 22, 34, 28, 30, 32];
const MISS_AT = 13; // counted index of the single miss (a home game, rested, inside the last 10)
const POS_AT = new Set([2, 9, 15]);
const NOT_RESTED_AT = new Set([3, 7, 16]);
const UNDER_MIN_AFTER = new Set([2, 7, 12]); // counted index after which an under-10-minute game is logged
const OPPS = ['MIA', 'CLE', 'ORL', 'MIL', 'ATL', 'CHI', 'DET', 'IND', 'TOR', 'WAS'];
type LogGame = { game_id: number; date: string; season: string; opponent_abbr: string; is_home: boolean; days_rest: number; minutes: number; value: number; counted: boolean; excluded_reason: string | null; result: string; in: Record<string, boolean> };
const gameLog: LogGame[] = [];
COUNTED_VALUES.forEach((value, ci) => {
  const push = (g: LogGame) => gameLog.push(g);
  const i = gameLog.length;
  const day = new Date(Date.UTC(2026, 9, 19 + i * 2));
  const home = ci % 2 === 1;
  push({
    game_id: 15000 + i, date: day.toISOString().slice(0, 10), season: '2026-27',
    opponent_abbr: OPPS[i % OPPS.length], is_home: home, days_rest: NOT_RESTED_AT.has(ci) ? 0 : 1 + (i % 3), minutes: 31 + ((i * 7) % 8), value,
    counted: true, excluded_reason: null, result: value > tatumLine ? 'hit' : value < tatumLine ? 'miss' : 'push',
    in: { l10: ci >= COUNTED_VALUES.length - 10, position: POS_AT.has(ci), season: true, venue: !home, rest: !NOT_RESTED_AT.has(ci) },
  });
  if (UNDER_MIN_AFTER.has(ci)) {
    const j = gameLog.length;
    const d2 = new Date(Date.UTC(2026, 9, 19 + j * 2));
    push({
      game_id: 15000 + j, date: d2.toISOString().slice(0, 10), season: '2026-27',
      opponent_abbr: OPPS[j % OPPS.length], is_home: false, days_rest: 1, minutes: 8.5, value: 9 + ci,
      counted: false, excluded_reason: 'under_minutes', result: 'miss',
      in: { l10: false, position: false, season: false, venue: false, rest: false },
    });
  }
});
if (COUNTED_VALUES.filter((v) => v < tatumLine).length !== 1 || COUNTED_VALUES[MISS_AT] >= tatumLine) throw new Error('fixture: tatum detail must have exactly one miss');

export const streakPickDetailFixture = {
  pick: streakBoardFixture.picks.find((p) => p.id === 101)!,
  game_log: gameLog,
  ladder: [-3, -2, -1, 0, 1, 2, 3].map((offset) => {
    const line = tatumLine + offset;
    const counted = gameLog.filter((g) => g.counted);
    const hits = counted.filter((g) => g.value > line).length;
    return {
      offset, line, hits, games: counted.length,
      rate: Math.round((hits / counted.length) * 1000) / 1000,
      price: offset <= 0 ? -140 + offset * 40 : offset === 1 ? 130 : null,
      book: offset <= 1 ? 'fanduel' : null,
    };
  }),
  matchup_games: [
    { date: '2026-01-14', opponent_abbr: 'NYK', value: 29, minutes: 37.0, opponent_player_minutes: 35.5, result: 'hit' },
    { date: '2025-12-02', opponent_abbr: 'NYK', value: 24, minutes: 36.1, opponent_player_minutes: 34.0, result: 'miss' },
    { date: '2025-11-08', opponent_abbr: 'NYK', value: 33, minutes: 38.4, opponent_player_minutes: 36.2, result: 'hit' },
    { date: '2025-04-01', opponent_abbr: 'NYK', value: 27, minutes: 35.0, opponent_player_minutes: 33.8, result: 'hit' },
  ],
};

/** Graded variant of the detail (past date). */
export const streakGradedPickDetailFixture = {
  ...streakPickDetailFixture,
  pick: { ...streakPickDetailFixture.pick, result: 'hit', actual_value: 29 },
};
