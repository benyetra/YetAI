import eng from '../../tests/fixtures/nfl-streak-engine-api.json';
import { normalizeStreakBoard, normalizeStreakPickDetail } from '@/lib/api/streaks';
import { seasonRows, defenseLine } from '@/components/streaks/card/chartData';
import { filterChip, warningText } from '@/lib/streakDisplay';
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
    const c = filterChip(f, null, null);
    expect(c.tone).toBe('off');
    expect(c.sample).toBe('neutral');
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

describe('neutral detection does not depend on the note text', () => {
  const venue = (note: string | null) => ({ ...normalizeStreakBoard(neutral()).picks[0].filters.find((x) => x.key === 'venue')!, note });
  it('off venue + null is_home is neutral with any or no note', () => {
    for (const note of [null, 'Neutral-site game', 'neutral site']) {
      const c = filterChip(venue(note), null, null);
      expect(c.sample).toBe('neutral');
      expect(c.title.toLowerCase()).toContain('neutral');
    }
  });
  it('off venue with a known home side is not neutral (NBA calls pass no is_home)', () => {
    expect(filterChip(venue(null), null, false).sample).not.toBe('neutral');
    expect(filterChip(venue(null)).sample).not.toBe('neutral');
  });
});

describe('warnings', () => {
  it('did_not_practice has its label; unknown codes read as words, never a raw key', () => {
    expect(warningText('did_not_practice')).toBe('Did not practice (latest report)');
    expect(warningText('limited_practice_note')).toBe('limited practice note');
    expect(warningText('questionable', 'kickoff')).toBe('Questionable — status may change before kickoff');
    expect(warningText('')).toBe('Availability note');
  });
});

describe('board availability', () => {
  it('normalises reported / report_pending, anything else to null, absent stays absent', () => {
    expect(normalizeStreakBoard({ ...eng.board, availability: 'report_pending' }).availability).toBe('report_pending');
    expect(normalizeStreakBoard({ ...eng.board, availability: 'reported' }).availability).toBe('reported');
    expect(normalizeStreakBoard({ ...eng.board, availability: 'weird' }).availability).toBeNull();
    expect('availability' in normalizeStreakBoard(eng.board)).toBe(false);
  });
});

describe('All props order', () => {
  it('keeps the API order (below-the-bar rows arrive sorted by filters passed); only withdrawn picks move last', async () => {
    const { orderPicks } = await import('@/lib/streakBoardState');
    const picks = normalizeStreakBoard(eng.board_all).picks;
    const ids = orderPicks(picks).map((p) => p.id);
    const expected = [...picks.filter((p) => !p.withdrawn_reason), ...picks.filter((p) => p.withdrawn_reason)].map((p) => p.id);
    expect(ids).toEqual(expected);
  });
});
