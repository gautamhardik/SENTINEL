import { NextResponse } from 'next/server';
import { callBackend } from '@/lib/backend';

export const dynamic = 'force-dynamic';

export async function GET() {
  try {
    const response = await callBackend('/health/ready', {}, 10_000);
    return NextResponse.json({ online: response.ok });
  } catch {
    return NextResponse.json({ online: false });
  }
}
