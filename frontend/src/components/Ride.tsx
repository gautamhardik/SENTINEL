import { reasonsOf } from '../lib/mapper';
import type { Sent } from './App';
import { Arrow } from './Icons';

/** Names each reason while the marble passes its hoop. */
export function Ride({ on, still, hoop, sent, onSkip }: {
  on: boolean;
  still: boolean; // there is no ride to watch: reduced motion, or no 3D world
  hoop: number;
  sent: Sent | null;
  onSkip: () => void;
}) {
  const reasons = sent ? reasonsOf(sent.response.explanation.top_risk_drivers, sent.facts) : [];
  const reason = on ? reasons[hoop] : undefined;
  return (
    <section className="screen ride" data-on={on} inert={!on} aria-label="The ride">
      <div className="caption" aria-live="polite">
        {on && still && <div><strong>Scoring…</strong></div>}
        {reason && (
          <div key={hoop} data-up={reason.impact > 0}>
            <strong>{reason.label}</strong>
            <span>{reason.value}</span>
            <em><Arrow up={reason.impact > 0} />{reason.impact > 0 ? 'Raises the risk' : 'Lowers the risk'}</em>
          </div>
        )}
      </div>
      <div className="ride-foot">
        <ol aria-hidden="true">
          {reasons.map((r, i) => <li key={r.label} data-done={hoop >= i} data-up={r.impact > 0} />)}
        </ol>
        {!still && <button type="button" className="plain" onClick={onSkip}>Skip the ride</button>}
      </div>
    </section>
  );
}
