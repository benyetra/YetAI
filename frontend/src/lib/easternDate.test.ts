import { easternIso, fmtEtClock, fmtEtTip } from '@/lib/easternDate';

describe('ET formatters', () => {
  it('formats clock and tip times in America/New_York', () => {
    expect(fmtEtClock('2026-11-30T15:42:00Z')).toBe('10:42 ET');
    expect(fmtEtClock('2026-07-01T14:05:00Z')).toBe('10:05 ET'); // EDT
    expect(fmtEtTip('2026-12-01T00:30:00Z')).toBe('7:30 PM ET');
  });
  it('treats Z-less timestamps as UTC and tolerates bad input', () => {
    expect(fmtEtClock('2026-11-30T15:42:00')).toBe('10:42 ET');
    expect(fmtEtClock(null)).toBe('—');
    expect(fmtEtTip('nope')).toBe('—');
  });
  it('midnight is 00:xx', () => {
    expect(fmtEtClock('2026-11-30T05:05:00Z')).toBe('00:05 ET');
  });
  it('easternIso unchanged', () => {
    expect(easternIso(new Date('2026-12-01T02:00:00Z'))).toBe('2026-11-30');
  });
});
