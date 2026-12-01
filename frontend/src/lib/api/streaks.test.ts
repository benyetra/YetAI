import {
  StreakApiError,
  fetchStreakBoard,
  fetchStreakPick,
  fetchStreakRecord,
  normalizeStreakBoard,
  normalizeStreakPick,
  normalizeStreakPickDetail,
  normalizeStreakRecord,
  streakBoardQuery,
} from '@/lib/api/streaks';
import { apiRequest } from '@/lib/api-config';
import {
  streakBoardFixture,
  streakPickDetailFixture,
  streakRecordFixture,
} from '../../../tests/fixtures/streak-finder';

jest.mock('@/lib/api-config', () => ({ apiRequest: jest.fn() }));
const mockReq = apiRequest as jest.Mock;
const respond = (status: number, body: unknown) =>
  Promise.resolve({
    ok: status >= 200 && status < 300,
    status,
    statusText: 'x',
    json: async () => body,
  });

describe('normalizers', () => {
  it('maps the board fixture', () => {
    const b = normalizeStreakBoard(streakBoardFixture);
    expect(b.counts).toEqual({ qualified: 5, near_miss: 9 });
    expect(b.picks[0].player_name).toBe('Jayson Tatum');
    expect(b.picks[0].filters).toHaveLength(5);
    expect(b.picks[0].best_price).toBe(-135);
    expect(b.picks.some((p) => p.withdrawn_reason)).toBe(true);
    expect(b.record?.qualified.hit_rate).toBeCloseTo(0.75);
  });
  it('tolerates missing and null fields', () => {
    const b = normalizeStreakBoard({ picks: [{ id: 1, player_name: 'A B', market: 'points', side: 'over', tier: 'qualified', filters: null, warnings: null, matchup_player: null }] });
    expect(b.picks[0].filters).toEqual([]);
    expect(b.picks[0].warnings).toEqual([]);
    expect(b.picks[0].matchup_player).toBeNull();
    expect(b.picks[0].price).toBeNull();
    expect(b.record).toBeNull(); // absent record stays null so the board can fall back to /record
    expect(normalizeStreakBoard(null).picks).toEqual([]);
    expect(normalizeStreakRecord({}).by_market).toEqual([]);
    const d = normalizeStreakPickDetail({ pick: { id: 1, player_name: 'A B', market: 'points', side: 'over', tier: 'qualified' } });
    expect(d.game_log).toEqual([]);
    expect(d.ladder).toEqual([]);
  });
  it('drops board picks with no id/name/market or an unknown side/tier (no coercion)', () => {
    const ok = { id: 1, player_name: 'A B', market: 'points', side: 'over', tier: 'qualified' };
    const b = normalizeStreakBoard({
      picks: [ok, { ...ok, id: 0 }, { ...ok, id: 2, player_name: '' }, { ...ok, id: 3, market: '' },
        { ...ok, id: 4, side: 'push' }, { ...ok, id: 5, tier: 'gold' }, { ...ok, id: 6, side: 'under', tier: 'near_miss' }],
    });
    expect(b.picks.map((p) => p.id)).toEqual([1, 6]);
    expect(b.picks[1]).toMatchObject({ side: 'under', tier: 'near_miss' });
  });
  it('rejects a malformed pick instead of faking one', () => {
    for (const bad of [undefined, {}, { id: 1, player_name: 'A', market: '' }, { id: 0, player_name: 'A', market: 'points' }]) {
      expect(() => normalizeStreakPick(bad)).toThrow(StreakApiError);
    }
    expect(() => normalizeStreakPickDetail({})).toThrow(StreakApiError);
    expect(() => normalizeStreakPickDetail({ pick: {}, game_log: [] })).toThrow(StreakApiError);
  });
  it('maps detail and record fixtures', () => {
    const d = normalizeStreakPickDetail(streakPickDetailFixture);
    expect(d.game_log.length).toBe(21);
    expect(d.game_log.some((g) => g.excluded_reason === 'under_minutes')).toBe(true);
    expect(d.ladder.map((l) => l.offset)).toEqual([-3, -2, -1, 0, 1, 2, 3]);
    expect(d.matchup_games.length).toBeGreaterThanOrEqual(3);
    expect(normalizeStreakRecord(streakRecordFixture).tiers.qualified.picks).toBe(41);
  });
  it('rejects unknown filter statuses safely', () => {
    const b = normalizeStreakBoard({ picks: [{ id: 1, player_name: 'A', market: 'points', side: 'over', tier: 'qualified', filters: [{ key: 'x', status: 'weird', rate: 'abc' }] }] });
    expect(b.picks[0].filters[0].status).toBe('off');
    expect(b.picks[0].filters[0].rate).toBeNull();
  });
});

describe('streakBoardQuery', () => {
  it('builds the query string including min_price', () => {
    expect(streakBoardQuery()).toBe('');
    expect(
      streakBoardQuery({ date: '2026-11-30', tier: 'qualified', market: 'points', side: 'under', minPrice: -250 }),
    ).toBe('?date=2026-11-30&tier=qualified&market=points&side=under&min_price=-250');
    expect(streakBoardQuery({ minPrice: 0 })).toBe('?min_price=0');
  });
});

describe('fetchers', () => {
  beforeEach(() => mockReq.mockReset());
  it('fetches and normalizes', async () => {
    mockReq.mockReturnValueOnce(respond(200, streakBoardFixture));
    const b = await fetchStreakBoard({ minPrice: -250 });
    expect(mockReq.mock.calls[0][0]).toBe('/api/v1/nba/streaks?min_price=-250');
    expect(b.picks.length).toBeGreaterThan(0);
    mockReq.mockReturnValueOnce(respond(200, streakPickDetailFixture));
    await fetchStreakPick(101);
    expect(mockReq.mock.calls[1][0]).toBe('/api/v1/nba/streaks/101');
    mockReq.mockReturnValueOnce(respond(200, streakRecordFixture));
    await fetchStreakRecord();
    expect(mockReq.mock.calls[2][0]).toBe('/api/v1/nba/streaks/record?days=30');
  });
  it.each([
    [403, { detail: 'Upgrade required' }, 'Upgrade required'],
    [404, { detail: 'streak_finder_disabled' }, 'streak_finder_disabled'],
    [500, {}, 'x'],
  ])('maps %i to StreakApiError', async (status, body, detail) => {
    mockReq.mockReturnValueOnce(respond(status, body));
    await expect(fetchStreakBoard()).rejects.toMatchObject({ status, detail });
    mockReq.mockReturnValueOnce(respond(status, body));
    await expect(fetchStreakBoard()).rejects.toBeInstanceOf(StreakApiError);
  });
});
