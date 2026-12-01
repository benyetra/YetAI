'use client';

import { useEffect, useState, type ReactNode } from 'react';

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
  testId,
  readout,
  hint = 'Hover, tap or use arrow keys on a bar for the exact value',
  legend,
  controls,
  rows,
  children,
}: {
  title: string;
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

export function Legend({ items }: { items: { color: string; label: string; line?: boolean }[] }) {
  return (
    <span style={{ display: 'inline-flex', gap: 12, fontSize: 11, color: 'var(--text-3)', flexWrap: 'wrap' }}>
      {items.map((i) => (
        <span key={i.label} style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
          <span aria-hidden style={{ width: i.line ? 12 : 8, height: i.line ? 0 : 8, borderTop: i.line ? `2px dashed ${i.color}` : undefined, background: i.line ? undefined : i.color, borderRadius: 2 }} />
          {i.label}
        </span>
      ))}
    </span>
  );
}
