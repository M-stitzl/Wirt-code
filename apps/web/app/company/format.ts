export const MISSING = "–";

export const money = (value: number | null | undefined, currency: string, digits = 1) =>
  value == null
    ? MISSING
    : new Intl.NumberFormat("en-US", {
        style: "currency", currency, notation: "compact", minimumFractionDigits: digits, maximumFractionDigits: digits,
      }).format(value);

export const price = (value: number | null | undefined, currency: string) =>
  value == null
    ? MISSING
    : new Intl.NumberFormat("en-US", { style: "currency", currency, minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(value);

export const decimal = (value: number | null | undefined, digits = 2) =>
  value == null
    ? MISSING
    : value.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });

/** Anteil (0.45) als Prozentwert. */
export const percent = (value: number | null | undefined) =>
  value == null ? MISSING : `${decimal(value * 100, 1)}%`;

export const signedPercent = (value: number, digits = 1) =>
  `${value >= 0 ? "▲ +" : "▼ -"}${decimal(Math.abs(value) * 100, digits)}%`;

export const tone = (value: number) => (value >= 0 ? "up" : "down");

export const day = (iso: string) =>
  new Date(iso).toLocaleDateString("en-US", { timeZone: "UTC", year: "numeric", month: "short", day: "numeric" });

export const moment = (iso: string) =>
  `${new Date(iso).toLocaleString("en-US", { timeZone: "UTC", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false })} UTC`;
