import type { Metadata } from 'next';
import Link from 'next/link';

export const metadata: Metadata = { title: 'Sentinel: the film' };

const FILM = 'https://github.com/gautamhardik/SENTINEL/releases/download/v2.0.0/Sentinel_Launch_Film_small.mp4';

export default function Film() {
  return (
    <main className="film-page">
      <video src={FILM} controls autoPlay playsInline preload="metadata" />
      <p>
        <Link className="go" href="/">Make a marble</Link>
        <a className="plain" href={FILM}>Download the film</a>
      </p>
    </main>
  );
}
