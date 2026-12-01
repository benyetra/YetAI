'use client';

import type { ReactNode } from 'react';
import { fmtMoney } from '@/lib/yetai-format';

export type BreakdownItem = {
  key: string;
  label: string;
  sublabel?: string;
  profit: number;
  /** Used for bar width when all profits are zero (e.g. bet count). */
  weight?: number;
  /** Extended mode: bar length in `scale` units (e.g. a 0–1 hit rate). */
  value?: number;
  /** Extended mode: bar colour. */
  tone?: BreakdownTone;
  /** Extended mode: replaces the profit figure on the right. */
  rightText?: ReactNode;
  /** Extended mode: visually separate this row (e.g. an informational row). */
  separated?: boolean;
  /** Extended mode: accessible description of the bar. */
  ariaLabel?: string;
  /** Extended mode: bar treatment. 'hatch' = striped, dim (low sample), 'dim' = faded (can't qualify), 'none' = no bar (off). */
  barStyle?: 'hatch' | 'dim' | 'none';
  /** Extended mode: skip the threshold tick on this row (e.g. an informational row that is not held to the bar). */
  noThreshold?: boolean;
  /** Extended mode: small heading shown above a separated row. */
  sectionLabel?: string;
};

export type BreakdownTone = 'pass' | 'near' | 'neutral' | 'fail';

const TONE_COLOR: Record<BreakdownTone, string> = {
  pass: 'var(--win)',
  near: 'var(--warn)',
  neutral: 'var(--text-3)',
  fail: 'var(--loss)',
};

export type BreakdownScale = { max: number };
export type BreakdownThreshold = { value: number; label?: string };

function ScaledBars({
  items,
  scale,
  threshold,
}: {
  items: BreakdownItem[];
  scale?: BreakdownScale;
  threshold?: BreakdownThreshold;
}) {
  const max = scale && scale.max > 0 ? scale.max : 1;
  const clamp = (v: number) => Math.min(100, Math.max(0, (v / max) * 100));
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      {items.map((item) => {
        const pct = clamp(item.value ?? 0);
        return (
          <div
            key={item.key}
            style={
              item.separated
                ? { marginTop: 4, paddingTop: 12, borderTop: '1px dashed var(--border, var(--surface-3))' }
                : undefined
            }
          >
            {item.sectionLabel ? (
              <div style={{ fontSize: 10.5, letterSpacing: '0.06em', textTransform: 'uppercase', color: 'var(--text-3)', marginBottom: 6 }}>
                {item.sectionLabel}
              </div>
            ) : null}
            <div
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                fontSize: 12.5,
                marginBottom: 5,
              }}
            >
              <span>
                {item.label}
                {item.sublabel ? (
                  <span className="dim mono" style={{ marginLeft: 6, fontSize: 11 }}>
                    {item.sublabel}
                  </span>
                ) : null}
              </span>
              <span className="mono" style={{ color: 'var(--text-2)' }}>
                {item.rightText ?? fmtMoney(item.profit, { signed: true })}
              </span>
            </div>
            <div
              role="meter"
              aria-label={item.ariaLabel ?? item.label}
              aria-valuemin={0}
              aria-valuemax={max}
              aria-valuenow={item.value ?? 0}
              style={{ position: 'relative', height: 6, background: 'var(--surface-3)', borderRadius: 999 }}
            >
              {item.barStyle === 'none' ? null : (
                <div
                  data-bar-style={item.barStyle}
                  style={{
                    height: '100%',
                    width: `${pct}%`,
                    background:
                      item.barStyle === 'hatch'
                        ? `repeating-linear-gradient(135deg, ${TONE_COLOR[item.tone ?? 'neutral']} 0 3px, transparent 3px 6px)`
                        : TONE_COLOR[item.tone ?? 'neutral'],
                    opacity: item.barStyle === 'dim' ? 0.4 : 1,
                    borderRadius: 999,
                  }}
                />
              )}
              {threshold && !item.noThreshold ? (
                <div
                  data-testid="breakdown-threshold"
                  title={threshold.label}
                  style={{
                    position: 'absolute',
                    top: -3,
                    bottom: -3,
                    left: `${clamp(threshold.value)}%`,
                    width: 2,
                    marginLeft: -1,
                    background: 'var(--text)',
                    opacity: 0.7,
                  }}
                />
              ) : null}
            </div>
          </div>
        );
      })}
    </div>
  );
}

export default function BreakdownBars({
  items,
  scale,
  threshold,
}: {
  items: BreakdownItem[];
  /** Extended mode: fixed 0..max bar scale driven by each item's `value`. */
  scale?: BreakdownScale;
  /** Extended mode: marker line at this value on the scale. */
  threshold?: BreakdownThreshold;
}) {
  if (!items.length) {
    return <p className="dim" style={{ fontSize: 13 }}>No data for this period yet.</p>;
  }

  const extended =
    scale != null ||
    threshold != null ||
    items.some(
      (i) => i.value != null || i.tone || i.rightText != null || i.separated || i.ariaLabel || i.barStyle || i.sectionLabel,
    );
  if (extended) return <ScaledBars items={items} scale={scale} threshold={threshold} />;

  const profitTotal = items.reduce((sum, item) => sum + Math.abs(item.profit), 0);
  const weightTotal =
    profitTotal > 0
      ? profitTotal
      : items.reduce((sum, item) => sum + (item.weight ?? 0), 0) || 1;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      {items.map((item) => {
        const weight =
          profitTotal > 0 ? Math.abs(item.profit) : (item.weight ?? 0);
        const pct = (weight / weightTotal) * 100;
        return (
          <div key={item.key}>
            <div
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                fontSize: 12.5,
                marginBottom: 5,
              }}
            >
              <span>
                {item.label}
                {item.sublabel ? (
                  <span className="dim mono" style={{ marginLeft: 6, fontSize: 11 }}>
                    {item.sublabel}
                  </span>
                ) : null}
              </span>
              <span
                className="mono"
                style={{
                  color:
                    item.profit > 0
                      ? 'var(--win)'
                      : item.profit < 0
                        ? 'var(--loss)'
                        : 'var(--text-3)',
                }}
              >
                {fmtMoney(item.profit, { signed: true })}
              </span>
            </div>
            <div style={{ height: 4, background: 'var(--surface-3)', borderRadius: 999 }}>
              <div
                style={{
                  height: '100%',
                  width: `${pct}%`,
                  background: 'var(--accent)',
                  borderRadius: 999,
                }}
              />
            </div>
          </div>
        );
      })}
    </div>
  );
}
