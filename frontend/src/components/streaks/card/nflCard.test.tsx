import { render, screen, waitFor } from '@testing-library/react';
import fx from '../../../../tests/fixtures/nfl-streak-api.json';
import type { StreakPick, StreakPickDetail } from '@/lib/api/streaks';
import { NFL_STREAK_LEAGUE, StreakLeagueProvider } from '@/lib/streakLeague';
import StreakPlayerCard from '../StreakPlayerCard';
import { defenseLine, ladderRows, seasonRows, tdTitle } from './chartData';
import { Last10Chart } from './Charts';

const cards = fx.cards as unknown as Record<string, StreakPickDetail>;
const yds = cards['302'];
const td = cards['306'];

jest.mock('@/lib/api/streaks', () => ({
  ...jest.requireActual('@/lib/api/streaks'),
  fetchStreakPick: jest.fn(),
}));
import { fetchStreakPick } from '@/lib/api/streaks';

describe('NFL card helpers', () => {
  it('anytime TD title', () => expect(tdTitle(7, 10)).toBe('Last 10 · scored in 7 of 10'));
  it('ladder labels 1+ TD / 2+ TDs, 2+ shows no price', () => {
    const rows = ladderRows(td.ladder, 'anytime_td');
    expect(rows.map((r) => r.label)).toEqual(['1+ TD', '2+ TDs']);
    expect(rows[1].priceOnly).toBeNull();
    expect(rows[1].text).toContain('no price');
  });
  it('NFL ladder readout says this week, not today', () => expect(ladderRows(td.ladder, 'anytime_td', 'This week').find((r) => r.text.includes('('))!.text).toContain('(this week)'));
  it('yardage ladder keeps numeric lines', () => expect(ladderRows(yds.ladder)[0].label).toBe(String(yds.ladder[0].line)));
  it('week ticks and snap readout', () => {
    const rows = seasonRows(yds.game_log, 'all');
    expect(rows.every((r) => /^W\d+$/.test(r.wk ?? ''))).toBe(true);
    expect(rows[rows.length - 1].text).toMatch(/W12 @ NYG: 107 — hit \(88% snaps\)/);
  });
  it('defense line joins tier note and defense object', () => {
    expect(defenseLine(yds.pick)).toMatch(/^.*PHI 27th of 32 · 171.8 rec yds allowed to WR\/g · 2026 to date$/);
  });
});

describe('NFL Last10Chart', () => {
  it('anytime TD title', () => {
    const f = td.pick.filters.find((x) => x.key === 'l10');
    render(<StreakLeagueProvider league={NFL_STREAK_LEAGUE}><Last10Chart log={td.game_log} line={0.5} filter={f} market="anytime_td" /></StreakLeagueProvider>);
    expect(screen.getAllByText(/scored in 9 of 10/).length).toBeGreaterThan(0);
  });
});

describe('NFL card', () => {
  const open = async (d: StreakPickDetail) => {
    (fetchStreakPick as jest.Mock).mockResolvedValue(d);
    render(<StreakLeagueProvider league={NFL_STREAK_LEAGUE}><StreakPlayerCard pickId={d.pick.id} initialPick={d.pick as StreakPick} onClose={() => {}} /></StreakLeagueProvider>);
    await waitFor(() => screen.getByTestId('streak-card-body'));
  };
  it('games vs table has no Min column and shows season/week', async () => {
    await open(yds);
    const t = screen.getByTestId('streak-matchup');
    const txt = t.textContent ?? '';
    expect(txt).toContain('Games vs PHI');
    expect(txt).toContain('2025 W13');
    expect(txt).not.toMatch(/\bMin\b/);
  });
  it('empty state', async () => {
    await open(td);
    expect(screen.getByTestId('streak-matchup-empty').textContent).toBe('No previous games against SEA');
  });
});
