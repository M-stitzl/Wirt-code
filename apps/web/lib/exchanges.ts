/** Börsen als Tabs. Die Listen sind eine feste Auswahl großer Werte, nicht die ganze Börse. */

export type Exchange = { id: string; name: string; symbols: string[]; nonstop?: boolean };

export const EXCHANGES: Exchange[] = [
  { id: "nasdaq", name: "Nasdaq", symbols: ["AAPL", "MSFT", "NVDA", "GOOGL", "AMZN", "META", "AVGO", "TSLA"] },
  { id: "nyse", name: "NYSE", symbols: ["LLY", "JPM", "V", "XOM", "JNJ", "KO", "RTX", "LMT"] },
  { id: "crypto", name: "Crypto", symbols: ["BTC/USD", "ETH/USD", "SOL/USD", "XRP/USD"], nonstop: true },
];

/** Kernhandel von Nasdaq und NYSE: Mo–Fr 9:30–16:00 New York, ohne Feiertage. */
export function usMarketOpen(date: Date) {
  const local = new Date(date.toLocaleString("en-US", { timeZone: "America/New_York" }));
  const minutes = local.getHours() * 60 + local.getMinutes();
  return local.getDay() % 6 !== 0 && minutes >= 570 && minutes < 960;
}
