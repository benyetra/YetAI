import { streakBoardFixture as board, streakPickDetailFixture as d } from '../../../tests/fixtures/streak-finder';
import type { StreakPick } from '@/lib/api/streaks';
import { scorecardItems } from './StreakPlayerCard';

const byId = (id: number) => board.picks.find((p) => p.id === id) as unknown as StreakPick;

describe('scorecardItems', () => {
  const items = scorecardItems(d.pick as unknown as StreakPick);
  it('five filters then a separated info row with its role named', () => {
    expect(items).toHaveLength(6);
    expect(items.filter((i) => i.separated).map((i) => i.key)).toEqual(['position_all']);
    expect(items[5].sectionLabel).toBe('Context · not one of the five filters');
  });
  it('qualified pick: every filter is a pass bar with its sample', () => {
    items.slice(0, 5).forEach((i) => {
      expect(i.tone).toBe('pass');
      expect(i.barStyle).toBeUndefined();
      expect(i.rightText).toMatch(/\d+\/\d+ · \d+%/);
    });
    expect(items[5].tone).toBe('neutral');
  });
  it('near filter is amber', () => {
    const it = scorecardItems(byId(201)).find((i) => i.key === 'venue');
    expect(it).toMatchObject({ tone: 'near', rightText: '8/9 · 89%' });
  });
  it('low sample is hatched with "N of M needed"', () => {
    const it = scorecardItems(byId(203)).find((i) => i.key === 'position');
    expect(it).toMatchObject({ tone: 'neutral', barStyle: 'hatch', rightText: '2/2 · 100% · need 3' });
  });
  it('fallback keeps its numbers on a hatched bar and says it cannot qualify', () => {
    const it = scorecardItems(byId(205)).find((i) => i.key === 'position');
    expect(it).toMatchObject({ tone: 'neutral', barStyle: 'hatch', rightText: "8/9 · 89% · vs team (fallback) · can't qualify" });
  });
  it('off has no bar', () => {
    const it = scorecardItems(byId(208)).find((i) => i.key === 'position');
    expect(it).toMatchObject({ barStyle: 'none', rightText: 'off', value: 0 });
  });
});
