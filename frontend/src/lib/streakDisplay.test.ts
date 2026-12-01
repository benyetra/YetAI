import { fmtWeekdayDate,
  EDGE_TITLE,
  bookLabel,
  fmtEdge,
  fmtShortDate,
  fmtSigned,
  filterChip,
  fmtRate,
  isStreakFinderUiEnabled,
  nearMissText,
  propLabel,
  rateTone,
  warningText,
  withdrawnText,
  withdrawnBanner,
  movedLineText,
  edgeBreakdown,
  edgeSentence,
  RESULT_TEXT,
} from '@/lib/streakDisplay';
import type { StreakFilter } from '@/lib/api/streaks';

const filt = (o: Partial<StreakFilter>): StreakFilter => ({
  key: 'l10', label: 'L10', hits: 9, games: 10, rate: 0.9, min_games: 10, status: 'pass', note: null, ...o,
});

describe('isStreakFinderUiEnabled', () => {
  it('is off by default and on for 1/true/all', () => {
    expect(isStreakFinderUiEnabled(undefined)).toBe(false);
    expect(isStreakFinderUiEnabled('')).toBe(false);
    expect(isStreakFinderUiEnabled('0')).toBe(false);
    for (const v of ['1', 'true', 'all', ' TRUE ']) expect(isStreakFinderUiEnabled(v)).toBe(true);
  });
});

describe('rateTone / fmtRate', () => {
  it('uses the 0.9 / 0.8 thresholds', () => {
    expect(rateTone(0.9)).toBe('pass');
    expect(rateTone(0.899)).toBe('near');
    expect(rateTone(0.8)).toBe('near');
    expect(rateTone(0.79)).toBe('neutral');
    expect(rateTone(null)).toBe('neutral');
    expect(fmtRate(0.889)).toBe('89%');
    expect(fmtRate(null)).toBe('—');
  });
});

describe('filterChip', () => {
  it('pass chip carries value, sample and aria label', () => {
    const c = filterChip(filt({}));
    expect(c).toMatchObject({ tone: 'pass', value: '90%', sample: '9/10' });
    expect(c.ariaLabel).toBe('L10 90%, 9 of 10 games, passes');
  });
  it.each([
    ['near', 'near'],
    ['fail', 'fail'],
    ['low_sample', 'low'],
    ['info', 'info'],
  ] as const)('maps %s', (status, tone) => {
    expect(filterChip(filt({ status })).tone).toBe(tone);
  });
  it('fallback reads "vs team"', () => {
    const c = filterChip(filt({ key: 'position', label: 'Pos', status: 'fallback', note: 'vs team', hits: 8, games: 9, rate: 0.889 }));
    expect(c.tone).toBe('fallback');
    expect(c.label).toBe('Pos·team');
    expect(c.value).toBe('89%');
    expect(c.sample).toBe('8/9');
  });
  it('low sample keeps the rate, a plain sample, and "min 10" in title/aria', () => {
    const c = filterChip(filt({ status: 'low_sample', hits: 2, games: 2, rate: 1 }));
    expect(c).toMatchObject({ tone: 'low', value: '100%', rateText: '100%', sample: '2/2', marked: true });
    expect(c.sample).not.toContain('min');
    expect(c.title).toContain('too few games to count: 2 of 10 needed');
    expect(c.ariaLabel).toContain('too few games to count: 2 of 10 needed');
  });
  it('off has a dash and no sample', () => {
    const c = filterChip(filt({ status: 'off', hits: 0, games: 0, rate: null }));
    expect(c).toMatchObject({ tone: 'off', value: '—', sample: '—' });
  });
});

describe('labels', () => {
  it('formats props, near misses, warnings, withdrawn, books', () => {
    expect(propLabel({ market: 'points', market_label: 'PTS', side: 'over', line: 24.5 })).toBe('PTS Over 24.5');
    expect(propLabel({ market: 'pra', market_label: '', side: 'under', line: 49.5 })).toBe('PRA Under 49.5');
    expect(nearMissText({ near_miss_detail: 'Away 8/9 (89%)', near_miss_reason: 'rate_short' })).toBe('Away 8/9 (89%)');
    expect(nearMissText({ near_miss_detail: null, near_miss_reason: 'low_sample' })).toBe('Too few games');
    expect(warningText('questionable')).toMatch(/Questionable/);
    expect(warningText('new_code')).toBe('new code');
    expect(withdrawnText('line_moved')).toBe('Line moved');
    expect(withdrawnText('stale_history')).toBe('Box score history is out of date');
    expect(withdrawnText('some_new_code')).toBe('Withdrawn');
    expect(withdrawnBanner('some_new_code')).toBe('Withdrawn');
    expect(withdrawnBanner('line_moved')).toBe('Withdrawn · Line moved');
    expect(bookLabel('fanduel')).toBe('FanDuel');
    expect(bookLabel(null)).toBe('');
  });
});

describe('fmtEdge', () => {
  it('shows a rate difference in percentage points', () => {
    expect(fmtEdge(0.306)).toBe('+30.6%');
    expect(fmtEdge(0.05)).toBe('+5.0%');
    expect(fmtEdge(-0.021)).toBe('−2.1%');
    expect(fmtEdge(null)).toBe('');
    expect(EDGE_TITLE).toMatch(/Lowest of the five hit rates minus the probability implied by the price/i);
  });
});

describe('fmtShortDate / fmtSigned', () => {
  it('formats dates and signed units', () => {
    expect(fmtShortDate('2026-01-14')).toBe("Jan 14 '26");
    expect(fmtShortDate('bad')).toBe('bad');
    expect(fmtSigned(2.14, 'u')).toBe('+2.1u');
    expect(fmtSigned(-0.5, '%')).toBe('−0.5%');
  });
});

describe('fmtWeekdayDate', () => {
  it('formats an ISO date without a timezone shift', () => {
    expect(fmtWeekdayDate('2026-11-29')).toBe('Sun Nov 29');
  });
});

describe('moved line / edge wording', () => {
  const base = { line: 25.5, price: -110, current_line: 25.5, current_price: -110 };
  it('shows "now" only when the line or price differs', () => {
    expect(movedLineText(base)).toBeNull();
    expect(movedLineText({ ...base, current_line: null, current_price: null })).toBeNull();
    expect(movedLineText({ ...base, current_line: 26.5, current_price: -105 })).toBe('now 26.5 (-105)');
    expect(movedLineText({ ...base, current_line: 26.5, current_price: null })).toBe('now 26.5');
    expect(movedLineText({ ...base, current_price: 100 })).toBe('now 25.5 (+100)');
  });
  it('edge is shown with what it is made of', () => {
    const p = { edge: 0.32, min_rate: 0.9, implied_prob: 0.58, price: -140 };
    expect(edgeBreakdown(p)).toBe('90% hit · 58% implied');
    expect(edgeSentence(p)).toBe('Lowest hit rate 90% vs 58% implied by -140 (edge +32.0%)');
    expect(edgeBreakdown({ ...p, edge: null })).toBe('');
  });
  it('void is a known result', () => { expect(RESULT_TEXT.void).toBe('Void'); });
});
