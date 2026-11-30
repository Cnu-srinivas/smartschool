"use client";

import type { ComponentProps, HTMLInputTypeAttribute } from "react";
import type { FieldPath, FieldValues } from "react-hook-form";

import {
  FormControl,
  FormDescription,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from "@/components/ui/form";
import { Input } from "@/components/ui/input";
import {
  InputGroup,
  InputGroupAddon,
  InputGroupInput,
  InputGroupText,
} from "@/components/ui/input-group";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { usePublicSettings } from "@/features/settings/api";
import { cn } from "@/lib/utils";

import { FieldShell, RequiredMark, type BaseFieldProps } from "./field-shell";

/* ----------------------------------- Text ----------------------------------- */

interface TextFieldProps<T extends FieldValues, N extends FieldPath<T>> extends BaseFieldProps<
  T,
  N
> {
  type?: HTMLInputTypeAttribute;
  placeholder?: string;
  autoComplete?: string;
  inputMode?: ComponentProps<"input">["inputMode"];
  dir?: "ltr" | "rtl" | "auto";
}

export function TextField<T extends FieldValues, N extends FieldPath<T>>({
  control,
  name,
  label,
  description,
  required,
  disabled,
  className,
  type = "text",
  ...inputProps
}: TextFieldProps<T, N>) {
  return (
    <FormField
      control={control}
      name={name}
      render={({ field }) => (
        <FieldShell
          label={label}
          description={description}
          required={required}
          className={className}
        >
          <FormControl>
            <Input
              {...inputProps}
              {...field}
              value={(field.value as string | null | undefined) ?? ""}
              type={type}
              disabled={disabled}
              aria-required={required}
            />
          </FormControl>
        </FieldShell>
      )}
    />
  );
}

/* ---------------------------------- Number ---------------------------------- */

interface NumberFieldProps<T extends FieldValues, N extends FieldPath<T>> extends BaseFieldProps<
  T,
  N
> {
  min?: number;
  max?: number;
  step?: number;
  placeholder?: string;
}

/** Stores `number | null` (empty input → null). */
export function NumberField<T extends FieldValues, N extends FieldPath<T>>({
  control,
  name,
  label,
  description,
  required,
  disabled,
  className,
  ...inputProps
}: NumberFieldProps<T, N>) {
  return (
    <FormField
      control={control}
      name={name}
      render={({ field }) => (
        <FieldShell
          label={label}
          description={description}
          required={required}
          className={className}
        >
          <FormControl>
            <Input
              {...inputProps}
              name={field.name}
              ref={field.ref}
              onBlur={field.onBlur}
              type="number"
              inputMode="numeric"
              dir="ltr"
              disabled={disabled}
              aria-required={required}
              value={field.value === null || field.value === undefined ? "" : String(field.value)}
              onChange={(event) => {
                const raw = event.target.value;
                field.onChange(raw === "" ? null : Number(raw));
              }}
            />
          </FormControl>
        </FieldShell>
      )}
    />
  );
}

/* ----------------------------------- Money ---------------------------------- */

const MONEY_INPUT_RE = /^\d*(\.\d{0,2})?$/;

/** Stores money as a decimal string ("1250.00"), never a float. Pair with `moneySchema`. */
export function MoneyField<T extends FieldValues, N extends FieldPath<T>>({
  control,
  name,
  label,
  description,
  required,
  disabled,
  className,
  placeholder = "0.00",
}: BaseFieldProps<T, N> & { placeholder?: string }) {
  const { data } = usePublicSettings();
  const symbol = data?.currency_symbol || data?.currency_code || "";
  return (
    <FormField
      control={control}
      name={name}
      render={({ field }) => (
        <FieldShell
          label={label}
          description={description}
          required={required}
          className={className}
        >
          <InputGroup dir="ltr">
            {symbol ? (
              <InputGroupAddon>
                <InputGroupText>{symbol}</InputGroupText>
              </InputGroupAddon>
            ) : null}
            <FormControl>
              <InputGroupInput
                name={field.name}
                ref={field.ref}
                inputMode="decimal"
                placeholder={placeholder}
                disabled={disabled}
                aria-required={required}
                className="tabular-nums"
                value={(field.value as string | null | undefined) ?? ""}
                onChange={(event) => {
                  const raw = event.target.value.replace(/,/g, "");
                  if (MONEY_INPUT_RE.test(raw)) field.onChange(raw);
                }}
                onBlur={() => {
                  const raw = (field.value as string | null | undefined) ?? "";
                  if (raw !== "" && !Number.isNaN(Number(raw)))
                    field.onChange(Number(raw).toFixed(2));
                  field.onBlur();
                }}
              />
            </FormControl>
          </InputGroup>
        </FieldShell>
      )}
    />
  );
}

/* --------------------------------- Textarea --------------------------------- */

export function TextareaField<T extends FieldValues, N extends FieldPath<T>>({
  control,
  name,
  label,
  description,
  required,
  disabled,
  className,
  rows = 3,
  placeholder,
}: BaseFieldProps<T, N> & { rows?: number; placeholder?: string }) {
  return (
    <FormField
      control={control}
      name={name}
      render={({ field }) => (
        <FieldShell
          label={label}
          description={description}
          required={required}
          className={className}
        >
          <FormControl>
            <Textarea
              {...field}
              value={(field.value as string | null | undefined) ?? ""}
              rows={rows}
              placeholder={placeholder}
              disabled={disabled}
              aria-required={required}
            />
          </FormControl>
        </FieldShell>
      )}
    />
  );
}

/* ---------------------------------- Select ---------------------------------- */

export interface SelectOption {
  value: string;
  label: string;
  disabled?: boolean;
}

interface SelectFieldProps<T extends FieldValues, N extends FieldPath<T>> extends BaseFieldProps<
  T,
  N
> {
  options: readonly SelectOption[];
  placeholder?: string;
  /** Store the value as a number (ids). */
  numeric?: boolean;
}

export function SelectField<T extends FieldValues, N extends FieldPath<T>>({
  control,
  name,
  label,
  description,
  required,
  disabled,
  className,
  options,
  placeholder,
  numeric = false,
}: SelectFieldProps<T, N>) {
  return (
    <FormField
      control={control}
      name={name}
      render={({ field }) => (
        <FieldShell
          label={label}
          description={description}
          required={required}
          className={className}
        >
          <Select
            name={field.name}
            disabled={disabled}
            value={field.value === null || field.value === undefined ? "" : String(field.value)}
            onValueChange={(value) => field.onChange(numeric ? Number(value) : value)}
          >
            <FormControl>
              <SelectTrigger
                className="w-full"
                onBlur={field.onBlur}
                ref={field.ref}
                aria-required={required}
              >
                <SelectValue placeholder={placeholder} />
              </SelectTrigger>
            </FormControl>
            <SelectContent>
              {options.map((option) => (
                <SelectItem key={option.value} value={option.value} disabled={option.disabled}>
                  {option.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </FieldShell>
      )}
    />
  );
}

/* -------------------------------- Switch / Checkbox -------------------------------- */

export function SwitchField<T extends FieldValues, N extends FieldPath<T>>({
  control,
  name,
  label,
  description,
  required,
  disabled,
  className,
}: BaseFieldProps<T, N>) {
  return (
    <FormField
      control={control}
      name={name}
      render={({ field }) => (
        <FormItem
          className={cn(
            "flex flex-row items-center justify-between gap-4 rounded-lg border p-3",
            className,
          )}
        >
          <div className="space-y-0.5">
            <FormLabel>
              {label}
              {required ? <RequiredMark /> : null}
            </FormLabel>
            {description ? <FormDescription>{description}</FormDescription> : null}
            <FormMessage />
          </div>
          <FormControl>
            <Switch
              name={field.name}
              ref={field.ref}
              onBlur={field.onBlur}
              checked={Boolean(field.value)}
              onCheckedChange={field.onChange}
              disabled={disabled}
            />
          </FormControl>
        </FormItem>
      )}
    />
  );
}

export function CheckboxField<T extends FieldValues, N extends FieldPath<T>>({
  control,
  name,
  label,
  description,
  disabled,
  className,
}: BaseFieldProps<T, N>) {
  return (
    <FormField
      control={control}
      name={name}
      render={({ field }) => (
        <FormItem className={cn("flex flex-row items-start gap-3", className)}>
          <FormControl>
            <Checkbox
              name={field.name}
              ref={field.ref}
              onBlur={field.onBlur}
              checked={Boolean(field.value)}
              onCheckedChange={(checked) => field.onChange(checked === true)}
              disabled={disabled}
            />
          </FormControl>
          <div className="space-y-1 leading-none">
            <FormLabel>{label}</FormLabel>
            {description ? <FormDescription>{description}</FormDescription> : null}
            <FormMessage />
          </div>
        </FormItem>
      )}
    />
  );
}
