const ICONS = {
  Terminal: "M3 5l7 7-7 7M12 19h9",
  Watchlist: "M12 3l2.8 5.8 6.2.9-4.5 4.4 1.1 6.3L12 17.4 6.4 20.4l1.1-6.3L3 9.7l6.2-.9z",
  Compare: "M3 17l6-6 4 4 8-9M3 21h18",
  Portfolio: "M12 3a9 9 0 109 9h-9zM15.5 3.7A9 9 0 0120.3 8.5h-4.8z",
  Ideas: "M9 18h6M10 21h4M12 3a6 6 0 00-3.5 10.9c.5.4.5 1.1.5 1.1h6s0-.7.5-1.1A6 6 0 0012 3z",
  Markets: "M3 20h18M4.5 20v-8h3v8M10.5 20V5h3v15M16.5 20V9h3v11",
  News: "M3 4h18v16H3zM7 8.5h2M7 12h2M7 15.5h2M12 8.5h5M12 12h5M12 15.5h5",
  Settings: "M12 8.5a3.5 3.5 0 100 7 3.5 3.5 0 000-7zM12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3M5.3 5.3l2.1 2.1M16.6 16.6l2.1 2.1M18.7 5.3l-2.1 2.1M7.4 16.6l-2.1 2.1",
  search: "M10.5 3.5a7 7 0 100 14 7 7 0 000-14zM16 16l5 5",
  prompt: "M9 5l7 7-7 7",
  arrow: "M4 12h16M14 6l6 6-6 6",
  down: "M6 9l6 6 6-6",
  plus: "M12 5v14M5 12h14",
  close: "M6 6l12 12M18 6L6 18",
};

export const Icon = ({ name }: { name: keyof typeof ICONS }) => (
  <svg className="icon" viewBox="0 0 24 24" aria-hidden="true"><path d={ICONS[name]} /></svg>
);

/** Platzhalter beim Laden. Screenreader hören nur den Text. */
export const Skeleton = () => <div className="skeleton" role="status" aria-label="Loading"><i /><i /><i /></div>;
