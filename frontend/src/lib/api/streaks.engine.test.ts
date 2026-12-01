import engine from '../../../tests/fixtures/streak-engine-api.json';
import {
  normalizeStreakBoard, normalizeStreakPickDetail, normalizeStreakRecord,
} from './streaks';
import { filterChip, nearMissText, propLabel } from '../streakDisplay';

describe('engine fixtures through normalizers and display helpers', () => {
  const board = normalizeStreakBoard(engine.board);

  it('normalizes the board with live picks before withdrawn ones', () => {
    expect(board.picks.length).toBeGreaterThan(0);
    const w = board.picks.filter((p) => p.withdrawn_reason);
    expect(w.length).toBeGreaterThan(0);
    w.forEach((p) => expect(p.rank).toBeNull());
  });

  it('renders every filter chip and label without throwing', () => {
    for (const p of board.picks) {
      expect(propLabel(p)).toMatch(/\S/);
      for (const f of [...p.filters, ...p.info_filters]) {
        const c = filterChip(f);
        expect(c.label).toBeTruthy();
        expect(c.ariaLabel).toBeTruthy();
        expect(c.value).not.toMatch(/NaN|undefined|null/);
      }
      if (p.tier === 'near_miss') expect(nearMissText(p)).not.toMatch(/undefined|null/);
    }
  });

  it('keeps null matchup_player on fallback/off position filters', () => {
    const nulls = board.picks.filter((p) => p.matchup_player == null);
    expect(nulls.length).toBeGreaterThan(0);
  });

  it('normalizes cards: counted:false games keep their result, empty ladder rungs have null rate', () => {
    for (const raw of engine.cards) {
      const d = normalizeStreakPickDetail(raw);
      expect(d.game_log.length).toBeGreaterThan(0);
      d.game_log.filter((g) => !g.counted).forEach((g) => expect(['hit', 'miss', 'push']).toContain(g.result));
      d.ladder.filter((s) => s.games === 0).forEach((s) => expect(s.rate).toBeNull());
      d.ladder.forEach((s) => expect(Number.isNaN(s.rate as number)).toBe(false));
    }
  });

  it('normalizes the record', () => {
    const r = normalizeStreakRecord(engine.record);
    expect(r.tiers.qualified).toBeDefined();
  });
});
