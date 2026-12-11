import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import fixture from '../../../tests/fixtures/arbitrage.json';
import ArbBoard from './ArbBoard';
import { apiRequest } from '@/lib/api-config';

jest.mock('@/lib/api-config', () => ({ apiRequest: jest.fn() }));
const mockReq = apiRequest as jest.Mock;
const reply = (status: number, body: unknown) => ({ ok: status < 400, status, statusText: '', json: async () => body });

const NOW = Date.parse('2026-12-10T12:10:00Z');

describe('ArbBoard', () => {
  beforeEach(() => {
    jest.spyOn(Date, 'now').mockReturnValue(NOW);
    window.localStorage.clear();
  });
  afterEach(() => jest.restoreAllMocks());

  it('renders rows in edge order, marks stale, and opens the calculator', async () => {
    mockReq.mockResolvedValue(reply(200, fixture));
    render(<ArbBoard />);
    const rows = await screen.findAllByTestId('arb-row');
    expect(screen.getAllByTestId('arb-card')).toHaveLength(5);
    expect(rows).toHaveLength(5);
    const edges = rows.map((r) => within(r).getByText(/^\d+\.\d\d%$/).textContent);
    expect(edges).toEqual(['2.44%', '2.31%', '1.99%', '1.72%', '1.23%']);
    expect(screen.getAllByTestId('arb-stale')).toHaveLength(1);
    expect(screen.getAllByTestId('arb-card-stale')).toHaveLength(1);
    expect(within(rows[0]).getByText('DraftKings: Boston Celtics +110')).not.toBeNull();
    expect(within(rows[3]).queryByTestId('arb-stale')).not.toBeNull();

    const btn = within(rows[0]).getByRole('button', { name: 'Calculate' });
    fireEvent.click(btn);
    expect(btn.getAttribute('aria-expanded')).toBe('true');
    const stakes = within(screen.getByRole('table')).getAllByTestId('arb-leg-stake').map((e) => e.textContent);
    expect(stakes[0]).toContain('$48.78');
    expect(stakes[1]).toContain('$51.22');
    expect(within(screen.getByRole('table')).getByTestId('arb-calc-summary').textContent).toContain('guaranteed profit $2.44');

    fireEvent.change(within(screen.getByRole('table')).getByLabelText('Round stakes'), { target: { value: '5' } });
    expect(within(screen.getByRole('table')).getByTestId('arb-calc-summary').textContent).toContain('guaranteed profit $0.00');
  });

  it('sends real book keys and shows labels', async () => {
    mockReq.mockResolvedValue(reply(200, fixture));
    render(<ArbBoard />);
    await screen.findAllByTestId('arb-row');
    fireEvent.click(screen.getByRole('checkbox', { name: 'Caesars' }));
    await waitFor(() => expect(mockReq.mock.calls.some(([url]) => String(url).includes('books=williamhill_us'))).toBe(true));
    expect(within(screen.getAllByTestId('arb-row')[4]).getByText(/Caesars:/)).not.toBeNull();
  });

  it('warns inside the calculator when the quote is stale', async () => {
    mockReq.mockResolvedValue(reply(200, fixture));
    render(<ArbBoard />);
    const rows = await screen.findAllByTestId('arb-row');
    fireEvent.click(within(rows[0]).getByRole('button', { name: 'Calculate' }));
    expect(screen.queryByRole('note')).toBeNull();
    fireEvent.click(within(rows[3]).getByRole('button', { name: 'Calculate' }));
    expect(within(screen.getByRole('table')).getByRole('note').textContent).toBe('Quote is 9 min old, re-check prices');
  });

  it('renders the not-available card on 404', async () => {
    mockReq.mockResolvedValue(reply(404, { detail: 'Not Found' }));
    render(<ArbBoard />);
    await waitFor(() => expect(screen.queryByText(/isn.t available/)).not.toBeNull());
  });
});
