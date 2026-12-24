import type { Ending } from '../world/scenery';
import { PredictionResponse, RiskDriver } from './types';

export interface Verdict {
  ending: Ending;
  title: string;
  meaning: string;
  action: string;
}

const VERDICTS: Record<string, Verdict> = {
  APPROVED_LEGITIMATE: {
    ending: 'approved', title: 'Straight through.', action: 'Approve the payment',
    meaning: 'The risk is so low that nobody needs to look at it.',
  },
  APPROVED_WITH_MONITORING: {
    ending: 'monitored', title: 'Through, but watched.', action: 'Approve and keep an eye on it',
    meaning: 'Not risky enough to stop, but not quite ordinary either.',
  },
  FLAGGED_FRAUD: {
    ending: 'flagged', title: 'Caught.', action: 'Hold it for a person to review',
    meaning: 'The risk is above the line where payments are held.',
  },
  FLAGGED_CRITICAL_FRAUD: {
    ending: 'critical', title: 'Stopped cold.', action: 'Decline it now',
    meaning: 'The risk is so high that it should not go through at all.',
  },
};

export function verdictOf(response: PredictionResponse): Verdict {
  const verdict = VERDICTS[response.decision];
  if (!verdict) throw new Error(`The scoring service sent an unknown decision: ${response.decision}`);
  return verdict;
}

export const percent = (p: number): string => {
  const value = p * 100;
  if (value < 0.1) return 'Under 0.1%';
  return `${value.toFixed(value < 10 || value > 99 ? 1 : 0)}%`;
};

const number = (v: number) => v.toLocaleString('en-US', { maximumFractionDigits: 2 });
const yesNo = (v: number) => (v === 1 ? 'Yes' : 'No');
const count = (one: string) => (v: number) => `${number(v)} ${one}${v === 1 ? '' : 's'}`;
const times = (v: number) => (Math.abs(v - 1) < 0.005 ? 'The same' : `${number(v)} times as much`);

