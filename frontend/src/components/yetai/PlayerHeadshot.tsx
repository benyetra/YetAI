'use client';

import { useEffect, useRef, useState } from 'react';

const NO_PHOTO_ID = 900000000;

export function headshotUrl(playerId: number): string {
  return `https://cdn.nba.com/headshots/nba/latest/260x190/${playerId}.png`;
}

export function initials(name: string): string {
  // Generational suffixes are not surnames: "Marvin Mims Jr." -> "MM".
  const all = name.trim().split(/\s+/).filter(Boolean);
  const parts = all.length > 2 ? all.filter((p, i) => i === 0 || !/^(jr|sr|ii|iii|iv|v)\.?$/i.test(p)) : all;
  if (!parts.length) return '?';
  const first = parts[0][0];
  const last = parts.length > 1 ? parts[parts.length - 1][0] : '';
  return `${first}${last}`.toUpperCase();
}

/** Circular headshot (NBA CDN by id, or any `url`) with an initials fallback (on error and for synthetic ids). */
export default function PlayerHeadshot({
  playerId,
  name,
  size = 40,
  url,
}: {
  playerId?: number | string;
  name: string;
  size?: number;
  /** URL mode (NFL): the image to show; null = no photo (initials). Leave undefined for the NBA CDN by id. */
  url?: string | null;
}) {
  const [failed, setFailed] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const imgRef = useRef<HTMLImageElement>(null);
  // A cached image can finish before React attaches onLoad.
  useEffect(() => { if (imgRef.current?.complete && imgRef.current.naturalWidth > 0) setLoaded(true); }, []);
  const base = {
    width: size,
    height: size,
    borderRadius: '50%',
    background: 'var(--surface-3)',
    flexShrink: 0,
  } as const;

  const id = Number(playerId);
  const src = url !== undefined ? url : Number.isFinite(id) && id < NO_PHOTO_ID ? headshotUrl(id) : null;
  if (failed || !src) {
    return (
      <span
        role="img"
        aria-label={name}
        className="mono"
        style={{
          ...base,
          display: 'inline-flex',
          alignItems: 'center',
          justifyContent: 'center',
          color: 'var(--text-3)',
          fontSize: Math.max(10, Math.round(size * 0.34)),
          fontWeight: 600,
        }}
      >
        {initials(name)}
      </span>
    );
  }
  if (url !== undefined) {
    // URL mode (NFL): the initials disc is there from the first paint, the photo fades in over it (no blank disc, no layout shift).
    return (
      <span
        role="img"
        aria-label={name}
        className="mono"
        style={{
          ...base,
          position: 'relative',
          overflow: 'hidden',
          display: 'inline-flex',
          alignItems: 'center',
          justifyContent: 'center',
          color: loaded ? 'transparent' : 'var(--text-3)',
          fontSize: Math.max(10, Math.round(size * 0.34)),
          fontWeight: 600,
        }}
      >
        {initials(name)}
        {/* eslint-disable-next-line @next/next/no-img-element -- remote CDN, same approach as other team/player images */}
        <img
          ref={imgRef}
          src={src}
          alt=""
          width={size}
          height={size}
          loading="lazy"
          onLoad={() => setLoaded(true)}
          onError={() => setFailed(true)}
          style={{ position: 'absolute', inset: 0, width: size, height: size, objectFit: 'cover', objectPosition: 'center top', opacity: loaded ? 1 : 0, transition: 'opacity 120ms' }}
        />
      </span>
    );
  }
  return (
    // eslint-disable-next-line @next/next/no-img-element -- remote NBA CDN, same approach as other team/player images
    <img
      src={src}
      alt={name}
      width={size}
      height={size}
      loading="lazy"
      onError={() => setFailed(true)}
      style={{ ...base, objectFit: 'cover', objectPosition: 'center top' }}
    />
  );
}
