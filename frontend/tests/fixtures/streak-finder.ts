/** Realistic /api/v1/nba/streaks payloads (STREAK-COMMON.md "API contract").
 *  Plain data, no jest imports: used by jest and by Playwright route mocks. */

const f = (key: string, label: string, hits: number, games: number, min_games: number, status: string, note: string | null = null) => ({
  key, label, hits, games,
  rate: games > 0 ? Math.round((hits / games) * 1000) / 1000 : null,
  min_games, status, note,
});

const passFilters = (extra: Record<string, unknown>[] = []) => [
  f('l10', 'L10', 9, 10, 10, 'pass'),
  f('position', 'Pos', 3, 3, 3, 'pass', 'vs J. Brunson'),
  f('season', 'Szn', 17, 18, 10, 'pass'),
  f('venue', 'Away', 9, 9, 5, 'pass'),
  f('rest', 'Rested', 14, 15, 5, 'pass'),
  ...extra,
];
const infoFilters = [f('position_all', 'vs PG', 15, 17, 0, 'info', 'all opposing starting PGs this season')];

const GAMES = [
  { event_id: 'g1', matchup: 'BOS @ NYK', away_abbr: 'BOS', home_abbr: 'NYK', tip_time: '2026-12-01T00:30:00Z' },
  { event_id: 'g2', matchup: 'LAL @ DEN', away_abbr: 'LAL', home_abbr: 'DEN', tip_time: '2026-12-01T02:00:00Z' },
  { event_id: 'g3', matchup: 'MIL @ PHI', away_abbr: 'MIL', home_abbr: 'PHI', tip_time: '2026-12-01T00:00:00Z' },
  { event_id: 'g4', matchup: 'DAL @ GSW', away_abbr: 'DAL', home_abbr: 'GSW', tip_time: '2026-12-01T03:00:00Z' },
];

type Seed = {
  id: number; pid: number; name: string; team: string; opp: string; home: boolean; ev: string;
  market: string; label: string; side: 'over' | 'under'; line: number; price: number; book: string;
  best?: [number, string]; tier: 'qualified' | 'near_miss'; filters?: Record<string, unknown>[];
  miss?: [string, string]; warnings?: string[]; withdrawn?: string | null; edge: number; rank: number;
};

const gameOf = (ev: string) => GAMES.find((g) => g.event_id === ev)!;

function pick(s: Seed) {
  const g = gameOf(s.ev);
  const filters = s.filters ?? passFilters();
  const rates = filters.map((x) => x.rate as number | null).filter((r): r is number => r != null);
  return {
    id: s.id, player_id: s.pid, player_name: s.name, team_abbr: s.team, opponent_abbr: s.opp,
    is_home: s.home, event_id: s.ev, matchup: g.matchup, tip_time: g.tip_time,
    market: s.market, market_label: s.label, side: s.side, line: s.line,
    price: s.price, book: s.book,
    best_price: s.best ? s.best[0] : s.price, best_book: s.best ? s.best[1] : s.book,
    current_line: s.line,
    tier: s.tier, near_miss_reason: s.miss ? s.miss[0] : null, near_miss_detail: s.miss ? s.miss[1] : null,
    filters, info_filters: s.pid >= 900000000 ? [] : infoFilters,
    min_rate: rates.length ? Math.min(...rates) : null,
    implied_prob: 0.583, edge: s.edge, total_games: 55, rank: s.rank,
    matchup_player: s.pid >= 900000000 ? null : { id: 1628973, name: 'Jalen Brunson', source: 'projected' },
    warnings: s.warnings ?? [], withdrawn_reason: s.withdrawn ?? null, result: null, actual_value: null,
  };
}

const q = (o: Partial<Seed> & Pick<Seed, 'id' | 'pid' | 'name' | 'team' | 'opp' | 'home' | 'ev' | 'market' | 'label' | 'side' | 'line' | 'price' | 'book' | 'edge' | 'rank'>): Seed => ({ tier: 'qualified', ...o });
const nm = (o: Parameters<typeof q>[0] & { miss: [string, string] }): Seed => ({ ...q(o), tier: 'near_miss' });

