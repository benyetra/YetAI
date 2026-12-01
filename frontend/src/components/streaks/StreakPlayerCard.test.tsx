import { streakPickDetailFixture as d } from '../../../tests/fixtures/streak-finder';
import type { StreakPick } from '@/lib/api/streaks';
import { scorecardItems } from './StreakPlayerCard';

describe('scorecardItems', () => {
  const items = scorecardItems(d.pick as unknown as StreakPick);
  it('five filters then a separated info row', () => {
    expect(items).toHaveLength(6);
    expect(items.filter((i) => i.separated).map((i) => i.key)).toEqual(['position_all']);
  });
  it('tone and right text follow rate and sample', () => {
    items.forEach((i) => {
      expect(i.rightText).toMatch(/\d+\/\d+ · \d+%|off/);
      if (i.key !== 'position_all') expect(['pass', 'near', 'neutral']).toContain(i.tone);
    });
  });
});
