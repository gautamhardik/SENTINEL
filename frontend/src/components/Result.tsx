import { useState } from 'react';
import { percent, placeOnScale, reasonsOf, reportText, verdictOf } from '../lib/mapper';
import { METHODS, money, readAmount } from '../lib/payment';
import type { Sent } from './App';
import { Arrow, Copy, Tick } from './Icons';

interface Props {
  on: boolean;
  sent: Sent | null;
  onAgain: () => void;
  onChange: () => void;
  onNew: () => void;
}

export function Result({ on, sent, onAgain, onChange, onNew }: Props) {
  const [copied, setCopied] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  if (!sent) return null;
  const { response, facts, draft } = sent;
  const verdict = verdictOf(response);
  const reasons = reasonsOf(response.explanation.top_risk_drivers, facts);
  const strongest = Math.max(...reasons.map((r) => Math.abs(r.impact)), 0.001);
  const p = response.calibrated_probability;
  const tiers = response.risk_tiers;

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(reportText(response, facts));
      setCopied(response.request_id);
      setFailed(false);
    } catch {
      // Browsers offer the clipboard only on https pages and on this computer.
      setCopied(null);
      setFailed(true);
    }
  };

  return (
    <section className="screen result" data-on={on} inert={!on} aria-label="Result">
      <div className="ticket" key={response.request_id}>
        <h2 tabIndex={-1}>{verdict.title}</h2>
        <p className="lead">
          <b>{percent(p)}</b> chance of fraud for {money(readAmount(draft.amount), draft.currency)}{' '}
          {METHODS[draft.method].article ? `by ${METHODS[draft.method].name.toLowerCase()}` : `in ${METHODS[draft.method].name.toLowerCase()}`}.{' '}
          {verdict.meaning}
        </p>

        <div className="scale" role="img" aria-label={`${percent(p)}. Watched from ${percent(tiers.monitoring)}, held from ${percent(tiers.decision)}, declined from ${percent(tiers.critical)}.`}>
          <i /><i /><i /><i />
          <b style={{ '--p': placeOnScale(p, tiers) } as React.CSSProperties} />
          <span style={{ left: '25%' }}>Watch {percent(tiers.monitoring)}</span>
          <span style={{ left: '50%' }}>Hold {percent(tiers.decision)}</span>
          <span style={{ left: '75%' }}>Decline {percent(tiers.critical)}</span>
        </div>
        <p className="advice">{verdict.action}</p>

        {response.warnings.map((warning) => <p className="notice" key={warning}>{warning}</p>)}

        <h3>Why</h3>
        {reasons.length === 0 && <p>The model gave no single reason.</p>}
        <ul className="why" aria-label="Reasons">
          {reasons.map(({ label, value, impact }, i) => (
            <li key={label} data-up={impact > 0} style={{ '--k': Math.abs(impact) / strongest, '--i': i } as React.CSSProperties}>
              <Arrow up={impact > 0} />
              <span><strong>{label}</strong>{value}</span>
              <span className="unseen">{impact > 0 ? 'raises' : 'lowers'} the risk by {Math.abs(impact).toFixed(2)}</span>
            </li>
          ))}
        </ul>

        <div className="actions">
          <button type="button" className="go" onClick={onAgain} title="The model remembers this sender">Send it again</button>
          <button type="button" className="plain" onClick={onChange}>Change it</button>
          <button type="button" className="plain" onClick={onNew}>New marble</button>
        </div>
        <p className="caveat">Scored by a model trained on 176 million simulated bank payments.</p>
        <footer>
          <span>{response.transaction_id}, scored in {Math.round(response.inference_latency_ms)} ms by model {response.model_version}</span>
          <button type="button" onClick={() => void copy()}>
            {copied === response.request_id ? <><Tick />Copied</> : <><Copy />{failed ? 'Copying is not possible here' : 'Copy report'}</>}
          </button>
        </footer>
      </div>
    </section>
  );
}
