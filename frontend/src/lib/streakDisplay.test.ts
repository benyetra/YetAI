import {
  bookLabel,
  filterChip,
  fmtRate,
  isStreakFinderUiEnabled,
  nearMissText,
  propLabel,
  rateTone,
  warningText,
  withdrawnText,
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
    expect(c.label).toContain('vs team');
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
    expect(bookLabel('fanduel')).toBe('FanDuel');
    expect(bookLabel(null)).toBe('');
  });
});
