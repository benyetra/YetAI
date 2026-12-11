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
    expect(rows).toHaveLength(5);
    const edges = rows.map((r) => within(r).getByText(/^\d+\.\d\d%$/).textContent);
    expect(edges).toEqual(['2.44%', '2.31%', '1.99%', '1.72%', '1.23%']);
    expect(screen.getAllByTestId('arb-stale')).toHaveLength(1);
    expect(within(rows[3]).queryByTestId('arb-stale')).not.toBeNull();

    const btn = within(rows[0]).getByRole('button', { name: 'Calculate' });
    fireEvent.click(btn);
    expect(btn.getAttribute('aria-expanded')).toBe('true');
    const stakes = screen.getAllByTestId('arb-leg-stake').map((e) => e.textContent);
    expect(stakes[0]).toContain('$48.78');
    expect(stakes[1]).toContain('$51.22');
    expect(screen.getByTestId('arb-calc-summary').textContent).toContain('guaranteed profit $2.44');

    fireEvent.change(screen.getByLabelText('Round stakes'), { target: { value: '5' } });
    expect(screen.getByTestId('arb-calc-summary').textContent).toContain('guaranteed profit $0.00');
  });

  it('renders the not-available card on 404', async () => {
    mockReq.mockResolvedValue(reply(404, { detail: 'Not Found' }));
    render(<ArbBoard />);
    await waitFor(() => expect(screen.queryByText(/isn.t available/)).not.toBeNull());
  });
});
