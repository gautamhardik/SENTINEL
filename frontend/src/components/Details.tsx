import { useEffect, useRef } from 'react';
import { CURRENCIES, Draft, Problems } from '../lib/payment';
import { Close } from './Icons';

interface Props {
  open: boolean;
  draft: Draft;
  change: (draft: Draft) => void;
  problems: Problems;
  onClose: () => void;
}

export function Details({ open, draft, change, problems, onClose }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (open && !dialog.current?.open) dialog.current?.showModal();
    if (!open) dialog.current?.close();
  }, [open]);

  const field = (key: 'fromBank' | 'toBank' | 'received' | 'time', label: string, extra: React.InputHTMLAttributes<HTMLInputElement> = {}) => (
    <label className="field">
      <span>{label}</span>
      <input
        value={draft[key]} autoComplete="off" aria-invalid={!!problems[key]} aria-describedby={problems[key] ? `${key}-problem` : undefined}
        onChange={(e) => change({ ...draft, [key]: e.target.value })} {...extra}
      />
      {problems[key] && <em id={`${key}-problem`}>{problems[key]}</em>}
    </label>
  );

  return (
    <dialog ref={dialog} className="details" onClose={onClose} aria-labelledby="details-title"
      onClick={(e) => e.target === e.currentTarget && dialog.current?.close()}>
      <form method="dialog">
        <header>
          <h2 id="details-title">Details</h2>
          <button type="submit" className="round" aria-label="Close"><Close /></button>
        </header>
        <div className="grid">
          {field('fromBank', 'Sending bank', { maxLength: 100 })}
          {field('toBank', 'Receiving bank', { maxLength: 100 })}
          {field('received', 'Amount that arrives', {
            inputMode: 'decimal', placeholder: 'Same as sent',
          })}
          <label className="field">
            <span>Currency that arrives</span>
            <select value={draft.receivedCurrency} onChange={(e) => change({ ...draft, receivedCurrency: e.target.value })}>
              {CURRENCIES.map((c) => <option key={c}>{c}</option>)}
            </select>
          </label>
          {field('time', 'Time of the payment, in UTC (empty means now)', { type: 'datetime-local', step: 1 })}
        </div>
        <button type="submit" className="go">Done</button>
      </form>
    </dialog>
  );
}
