import { fireEvent, render, screen } from '@testing-library/react';
import PlayerHeadshot from './PlayerHeadshot';

describe('PlayerHeadshot', () => {
  it('renders the NBA CDN image with fixed dimensions for a normal id', () => {
    render(<PlayerHeadshot playerId={1628369} name="Jayson Tatum" size={40} />);
    const img = screen.getByRole('img', { name: 'Jayson Tatum' });
    expect(img.tagName).toBe('IMG');
    expect(img.getAttribute('src')).toBe('https://cdn.nba.com/headshots/nba/latest/260x190/1628369.png');
    // Width/height attributes and inline size reserve the box, so a late load cannot shift layout.
    expect(img.getAttribute('width')).toBe('40');
    expect(img.getAttribute('height')).toBe('40');
    expect([img.style.width, img.style.height]).toEqual(['40px', '40px']);
  });

  it('shows initials for synthetic ids (>= 900000000)', () => {
    render(<PlayerHeadshot playerId={900000123} name="Two-Way Rookie" size={40} />);
    const el = screen.getByRole('img', { name: 'Two-Way Rookie' });
    expect(el.tagName).toBe('SPAN');
    expect(el.textContent).toBe('TR');
    expect([el.style.width, el.style.height]).toEqual(['40px', '40px']);
  });

  it('falls back to initials after an image error', () => {
    render(<PlayerHeadshot playerId={1628369} name="Jayson Tatum" size={40} />);
    fireEvent.error(screen.getByRole('img', { name: 'Jayson Tatum' }));
    const el = screen.getByRole('img', { name: 'Jayson Tatum' });
    expect(el.tagName).toBe('SPAN');
    expect(el.textContent).toBe('JT');
  });
});
