"use client";

import { useLocale } from "next-intl";
import { useCallback, useMemo } from "react";

import { usePublicSettings } from "@/features/settings/api";
import { toDateFnsPattern } from "@/features/settings/schemas";
import {
  DEFAULT_CURRENCY,
  DEFAULT_DATE_FORMAT,
  formatDate,
  formatDateTime,
  formatMoney,
} from "@/lib/format";

/** Money/date formatters bound to the school's settings and the UI locale. */
export function useFormatters() {
  const locale = useLocale();
  const { data } = usePublicSettings();
  const currency = data?.currency_code ?? DEFAULT_CURRENCY;
  const symbol = data?.currency_symbol ?? null;
  const placement = data?.currency_position ?? "before";
  const datePattern = data?.date_format ? toDateFnsPattern(data.date_format) : DEFAULT_DATE_FORMAT;

  const money = useCallback(
    (value: string | number | null | undefined) =>
      formatMoney(value, { currency, locale, symbol, symbolPlacement: placement }),
    [currency, locale, symbol, placement],
  );
  const date = useCallback(
    (value: string | Date | null | undefined) => formatDate(value, datePattern),
    [datePattern],
  );
  const dateTime = useCallback(
    (value: string | Date | null | undefined) => formatDateTime(value, datePattern),
    [datePattern],
  );

  return useMemo(
    () => ({ money, date, dateTime, datePattern, currency }),
    [money, date, dateTime, datePattern, currency],
  );
}
