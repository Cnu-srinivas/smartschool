"use client";

import type { ReactNode } from "react";
import type { Control, FieldPath, FieldValues } from "react-hook-form";

import { FormDescription, FormItem, FormLabel, FormMessage } from "@/components/ui/form";
import { cn } from "@/lib/utils";

/** Props shared by every react-hook-form bound field helper. */
export interface BaseFieldProps<TValues extends FieldValues, TName extends FieldPath<TValues>> {
  control: Control<TValues>;
  name: TName;
  label: ReactNode;
  description?: ReactNode;
  /** Visual marker + aria-required; validation itself lives in the zod schema. */
  required?: boolean;
  disabled?: boolean;
  className?: string;
}

export function RequiredMark() {
  return (
    <span className="text-destructive" aria-hidden>
      *
    </span>
  );
}

interface FieldShellProps {
  label: ReactNode;
  description?: ReactNode;
  required?: boolean;
  className?: string;
  children: ReactNode;
}

/** Label + control + description + message layout used by all field helpers. */
export function FieldShell({ label, description, required, className, children }: FieldShellProps) {
  return (
    <FormItem className={cn(className)}>
      <FormLabel>
        {label}
        {required ? <RequiredMark /> : null}
      </FormLabel>
      {children}
      {description ? <FormDescription>{description}</FormDescription> : null}
      <FormMessage />
    </FormItem>
  );
}
