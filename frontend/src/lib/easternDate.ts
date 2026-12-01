import { parseApiTimestamp } from '@/lib/formatting';

/** Today's date in America/New_York (YYYY-MM-DD) — the day backend grading windows use. */
export function easternIso(now: Date = new Date()): string {
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: 'America/New_York',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(now);
}

/** "10:42 ET" for an API timestamp (Z-less input is treated as UTC). */
export function fmtEtClock(iso: string | Date | null | undefined): string {
  const d = parseApiTimestamp(iso);
  if (!d) return '—';
  const time = new Intl.DateTimeFormat('en-US', {
    timeZone: 'America/New_York', hour: 'numeric', minute: '2-digit', hour12: false,
  }).format(d);
  return `${time.replace(/^24:/, '00:')} ET`;
}

/** "7:30 PM ET" for tip times. */
export function fmtEtTip(iso: string | Date | null | undefined): string {
  const d = parseApiTimestamp(iso);
  if (!d) return '—';
  const time = new Intl.DateTimeFormat('en-US', {
    timeZone: 'America/New_York', hour: 'numeric', minute: '2-digit', hour12: true,
  }).format(d);
  return `${time} ET`;
}