export function formatDuration(seconds: number): string {
  const s = Math.floor(seconds);
  // The model sees whole minutes.
  if (s < 60) return 'Less than a minute';
  if (s < 3600) return `${Math.floor(s / 60)} min`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ${Math.floor((s % 3600) / 60)} min`;
  return `${Math.floor(s / 86400)} d ${Math.floor((s % 86400) / 3600)} h`;
}

export interface TransactionFacts {
  paymentFormat: string;
  timestamp: string;
  /** Recorded payments before this one: sent by the sender, received by the receiver. */
  earlier: { sender: number; receiver: number };
}

interface FeatureText {
  label: string;
  format?: (value: number, facts: TransactionFacts) => string;
  /** The value means something only after this many earlier payments; before that the model gets a stand-in. */
  needs?: ['sender' | 'receiver', number];
}

const sender = (label: string, format?: FeatureText['format'], payments = 1): FeatureText => ({ label, format, needs: ['sender', payments] });
const timeOfDay: FeatureText = { label: 'Time of day', format: (_, facts) => `${utc(facts.timestamp, { hour: '2-digit', minute: '2-digit', hour12: false })} UTC` };
const history: FeatureText = { label: 'Earlier payments by sender', format: (_, facts) => count('payment')(facts.earlier.sender), needs: ['sender', 1] };
const weekday: FeatureText = { label: 'Day of the week', format: (_, facts) => utc(facts.timestamp, { weekday: 'long' }) };

// What each feature means is defined in docs/data_dictionary.md. Amounts carry no currency sign: they are in whatever
// currency the payment used.
const FEATURES: Record<string, FeatureText> = {
  payment_format_encoded: { label: 'Payment method', format: (_, facts) => facts.paymentFormat },
  Amount_Paid: { label: 'Amount paid' },
  Amount_Received: { label: 'Amount received' },
  amount_difference: { label: 'Paid minus received' },
  amount_ratio: { label: 'Paid divided by received' },
  log_amount: { label: 'Amount, on a log scale' },
  is_amount_outlier: { label: 'Amount above 10,000', format: yesNo },
  high_value_flag: { label: 'Amount of 10,000 or more', format: yesNo },
  self_transfer_flag: { label: 'Sender is also the receiver', format: yesNo },
  cross_bank_flag: { label: 'Between different banks', format: yesNo },
  currency_mismatch_flag: { label: 'Between different currencies', format: yesNo },
  hour: timeOfDay, sin_hour: timeOfDay, cos_hour: timeOfDay,
  business_hours_flag: { label: 'During business hours', format: yesNo },
  night_transaction_flag: { label: 'At night', format: yesNo },
  weekday, sin_day: weekday, cos_day: weekday,
  weekend_flag: { label: 'On a weekend', format: yesNo },
  month: { label: 'Month', format: (_, facts) => utc(facts.timestamp, { month: 'long' }) },
  quarter: { label: 'Quarter of the year', format: (v) => `Q${v}` },
  receiver_in_degree: { label: 'Earlier payments to receiver', format: count('payment'), needs: ['receiver', 1] },
  unique_counterparties: sender('People the sender has paid', (v) => count('account')(Math.max(0, v - 1))),
  account_total_paid: sender('Total the sender paid before'),
  // The formula divides by n + 0.00001; without that the average reads as people expect it.
  account_avg_amount: sender('Usual amount of the sender', (v, { earlier: { sender: n } }) => number(v * (1 + 1e-5 / n))),
  account_max_amount: sender('Largest earlier amount'),
  account_min_amount: sender('Smallest earlier amount'),
  account_variance: sender('Spread of earlier amounts'),
  account_std: sender('Spread of earlier amounts'),
  coefficient_of_variation: sender('Spread of earlier amounts'),
  account_total_received: { label: 'Total the receiver got before', needs: ['receiver', 1] },
  account_net_flow: { label: "Sender's total minus receiver's total" },
  ratio_to_account_average: sender('Compared with the usual amount', times),
  ratio_to_account_max: sender('Compared with the largest amount', times),
  amount_zscore: { label: 'Compared with all payments', format: (v) => (v < 0 ? 'Below the average' : 'Above the average') },
  lag_amount_1: sender('Previous amount'),
  lag_amount_2: sender('Amount two payments ago', undefined, 2),
  lag_amount_5: sender('Amount five payments ago', undefined, 5),
  amount_diff_lag1: sender('Change from the previous amount'),
  amount_diff_rolling5: sender('Change from the last five', undefined, 5),
  rolling_mean_5: sender('Average of the last five', undefined, 5),
  rolling_std_5: sender('Spread of the last five', undefined, 5),
  rolling_max_5: sender('Largest of the last five', undefined, 5),
  rolling_min_5: sender('Smallest of the last five', undefined, 5),
  rolling_sum_5: sender('Sum of the last five', undefined, 5),
  rolling_mean_20: sender('Average of the last twenty', undefined, 20),
  rolling_sum_20: sender('Sum of the last twenty', undefined, 20),
  seconds_since_last_tx: sender('Since the sender last paid', formatDuration),
  days_since_last_transaction: sender('Since the sender last paid', (v) => formatDuration(v * 86400)),
  receiver_seconds_since_last_tx: { label: 'Since the receiver was last paid', format: formatDuration, needs: ['receiver', 1] },
  rapid_transfer_flag: sender('Sender active within 5 minutes', yesNo),
  receiver_rapid_flag: { label: 'Receiver paid within 5 minutes', format: yesNo, needs: ['receiver', 1] },
  // Despite their names, these three divide overall traffic by the number of the sender's payments. Traffic hardly
  // changes from one payment to the next, so what they tell the model is how long the sender has been around.
  bank_fraud_rate: history, payment_format_risk: history, currency_risk: history,
  account_transaction_count: history, sender_out_degree: history,
};

const shortName = (feature: string) => feature.replace(/^numeric__/, '');

function formatFeatureName(feature: string): string {
  const name = shortName(feature);
  const text = name.replace(/_/g, ' ');
  return FEATURES[name]?.label ?? text.charAt(0).toUpperCase() + text.slice(1);
}

function formatFeatureObservedValue(feature: string, value: number, facts: TransactionFacts): string {
  const { needs, format } = FEATURES[shortName(feature)] ?? {};
  if (needs && facts.earlier[needs[0]] < needs[1]) {
    if (facts.earlier[needs[0]] === 0) return needs[0] === 'sender' ? 'Never paid before' : 'Never been paid before';
    return `Fewer than ${needs[1]} payments so far`;
  }
  return format ? format(value, facts) : number(value);
}

export interface Reason {
  label: string;
  value: string;
  impact: number;
}

const MOST_REASONS = 5; // one for each hoop

/**
 * The model's reasons in plain words. Several features can say the same thing: a sender without history sets twenty of
 * them. They become one reason, and their impacts add up, as SHAP values may.
 */
export function reasonsOf(drivers: RiskDriver[], facts: TransactionFacts): Reason[] {
  const reasons = new Map<string, Reason>();
  for (const { feature, value, shap_impact } of drivers) {
    const { needs } = FEATURES[shortName(feature)] ?? {};
    const fresh = needs && facts.earlier[needs[0]] === 0;
    const label = fresh ? (needs[0] === 'sender' ? 'New sender' : 'New receiver') : formatFeatureName(feature);
    const known = reasons.get(label);
    if (known) known.impact += shap_impact;
    else reasons.set(label, { label, value: formatFeatureObservedValue(feature, value, facts), impact: shap_impact });
  }
  return [...reasons.values()].sort((a, b) => Math.abs(b.impact) - Math.abs(a.impact)).slice(0, MOST_REASONS);
}

/** Where a probability sits on a scale whose four parts are equally wide, from 0 to 1. */
export function placeOnScale(p: number, tiers: PredictionResponse['risk_tiers']): number {
  const limits = [0, tiers.monitoring, tiers.decision, tiers.critical, 1];
  const part = Math.min(3, limits.findLastIndex((limit) => p >= limit));
  return (part + (p - limits[part]) / (limits[part + 1] - limits[part])) / 4;
}

// The model uses UTC, so times are shown in UTC as well.
function utc(timestamp: string, options: Intl.DateTimeFormatOptions): string {
  const hasOffset = /(Z|[+-]\d{2}:?\d{2})$/i.test(timestamp);
  const date = new Date(hasOffset ? timestamp : `${timestamp.replace(' ', 'T')}Z`);
  return Number.isNaN(date.getTime()) ? timestamp : date.toLocaleString('en-US', { ...options, timeZone: 'UTC' });
}

export function reportText(res: PredictionResponse, facts: TransactionFacts): string {
  const drivers = reasonsOf(res.explanation.top_risk_drivers, facts).map(({ label, value, impact }) =>
    `- ${label}: ${value} (${impact > 0 ? 'raises' : 'lowers'} the risk, ${impact > 0 ? '+' : ''}${impact.toFixed(2)})`);
  return [
    'SENTINEL RISK REPORT', '',
    `Transaction: ${res.transaction_id}`,
    `Transaction time: ${facts.timestamp}`,
    `Scored at: ${res.timestamp}`,
    `Decision: ${res.decision}`,
    `Fraud probability: ${(res.calibrated_probability * 100).toFixed(2)}%`,
    `Decision threshold: ${(res.threshold * 100).toFixed(2)}%`,
    `Recommended action: ${res.recommended_action}`,
    ...(res.warnings.length ? [`Warnings: ${res.warnings.join(' ')}`] : []), '',
    'Main drivers (SHAP, log-odds of the raw model score):',
    ...(drivers.length ? drivers : ['- None']), '',
    `Model version: ${res.model_version}`,
    `Request: ${res.request_id}`,
  ].join('\n');
}
