import type { MatchDetail, PlayerStats, TeamStats } from '../../types';
import { formatAdr, formatInt, formatPct } from '../../utils/format';

function TeamColumn({
  side,
  label,
  team,
}: {
  side: 'CT' | 'T';
  label: string;
  team: TeamStats | null | undefined;
}) {
  const players = Array.isArray(team?.players) ? team.players : [];
  return (
    <section className={`team-card team-${side.toLowerCase()}`} aria-label={`Team ${side} — ${label}`}>
      <header className="team-head">
        <span className={`team-badge ${side.toLowerCase()}`}>{side}</span>
        <div className="team-name">
          <div className="team-side">{label}</div>
          <div className="team-sub">{players.length === 1 ? '1 player' : `${formatInt(players.length)} players`}</div>
        </div>
        <span className="team-score" title={`Rounds won by the team that started on ${side}`}>
          {formatInt(team?.score ?? null)}
        </span>
      </header>

      {players.length === 0 ? (
        <p className="team-empty">No stats for this team.</p>
      ) : (
        <div className="team-table-wrap">
          <table className="team-table">
            <thead>
              <tr>
                <th scope="col" className="col-player">
                  Player
                </th>
                <th scope="col" title="Kills">
                  K
                </th>
                <th scope="col" title="Deaths">
                  D
                </th>
                <th scope="col" title="Assists">
                  A
                </th>
                <th scope="col" title="Average damage per round">
                  ADR
                </th>
                <th scope="col" title="% of headshot kills">
                  HS%
                </th>
              </tr>
            </thead>
            <tbody>
              {players.map((player: PlayerStats, index: number) => {
                const name = (player.name ?? '').trim() || 'Player';
                return (
                  <tr key={`${player.steamid ?? name}-${index}`} className={player.featured ? 'featured' : undefined}>
                    <td className="col-player">
                      <span className="player-cell">
                        {player.featured ? <i className="feat-dot" title="You (POV)" aria-hidden="true" /> : null}
                        <span className="player-name" title={name}>
                          {name}
                        </span>
                        {player.featured ? <span className="sr-only">(you)</span> : null}
                      </span>
                    </td>
                    <td>{formatInt(player.kills ?? null)}</td>
                    <td>{formatInt(player.deaths ?? null)}</td>
                    <td>{formatInt(player.assists ?? null)}</td>
                    <td>{formatAdr(player.adr ?? null)}</td>
                    <td>{formatPct(player.hs_pct ?? null)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export function StatsTab({ teams }: { teams: MatchDetail['teams'] }) {
  const ct = teams?.CT ?? null;
  const t = teams?.T ?? null;
  if (!ct && !t) {
    return (
      <div className="tab-empty">
        <p>Stats unavailable for this match.</p>
        <p className="muted">Re-analyze the demo to generate the teams and player numbers.</p>
      </div>
    );
  }
  return (
    <div className="stats-grid">
      <TeamColumn side="CT" label="Started as CT" team={ct} />
      <TeamColumn side="T" label="Started as T" team={t} />
    </div>
  );
}
