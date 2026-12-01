import { fireEvent, render, screen } from '@testing-library/react';
import PlayerHeadshot from './PlayerHeadshot';

describe('PlayerHeadshot URL mode', () => {
  it('renders the given url with fixed dimensions', () => {
    render(<PlayerHeadshot playerId="00-0033873" url="https://img.example/dak.png" name="Dak Prescott" size={40} />);
    const disc = screen.getByRole('img', { name: 'Dak Prescott' });
    const img = disc.querySelector('img') as HTMLImageElement;
    expect(img.getAttribute('src')).toBe('https://img.example/dak.png');
    expect([img.getAttribute('width'), img.getAttribute('height'), img.style.width, img.style.height, disc.style.width]).toEqual(['40', '40', '40px', '40px', '40px']);
  });
  it('shows initials while the image loads, then the photo (disc size never changes)', () => {
    render(<PlayerHeadshot url="https://img.example/dak.png" name="Dak Prescott" size={40} />);
    const disc = screen.getByRole('img', { name: 'Dak Prescott' });
    const img = disc.querySelector('img') as HTMLImageElement;
    expect([disc.textContent, img.style.opacity, disc.style.color]).toEqual(['DP', '0', 'var(--text-3)']);
    fireEvent.load(img);
    expect([img.style.opacity, disc.style.color, disc.style.width]).toEqual(['1', 'transparent', '40px']);
  });
  it('null url, or a load error, shows initials at the same size (never the NBA CDN)', () => {
    const { unmount } = render(<PlayerHeadshot playerId="00-0033873" url={null} name="Dak Prescott" size={40} />);
    let el = screen.getByRole('img', { name: 'Dak Prescott' });
    expect([el.tagName, el.textContent, el.style.width]).toEqual(['SPAN', 'DP', '40px']);
    unmount();
    render(<PlayerHeadshot url="https://img.example/x.png" name="CeeDee Lamb" size={40} />);
    fireEvent.error(screen.getByRole('img', { name: 'CeeDee Lamb' }));
    el = screen.getByRole('img', { name: 'CeeDee Lamb' });
    expect([el.tagName, el.textContent]).toEqual(['SPAN', 'CL']);
  });
});

import { initials } from './PlayerHeadshot';
describe('initials', () => {
  it('skips generational suffixes', () => {
    expect(initials('Marvin Mims Jr.')).toBe('MM');
    expect(initials('Michael Pittman Jr.')).toBe('MP');
    expect(initials('Kenneth Walker III')).toBe('KW');
    expect(initials('LeBron James')).toBe('LJ');
  });
});
