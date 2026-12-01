import { teamLogoUrl } from '@/lib/team-logos';
import { teamColors } from '@/lib/team-colors';

// NBA.com tricodes, as the backend sends them (nba_api static teams).
const NBA_TRICODES = [
  'ATL', 'BOS', 'BKN', 'CHA', 'CHI', 'CLE', 'DAL', 'DEN', 'DET', 'GSW',
  'HOU', 'IND', 'LAC', 'LAL', 'MEM', 'MIA', 'MIL', 'MIN', 'NOP', 'NYK',
  'OKC', 'ORL', 'PHI', 'PHX', 'POR', 'SAC', 'SAS', 'TOR', 'UTA', 'WAS',
];

describe('NBA abbreviations resolve to a logo and colours', () => {
  it.each(NBA_TRICODES)('%s', (abbr) => {
    expect(teamLogoUrl(abbr, { league: 'NBA', abbr })).toMatch(/^\/team-logos\/nba\/.+\.png$/);
    expect(teamColors(abbr, { league: 'NBA', abbr }).primary).not.toBe('#444444');
  });

  it('keeps the ESPN spellings working', () => {
    expect(teamLogoUrl('GS', { league: 'NBA', abbr: 'GS' })).toBe(teamLogoUrl('GSW', { league: 'NBA', abbr: 'GSW' }));
  });
});
