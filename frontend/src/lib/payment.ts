import { TransactionPayload } from './types';
import { currentTimestamp, newTransactionId } from './ids';

export const CURRENCIES = ['USD', 'EUR', 'GBP', 'CAD', 'AUD'] as const;

/** What the person edits. Id and time are added at the moment of sending. */
export interface Draft {
  amount: string;
  currency: string;
  method: number; // index into KINDS
  from: string;
  to: string;
  fromBank: string;
  toBank: string;
  /** Empty means: the receiver gets the same amount in the same currency. */
  received: string;
  receivedCurrency: string;
  /** Empty means: now. */
  time: string;
}

export const METHODS = [
  { id: 'ACH', name: 'Bank transfer', article: 'a', short: 'ACH' },
  { id: 'Cheque', name: 'Cheque', article: 'a', short: 'Cheque' },
  { id: 'Credit Card', name: 'Credit card', article: 'a', short: 'Card' },
  { id: 'Wire', name: 'Wire', article: 'a', short: 'Wire' },
  { id: 'Cash', name: 'Cash', article: '', short: 'Cash' },
  { id: 'Bitcoin', name: 'Bitcoin', article: '', short: 'Bitcoin' },
  { id: 'Reinvestment', name: 'Reinvestment', article: 'a', short: 'Reinvest' },
] as const;

const base = { currency: 'USD', receivedCurrency: 'USD', received: '', fromBank: '10', toBank: '20', time: '' };

// Example inputs only. They promise nothing about the result: the model decides.
const EXAMPLES: Draft[] = [
  { ...base, amount: '1200', method: 1, from: 'DEMO_301', to: 'DEMO_302' },
  { ...base, amount: '18500', method: 0, from: 'DEMO_201', to: 'DEMO_202' },
  { ...base, amount: '89.99', method: 2, from: 'DEMO_401', to: 'DEMO_402' },
  { ...base, amount: '25000', received: '23150', receivedCurrency: 'EUR', method: 3, from: 'DEMO_501', to: 'DEMO_502' },
  { ...base, amount: '3200', method: 5, from: 'DEMO_601', to: 'DEMO_602' },
  { ...base, amount: '45.50', method: 0, from: 'DEMO_101', to: 'DEMO_102' },
  { ...base, amount: '640', method: 4, from: 'DEMO_701', to: 'DEMO_702' },
  { ...base, amount: '150000', method: 6, from: 'DEMO_801', to: 'DEMO_802' },
];

export const firstDraft = (): Draft => ({ ...EXAMPLES[0] });

export function surprise(current: Draft): Draft {
  const others = EXAMPLES.filter((e) => e.from !== current.from || e.amount !== current.amount);
  return { ...others[Math.floor(Math.random() * others.length)] };
}

const MAX_AMOUNT = 1e12;
export const SLIDER_TOP = 6; // the slider goes from 1 to 10^6; larger amounts can be typed

/**
 * Reads what a person typed: 1200, 1,200.50 or 12,50. Anything else is NaN, never a guess.
 */
export function readAmount(text: string): number {
  const t = text.trim();
  if (/^\d{1,3}(,\d{3})+(\.\d+)?$/.test(t)) return Number(t.replaceAll(',', ''));
  if (/^\d+([.,]\d+)?$/.test(t)) return Number(t.replace(',', '.'));
  return NaN;
}

/** 0 for an amount of 1, 1 for a million or more. Also sets the size of the marble. */
export function weightOf(amount: string): number {
  const value = readAmount(amount);
  return value > 1 ? Math.min(1, Math.log10(value) / SLIDER_TOP) : 0;
}

export function amountAt(weight: number): string {
  const value = 10 ** (weight * SLIDER_TOP);
  const digits = 10 ** Math.max(0, Math.floor(Math.log10(value)) - 1);
  return String(Math.max(1, Math.round(value / digits) * digits));
}

export type Problems = Partial<Record<keyof Draft, string>>;

function amountProblem(text: string): string | undefined {
  const value = readAmount(text);
  if (Number.isNaN(value)) return 'Enter the amount as a number, for example 1200.50.';
  if (value <= 0) return 'Enter an amount above 0.';
  if (value > MAX_AMOUNT) return 'That is too much. The limit is one trillion.';
  return undefined;
}

/** Changes the sent amount. An amount that arrives in another currency keeps its exchange rate. */
export function withAmount(draft: Draft, amount: string): Draft {
  const [before, after, arrives] = [draft.amount, amount, draft.received].map(readAmount);
  const received = draft.received && before > 0 && after > 0 && arrives > 0
    ? String(Math.max(0.01, Math.round((arrives * after * 100) / before) / 100))
    : draft.received;
  return { ...draft, amount, received };
}

export function check(draft: Draft): Problems {
  const problems: Problems = {};
  problems.amount = amountProblem(draft.amount);
  if (draft.received.trim()) problems.received = amountProblem(draft.received);
  else if (draft.receivedCurrency !== draft.currency) {
    problems.received = `Enter how much arrives in ${draft.receivedCurrency}.`;
  }
  for (const key of ['from', 'to', 'fromBank', 'toBank'] as const) {
    if (!draft[key].trim()) problems[key] = 'This cannot be empty.';
  }
  if (draft.time && Number.isNaN(Date.parse(`${draft.time}Z`))) problems.time = 'Enter a date and time.';
  else if (draft.time && Date.parse(`${draft.time}Z`) > Date.now() + 60_000) problems.time = 'The time cannot be in the future.';
  return Object.fromEntries(Object.entries(problems).filter(([, text]) => text));
}

export function toPayload(draft: Draft): TransactionPayload {
  const amount = readAmount(draft.amount);
  const name = (text: string) => text.trim().replace(/\s+/g, ' '); // also turns pasted special spaces into normal ones
  return {
    transaction_id: newTransactionId(),
    Timestamp: draft.time ? `${draft.time.length === 16 ? `${draft.time}:00` : draft.time}Z` : currentTimestamp(),
    From_Account: name(draft.from),
    To_Account: name(draft.to),
    From_Bank: name(draft.fromBank),
    To_Bank: name(draft.toBank),
    Amount_Paid: amount,
    Amount_Received: draft.received.trim() ? readAmount(draft.received) : amount,
    Payment_Format: METHODS[draft.method].id,
    Payment_Currency: draft.currency,
    Receiving_Currency: draft.receivedCurrency,
  };
}

export const money = (amount: number, currency: string): string =>
  new Intl.NumberFormat('en-US', { style: 'currency', currency, maximumFractionDigits: amount % 1 ? 2 : 0 }).format(amount);
