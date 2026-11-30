"use client";

import { ExternalLink } from "lucide-react";
import { useTranslations } from "next-intl";
import type { FieldPath, FieldValues, UseFormReturn } from "react-hook-form";

import { StatusBadge } from "@/components/status-badge";
import { FieldShell } from "@/components/form";
import { Button } from "@/components/ui/button";
import { FormControl, FormField } from "@/components/ui/form";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";

import {
  CONTENT_STATES,
  type CmsBannerState,
  type CmsContentState,
  type CmsMessage,
  type CmsPublishStatus,
} from "../schemas";

const STATE_TONES = {
  draft: "neutral",
  scheduled: "info",
  published: "success",
  expired: "warning",
} as const;

const BANNER_TONES = {
  active: "success",
  scheduled: "info",
  ended: "neutral",
  inactive: "neutral",
} as const;

/** Translated messages for the custom zod checks (see `CmsMessage`). */
export function useCmsMessages(): CmsMessage {
  const t = useTranslations("cms");
  return (key) => t(`errors.${key}`);
}

export function ContentStateBadge({ state }: { state: CmsContentState }) {
  const t = useTranslations("cms");
  return <StatusBadge status={state} label={t(`state.${state}`)} tone={STATE_TONES[state]} />;
}

export function BannerStateBadge({ state }: { state: CmsBannerState }) {
  const t = useTranslations("cms");
  return (
    <StatusBadge status={state} label={t(`banner_state.${state}`)} tone={BANNER_TONES[state]} />
  );
}

/** "State" filter for content lists. */
export function StateFilter({
  value,
  onChange,
}: {
  value: CmsContentState | "all";
  onChange: (value: CmsContentState | "all") => void;
}) {
  const t = useTranslations("cms");
  return (
    <Select value={value} onValueChange={(v) => onChange(v as CmsContentState | "all")}>
      <SelectTrigger className="w-full sm:w-44" aria-label={t("filter_state")}>
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        <SelectItem value="all">{t("all_states")}</SelectItem>
        {CONTENT_STATES.map((state) => (
          <SelectItem key={state} value={state}>
            {t(`state.${state}`)}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

interface DateTimeFieldProps<T extends FieldValues> {
  form: UseFormReturn<T>;
  name: FieldPath<T>;
  label: string;
  description?: string;
}

/** `<input type="datetime-local">` bound to a string field ("" = none). */
export function DateTimeField<T extends FieldValues>({
  form,
  name,
  label,
  description,
}: DateTimeFieldProps<T>) {
  return (
    <FormField
      control={form.control}
      name={name}
      render={({ field }) => (
        <FieldShell label={label} description={description}>
          <FormControl>
            <Input
              type="datetime-local"
              dir="ltr"
              name={field.name}
              ref={field.ref}
              onBlur={field.onBlur}
              value={(field.value as string | undefined) ?? ""}
              onChange={(e) => field.onChange(e.target.value)}
            />
          </FormControl>
        </FieldShell>
      )}
    />
  );
}

interface PublishFieldsProps<T extends FieldValues> {
  form: UseFormReturn<T>;
}

/** Status (draft / published) + publication date, shared by pages, news, events and albums. */
export function PublishFields<T extends FieldValues>({ form }: PublishFieldsProps<T>) {
  const t = useTranslations("cms");
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <FormField
        control={form.control}
        name={"status" as FieldPath<T>}
        render={({ field }) => (
          <FieldShell label={t("status")}>
            <Select
              value={field.value as CmsPublishStatus}
              onValueChange={(v) => field.onChange(v as CmsPublishStatus)}
            >
              <FormControl>
                <SelectTrigger className="w-full">
                  <SelectValue />
                </SelectTrigger>
              </FormControl>
              <SelectContent>
                <SelectItem value="draft">{t("status_draft")}</SelectItem>
                <SelectItem value="published">{t("status_published")}</SelectItem>
              </SelectContent>
            </Select>
          </FieldShell>
        )}
      />
      <DateTimeField
        form={form}
        name={"publish_at" as FieldPath<T>}
        label={t("publish_at")}
        description={t("publish_at_hint")}
      />
    </div>
  );
}

/** "View on site" link for published content. */
export function ViewOnSite({ path, state }: { path: string; state: CmsContentState }) {
  const t = useTranslations("cms");
  if (state !== "published") return null;
  return (
    <Button asChild variant="ghost" size="sm">
      <a href={path} target="_blank" rel="noopener noreferrer">
        <ExternalLink aria-hidden />
        {t("view_on_site")}
      </a>
    </Button>
  );
}
