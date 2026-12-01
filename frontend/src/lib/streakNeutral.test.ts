import eng from '../../tests/fixtures/nfl-streak-engine-api.json';
import { normalizeStreakBoard, normalizeStreakPickDetail } from '@/lib/api/streaks';
import { seasonRows, defenseLine } from '@/components/streaks/card/chartData';
import { filterChip } from '@/lib/streakDisplay';
import { NBA_STREAK_LEAGUE, NFL_STREAK_LEAGUE } from '@/lib/streakLeague';

const neutral = () => {
  const b = JSON.parse(JSON.stringify(eng.board));
  Object.assign(b.picks[0], { is_home: null, matchup: 'DAL vs PHI' });
  const v = b.picks[0].filters.find((f: { key: string }) => f.key === 'venue');
  Object.assign(v, { status: 'off', min_games: 0, hits: 0, games: 0, rate: null, note: 'neutral site' });
  return b;
};

describe('neutral-site pick', () => {
  it('normaliser keeps null is_home (pick and game log), NBA booleans unchanged', () => {
    expect(normalizeStreakBoard(neutral()).picks[0].is_home).toBeNull();
    expect(normalizeStreakBoard(eng.board).picks[0].is_home).toBe(false);
    const d = JSON.parse(JSON.stringify(eng.card_receiving));
    d.game_log[0].is_home = null;
    const log = normalizeStreakPickDetail(d).game_log;
    expect(log[0].is_home).toBeNull();
    expect(seasonRows(log, 'all')[0].text).toContain(' vs ');
  });
  it('venue chip is off with the neutral-site reason in title and aria', () => {
    const f = normalizeStreakBoard(neutral()).picks[0].filters.find((x) => x.key === 'venue')!;
    const c = filterChip(f);
    expect(c.tone).toBe('off');
    expect(c.title).toContain('neutral site');
    expect(c.ariaLabel).toContain('neutral site');
  });
});

describe('league config + shared helpers', () => {
  it('fmtTip per league', () => {
    expect(NFL_STREAK_LEAGUE.fmtTip('2026-12-07T18:00:00Z')).toBe('Mon 1:00 PM ET');
    expect(NBA_STREAK_LEAGUE.fmtTip('2026-12-07T18:00:00Z')).not.toMatch(/Mon/);
  });
  it('defenseLine strips the rank in the note and shares defenseText', () => {
    const p = normalizeStreakBoard(eng.board).picks[0];
    expect(defenseLine(p)).toBe('vs soft rec D · PHI 27th of 32 · 171.4 rec yds allowed to WR/g · 2026 to date');
  });
});