const seeds: Seed[] = [
  q({ id: 101, pid: 1628369, name: 'Jayson Tatum', team: 'BOS', opp: 'NYK', home: false, ev: 'g1', market: 'points', label: 'PTS', side: 'over', line: 24.5, price: -140, book: 'fanduel', best: [-135, 'draftkings'], edge: 0.306, rank: 1, warnings: ['questionable'] }),
  q({ id: 102, pid: 203999, name: 'Nikola Jokic', team: 'DEN', opp: 'LAL', home: true, ev: 'g2', market: 'rebounds', label: 'REB', side: 'over', line: 11.5, price: -125, book: 'betmgm', edge: 0.21, rank: 2 }),
  q({ id: 103, pid: 1630178, name: 'Tyrese Maxey', team: 'PHI', opp: 'MIL', home: true, ev: 'g3', market: 'assists', label: 'AST', side: 'over', line: 5.5, price: -160, book: 'fanduel', best: [-150, 'caesars'], edge: 0.18, rank: 3 }),
  q({ id: 104, pid: 201939, name: 'Stephen Curry', team: 'GSW', opp: 'DAL', home: true, ev: 'g4', market: 'three_pt_made', label: '3PM', side: 'over', line: 3.5, price: 105, book: 'draftkings', edge: 0.15, rank: 4, warnings: ['minutes_restriction'] }),
  q({ id: 105, pid: 1629029, name: 'Luka Doncic', team: 'DAL', opp: 'GSW', home: false, ev: 'g4', market: 'pra', label: 'PRA', side: 'under', line: 49.5, price: -115, book: 'fanduel', edge: 0.12, rank: 5, filters: [f('l10', 'L10', 10, 10, 10, 'pass'), f('position', 'Pos', 0, 0, 3, 'fallback', 'vs team'), f('season', 'Szn', 16, 17, 10, 'pass'), f('venue', 'Away', 8, 8, 5, 'pass'), f('rest', 'Rested', 12, 13, 5, 'pass')] }),
  q({ id: 106, pid: 900000123, name: 'Two-Way Rookie', team: 'MIL', opp: 'PHI', home: false, ev: 'g3', market: 'points', label: 'PTS', side: 'over', line: 8.5, price: -190, book: 'betmgm', edge: 0.05, rank: 6, warnings: ['early_season'], filters: [f('l10', 'L10', 9, 10, 10, 'pass', 'incl. last season'), f('position', 'Pos', 0, 0, 3, 'off'), f('season', 'Szn', 9, 10, 10, 'pass'), f('venue', 'Away', 5, 5, 5, 'pass'), f('rest', 'Rested', 8, 9, 5, 'pass')] }),
  nm({ id: 201, pid: 1628369, name: 'Jayson Tatum', team: 'BOS', opp: 'NYK', home: false, ev: 'g1', market: 'rebounds', label: 'REB', side: 'over', line: 7.5, price: -130, book: 'fanduel', edge: 0.1, rank: 7, miss: ['rate_short', 'Away 8/9 (89%)'], filters: [f('l10', 'L10', 9, 10, 10, 'pass'), f('position', 'Pos', 3, 3, 3, 'pass', 'vs J. Brunson'), f('season', 'Szn', 17, 18, 10, 'pass'), f('venue', 'Away', 8, 9, 5, 'near'), f('rest', 'Rested', 14, 15, 5, 'pass')] }),
  nm({ id: 202, pid: 203999, name: 'Nikola Jokic', team: 'DEN', opp: 'LAL', home: true, ev: 'g2', market: 'assists', label: 'AST', side: 'over', line: 9.5, price: -145, book: 'draftkings', edge: 0.09, rank: 8, miss: ['rate_short', 'L10 8/10 (80%)'], filters: [f('l10', 'L10', 8, 10, 10, 'near'), f('position', 'Pos', 3, 3, 3, 'pass'), f('season', 'Szn', 15, 17, 10, 'near'), f('venue', 'Home', 9, 9, 5, 'pass'), f('rest', 'Rested', 12, 13, 5, 'pass')] }),
  nm({ id: 203, pid: 2544, name: 'LeBron James', team: 'LAL', opp: 'DEN', home: false, ev: 'g2', market: 'points', label: 'PTS', side: 'over', line: 24.5, price: -120, book: 'fanduel', edge: 0.08, rank: 9, miss: ['low_sample', 'Pos 2 games (needs 3)'], filters: [f('l10', 'L10', 9, 10, 10, 'pass'), f('position', 'Pos', 2, 2, 3, 'low_sample'), f('season', 'Szn', 14, 15, 10, 'pass'), f('venue', 'Away', 6, 6, 5, 'pass'), f('rest', 'Rested', 10, 11, 5, 'pass')] }),
  nm({ id: 204, pid: 1630178, name: 'Tyrese Maxey', team: 'PHI', opp: 'MIL', home: true, ev: 'g3', market: 'points', label: 'PTS', side: 'over', line: 26.5, price: -110, book: 'betmgm', edge: 0.07, rank: 10, miss: ['rate_short', 'Szn 13/17 (76%)'], filters: [f('l10', 'L10', 9, 10, 10, 'pass'), f('position', 'Pos', 3, 3, 3, 'pass'), f('season', 'Szn', 13, 17, 10, 'fail'), f('venue', 'Home', 8, 8, 5, 'pass'), f('rest', 'Rested', 11, 12, 5, 'pass')] }),
  nm({ id: 205, pid: 201939, name: 'Stephen Curry', team: 'GSW', opp: 'DAL', home: true, ev: 'g4', market: 'points', label: 'PTS', side: 'under', line: 31.5, price: -105, book: 'draftkings', best: [100, 'fanduel'], edge: 0.06, rank: 11, miss: ['rate_short', 'L10 8/10 (80%)'], filters: [f('l10', 'L10', 8, 10, 10, 'near'), f('position', 'Pos', 3, 3, 3, 'pass'), f('season', 'Szn', 16, 17, 10, 'pass'), f('venue', 'Home', 7, 7, 5, 'pass'), f('rest', 'Rested', 11, 12, 5, 'pass')] }),
  nm({ id: 206, pid: 1629029, name: 'Luka Doncic', team: 'DAL', opp: 'GSW', home: false, ev: 'g4', market: 'assists', label: 'AST', side: 'over', line: 8.5, price: -150, book: 'fanduel', edge: 0.06, rank: 12, miss: ['rate_short', 'Away 7/8 (88%)'], filters: [f('l10', 'L10', 9, 10, 10, 'pass'), f('position', 'Pos', 0, 0, 3, 'fallback', 'vs team'), f('season', 'Szn', 16, 17, 10, 'pass'), f('venue', 'Away', 7, 8, 5, 'near'), f('rest', 'Rested', 12, 13, 5, 'pass')] }),
  nm({ id: 207, pid: 1628973, name: 'Jalen Brunson', team: 'NYK', opp: 'BOS', home: true, ev: 'g1', market: 'three_pt_made', label: '3PM', side: 'over', line: 2.5, price: -135, book: 'caesars', edge: 0.05, rank: 13, miss: ['rate_short', 'Szn 14/17 (82%)'], filters: [f('l10', 'L10', 9, 10, 10, 'pass'), f('position', 'Pos', 0, 0, 3, 'off'), f('season', 'Szn', 14, 17, 10, 'near'), f('venue', 'Home', 8, 8, 5, 'pass'), f('rest', 'Rested', 11, 12, 5, 'pass')] }),
  nm({ id: 208, pid: 1630217, name: 'Tyrese Haliburton', team: 'IND', opp: 'MIL', home: true, ev: 'g3', market: 'assists', label: 'AST', side: 'over', line: 10.5, price: -170, book: 'fanduel', edge: 0.04, rank: 14, miss: ['rate_short', 'L10 7/10 (70%)'], filters: [f('l10', 'L10', 7, 10, 10, 'fail'), f('position', 'Pos', 3, 3, 3, 'pass'), f('season', 'Szn', 16, 17, 10, 'pass'), f('venue', 'Home', 8, 8, 5, 'pass'), f('rest', 'Rested', 12, 13, 5, 'pass')] }),
  nm({ id: 209, pid: 203507, name: 'Giannis Antetokounmpo', team: 'MIL', opp: 'PHI', home: false, ev: 'g3', market: 'rebounds', label: 'REB', side: 'over', line: 11.5, price: -118, book: 'betmgm', edge: 0.04, rank: 15, miss: ['rate_short', 'Rested 8/10 (80%)'], warnings: ['doubtful'], filters: [f('l10', 'L10', 9, 10, 10, 'pass'), f('position', 'Pos', 3, 3, 3, 'pass'), f('season', 'Szn', 16, 17, 10, 'pass'), f('venue', 'Away', 6, 6, 5, 'pass'), f('rest', 'Rested', 8, 10, 5, 'near')] }),
  nm({ id: 210, pid: 1627759, name: 'Jaylen Brown', team: 'BOS', opp: 'NYK', home: false, ev: 'g1', market: 'pra', label: 'PRA', side: 'over', line: 38.5, price: -125, book: 'draftkings', edge: 0.03, rank: 16, miss: ['rate_short', 'L10 8/10 (80%)'], withdrawn: 'line_moved', filters: [f('l10', 'L10', 8, 10, 10, 'near'), f('position', 'Pos', 3, 3, 3, 'pass'), f('season', 'Szn', 15, 17, 10, 'near'), f('venue', 'Away', 7, 8, 5, 'near'), f('rest', 'Rested', 11, 12, 5, 'pass')] }),
];

