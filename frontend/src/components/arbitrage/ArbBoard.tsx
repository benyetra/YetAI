'use client';

import { Fragment, useCallback, useEffect, useMemo, useState } from 'react';
import { PowerOff } from 'lucide-react';
import { PredictionsError } from '@/components/PredictionsTable';
import {
  ARB_BOOKS, ARB_SPORTS, ArbApiError, bookLabel, legNote, fetchArbitrage, formatAge, formatAmerican, isStale, legStakes,
  legText, marketText, matchesFilters, normalizeArbOpportunity, quoteAgeSeconds, sportLabel, STALE_SECONDS, stakeOutcome,
  type ArbOpportunity, type ArbStatus, type StakeRound,
} from '@/lib/arbitrage';

const BOOKS_KEY = 'yetai.arb.books';
const POLL_MS = 30_000;

export function ArbUnavailable() {
  return (
    <section className="card" style={{ padding: 40, textAlign: 'center' }}>
      <PowerOff size={40} aria-hidden style={{ margin: '0 auto 12px', color: 'var(--text-3)' }} />
      <h3 className="type-section-title" style={{ marginBottom: 8 }}>Arbitrage isn&apos;t available</h3>
      <p className="dim" style={{ maxWidth: 400, margin: '0 auto', fontSize: 13 }}>This page is switched off or restricted to admins.</p>
    </section>
  );
}

function loadBooks(): string[] {
  if (typeof window === 'undefined') return [];
  try {
    const v = JSON.parse(window.localStorage.getItem(BOOKS_KEY) ?? '[]');
    return Array.isArray(v) ? v.filter((b): b is string => typeof b === 'string') : [];
  } catch {
    return [];
  }
}

const usd = (n: number) => `${n < 0 ? '-' : ''}$${Math.abs(n).toFixed(2)}`;
const when = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { weekday: 'short', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });

function Calculator({ opp, idSuffix, ageSeconds }: { opp: ArbOpportunity; idSuffix: string; ageSeconds: number }) {
  const [totalText, setTotalText] = useState('100');
  const [round, setRound] = useState<StakeRound>(0);
  const total = Number(totalText);
  const valid = Number.isFinite(total) && total > 0;
  const stakes = useMemo(() => legStakes(valid ? total : 0, opp.legs, round), [valid, total, opp.legs, round]);
  const out = useMemo(() => stakeOutcome(stakes, opp.legs), [stakes, opp.legs]);
  const id = `arb-calc-${opp.id}-${idSuffix}`;
  const stale = ageSeconds > STALE_SECONDS;
  return (
    <div style={{ display: 'grid', gap: 10 }}>
      {stale ? (
        <p role="note" data-testid="arb-calc-stale" style={{ margin: 0, fontSize: 13, fontWeight: 600 }}>
          Quote is {Number.isFinite(ageSeconds) ? `${Math.floor(ageSeconds / 60)} min` : 'of unknown age'} old, re-check prices
        </p>
      ) : null}
      <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'end' }}>
        <label htmlFor={`${id}-total`} style={{ display: 'grid', gap: 4, fontSize: 12 }}>
          Total stake ($)
          <input id={`${id}-total`} type="number" inputMode="decimal" min="0" step="any" value={totalText} onChange={(e) => setTotalText(e.target.value)} style={{ width: 110 }} />
        </label>
        <label htmlFor={`${id}-round`} style={{ display: 'grid', gap: 4, fontSize: 12 }}>
          Round stakes
          <select id={`${id}-round`} value={round} onChange={(e) => setRound(Number(e.target.value) as StakeRound)}>
            <option value={0}>Exact</option>
            <option value={1}>$1</option>
            <option value={5}>$5</option>
          </select>
        </label>
      </div>
      <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 4, fontSize: 13 }}>
        {opp.legs.map((l, i) => (
          <li key={i} data-testid="arb-leg-stake">
            <strong>{usd(stakes[i])}</strong> on {legText(opp, l)} at {bookLabel(l.book)} ({formatAmerican(l.price_american)}) → pays {usd(out.payouts[i])}{l.fee_rate > 0 ? ' after fees' : ''}
          </li>
        ))}
      </ul>
      <p style={{ margin: 0, fontSize: 13 }} data-testid="arb-calc-summary">
        Staked {usd(out.totalStaked)} · guaranteed profit <strong>{usd(out.worstCaseProfit)}</strong> ({out.worstCaseRoiPct.toFixed(2)}% ROI)
      </p>
    </div>
  );
}

