import 'server-only';

// Read on the server only. NEXT_PUBLIC_API_URL is the name older deployments use.
function backendUrl(): string {
  const url = process.env.BACKEND_API_URL || process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
  return url.replace(/\/+$/, '');
}

export async function callBackend(path: string, init: RequestInit = {}, timeoutMs = 30_000): Promise<Response> {
  const headers = new Headers(init.headers);
  if (process.env.SENTINEL_API_KEY) {
    headers.set('X-API-Key', process.env.SENTINEL_API_KEY);
  }
  return fetch(`${backendUrl()}${path}`, {
    ...init,
    headers,
    cache: 'no-store',
    signal: AbortSignal.timeout(timeoutMs),
  });
}
