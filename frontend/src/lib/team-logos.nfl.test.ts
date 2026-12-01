import { teamLogoUrl } from '@/lib/team-logos';
import { teamColors } from '@/lib/team-colors';

const NFL = [
  'ARI', 'ATL', 'BAL', 'BUF', 'CAR', 'CHI', 'CIN', 'CLE', 'DAL', 'DEN', 'DET', 'GB', 'HOU', 'IND', 'JAX', 'KC', 'LA', 'LAC', 'LV', 'MIA', 'MIN', 'NE', 'NO',
  'NYG', 'NYJ', 'PHI', 'PIT', 'SEA', 'SF', 'TB', 'TEN', 'WAS',
  // historical / alternate spellings nflverse can send
  'OAK', 'SD', 'STL', 'LAR', 'WSH',
];

describe('NFL abbreviations resolve to a logo and colours', () => {
  it.each(NFL)('%s', (abbr) => {
    expect(teamLogoUrl(abbr, { league: 'NFL', abbr })).toMatch(/^\/team-logos\/nfl\/[a-z0-9_]+\.svg$/);
    expect(teamColors(abbr, { league: 'NFL', abbr }).primary).not.toBe('#444444');
  });
  it.each([['LAR', '#003594'], ['LV', '#000000'], ['LAC', '#0080c6'], ['WSH', '#5a1414']])('%s primary colour', (abbr, hex) => {
    expect(teamColors(abbr, { league: 'NFL', abbr }).primary).toBe(hex);
  });
  it('aliases land on the current franchise', () => {
    const logo = (a: string) => teamLogoUrl(a, { league: 'NFL', abbr: a });
    expect([logo('OAK'), logo('SD'), logo('STL'), logo('LA'), logo('WSH')]).toEqual([logo('LV'), logo('LAC'), logo('LAR'), logo('LAR'), logo('WAS')]);
  });
});
