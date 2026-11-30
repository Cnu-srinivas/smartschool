"use client";

import { CalendarIcon, X } from "lucide-react";
import { parseISO, isValid } from "date-fns";
import { useTranslations } from "next-intl";
import { useState } from "react";
import type { FieldPath, FieldValues } from "react-hook-form";

import { Button } from "@/components/ui/button";
import { Calendar } from "@/components/ui/calendar";
import { FormControl, FormField } from "@/components/ui/form";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { toIsoDate } from "@/lib/format";
import { useFormatters } from "@/lib/use-formatters";
import { cn } from "@/lib/utils";

import { FieldShell, type BaseFieldProps } from "./field-shell";

interface DatePickerProps {
  /** ISO date "yyyy-MM-dd" or "" / null. */
  value: string | null | undefined;
  onChange: (value: string | null) => void;
  placeholder?: string;
  disabled?: boolean;
  clearable?: boolean;
  id?: string;
  className?: string;
  "aria-describedby"?: string;
  "aria-invalid"?: boolean;
}

/** Standalone date picker (also used in table filters). Emits ISO dates. */
export function DatePicker({
  value,
  onChange,
  placeholder,
  disabled,
  clearable = true,
  className,
  ...aria
}: DatePickerProps) {
  const t = useTranslations("form");
  const { date } = useFormatters();
  const [open, setOpen] = useState(false);
  const parsed = value ? parseISO(value) : undefined;
  const selected = parsed && isValid(parsed) ? parsed : undefined;

  return (
    <div className={cn("relative flex items-center", className)}>
      <Popover open={open} onOpenChange={setOpen}>
        <PopoverTrigger asChild>
          <Button
            type="button"
            variant="outline"
            disabled={disabled}
            className={cn("w-full justify-start font-normal", !selected && "text-muted-foreground")}
            {...aria}
          >
            <CalendarIcon data-icon="inline-start" aria-hidden />
            {selected ? date(selected) : (placeholder ?? t("pick_date"))}
          </Button>
        </PopoverTrigger>
        <PopoverContent className="w-auto p-0" align="start">
          <Calendar
            mode="single"
            selected={selected}
            defaultMonth={selected}
            captionLayout="dropdown"
            onSelect={(day) => {
              onChange(day ? toIsoDate(day) : null);
              setOpen(false);
            }}
          />
        </PopoverContent>
      </Popover>
      {clearable && selected && !disabled ? (
        <Button
          type="button"
          variant="ghost"
          size="icon-xs"
          className="absolute end-1.5"
          onClick={() => onChange(null)}
          aria-label={t("clear_date")}
        >
          <X aria-hidden />
        </Button>
      ) : null}
    </div>
  );
}

/** Stores an ISO date string ("2025-06-01") or null. */
export function DateField<T extends FieldValues, N extends FieldPath<T>>({
  control,
  name,
  label,
  description,
  required,
  disabled,
  className,
  placeholder,
}: BaseFieldProps<T, N> & { placeholder?: string }) {
  return (
    <FormField
      control={control}
      name={name}
      render={({ field, fieldState }) => (
        <FieldShell
          label={label}
          description={description}
          required={required}
          className={className}
        >
          <FormControl>
            <DatePicker
              value={field.value as string | null | undefined}
              onChange={field.onChange}
              placeholder={placeholder}
              disabled={disabled}
              clearable={!required}
              aria-invalid={Boolean(fieldState.error)}
            />
          </FormControl>
        </FieldShell>
      )}
    />
  );
}
