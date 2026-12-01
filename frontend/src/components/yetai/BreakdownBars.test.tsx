import { render } from '@testing-library/react';
import BreakdownBars from '@/components/yetai/BreakdownBars';

const items = [
  { key: 'a', label: 'NFL', sublabel: '12 bets', profit: 40 },
  { key: 'b', label: 'NBA', profit: -10 },
  { key: 'c', label: 'MLB', profit: 0, weight: 3 },
];

describe('BreakdownBars legacy mode', () => {
  it('renders the original markup when no new props are passed', () => {
    const { container } = render(<BreakdownBars items={items} />);
    expect(container.innerHTML).toMatchSnapshot();
  });
});

describe('BreakdownBars scaled mode', () => {
  it('draws fixed-scale bars, a threshold marker, tones and custom right text', () => {
    const { getAllByRole, getAllByTestId, getByText } = render(
      <BreakdownBars
        scale={{ max: 1 }}
        threshold={{ value: 0.9, label: '90% bar' }}
        items={[
          { key: 'l10', label: 'L10', profit: 0, value: 0.9, tone: 'pass', rightText: '9/10', ariaLabel: 'L10 90%, 9 of 10' },
          { key: 'pos', label: 'vs PG', profit: 0, value: 0.5, tone: 'neutral', rightText: '5/10', separated: true },
        ]}
      />,
    );
    const meters = getAllByRole('meter');
    expect(meters).toHaveLength(2);
    expect(meters[0].getAttribute('aria-label')).toBe('L10 90%, 9 of 10');
    expect((meters[0].firstChild as HTMLElement).style.width).toBe('90%');
    expect((meters[0].firstChild as HTMLElement).style.background).toBe('var(--win)');
    expect((meters[1].firstChild as HTMLElement).style.width).toBe('50%');
    expect(getByText('9/10')).toBeTruthy();
    expect(getAllByTestId('breakdown-threshold')[0].style.left).toBe('90%');
  });
});
