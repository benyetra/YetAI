import type { StreakPick } from '@/lib/api/streaks';
import { NBA_STREAK_LEAGUE, NFL_STREAK_LEAGUE } from './streakLeague';
import { propLabel } from './streakDisplay';

const pick = (o: Partial<StreakPick>) => ({ market: 'points', market_label: 'PTS', side: 'over', line: 24.5, player_name: 'X', price: -110, book: 'fanduel', ...o }) as StreakPick;

describe('StreakLeague', () => {
  it('NBA keeps today\'s literals', () => {
    expect(NBA_STREAK_LEAGUE).toMatchObject({ key: 'NBA', apiBase: '/api/v1/nba/streaks', glyphLeague: 'NBA', headshot: 'nba-id', slateUnit: 'day' });
    expect(NBA_STREAK_LEAGUE.copy).toMatchObject({ slateWord: 'today', excludedLabel: 'Under 10 min (not counted)', positionHeader: 'Pos' });
    expect(NBA_STREAK_LEAGUE.logColumns).toEqual({ minutes: true, snapPct: false });
    expect(NBA_STREAK_LEAGUE.marketNames.three_pt_made).toBe('3-pointers');
    const p = pick({});
    expect(NBA_STREAK_LEAGUE.propText(p)).toBe(propLabel(p));
  });

  it('NFL config', () => {
    expect(NFL_STREAK_LEAGUE).toMatchObject({ key: 'NFL', apiBase: '/api/v1/nfl/streaks', glyphLeague: 'NFL', headshot: 'url', slateUnit: 'week' });
    expect(NFL_STREAK_LEAGUE.marketShort).toEqual({ passing_yards: 'Pass Yds', receiving_yards: 'Rec Yds', anytime_td: 'Anytime TD' });
    expect(NFL_STREAK_LEAGUE.copy).toMatchObject({ slateWord: 'this week', excludedLabel: 'Under 25% snaps (not counted)', positionHeader: 'Def' });
    expect(NFL_STREAK_LEAGUE.logColumns).toEqual({ minutes: false, snapPct: true });
  });

  it('propText: yardage reads "Pass Yds Over 245.5", anytime TD drops side and line', () => {
    expect(NFL_STREAK_LEAGUE.propText(pick({ market: 'passing_yards', line: 245.5 }))).toBe('Pass Yds Over 245.5');
    expect(NFL_STREAK_LEAGUE.propText(pick({ market: 'receiving_yards', side: 'under', line: 74.5 }))).toBe('Rec Yds Under 74.5');
    expect(NFL_STREAK_LEAGUE.propText(pick({ market: 'anytime_td', line: 0.5 }))).toBe('Anytime TD');
  });

  it('uiFlag follows each env flag, default off', () => {
    expect(NBA_STREAK_LEAGUE.uiFlag()).toBe(false);
    expect(NFL_STREAK_LEAGUE.uiFlag()).toBe(false);
  });
});