// Live picks first (qualified then near_miss by rank), withdrawn last.
const sorted = seeds.map(pick).sort((a, b) => {
  const w = Number(a.withdrawn_reason != null) - Number(b.withdrawn_reason != null);
  if (w) return w;
  return Number(a.tier === 'near_miss') - Number(b.tier === 'near_miss') || a.rank - b.rank;
});
// Make one qualified pick withdrawn too, below the live ones.
const withdrawnQualified = { ...pick(q({ id: 107, pid: 1630162, name: 'Anthony Edwards', team: 'MIN', opp: 'LAL', home: true, ev: 'g2', market: 'points', label: 'PTS', side: 'over', line: 27.5, price: -135, book: 'fanduel', edge: 0.1, rank: 17, withdrawn: 'ruled_out' })) };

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
  counts: { qualified: 6, near_miss: 9 },
  markets: ['points', 'rebounds', 'assists', 'three_pt_made', 'pra'],
  games: GAMES,
  record: {
    days: 30,
    qualified: { ...streakRecordFixture.tiers.qualified },
    near_miss: { ...streakRecordFixture.tiers.near_miss },
  },
  picks: [...sorted.filter((p) => p.withdrawn_reason == null), ...sorted.filter((p) => p.withdrawn_reason != null), withdrawnQualified],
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
const VALUES = [31, 28, 22, 35, 27, 26, 30, 19, 33, 29, 25, 38, 24, 27, 31, 26, 29, 34, 23, 28, 30, 27, 32, 25, 29, 36, 28, 26, 31, 33];
const OPPS = ['MIA', 'CLE', 'ORL', 'MIL', 'ATL', 'CHI', 'DET', 'IND', 'TOR', 'WAS'];
const L10_START = VALUES.length - 10;
const tatumLine = 24.5;
const gameLog = VALUES.map((value, i) => {
  const underMinutes = i === 7 || i === 12 || i === 21;
  const minutes = underMinutes ? 8.5 : 31 + ((i * 7) % 8);
  const home = i % 2 === 0;
  const day = new Date(Date.UTC(2026, 9, 24 + i * 2));
  const result = value > tatumLine ? 'hit' : value < tatumLine ? 'miss' : 'push';
  return {
    game_id: 15000 + i, date: day.toISOString().slice(0, 10), season: '2026-27',
    opponent_abbr: OPPS[i % OPPS.length], is_home: home, days_rest: 1 + (i % 3), minutes, value,
    counted: !underMinutes, excluded_reason: underMinutes ? 'under_minutes' : null, result,
    in: { l10: i >= L10_START, position: i % 9 === 0, season: true, venue: !home, rest: i % 3 !== 0 },
  };
});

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
