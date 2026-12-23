/** Formate aus contracts/. Jedes Feld kann null sein. */

export type Envelope<T> = { data: T; source: string; asOf: string; delayed: boolean };

export type Bar = {
  /** Tag (2026-12-22) oder Beginn der Kerze in UTC (2026-12-22T14:30:00Z). */
  time: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number | null;
  /** Fehlt bei Kursen innerhalb des Tages. */
  sma50?: number | null;
  sma200?: number | null;
};

export type SearchHit = { symbol: string; name: string; type: string | null };

export type IndexRow = {
  id: string;
  name: string;
  price: number | null;
  change: number | null;
  changePercent: number | null;
  asOf: string | null;
};

export type NewsItem = {
  id: number;
  headline: string;
  publisher: string | null;
  url: string | null;
  publishedAt: string;
};

export type Quote = {
  price: number;
  change: number | null;
  changePercent: number | null;
  source: string;
  asOf: string;
  delayed: boolean;
};

export type Tick = { time: string; price: number };

export type Range = "live" | "1d" | "5d" | "1mo" | "3mo" | "6mo" | "1y" | "5y";

/** Zeiträume für COMP und PORT. */
export type Span = "1mo" | "3mo" | "6mo" | "1y" | "2y" | "5y";

export type Position = { symbol: string; shares: number };

type Maybe = number | null;

export type Assumption = { value: Maybe; source: "reported" | "default" | "user" };
export type Sheet = { value: number; periodEnd: string; basis: string } | null;

export type Valuation = {
  name: string;
  industry: string | null;
  price: number;
  inputs: {
    revenue: Sheet;
    netIncome: Sheet;
    freeCashFlow: Sheet;
    netDebt: { value: number; source: string; debtAsOf: string | null } | null;
    securities: { value: number } | null;
    shares: { value: number; basis: string } | null;
  };
  assumptions: Record<"growth" | "fcfMargin" | "discountRate" | "terminalGrowth", Assumption>;
  footballField: {
    method: "dcf" | "pe" | "evRevenue" | "evEbitda" | "range52Week";
    low: number;
    mid: Maybe;
    high: number;
    upside: Maybe;
    multiple?: { low: number; mid: number; high: number };
    peerCount?: number;
  }[];
  dcf: {
    perShare: number;
    low: number;
    high: number;
    enterpriseValue: number;
    equityValue: number;
    terminalShare: number;
    impliedGrowth: Maybe;
    /** perShare[i][j]: i ist der Zins, j das Wachstum. */
    sensitivity: { discountRates: number[]; growthRates: number[]; perShare: number[][] };
  } | null;
  dcfUnavailable: string | null;
  peers: { symbol: string; pe: Maybe; evRevenue: Maybe; evEbitda: Maybe }[];
  notes: string[];
};

export type Phase = "phase1" | "phase2" | "phase3" | "filed" | "approved";

export type Pipeline = {
  price: number;
  perShare: number;
  low: number;
  high: number;
  upside: number;
  overheadValue: number;
  drugs: {
    name: string;
    probability: number;
    probabilitySource: "average" | "user";
    rnpv: number;
    rnpvPerShare: number;
    sharePriceIfApproved: number;
    sharePriceIfFailed: number;
  }[];
  inputs: { netDebt: { value: number; source: string } };
  cashRunway: { liquidity: Maybe; burnPerYear: Maybe; years: Maybe };
  notes: string[];
};

export type Comparison = {
  start: string;
  end: string;
  limitedBy: string | null;
  dates: string[];
  series: {
    symbol: string;
    isBenchmark: boolean;
    totalReturn: Maybe;
    annualizedReturn: Maybe;
    volatility: Maybe;
    maxDrawdown: Maybe;
    excessReturn: Maybe;
    returns: number[];
  }[];
  missing: { symbol: string; message: string }[];
};

type Loss = { percent: number; amount: number } | null;

export type Portfolio = {
  start: string;
  end: string;
  limitedBy: string | null;
  value: number;
  positions: { symbol: string; shares: number; price: number; value: number; weight: number; totalReturn: number; contribution: number }[];
  performance: { totalReturn: Maybe; annualizedReturn: Maybe; maxDrawdown: Maybe; benchmarkReturn: Maybe; excessReturn: Maybe };
  risk: { observations: number; volatility: Maybe; beta: Maybe; var95: Loss; var99: Loss; expectedShortfall95: Loss };
  dates: string[];
  returns: number[];
  benchmarkReturns: number[] | null;
};

export type Sector = "pharma" | "defense" | "ai";
export type Building = "valuation" | "momentum" | "earnings" | "catalyst" | "risk";
type Scenario = { value: number; return: number; probability: Maybe };

export type Idea = {
  rank: Maybe;
  symbol: string;
  name: string | null;
  price: number;
  catalyst: { type: string; date: string; confirmed: boolean } | null;
  scenarios: { bad: Scenario; base: Scenario; good: Scenario; breakEvenProbability: Maybe } | null;
  valuationUnavailable: string | null;
  scores: Record<Building, Maybe>;
  coverage: number;
  score: Maybe;
  reasons: string[];
  counterarguments: string[];
  refutedBy: { type: string; text: string }[];
};

export type Ideas = {
  benchmarkSymbol: string;
  approved: boolean;
  weights: Record<Building, number>;
  ideas: Idea[];
  missing: string[];
  limitations: string[];
};

export type Paper = {
  benchmarkSymbol: string;
  rules: { top: number; holdDays: number; costBps: number; minFinished: number };
  summary: {
    recorded: number;
    finished: number;
    enough: boolean;
    averageExcessVsBenchmark: Maybe;
    averageExcessVsWholeList: Maybe;
    shareAheadOfBenchmark: Maybe;
    averageRankCorrelation: Maybe;
  };
  snapshots: {
    week: string;
    status: "waiting" | "running" | "finished";
    daysHeld: number;
    top: Maybe;
    wholeList: Maybe;
    benchmark: Maybe;
    rankCorrelation: Maybe;
    picks: { symbol: string; return: Maybe }[];
    withoutPrices: string[];
  }[];
  limitations: string[];
};

type Stats = { annualizedReturn: number; totalReturn: number; volatility: number; maxDrawdown: number; turnoverPerYear?: number };
type Versus = { annualizedExcess: number; monthsAhead: number; tStat: number; significant: boolean };
type Gap = { excessVsBenchmark: number; excessVsEqualWeight: number };

export type Backtest = {
  benchmarkSymbol: string;
  symbols: string[];
  missing: string[];
  limitations: string[];
  start: string;
  end: string;
  months: number;
  strategy: Stats;
  equalWeight: Stats;
  benchmark: Stats;
  vsBenchmark: Versus;
  vsEqualWeight: Versus;
  halves: ({ start: string; end: string } & Gap)[];
  lookbacks: ({ lookbackMonths: number } & Gap)[];
  checks: Record<string, boolean>;
  approved: boolean;
  ranking: { symbol: string; momentum: number; selected: boolean }[];
  series: { dates: string[]; strategy: number[]; equalWeight: number[]; benchmark: number[] };
};
