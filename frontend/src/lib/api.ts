import { ApiErrorPayload, PredictionResponse, TransactionPayload } from './types';

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
    this.name = 'ApiError';
  }
}

export async function predictTransaction(payload: TransactionPayload): Promise<PredictionResponse> {
  let response: Response;
  try {
    response = await fetch('/api/v1/predict', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      body: JSON.stringify(payload),
    });
  } catch {
    throw new ApiError('The server cannot be reached. Check your connection.', 0);
  }

  if (!response.ok) {
    const body: Partial<ApiErrorPayload> | null = await response.json().catch(() => null);
    throw new ApiError(describe(body) ?? `The request failed with status ${response.status}.`, response.status);
  }
  return response.json();
}

function describe(body: Partial<ApiErrorPayload> | null): string | undefined {
  if (!body?.error?.message) return undefined;
  const fields = (body.error.details ?? []).map((d) => `${d.loc[d.loc.length - 1]}: ${d.msg}`);
  return fields.length ? `${body.error.message}. ${fields.join('; ')}` : body.error.message;
}

export async function isBackendOnline(): Promise<boolean> {
  try {
    const response = await fetch('/api/health', { cache: 'no-store' });
    return response.ok && (await response.json()).online === true;
  } catch {
    return false;
  }
}
