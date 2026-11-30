"use client";

import { Loader2, RotateCcw, Save } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";

import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import type { Messages } from "@/i18n/merge";
import { usePermission } from "@/lib/permissions";

import { systemConfigApi, useAllOverrides, useLanguageMutation, useLanguages } from "../api";
import { flattenMessages, loadBundledMessages, overrideProblem } from "../messages";
import type { Language, TranslationOverride } from "../schemas";

const PAGE = 25;

function useBundle(locale: string | null): Messages | null | undefined {
  const [bundle, setBundle] = useState<{ locale: string; messages: Messages | null } | null>(null);
  useEffect(() => {
    if (!locale) return;
    let cancelled = false;
    void loadBundledMessages(locale).then((messages) => {
      if (!cancelled) setBundle({ locale, messages });
    });
    return () => {
      cancelled = true;
    };
  }, [locale]);
  return bundle && bundle.locale === locale ? bundle.messages : undefined;
}

interface Row {
  key: string;
  source: string;
  bundled: string | null;
  override: TranslationOverride | null;
}

function TranslationRow({
  language,
  namespace,
  row,
}: {
  language: Language;
  namespace: string;
  row: Row;
}) {
  const t = useTranslations("systemConfig");
  const canEdit = usePermission("language", "edit");
  const [value, setValue] = useState(row.override?.value ?? "");
  useEffect(() => setValue(row.override?.value ?? ""), [row.override]);
  const save = useLanguageMutation((text: string) =>
    systemConfigApi.upsertOverride(language.id, { namespace, key: row.key, value: text }),
  );
  const revert = useLanguageMutation((id: number) =>
    systemConfigApi.deleteOverride(language.id, id),
  );
  const dirty = value !== (row.override?.value ?? "");
  const problem = dirty && value ? overrideProblem(row.source, value) : null;
  const id = `tr-${namespace}-${row.key}`;

  return (
    <li className="grid gap-2 border-b py-3 lg:grid-cols-[minmax(0,14rem)_minmax(0,1fr)_minmax(0,1fr)]">
      <div className="min-w-0">
        <code className="text-xs break-all" dir="ltr">
          {row.key}
        </code>
      </div>
      <div className="min-w-0 space-y-1 text-sm">
        <p>{row.source}</p>
        {row.bundled !== null && row.bundled !== row.source ? (
          <p className="text-muted-foreground" dir={language.is_rtl ? "rtl" : "ltr"}>
            {row.bundled}
          </p>
        ) : null}
      </div>
      <div className="min-w-0 space-y-1">
        <Label htmlFor={id} className="sr-only">
          {t("translation_for", { key: row.key })}
        </Label>
        <Textarea
          id={id}
          rows={1}
          className="min-h-9"
          dir={language.is_rtl ? "rtl" : "ltr"}
          placeholder={row.bundled ?? row.source}
          value={value}
          disabled={!canEdit}
          aria-invalid={problem !== null}
          onChange={(event) => setValue(event.target.value)}
        />
        {problem ? (
          <p role="alert" className="text-xs text-destructive">
            {t(`override_${problem.problem}`, { names: (problem.names ?? []).join(", ") })}
          </p>
        ) : null}
        {canEdit ? (
          <div className="flex gap-2">
            <Button
              type="button"
              size="xs"
              disabled={!dirty || !value.trim() || problem !== null || save.isPending}
              onClick={() => save.mutate(value, { onSuccess: () => toast.success(t("saved")) })}
            >
              {save.isPending ? (
                <Loader2 className="animate-spin" aria-hidden />
              ) : (
                <Save aria-hidden />
              )}
              {t("save")}
            </Button>
            {row.override ? (
              <Button
                type="button"
                size="xs"
                variant="ghost"
                disabled={revert.isPending}
                onClick={() =>
                  row.override &&
                  revert.mutate(row.override.id, { onSuccess: () => toast.success(t("reverted")) })
                }
              >
                <RotateCcw aria-hidden />
                {t("revert")}
              </Button>
            ) : null}
          </div>
        ) : null}
      </div>
    </li>
  );
}

