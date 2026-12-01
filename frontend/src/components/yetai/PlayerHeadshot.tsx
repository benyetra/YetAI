'use client';

import { useState } from 'react';

const NO_PHOTO_ID = 900000000;

export function headshotUrl(playerId: number): string {
  return `https://cdn.nba.com/headshots/nba/latest/260x190/${playerId}.png`;
}

function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return '?';
  const first = parts[0][0];
  const last = parts.length > 1 ? parts[parts.length - 1][0] : '';
  return `${first}${last}`.toUpperCase();
}

/** Circular NBA headshot with an initials fallback (on error and for synthetic ids). */
export default function PlayerHeadshot({
  playerId,
  name,
  size = 40,
}: {
  playerId: number;
  name: string;
  size?: number;
}) {
  const [failed, setFailed] = useState(false);
  const base = {
    width: size,
    height: size,
    borderRadius: '50%',
    background: 'var(--surface-3)',
    flexShrink: 0,
  } as const;

  if (failed || !Number.isFinite(playerId) || playerId >= NO_PHOTO_ID) {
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
  return (
    // eslint-disable-next-line @next/next/no-img-element -- remote NBA CDN, same approach as other team/player images
    <img
      src={headshotUrl(playerId)}
      alt={name}
      width={size}
      height={size}
      loading="lazy"
      onError={() => setFailed(true)}
      style={{ ...base, objectFit: 'cover', objectPosition: 'center top' }}
    />
  );
}
