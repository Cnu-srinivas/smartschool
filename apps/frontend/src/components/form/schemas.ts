import { z } from "zod";

/** Decimal string with up to 2 decimals ("1250.00"). Use with <MoneyField>. */
export const moneySchema = z
  .string()
  .trim()
  .min(1, "required")
  .regex(/^\d{1,10}(\.\d{1,2})?$/, "invalid_amount");

export const optionalMoneySchema = z.union([z.literal(""), moneySchema]);
