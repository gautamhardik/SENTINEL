const box = { viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 2.4, strokeLinecap: 'round', strokeLinejoin: 'round', 'aria-hidden': true } as const;

export const Dice = () => (
  <svg {...box}><rect x="4" y="4" width="16" height="16" rx="4.5" /><path d="M9 9h.01M15 15h.01M15 9h.01M9 15h.01" strokeWidth="3.2" /></svg>
);
export const Sliders = () => (
  <svg {...box}><path d="M4 8h8M18 8h2M4 16h2M12 16h8" /><circle cx="15" cy="8" r="2.6" /><circle cx="9" cy="16" r="2.6" /></svg>
);
export const Close = () => <svg {...box}><path d="M6 6l12 12M18 6L6 18" /></svg>;
export const Copy = () => (
  <svg {...box}><rect x="8.5" y="8.5" width="11.5" height="11.5" rx="3" /><path d="M15.5 4.5H7A2.5 2.5 0 0 0 4.5 7v8.5" /></svg>
);
export const Tick = () => <svg {...box}><path d="M5 12.500l4.5 4.500L19 7.5" /></svg>;
export const Speaker = ({ on }: { on: boolean }) => (
  <svg {...box}>
    <path d="M4 10v4h3.500l4.5 4V6L7.5 10z" fill="currentColor" />
    {on ? <path d="M15.5 9.200a4 4 0 0 1 0 5.600M18.2 6.500a8 8 0 0 1 0 11" /> : <path d="M16 9.500l5 5M21 9.500l-5 5" />}
  </svg>
);
export const Arrow = ({ up }: { up: boolean }) => (
  <svg {...box} style={up ? undefined : { transform: 'rotate(180deg)' }}><path d="M12 19V5M6 11l6-6 6 6" /></svg>
);
