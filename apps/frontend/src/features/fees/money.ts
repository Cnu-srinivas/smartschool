/**
 * Exact decimal arithmetic for money strings ("1250.00") using integer cents (BigInt).
 * Used only for live UI hints (e.g. the allocation total); the server recomputes everything.
 */

const MONEY_RE = /^-?\d+(\.\d{1,2})?$/;

export function isMoney(value: string): boolean {
  return MONEY_RE.test(value.trim());
}

export function toCents(value: string | null | undefined): bigint {
  const raw = (value ?? "").trim();
  if (!raw || !isMoney(raw)) return 0n;
  const negative = raw.startsWith("-");
  const [whole, frac = ""] = raw.replace("-", "").split(".");
  const cents = BigInt(whole || "0") * 100n + BigInt((frac + "00").slice(0, 2));
  return negative ? -cents : cents;
}

export function fromCents(cents: bigint): string {
  const negative = cents < 0n;
  const abs = negative ? -cents : cents;
  const whole = abs / 100n;
  const frac = (abs % 100n).toString().padStart(2, "0");
  return `${negative ? "-" : ""}${whole.toString()}.${frac}`;
}

export function addMoney(...values: (string | null | undefined)[]): string {
  return fromCents(values.reduce<bigint>((sum, v) => sum + toCents(v), 0n));
}

export function subMoney(a: string, b: string): string {
  return fromCents(toCents(a) - toCents(b));
}

export function compareMoney(a: string, b: string): number {
  const diff = toCents(a) - toCents(b);
  return diff === 0n ? 0 : diff > 0n ? 1 : -1;
}

export function isPositive(value: string | null | undefined): boolean {
  return toCents(value) > 0n;
}