export function TranslationsEditor() {
  const t = useTranslations("systemConfig");
  const languages = useLanguages({ page: 1, size: 200, sort: "code" });
  const [languageId, setLanguageId] = useState<number | null>(null);
  const language = languages.data?.items.find((l) => l.id === languageId) ?? null;
  useEffect(() => {
    if (languageId === null && languages.data?.items.length) {
      const first = languages.data.items.find((l) => l.code !== "en") ?? languages.data.items[0];
      setLanguageId(first?.id ?? null);
    }
  }, [languageId, languages.data]);
  const english = useBundle("en");
  const bundle = useBundle(language?.code ?? null);
  const overrides = useAllOverrides(languageId);
  const [namespace, setNamespace] = useState("common");
  const [search, setSearch] = useState("");
  const [onlyOverridden, setOnlyOverridden] = useState(false);
  const [page, setPage] = useState(1);

  const namespaces = useMemo(() => (english ? Object.keys(english).sort() : []), [english]);
  const rows = useMemo<Row[]>(() => {
    const ns = english?.[namespace];
    if (!ns || typeof ns === "string") return [];
    const source = flattenMessages(ns);
    const bundledNs = bundle?.[namespace];
    const bundled = bundledNs && typeof bundledNs !== "string" ? flattenMessages(bundledNs) : {};
    const byKey = new Map(
      (overrides.data ?? []).filter((o) => o.namespace === namespace).map((o) => [o.key, o]),
    );
    const term = search.trim().toLowerCase();
    return Object.entries(source)
      .map(([key, text]) => ({
        key,
        source: text,
        bundled: bundled[key] ?? null,
        override: byKey.get(key) ?? null,
      }))
      .filter((row) => !onlyOverridden || row.override !== null)
      .filter(
        (row) =>
          !term ||
          row.key.toLowerCase().includes(term) ||
          row.source.toLowerCase().includes(term) ||
          (row.override?.value.toLowerCase().includes(term) ?? false),
      );
  }, [english, bundle, overrides.data, namespace, search, onlyOverridden]);
  const pages = Math.max(1, Math.ceil(rows.length / PAGE));
  const visible = rows.slice((page - 1) * PAGE, page * PAGE);
  useEffect(() => setPage(1), [namespace, search, onlyOverridden, languageId]);

  if (languages.isPending || english === undefined) return <Skeleton className="h-96 w-full" />;
  if (languages.isError)
    return <ErrorState error={languages.error} onRetry={() => void languages.refetch()} />;

  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">{t("translations_description")}</p>
      <div className="flex flex-wrap items-end gap-3">
        <div className="space-y-1">
          <Label htmlFor="tr-language">{t("language")}</Label>
          <Select
            value={languageId === null ? "" : String(languageId)}
            onValueChange={(value) => setLanguageId(Number(value))}
          >
            <SelectTrigger id="tr-language" className="w-48">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {(languages.data?.items ?? []).map((l) => (
                <SelectItem key={l.id} value={String(l.id)}>
                  {l.native_name ?? l.name} ({l.code})
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="space-y-1">
          <Label htmlFor="tr-namespace">{t("namespace")}</Label>
          <Select value={namespace} onValueChange={setNamespace}>
            <SelectTrigger id="tr-namespace" className="w-48">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {namespaces.map((ns) => (
                <SelectItem key={ns} value={ns}>
                  {ns}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="min-w-48 flex-1 space-y-1">
          <Label htmlFor="tr-search">{t("search_keys")}</Label>
          <Input
            id="tr-search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
        </div>
        <label className="flex items-center gap-2 pb-2 text-sm">
          <Checkbox
            checked={onlyOverridden}
            onCheckedChange={(v) => setOnlyOverridden(v === true)}
          />
          {t("only_overridden")}
        </label>
      </div>
      {!language ? (
        <EmptyState title={t("choose_language")} />
      ) : overrides.isError ? (
        <ErrorState error={overrides.error} onRetry={() => void overrides.refetch()} />
      ) : overrides.isPending ? (
        <Skeleton className="h-64 w-full" />
      ) : visible.length === 0 ? (
        <EmptyState title={t("no_keys")} />
      ) : (
        <>
          <ul aria-label={t("translations")}>
            {visible.map((row) => (
              <TranslationRow
                key={`${language.id}-${namespace}-${row.key}`}
                language={language}
                namespace={namespace}
                row={row}
              />
            ))}
          </ul>
          <div className="flex items-center justify-between text-sm">
            <span className="text-muted-foreground">{t("keys_count", { count: rows.length })}</span>
            <div className="flex items-center gap-2">
              <Button
                variant="outline"
                size="sm"
                disabled={page <= 1}
                onClick={() => setPage(page - 1)}
              >
                {t("previous")}
              </Button>
              <span>{t("page_of", { page, pages })}</span>
              <Button
                variant="outline"
                size="sm"
                disabled={page >= pages}
                onClick={() => setPage(page + 1)}
              >
                {t("next")}
              </Button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
