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
    <section className={`team-card team-${side.toLowerCase()}`} aria-label={`Time ${side} — ${label}`}>
      <header className="team-head">
        <span className={`team-badge ${side.toLowerCase()}`}>{side}</span>
        <div className="team-name">
          <div className="team-side">{label}</div>
          <div className="team-sub">{players.length === 1 ? '1 jogador' : `${formatInt(players.length)} jogadores`}</div>
        </div>
        <span className="team-score" title={`Rounds vencidos pelo time que começou de ${side}`}>
          {formatInt(team?.score ?? null)}
        </span>
      </header>

      {players.length === 0 ? (
        <p className="team-empty">Sem estatísticas deste time.</p>
      ) : (
        <div className="team-table-wrap">
          <table className="team-table">
            <thead>
              <tr>
                <th scope="col" className="col-player">
                  Jogador
                </th>
                <th scope="col" title="Abates">
                  K
                </th>
                <th scope="col" title="Mortes">
                  D
                </th>
                <th scope="col" title="Assistências">
                  A
                </th>
                <th scope="col" title="Dano médio por round">
                  ADR
                </th>
                <th scope="col" title="% de abates na cabeça">
                  HS%
                </th>
              </tr>
            </thead>
            <tbody>
              {players.map((player: PlayerStats, index: number) => {
                const name = (player.name ?? '').trim() || 'Jogador';
                return (
                  <tr key={`${player.steamid ?? name}-${index}`} className={player.featured ? 'featured' : undefined}>
                    <td className="col-player">
                      <span className="player-cell">
                        {player.featured ? <i className="feat-dot" title="Você (POV)" aria-hidden="true" /> : null}
                        <span className="player-name" title={name}>
                          {name}
                        </span>
                        {player.featured ? <span className="sr-only">(você)</span> : null}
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
        <p>Estatísticas indisponíveis para esta partida.</p>
        <p className="muted">Reanalise a demo para gerar os times e os números dos jogadores.</p>
      </div>
    );
  }
  return (
    <div className="stats-grid">
      <TeamColumn side="CT" label="Começou como CT" team={ct} />
      <TeamColumn side="T" label="Começou como TR" team={t} />
    </div>
  );
}
