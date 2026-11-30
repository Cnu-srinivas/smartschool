"use client";

import { Loader2 } from "lucide-react";
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";
import type { FieldValues, SubmitHandler, UseFormReturn } from "react-hook-form";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Form } from "@/components/ui/form";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetFooter,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { cn } from "@/lib/utils";

interface EntityFormProps<T extends FieldValues> {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: ReactNode;
  description?: ReactNode;
  form: UseFormReturn<T>;
  onSubmit: SubmitHandler<T>;
  pending?: boolean;
  submitLabel?: string;
  children: ReactNode;
  className?: string;
  /** false = cannot be closed without submitting (forced flows). */
  dismissible?: boolean;
}

function FormActions({
  pending,
  submitLabel,
  onCancel,
}: {
  pending: boolean;
  submitLabel?: string;
  onCancel?: () => void;
}) {
  const t = useTranslations("common");
  return (
    <>
      {onCancel ? (
        <Button type="button" variant="outline" onClick={onCancel} disabled={pending}>
          {t("cancel")}
        </Button>
      ) : null}
      <Button type="submit" disabled={pending}>
        {pending ? <Loader2 className="animate-spin" data-icon="inline-start" aria-hidden /> : null}
        {submitLabel ?? t("save")}
      </Button>
    </>
  );
}

/**
 * Create/edit dialog for small entities. The parent owns the form (useForm + zod
 * resolver) and calls `form.reset(values)` before opening, so the same dialog serves
 * both "create" and "edit".
 */
export function EntityFormDialog<T extends FieldValues>({
  open,
  onOpenChange,
  title,
  description,
  form,
  onSubmit,
  pending = false,
  submitLabel,
  children,
  className,
  dismissible = true,
}: EntityFormProps<T>) {
  return (
    <Dialog open={open} onOpenChange={(next) => dismissible && !pending && onOpenChange(next)}>
      <DialogContent
        className={cn("sm:max-w-lg", className)}
        showCloseButton={dismissible}
        onEscapeKeyDown={(event) => !dismissible && event.preventDefault()}
        onInteractOutside={(event) => !dismissible && event.preventDefault()}
      >
        <Form {...form}>
          <form onSubmit={form.handleSubmit(onSubmit)} noValidate className="grid gap-4">
            <DialogHeader>
              <DialogTitle>{title}</DialogTitle>
              {description ? <DialogDescription>{description}</DialogDescription> : null}
            </DialogHeader>
            <div className="grid max-h-[65vh] gap-4 overflow-y-auto px-0.5">{children}</div>
            <DialogFooter>
              <FormActions
                pending={pending}
                submitLabel={submitLabel}
                onCancel={dismissible ? () => onOpenChange(false) : undefined}
              />
            </DialogFooter>
          </form>
        </Form>
      </DialogContent>
    </Dialog>
  );
}

/** Same contract as EntityFormDialog, for larger forms (slides in from the inline-end). */
export function EntityFormSheet<T extends FieldValues>({
  open,
  onOpenChange,
  title,
  description,
  form,
  onSubmit,
  pending = false,
  submitLabel,
  children,
  className,
}: EntityFormProps<T>) {
  return (
    <Sheet open={open} onOpenChange={(next) => !pending && onOpenChange(next)}>
      <SheetContent className={cn("w-full sm:max-w-xl", className)}>
        <Form {...form}>
          <form onSubmit={form.handleSubmit(onSubmit)} noValidate className="flex h-full flex-col">
            <SheetHeader>
              <SheetTitle>{title}</SheetTitle>
              {description ? <SheetDescription>{description}</SheetDescription> : null}
            </SheetHeader>
            <div className="grid flex-1 gap-4 overflow-y-auto px-4">{children}</div>
            <SheetFooter className="flex-row justify-end">
              <FormActions
                pending={pending}
                submitLabel={submitLabel}
                onCancel={() => onOpenChange(false)}
              />
            </SheetFooter>
          </form>
        </Form>
      </SheetContent>
    </Sheet>
  );
}
