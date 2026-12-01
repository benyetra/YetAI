import { fireEvent, render, screen } from '@testing-library/react';
import PlayerHeadshot from './PlayerHeadshot';

describe('PlayerHeadshot URL mode', () => {
  it('renders the given url with fixed dimensions', () => {
    render(<PlayerHeadshot playerId="00-0033873" url="https://img.example/dak.png" name="Dak Prescott" size={40} />);
    const img = screen.getByRole('img', { name: 'Dak Prescott' });
    expect(img.tagName).toBe('IMG');
    expect(img.getAttribute('src')).toBe('https://img.example/dak.png');
    expect([img.getAttribute('width'), img.getAttribute('height'), img.style.width, img.style.height]).toEqual(['40', '40', '40px', '40px']);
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
