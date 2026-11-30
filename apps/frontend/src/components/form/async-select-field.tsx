"use client";

import { useQuery } from "@tanstack/react-query";
import { Check, ChevronsUpDown, Loader2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import type { FieldPath, FieldValues } from "react-hook-form";

import { Button } from "@/components/ui/button";
import {
  Command,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
} from "@/components/ui/command";
import { FormControl, FormField } from "@/components/ui/form";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { api } from "@/lib/api-client";
import type { Page, QueryParams } from "@/lib/api-types";
import { useDebouncedValue } from "@/lib/use-debounced-value";
import { cn } from "@/lib/utils";

import { FieldShell, type BaseFieldProps } from "./field-shell";

export interface AsyncOption {
  value: number | string;
  label: string;
  description?: string;
}

interface AsyncComboboxProps<TItem> {
  /** List endpoint returning Page<TItem>; searched with `?q=`. */
  endpoint: string;
  toOption: (item: TItem) => AsyncOption;
  /** Extra query params (filters). */
  params?: QueryParams;
  value: number | string | null | undefined;
  onChange: (value: number | string | null, option: AsyncOption | null) => void;
  /** Label for the current value when it is not in the first page of results (edit forms). */
  initialOption?: AsyncOption | null;
  placeholder?: string;
  disabled?: boolean;
  id?: string;
  "aria-label"?: string;
  "aria-describedby"?: string;
  "aria-invalid"?: boolean;
}

/** Searchable single-select backed by a paginated endpoint. */
export function AsyncCombobox<TItem>({
  endpoint,
  toOption,
  params,
  value,
  onChange,
  initialOption = null,
  placeholder,
  disabled,
  ...aria
}: AsyncComboboxProps<TItem>) {
  const t = useTranslations("form");
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const [picked, setPicked] = useState<AsyncOption | null>(initialOption);
  const q = useDebouncedValue(search, 250);

  const query = useQuery({
    queryKey: ["async-select", endpoint, params ?? {}, q],
    queryFn: ({ signal }) =>
      api.get<Page<TItem>>(endpoint, { query: { ...params, q, size: 20 }, signal }),
    enabled: open,
    staleTime: 60_000,
  });
  const options = (query.data?.items ?? []).map(toOption);
  const selected =
    options.find((o) => o.value === value) ?? (picked && picked.value === value ? picked : null);

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button
          type="button"
          variant="outline"
          role="combobox"
          aria-expanded={open}
          disabled={disabled}
          className={cn("w-full justify-between font-normal", !selected && "text-muted-foreground")}
          {...aria}
        >
          <span className="truncate">
            {selected?.label ?? placeholder ?? t("select_placeholder")}
          </span>
          <ChevronsUpDown className="opacity-50" aria-hidden />
        </Button>
      </PopoverTrigger>
      <PopoverContent className="w-(--radix-popover-trigger-width) p-0" align="start">
        <Command shouldFilter={false}>
          <CommandInput
            value={search}
            onValueChange={setSearch}
            placeholder={t("search_placeholder")}
          />
          <CommandList>
            {query.isFetching ? (
              <div className="flex items-center justify-center py-6" role="status">
                <Loader2 className="size-4 animate-spin" aria-hidden />
                <span className="sr-only">{t("loading")}</span>
              </div>
            ) : (
              <CommandEmpty>{query.isError ? t("load_failed") : t("no_results")}</CommandEmpty>
            )}
            <CommandGroup>
              {options.map((option) => (
                <CommandItem
                  key={String(option.value)}
                  value={String(option.value)}
                  onSelect={() => {
                    const same = option.value === value;
                    setPicked(same ? null : option);
                    onChange(same ? null : option.value, same ? null : option);
                    setOpen(false);
                  }}
                >
                  <Check
                    className={cn(option.value === value ? "opacity-100" : "opacity-0")}
                    aria-hidden
                  />
                  <div className="min-w-0">
                    <p className="truncate">{option.label}</p>
                    {option.description ? (
                      <p className="truncate text-xs text-muted-foreground">{option.description}</p>
                    ) : null}
                  </div>
                </CommandItem>
              ))}
            </CommandGroup>
          </CommandList>
        </Command>
      </PopoverContent>
    </Popover>
  );
}

type AsyncSelectFieldProps<T extends FieldValues, N extends FieldPath<T>, TItem> = BaseFieldProps<
  T,
  N
> &
  Pick<
    AsyncComboboxProps<TItem>,
    "endpoint" | "toOption" | "params" | "initialOption" | "placeholder"
  >;

export function AsyncSelectField<T extends FieldValues, N extends FieldPath<T>, TItem>({
  control,
  name,
  label,
  description,
  required,
  disabled,
  className,
  ...comboProps
}: AsyncSelectFieldProps<T, N, TItem>) {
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
            <AsyncCombobox<TItem>
              {...comboProps}
              value={field.value as number | string | null | undefined}
              onChange={(value) => field.onChange(value)}
              disabled={disabled}
              aria-invalid={Boolean(fieldState.error)}
            />
          </FormControl>
        </FieldShell>
      )}
    />
  );
}