export default function ArbBoard() {
  const [status, setStatus] = useState<ArbStatus>('open');
  const [sport, setSport] = useState('');
  const [minEdgeText, setMinEdgeText] = useState('0');
  const [books, setBooks] = useState<string[]>([]);
  const [opps, setOpps] = useState<ArbOpportunity[]>([]);
  const [scannedAt, setScannedAt] = useState<string | null>(null);
  const [error, setError] = useState<Error | null>(null);
  const [loading, setLoading] = useState(true);
  const [attempt, setAttempt] = useState(0);
  const [now, setNow] = useState(() => Date.now());
  const [open, setOpen] = useState<number | null>(null);

  useEffect(() => setBooks(loadBooks()), []);
  const toggleBook = (b: string) =>
    setBooks((cur) => {
      const next = cur.includes(b) ? cur.filter((x) => x !== b) : [...cur, b];
      try { window.localStorage.setItem(BOOKS_KEY, JSON.stringify(next)); } catch { /* storage unavailable */ }
      return next;
    });

  const minEdge = Number(minEdgeText) > 0 ? Number(minEdgeText) : 0;

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const res = await fetchArbitrage({ sport, minEdge, books, status });
        if (cancelled) return;
        setOpps(res.opportunities);
        setScannedAt(res.scanned_at);
        setError(null);
      } catch (e) {
        if (!cancelled) setError(e instanceof Error ? e : new Error(String(e)));
      } finally {
        if (!cancelled) { setLoading(false); setNow(Date.now()); }
      }
    };
    setLoading(true);
    void load();
    const t = setInterval(() => { if (!document.hidden) void load(); }, POLL_MS);
    return () => { cancelled = true; clearInterval(t); };
  }, [sport, minEdge, books, status, attempt]);

  // Keep quote ages ticking between polls.
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 15_000);
    return () => clearInterval(t);
  }, []);

  // Websocket relay (NotificationProvider dispatches yetai:arbitrage).
  const filters = useMemo(() => ({ sport, minEdge, books }), [sport, minEdge, books]);
  useEffect(() => {
    if (status !== 'open') return;
    const onArb = (ev: Event) => {
      const opp = normalizeArbOpportunity((ev as CustomEvent).detail);
      if (!opp.id || opp.closed_at || !matchesFilters(opp, filters)) return;
      setOpps((cur) => [opp, ...cur.filter((o) => o.id !== opp.id)]);
      setNow(Date.now());
    };
    window.addEventListener('yetai:arbitrage', onArb);
    return () => window.removeEventListener('yetai:arbitrage', onArb);
  }, [status, filters]);

  const sorted = useMemo(() => [...opps].sort((a, b) => b.edge_pct - a.edge_pct), [opps]);
  const bookOptions = useMemo(() => {
    const seen = new Set<string>([...ARB_BOOKS, ...books]);
    opps.forEach((o) => o.legs.forEach((l) => seen.add(l.book)));
    return [...seen];
  }, [opps, books]);

  const retry = useCallback(() => setAttempt((n) => n + 1), []);

  if (error instanceof ArbApiError && error.status === 404) return <ArbUnavailable />;
  if (error) {
    return (
      <div style={{ display: 'grid', gap: 12 }}>
        <PredictionsError message={error.message} />
        <div><button type="button" className="btn btn-sm" onClick={retry}>Retry</button></div>
      </div>
    );
  }

  return (
    <div style={{ display: 'grid', gap: 12 }}>
      <div role="tablist" aria-label="Arbitrage status" style={{ display: 'flex', gap: 8 }}>
        {(['open', 'recent'] as const).map((s) => (
          <button key={s} type="button" role="tab" aria-selected={status === s} className={`btn btn-sm${status === s ? ' btn-primary' : ''}`} onClick={() => setStatus(s)}>
            {s === 'open' ? 'Open' : 'Recent'}
          </button>
        ))}
      </div>

      <div className="card card-tight" style={{ display: 'grid', gap: 10 }}>
        <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'end' }}>
          <label style={{ display: 'grid', gap: 4, fontSize: 12 }}>
            Sport
            <select value={sport} onChange={(e) => setSport(e.target.value)}>
              <option value="">All sports</option>
              {ARB_SPORTS.map((s) => <option key={s.key} value={s.key}>{s.label}</option>)}
            </select>
          </label>
          <label style={{ display: 'grid', gap: 4, fontSize: 12 }}>
            Min edge (%)
            <input type="number" min="0" step="0.1" value={minEdgeText} onChange={(e) => setMinEdgeText(e.target.value)} style={{ width: 90 }} />
          </label>
        </div>
        <fieldset style={{ border: 0, margin: 0, padding: 0 }}>
          <legend className="dim" style={{ fontSize: 12, marginBottom: 4 }}>My books (none selected = all)</legend>
          <div style={{ display: 'flex', gap: '4px 14px', flexWrap: 'wrap' }}>
            {bookOptions.map((b) => (
              <label key={b} style={{ display: 'flex', gap: 6, alignItems: 'center', fontSize: 13 }}>
                <input type="checkbox" checked={books.includes(b)} onChange={() => toggleBook(b)} /> {bookLabel(b)}
              </label>
            ))}
          </div>
        </fieldset>
      </div>

      <p className="dim" style={{ margin: 0, fontSize: 12 }}>
        Last scanned: {scannedAt ? when(scannedAt) : 'never'}
      </p>

      {loading && !opps.length ? (
        <p className="dim" role="status">Loading…</p>
      ) : !sorted.length ? (
        <section className="card" style={{ padding: 24, textAlign: 'center' }}>
          <p className="dim" style={{ margin: 0 }}>No arbitrage opportunities right now.</p>
        </section>
      ) : (
        <>
        <ul className="md:hidden m-0 grid list-none gap-2.5 p-0" aria-label="Arbitrage opportunities">
          {sorted.map((o) => {
            const stale = isStale(o, now);
            const expanded = open === o.id;
            return (
              <li key={o.id} data-testid="arb-card" className="card card-tight" style={{ display: 'grid', gap: 8, opacity: stale || o.closed_at ? 0.7 : 1 }}>
                <div>
                  <div style={{ fontWeight: 600 }}>{o.away_team} @ {o.home_team}</div>
                  <div className="dim" style={{ fontSize: 12 }}>{sportLabel(o.sport_key)} · {when(o.commence_time)}</div>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, fontSize: 13 }}>
                  <span>{marketText(o)}</span>
                  <strong>{o.edge_pct.toFixed(2)}%</strong>
                </div>
                <div style={{ display: 'grid', gap: 2, fontSize: 13 }}>
                  {o.legs.map((l, i) => (
                    <div key={i}>{bookLabel(l.book)}: {legText(o, l)} {formatAmerican(l.price_american)}{legNote(l)}</div>
                  ))}
                </div>
                <div style={{ fontSize: 12 }}>
                  Oldest quote {formatAge(quoteAgeSeconds(o, now))}
                  {stale ? <span className="pill" data-testid="arb-card-stale" style={{ marginLeft: 6 }}>stale</span> : null}
                  {o.closed_at ? <span className="pill" style={{ marginLeft: 6 }}>closed</span> : null}
                </div>
                <div>
                  <button type="button" className="btn btn-sm" aria-expanded={expanded} aria-controls={`arb-calc-${o.id}-card`} onClick={() => setOpen(expanded ? null : o.id)}>
                    {expanded ? 'Hide' : 'Calculate'}
                  </button>
                </div>
                {expanded ? (
                  <div id={`arb-calc-${o.id}-card`}>
                    <Calculator opp={o} idSuffix="card" ageSeconds={quoteAgeSeconds(o, now)} />
                  </div>
                ) : null}
              </li>
            );
          })}
        </ul>
        <div className="hidden md:block" role="region" aria-label="Arbitrage opportunities table" tabIndex={0} style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', minWidth: 760, borderCollapse: 'collapse', fontSize: 13 }}>
            <caption className="sr-only">Arbitrage opportunities sorted by edge, highest first</caption>
            <thead>
              <tr style={{ textAlign: 'left' }}>
                {['Sport', 'Matchup', 'Starts', 'Market', 'Edge', 'Legs', 'Oldest quote', 'Stakes'].map((h) => (
                  <th key={h} scope="col" style={{ padding: '6px 8px', borderBottom: '1px solid var(--border)', fontWeight: 600 }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {sorted.map((o) => {
                const stale = isStale(o, now);
                const expanded = open === o.id;
                return (
                  <Fragment key={o.id}>
                    <tr data-testid="arb-row" style={{ opacity: stale || o.closed_at ? 0.6 : 1, borderBottom: '1px solid var(--border)', verticalAlign: 'top' }}>
                      <td style={{ padding: '8px' }}>{sportLabel(o.sport_key)}</td>
                      <td style={{ padding: '8px' }}>{o.away_team} @ {o.home_team}</td>
                      <td style={{ padding: '8px' }}>{when(o.commence_time)}</td>
                      <td style={{ padding: '8px' }}>{marketText(o)}</td>
                      <td style={{ padding: '8px', fontWeight: 600 }}>{o.edge_pct.toFixed(2)}%</td>
                      <td style={{ padding: '8px' }}>
                        {o.legs.map((l, i) => (
                          <div key={i}>{bookLabel(l.book)}: {legText(o, l)} {formatAmerican(l.price_american)}{legNote(l)}</div>
                        ))}
                      </td>
                      <td style={{ padding: '8px' }}>
                        {formatAge(quoteAgeSeconds(o, now))}
                        {stale ? <span className="pill" data-testid="arb-stale" style={{ marginLeft: 6 }}>stale</span> : null}
                        {o.closed_at ? <span className="pill" style={{ marginLeft: 6 }}>closed</span> : null}
                      </td>
                      <td style={{ padding: '8px' }}>
                        <button type="button" className="btn btn-sm" aria-expanded={expanded} aria-controls={`arb-calc-${o.id}-table`} onClick={() => setOpen(expanded ? null : o.id)}>
                          {expanded ? 'Hide' : 'Calculate'}
                        </button>
                      </td>
                    </tr>
                    {expanded ? (
                      <tr id={`arb-calc-${o.id}-table`}>
                        <td colSpan={8} style={{ padding: '8px 8px 14px', borderBottom: '1px solid var(--border)' }}>
                          <Calculator opp={o} idSuffix="table" ageSeconds={quoteAgeSeconds(o, now)} />
                        </td>
                      </tr>
                    ) : null}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
        </>
      )}

      <p className="dim" style={{ margin: 0, fontSize: 12.5, maxWidth: 720 }}>
        Odds move fast, and an arb can disappear before both bets are placed. Check every price at the book before betting.
        Books may limit or close accounts that bet arbs. This is information, not advice.
      </p>
    </div>
  );
}
