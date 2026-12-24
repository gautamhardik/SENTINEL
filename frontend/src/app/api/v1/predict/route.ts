import { NextRequest, NextResponse } from 'next/server';
import { callBackend } from '@/lib/backend';

const MAX_BODY_CHARACTERS = 10_000;

function failure(status: number, code: string, message: string) {
  return NextResponse.json({ error: { code, message } }, { status });
}

// Forwards one transaction to the backend, adding the API key that the browser must not see.
export async function POST(request: NextRequest) {
  // Browsers send this type to another site only after asking it, so other websites cannot record payments here.
  if (!request.headers.get('Content-Type')?.toLowerCase().startsWith('application/json')) {
    return failure(415, 'UNSUPPORTED_MEDIA_TYPE', 'Send the transaction as application/json.');
  }
  const body = await request.text();
  if (body.length > MAX_BODY_CHARACTERS) {
    return failure(413, 'PAYLOAD_TOO_LARGE', 'The request is too large.');
  }
  try {
    const response = await callBackend('/api/v1/predict', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body,
    });
    if (response.status === 401) {
      console.error('The backend refused SENTINEL_API_KEY.');
      return failure(502, 'BACKEND_MISCONFIGURED', 'The scoring service is not configured correctly.');
    }
    return new NextResponse(await response.text(), {
      status: response.status,
      headers: { 'Content-Type': response.headers.get('Content-Type') ?? 'application/json' },
    });
  } catch (error) {
    console.error('The scoring service cannot be reached:', error);
    return failure(503, 'BACKEND_UNREACHABLE', 'The scoring service cannot be reached.');
  }
}
