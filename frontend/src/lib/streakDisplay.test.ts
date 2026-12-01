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
  movedLine,
  edgeWithheld,
  resultText,
  weakestFilter,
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
    expect(warningText('questionable')).toMatch(/before tip$/);
    expect(warningText('questionable', 'kickoff')).toBe('Questionable — status may change before kickoff');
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
    expect(EDGE_TITLE).toBe('Hit rate minus implied probability; not expected value');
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
  it('moved line is a tag (line off offer); a price-only move is a muted "now"', () => {
    expect(movedLine(base)).toBeNull();
    expect(movedLine({ ...base, current_line: null, current_price: null })).toBeNull();
    expect(movedLine({ ...base, current_line: 26.5, current_price: -105 })).toEqual({ kind: 'line', text: 'Line moved 25.5 → 26.5 (-105)' });
    expect(movedLine({ ...base, current_line: 26.5, current_price: null })).toEqual({ kind: 'line', text: 'Line moved 25.5 → 26.5' });
    expect(movedLine({ ...base, current_price: 100 })).toEqual({ kind: 'price', text: 'now +100' });
    expect(movedLine({ ...base, current_line: 25.5, current_price: -105 })).toEqual({ kind: 'price', text: 'now -105' });
  });
  it('edge is shown with what it is made of, naming the weakest filter', () => {
    const filters = [filt({ key: 'l10', label: 'L10', hits: 10, games: 10, rate: 1 }), filt({ key: 'venue', label: 'Away', hits: 9, games: 10, rate: 0.9 })];
    const p = { edge: 0.376, min_rate: 0.9, implied_prob: 0.524, price: -110, filters };
    expect(edgeBreakdown(p)).toBe('90% hit · 52% implied');
    expect(weakestFilter(p)?.label).toBe('Away');
    expect(edgeSentence(p)).toBe('Lowest: Away 9/10 (90%) vs 52% implied by -110 (edge +37.6%)');
    expect(edgeBreakdown({ ...p, edge: null })).toBe('');
  });
  it('withdrawn: edge withheld with the reason or the live line', () => {
    expect(edgeWithheld({ withdrawn_reason: 'line_moved', line: 9.5, current_line: 12.5 })).toBe('Edge not shown: pick withdrawn (line now 12.5)');
    expect(edgeWithheld({ withdrawn_reason: 'ruled_out', line: 9.5, current_line: null })).toBe('Edge not shown: pick withdrawn (Ruled out)');
  });
  it('a withdrawn pick graded at its published line says so; void never does', () => {
    expect(resultText({ result: 'hit', actual_value: 12, withdrawn_reason: 'line_moved' })).toBe('Hit · 12 · as published');
    expect(resultText({ result: 'hit', actual_value: 12, withdrawn_reason: null })).toBe('Hit · 12');
    expect(resultText({ result: 'void', actual_value: null, withdrawn_reason: 'ruled_out' })).toBe('Void');
    expect(resultText({ result: null, actual_value: null, withdrawn_reason: null })).toBe('');
  });
  it('void is a known result', () => { expect(RESULT_TEXT.void).toBe('Void'); });
});
