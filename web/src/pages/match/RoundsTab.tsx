import { useMemo } from 'react';
import type { Moment, RoundInfo } from '../../types';
import { formatInt } from '../../utils/format';

interface RoundsTabProps {
  rounds: RoundInfo[];
  moments: Moment[];
  onOpenMoment: (momentId: string) => void;
}

function winnerText(winner: RoundInfo['winner']): string {
  if (!winner) return 'Round with no winner';
  return `${winner} won`;
}

function resultText(result: RoundInfo['result']): string {
  if (result === 'win') return 'win';
  if (result === 'loss') return 'loss';
  return '—';
}

export function RoundsTab({ rounds, moments, onOpenMoment }: RoundsTabProps) {
  const firstMomentByRound = useMemo(() => {
    const map = new Map<number, Moment>();
    for (const moment of moments) {
      if (moment.round === null || moment.round === undefined) continue;
      if (!map.has(moment.round)) map.set(moment.round, moment); // moments already sorted by rank
    }
    return map;
  }, [moments]);

  const wins = rounds.filter((round) => round.result === 'win').length;
  const losses = rounds.filter((round) => round.result === 'loss').length;

  if (rounds.length === 0) {
    return (
      <div className="tab-empty">
        <p>Round timeline unavailable for this match.</p>
        <p className="muted">Re-analyze the demo to rebuild the rounds.</p>
      </div>
    );
  }

  return (
    <div className="rounds-wrap">
      <div className="hlbar">
        <div className="t">
          Round timeline{' '}
          <small>
            {formatInt(rounds.length)} rounds · {formatInt(wins)} {wins === 1 ? 'win' : 'wins'} ·{' '}
            {formatInt(losses)} {losses === 1 ? 'loss' : 'losses'}
          </small>
        </div>
      </div>
      <div className="rounds-list" role="list">
        {rounds.map((round) => {
          const moment = firstMomentByRound.get(round.index);
          const tone = round.result === 'win' ? 'w' : round.result === 'loss' ? 'l' : 'n';
          return (
            <div key={round.index} className="round-row" role="listitem">
              <span className={`rbadge ${tone}`}>R{round.index}</span>
              <span className="rwin">{winnerText(round.winner)}</span>
              <span className={`rres ${tone}`}>{resultText(round.result)}</span>
              <span className="rspacer" />
              {moment ? (
                <button
                  type="button"
                  className="rmoment"
                  onClick={() => onOpenMoment(moment.id)}
                  title="Select this moment and go back to Highlights"
                >
                  <span className="rm-score">{formatInt(Math.round(moment.score ?? 0))}</span>
                  <span className="rm-title">{moment.title || 'Moment'}</span>
                  <span className="rm-go">View in Highlights</span>
                </button>
              ) : (
                <span className="rm-none">no moment</span>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
