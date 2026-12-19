import fixture from '../../tests/fixtures/arbitrage.json';
import {
  ARB_BOOKS, arbitrageEnabled, bookLabel, legNote, isStale, legStakes, legText, marketText, normalizeArbResponse, quoteAgeSeconds, stakeOutcome,
} from './arbitrage';

const legs = [
  { stake_pct: 48.78, price_decimal: 2.1 },
  { stake_pct: 51.22, price_decimal: 2.0 },
];

describe('stake math', () => {
  it('exact: dollars per leg and worst-case profit', () => {
    const s = legStakes(100, legs, 0);
    expect(s).toEqual([48.78, 51.22]);
    // payouts 48.78*2.10=102.438 -> 102.44, 51.22*2=102.44; profit = 2.44 both
    const o = stakeOutcome(s, legs);
    expect(o.totalStaked).toBe(100);
    expect(o.payouts).toEqual([102.44, 102.44]);
    expect(o.worstCaseProfit).toBe(2.44);
    expect(o.worstCaseRoiPct).toBe(2.44);
  });
  it('round $1: 49/51 -> payouts 102.90/102.00, worst case +$2.00', () => {
    const s = legStakes(100, legs, 1);
    expect(s).toEqual([49, 51]);
    const o = stakeOutcome(s, legs);
    expect(o.profits).toEqual([2.9, 2]);
    expect(o.worstCaseProfit).toBe(2);
    expect(o.worstCaseRoiPct).toBe(2);
  });
  it('round $5: 50/50 -> payouts 105/100, worst case $0', () => {
    const s = legStakes(100, legs, 5);
    expect(s).toEqual([50, 50]);
    expect(stakeOutcome(s, legs).worstCaseProfit).toBe(0);
  });
  it('rounded total can differ from the entered total', () => {
    // 33 * .4878 = 16.1 -> 16 ; 33 * .5122 = 16.9 -> 17 ; total 33. 52*.4878=25.37->25 ; 52*.5122=26.63->27 ; total 52
    expect(stakeOutcome(legStakes(52, legs, 1), legs).totalStaked).toBe(52);
    // 10*.4878=4.878->5, 10*.5122=5.122->5 at $5 -> 10; 13 -> 6.34->5, 6.66->5 = 10
    expect(stakeOutcome(legStakes(13, legs, 5), legs).totalStaked).toBe(10);
  });
});

describe('staleness', () => {
  const now = Date.parse('2026-12-10T12:10:00Z');
  const [fresh, stale] = [
    { legs: [{ book_updated_at: '2026-12-10T12:09:20Z' }, { book_updated_at: '2026-12-10T12:09:50Z' }] },
    { legs: [{ book_updated_at: '2026-12-10T12:01:00Z' }, { book_updated_at: '2026-12-10T12:09:50Z' }] },
  ] as never[];
  it('age is measured from the oldest leg quote', () => {
    expect(quoteAgeSeconds(fresh, now)).toBe(40);
    expect(quoteAgeSeconds(stale, now)).toBe(540);
  });
  it('stale only beyond 300s', () => {
    expect(isStale(fresh, now)).toBe(false);
    expect(isStale(stale, now)).toBe(true);
  });
});

describe('labels', () => {
  const spread = { market: 'spreads', line: -3.5, home_team: 'Buffalo Bills' } as const;
  it('totals and moneyline', () => {
    expect(marketText({ market: 'totals', line: 221.5, home_team: 'x' })).toBe('Total 221.5');
    expect(marketText({ market: 'h2h', line: null, home_team: 'x' })).toBe('Moneyline');
    expect(legText({ market: 'totals', line: 221.5 }, { outcome: 'under', label: 'Under' })).toBe('Under 221.5');
  });
  it('spread line is the home point; away side is negated', () => {
    expect(marketText(spread)).toBe('Spread Buffalo Bills -3.5');
    expect(legText(spread, { outcome: 'home', label: 'Buffalo Bills' })).toBe('Buffalo Bills -3.5');
    expect(legText(spread, { outcome: 'away', label: 'Miami Dolphins' })).toBe('Miami Dolphins +3.5');
  });
});

describe('normalizer + flag', () => {
  it('coerces string numerics from Postgres numeric', () => {
    const res = normalizeArbResponse(fixture);
    expect(res.opportunities).toHaveLength(5);
    const o = res.opportunities.find((x) => x.id === 105)!;
    expect(typeof o.edge_pct).toBe('number');
    expect(typeof o.legs[0].price_decimal).toBe('number');
    expect(o.legs[1].price_american).toBe(-105);
  });
  it('tolerates junk', () => {
    expect(normalizeArbResponse(null)).toEqual({ scanned_at: null, opportunities: [] });
  });
  it('flag defaults off', () => {
    expect(arbitrageEnabled(undefined)).toBe(false);
    expect(arbitrageEnabled('0')).toBe(false);
    expect(arbitrageEnabled('On')).toBe(true);
    expect(arbitrageEnabled('1')).toBe(true);
  });
});

describe('books', () => {
  it('labels known keys and falls back to the raw key', () => {
    expect(bookLabel('williamhill_us')).toBe('Caesars');
    expect(bookLabel('draftkings')).toBe('DraftKings');
    expect(bookLabel('mystery_book')).toBe('mystery_book');
  });
  it('uses real Odds API keys and never pinnacle', () => {
    expect(ARB_BOOKS).toContain('williamhill_us');
    expect(ARB_BOOKS).not.toContain('pinnacle');
    expect(ARB_BOOKS.every((k) => bookLabel(k) !== k)).toBe(true);
  });
});

describe('exchanges', () => {
  it('offers Kalshi and Polymarket US in the books filter, with labels', () => {
    expect(ARB_BOOKS).toEqual(expect.arrayContaining(['kalshi', 'polymarket_us']));
    expect(ARB_BOOKS).toHaveLength(8);
    expect(ARB_BOOKS).not.toEqual(expect.arrayContaining(['betrivers']));
    expect(ARB_BOOKS).not.toEqual(expect.arrayContaining(['novig']));
    expect(bookLabel('kalshi')).toBe('Kalshi');
    expect(bookLabel('polymarket_us')).toBe('Polymarket');
  });

  it('flags only fee-charging legs', () => {
    expect(legNote({ fee_rate: 0.07 })).toContain('after fees');
    expect(legNote({ fee_rate: 0 })).toBe('');
  });
});
