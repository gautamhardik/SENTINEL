import { useRef } from 'react';
import { CURRENCIES, Draft, METHODS, Problems, amountAt, weightOf, withAmount } from '../lib/payment';
import { Dice, Sliders } from './Icons';
import { Portrait } from './App';

interface Props {
  on: boolean;
  draft: Draft;
  change: (draft: Draft) => void;
  problems: Problems;
  portraits: string[];
  error: string | null;
  offline: boolean;
  onRoll: () => void;
  onSurprise: () => void;
  onDetails: () => void;
  onSpin: (dx: number, dy: number) => void;
  onPoke: () => void;
}

export function Workshop({
  on, draft, change, problems, portraits, error, offline, onRoll, onSurprise, onDetails, onSpin, onPoke,
}: Props) {
  const drag = useRef<{ x: number; y: number; moved: number } | null>(null);
  const weight = weightOf(draft.amount);
  const method = METHODS[draft.method];
  const set = <K extends keyof Draft>(key: K, value: Draft[K]) => change({ ...draft, [key]: value });

  return (
    <section className="screen workshop" data-on={on} inert={!on} aria-label="Make a marble" tabIndex={-1}>
      <div
        className="handle"
        onPointerDown={(e) => {
          e.currentTarget.setPointerCapture(e.pointerId);
          drag.current = { x: e.clientX, y: e.clientY, moved: 0 };
        }}
        onPointerMove={(e) => {
          if (!drag.current) return;
          const [dx, dy] = [e.clientX - drag.current.x, e.clientY - drag.current.y];
          drag.current = { x: e.clientX, y: e.clientY, moved: drag.current.moved + Math.abs(dx) + Math.abs(dy) };
          onSpin(dx, dy);
        }}
        onPointerUp={() => {
          if (drag.current && drag.current.moved < 6) onPoke();
          drag.current = null;
        }}
        onPointerCancel={() => { drag.current = null; }}
      />

      <fieldset className="methods">
        <legend className="unseen">Payment method</legend>
        {METHODS.map((m, i) => (
          <label key={m.id} style={{ '--i': i } as React.CSSProperties}>
            <input type="radio" name="method" checked={draft.method === i} onChange={() => set('method', i)} />
            <Portrait src={portraits[i]} />
            <span>{m.short}</span>
          </label>
        ))}
      </fieldset>

      <form
        className="tray"
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          onRoll();
        }}
      >
        {(error || offline) && (
          <p className="notice" role="alert">
            {error ? `It rolled back. ${error}` : 'The scoring service is not answering yet. You can build a marble meanwhile.'}
          </p>
        )}
        <div className="sentence">
          <span>Send</span>
          <span className="pair">
            <select aria-label="Currency" value={draft.currency} onChange={(e) => {
              const currency = e.target.value;
              // Keep both sides in the same currency unless they were already different.
              change({ ...draft, currency, receivedCurrency: draft.receivedCurrency === draft.currency ? currency : draft.receivedCurrency });
            }}>
              {CURRENCIES.map((c) => <option key={c}>{c}</option>)}
            </select>
            <input
              aria-label="Amount" inputMode="decimal" autoComplete="off" value={draft.amount} aria-invalid={!!problems.amount}
              style={{ width: `${Math.max(3, draft.amount.length) + 1.2}ch` }}
              onChange={(e) => change(withAmount(draft, e.target.value))}
            />
          </span>
          {(draft.received || draft.receivedCurrency !== draft.currency) && (
            <span className="pair"><span>arriving as</span>
              <input
                aria-label="Amount that arrives" inputMode="decimal" autoComplete="off" value={draft.received} aria-invalid={!!problems.received}
                style={{ width: `${Math.max(3, draft.received.length) + 1.6}ch` }} onChange={(e) => set('received', e.target.value)}
              />
              <b>{draft.receivedCurrency}</b>
            </span>
          )}
          <span>{method.article ? `by ${method.article}` : 'in'} <b>{method.name.toLowerCase()}</b></span>
          <span className="pair"><span>from</span>
            <input
              aria-label="Sending account" autoComplete="off" spellCheck={false} maxLength={100} value={draft.from} aria-invalid={!!problems.from}
              style={{ width: `${Math.min(18, Math.max(5, draft.from.length)) + 1.6}ch` }} onChange={(e) => set('from', e.target.value)}
            />
          </span>
          <span className="pair"><span>to</span>
            <input
              aria-label="Receiving account" autoComplete="off" spellCheck={false} maxLength={100} value={draft.to} aria-invalid={!!problems.to}
              style={{ width: `${Math.min(18, Math.max(5, draft.to.length)) + 1.6}ch` }} onChange={(e) => set('to', e.target.value)}
            />
          </span>
        </div>
        {(problems.amount || problems.received || problems.from || problems.to) && (
          <p className="notice" role="alert">{problems.amount ?? problems.received ?? 'Name both accounts.'}</p>
        )}

        <label className="pump" style={{ '--w': weight } as React.CSSProperties}>
          <span className="unseen">Amount, from 1 to one million</span>
          <input
            type="range" min={0} max={1} step={0.005} value={weight} aria-valuetext={`${draft.amount} ${draft.currency}`}
            onChange={(e) => change(withAmount(draft, amountAt(Number(e.target.value))))}
          />
        </label>

        <div className="actions">
          <button type="button" className="plain" onClick={onSurprise}><Dice />Surprise me</button>
          <button type="button" className="plain" onClick={onDetails}><Sliders />Details</button>
          <button type="submit" className="go">Let it roll</button>
        </div>
      </form>
    </section>
  );
}
