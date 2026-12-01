import { gamblyLegFromProp } from '@/lib/gambly';

describe('NFL Gambly legs', () => {
  it('yardage legs', () => {
    expect(gamblyLegFromProp({ player: 'Dak Prescott', side: 'over', line: 245.5, market: 'passing_yards', price: -115, book: 'fanduel' })).toBe('Dak Prescott Over 245.5 passing yards (-115) at FanDuel');
    expect(gamblyLegFromProp({ player: 'CeeDee Lamb', side: 'over', line: 74.5, market: 'receiving_yards', price: -120, book: 'fanduel' })).toBe('CeeDee Lamb Over 74.5 receiving yards (-120) at FanDuel');
  });
  it('anytime TD has no side or line', () => {
    expect(gamblyLegFromProp({ player: 'CeeDee Lamb', side: 'over', line: 0.5, market: 'anytime_td', price: 120, book: 'fanduel' })).toBe('CeeDee Lamb anytime touchdown (+120) at FanDuel');
    expect(gamblyLegFromProp({ player: 'CeeDee Lamb', side: 'over', line: 0.5, market: 'anytime_td' })).toBe('CeeDee Lamb anytime touchdown');
  });
});
