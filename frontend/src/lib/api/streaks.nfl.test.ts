import { normalizeStreakBoard, normalizeStreakPickDetail, streakBoardQuery } from './streaks';
import { defenseText } from '../streakDisplay';
import fx from '../../../tests/fixtures/nfl-streak-api.json';

describe('NFL normalisers', () => {
  const board = normalizeStreakBoard(fx.board);
  it('keeps string GSIS ids', () => {
    expect(board.picks[0].player_id).toBe('00-0033873');
    expect(typeof normalizeStreakBoard({ picks: [{ ...fx.board.picks[0], player_id: 1628369 }] }).picks[0].player_id).toBe('number');
  });
  it('week fields on the board', () => {
    expect(board).toMatchObject({ season: 2026, week: 13, week_label: 'Week 13', previous_week: { season: 2026, week: 12 }, starters: null });
    expect(board.weeks?.[0]).toEqual({ season: 2026, week: 13, label: 'Week 13' });
    expect(board.weeks).toHaveLength(13);
    expect(normalizeStreakBoard(fx.board_empty_current).previous_week).toEqual({ season: 2026, week: 13 });
    expect(normalizeStreakBoard({ ...fx.board, previous_week: null }).previous_week).toBeNull();
  });
  it('pick fields: position, headshot, week, game date, defense (incl. null)', () => {
    expect(board.picks[0]).toMatchObject({ position: 'QB', week: 13, game_date: '2026-12-07', matchup_player: null });
    expect(board.picks[0].defense).toEqual({ abbr: 'PHI', tier: 'soft', rank: 28, of: 32, stat_label: 'pass yds allowed/g', value: 251.3, basis: '2026 to date' });
    const noDef = board.picks.find((p) => p.defense === null);
    expect(noDef).toBeDefined();
    expect(board.picks.find((p) => p.headshot_url === null)).toBeDefined();
  });
  it('defense: missing rank is null (never "0th"), unknown tier is null', () => {
    const d = normalizeStreakBoard({ picks: [{ ...fx.board.picks[0], defense: { abbr: 'PHI', tier: 'weird', of: 32, stat_label: 'pass yds allowed/g', value: 251.3, basis: '2026 to date' } }] }).picks[0].defense!;
    expect(d.rank).toBeNull();
    expect(d.tier).toBeNull();
    const text = defenseText('vs soft pass D (PHI 28th)', d);
    expect(text).not.toMatch(/0th|28th|of 32/);
    expect(text).toBe('vs soft pass D · 251.3 pass yds allowed/g · 2026 to date');
  });
  it('NBA payloads gain no NFL keys', () => {
    const nba = normalizeStreakBoard({ date: '2026-11-30', picks: [{ id: 1, player_id: 5, player_name: 'A', market: 'points', side: 'over', tier: 'qualified' }] });
    expect(Object.keys(nba.picks[0])).not.toContain('position');
    expect(Object.keys(nba)).not.toContain('week');
    expect(nba.starters).toBe('');
  });
  it('card: game log week + snap_pct, excluded reason, matchup_games', () => {
    const d = normalizeStreakPickDetail(fx.cards['302']);
    const under = d.game_log.find((g) => g.excluded_reason === 'under_snaps');
    expect(under).toMatchObject({ counted: false, minutes: null, snap_pct: 0.18, week: 13, season: '2025' });
    expect(d.game_log.some((g) => g.season === '2026') && d.game_log.some((g) => g.season === '2025')).toBe(true);
    expect(d.matchup_games[0]).toEqual({ date: '2025-11-27', season: '2025', week: 13, opponent_abbr: 'PHI', value: 31, snap_pct: 0.18, result: 'miss', minutes: null, opponent_player_minutes: null });
    expect(normalizeStreakPickDetail(fx.cards['306']).matchup_games).toEqual([]);
    expect(d.pick.matchup_player).toBeNull();
  });
  it('board query carries season + week', () => {
    expect(streakBoardQuery({ season: 2026, week: 12, tier: 'all' })).toBe('?season=2026&week=12&tier=all');
  });
});
