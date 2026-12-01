'use client';

import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';

export function usePrefersReducedMotion(): boolean {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return;
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
    setReduced(mq.matches);
    const on = () => setReduced(mq.matches);
    mq.addEventListener?.('change', on);
    return () => mq.removeEventListener?.('change', on);
  }, []);
  return reduced;
}

export const srOnly = {
  position: 'absolute', width: 1, height: 1, padding: 0, margin: -1,
  overflow: 'hidden', clip: 'rect(0,0,0,0)', whiteSpace: 'nowrap', border: 0,
} as const;

/**
 * Section wrapper: title, a live readout (set by hover/tap/arrow keys on a bar) and a
 * visually hidden table so every exact value is reachable without a pointer.
 */
export default function ChartFrame({
  title,
  note,
  testId,
  readout,
  hint = 'Hover, tap or focus a bar (arrow keys) for the exact value',
  legend,
  controls,
  rows,
  children,
}: {
  title: string;
  /** Visible qualifier next to the title (e.g. "incl. last season"). */
  note?: string | null;
  testId: string;
  readout: string | null;
  hint?: string;
  legend?: ReactNode;
  controls?: ReactNode;
  rows: { label: string; text: string }[];
  children: ReactNode;
}) {
  return (
    <section data-testid={testId} aria-label={title} style={{ minWidth: 0 }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap', marginBottom: 8 }}>
        <h3 className="type-label" style={{ margin: 0, fontSize: 11, letterSpacing: '0.08em', textTransform: 'uppercase', color: 'var(--text-3)' }}>
          {title}
          {note ? <span data-testid={`${testId}-note`} className="mono" style={{ marginLeft: 8, textTransform: 'none', letterSpacing: 0, color: 'var(--text-2)' }}>· {note}</span> : null}
        </h3>
        {legend}
      </div>
      {controls}
      {children}
      <p
        className="mono"
        aria-live="polite"
        data-testid={`${testId}-readout`}
        style={{ margin: '6px 0 0', minHeight: 18, fontSize: 12, color: readout ? 'var(--text)' : 'var(--text-4)' }}
      >
        {readout ?? hint}
      </p>
      <table style={srOnly}>
        <caption>{title}</caption>
        <tbody>
          {rows.map((r) => (
            <tr key={r.label}>
              <th scope="row">{r.label}</th>
              <td>{r.text}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

/** Horizontal scroller that is keyboard-reachable and fades its right edge while more content is off-screen. */
export function ScrollRegion({ label, testId, endKey, scrollToEnd = true, startFraction = null, children }: { label: string; testId: string; /** Re-scroll to the newest (right-hand) end when this changes. */ endKey?: string | number; /** false: stay at the left (a row of pills), only the edge fade is wanted. */ scrollToEnd?: boolean; /** 0–1: scroll so this point of the content sits at the left edge instead of the end (e.g. the first highlighted game). */ startFraction?: number | null; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  const [more, setMore] = useState(false);
  const check = useCallback(() => {
    const el = ref.current;
    if (el) setMore(el.scrollWidth - el.clientWidth - el.scrollLeft > 4);
  }, []);
  useEffect(() => {
    const el = ref.current;
    const toEnd = () => {
      if (!el) return;
      if (startFraction != null && Number.isFinite(startFraction)) el.scrollLeft = Math.max(0, startFraction * el.scrollWidth - 24);
      else if (scrollToEnd) el.scrollLeft = el.scrollWidth;
      check();
    };
    toEnd();
    // The chart measures itself after mount: scroll again once it has its width.
    const raf = requestAnimationFrame(toEnd);
    const t = window.setTimeout(toEnd, 150);
    return () => { cancelAnimationFrame(raf); window.clearTimeout(t); };
  }, [endKey, check, scrollToEnd, startFraction]);
  useEffect(() => {
    check();
    window.addEventListener('resize', check);
    return () => window.removeEventListener('resize', check);
  }, [check]);
  return (
    <div style={{ position: 'relative' }}>
      <div ref={ref} onScroll={check} data-testid={testId} role="region" aria-label={label} tabIndex={0} style={{ overflowX: 'auto', maxWidth: '100%' }}>
        {children}
      </div>
      {more ? (
        <div aria-hidden data-testid={`${testId}-fade`}
          style={{ position: 'absolute', top: 0, right: 0, bottom: 0, width: 36, pointerEvents: 'none', background: 'linear-gradient(to right, transparent, var(--surface))' }} />
      ) : null}
    </div>
  );
}

const HATCH_SWATCH = 'repeating-linear-gradient(135deg, var(--text-4) 0 2px, var(--surface) 2px 4px)';

/** Legend swatch drawn like its mark on the chart: dashed rule for lines, the bar hatch for under-10-minute games, outline for pushes. */
export function Legend({ items }: { items: { color: string; label: string; line?: boolean; hatch?: boolean; outline?: boolean }[] }) {
  return (
    // paddingRight keeps the last label's glyphs off the section edge (it was clipped flush at 1440).
    <span style={{ display: 'inline-flex', gap: 12, fontSize: 11, color: 'var(--text-3)', flexWrap: 'wrap', justifyContent: 'flex-end', maxWidth: '100%', paddingRight: 4 }}>
      {items.map((i) => (
        <span key={i.label} style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
          {i.line ? (
            <span aria-hidden data-swatch="line" style={{ width: 16, height: 2, flex: '0 0 16px', backgroundImage: `repeating-linear-gradient(90deg, ${i.color} 0 4px, transparent 4px 7px)` }} />
          ) : (
            <span aria-hidden data-swatch={i.hatch ? 'hatch' : i.outline ? 'outline' : 'solid'}
              style={{ width: 10, height: 10, flex: '0 0 10px', borderRadius: 2, background: i.hatch ? HATCH_SWATCH : i.outline ? undefined : i.color, border: i.outline ? `1.5px solid ${i.color}` : i.hatch ? '1px solid var(--text-3)' : undefined }} />
          )}
          {i.label}
        </span>
      ))}
    </span>
  );
}
