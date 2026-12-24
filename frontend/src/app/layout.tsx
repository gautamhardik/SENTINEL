import type { Metadata, Viewport } from 'next';
import { Bagel_Fat_One, Instrument_Sans } from 'next/font/google';
import './globals.css';

// Downloaded at build time and served by this site, so visitors do not contact Google.
const display = Bagel_Fat_One({ subsets: ['latin'], weight: '400', variable: '--display' });
const text = Instrument_Sans({ subsets: ['latin'], variable: '--text' });

export const metadata: Metadata = {
  title: 'Sentinel: let it roll',
  description: 'Turn a payment into a marble and ride along while a fraud model decides how it ends.',
};

export const viewport: Viewport = { themeColor: '#0f62e6', viewportFit: 'cover' };

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className={`${display.variable} ${text.variable}`}>
      <body>{children}</body>
    </html>
  );
}
