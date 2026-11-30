/**
 * Display-currency conversion helpers (mirror `convert_from_base` in
 * apps/backend/app/modules/system_config/currencies.py).
 *
 * Amounts are always stored and sent in the school's base currency; these helpers only turn
 * a base amount into another currency *for display*, using exact decimal arithmetic (BigInt)
 * and half-up rounding, never floats.
 */

const DECIMAL_RE = /^(-)?(\d+)(?:\.(\d+))?$/;

interface Scaled {
  value: bigint;
  scale: number;
}

function parseDecimal(raw: string): Scaled | null {
  const match = DECIMAL_RE.exec(raw.trim());
  if (!match) return null;
  const [, sign, whole, fraction = ""] = match;
  const value = BigInt(`${whole}${fraction}`);
  return { value: sign ? -value : value, scale: fraction.length };
}

/** `amount * rate`, rounded half-up (away from zero) to `places` decimals; null if invalid. */
export function convertFromBase(
  amount: string,
  rate: string,
  places: number | null | undefined,
): string | null {
  const a = parseDecimal(amount);
  const r = parseDecimal(rate);
  if (!a || !r || places === null || places === undefined || places < 0 || places > 8) return null;
  const product = a.value * r.value;
  const scale = a.scale + r.scale;
  const negative = product < 0n;
  let magnitude = negative ? -product : product;
  if (scale > places) {
    const divisor = 10n ** BigInt(scale - places);
    const remainder = magnitude % divisor;
    magnitude /= divisor;
    if (remainder * 2n >= divisor) magnitude += 1n;
  } else {
    magnitude *= 10n ** BigInt(places - scale);
  }
  const digits = magnitude.toString().padStart(places + 1, "0");
  const whole = places > 0 ? digits.slice(0, -places) : digits;
  const fraction = places > 0 ? `.${digits.slice(-places)}` : "";
  return `${negative && magnitude !== 0n ? "-" : ""}${whole}${fraction}`;
}

/** "€91.23" / "91.23 kr" for a converted amount. */
export function formatConverted(
  value: string,
  symbol: string,
  position: "before" | "after",
): string {
  return position === "after" ? `${value} ${symbol}` : `${symbol}${value}`;
}
