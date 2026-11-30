"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Plus, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { AsyncCombobox, DateField, EntityFormSheet, TextField } from "@/components/form";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { RichTextField } from "@/features/communications/components/rich-text-editor";
import { useClassSectionOptions } from "@/features/homework/components/shared";
import { isApiError } from "@/lib/api-client";

import { downloadsApi, useDownloadsMutation, useRoleOptions } from "../api";
import {
  audienceKey,
  shareFormSchema,
  type AudienceInput,
  type AudienceKind,
  type Content,
  type ShareFormValues,
  type StudentOption,
} from "../schemas";

const KINDS: AudienceKind[] = ["all_students", "all_parents", "class_section", "student", "role"];

interface Labelled extends AudienceInput {
  label: string;
}

function today(): string {
  return new Date().toISOString().slice(0, 10);
}

/** Pick an audience kind and its target, then add it to the list. */
export function AudienceBuilder({
  value,
  onChange,
}: {
  value: Labelled[];
  onChange: (value: Labelled[]) => void;
}) {
  const t = useTranslations("downloads");
  const [kind, setKind] = useState<AudienceKind>("class_section");
  const [target, setTarget] = useState<{ id: number; label: string } | null>(null);
  const classSections = useClassSectionOptions();
  const roles = useRoleOptions(kind === "role");
  const needsTarget = kind === "class_section" || kind === "student" || kind === "role";

  const add = () => {
    const entry: Labelled = {
      kind,
      role_id: kind === "role" ? target?.id : null,
      class_section_id: kind === "class_section" ? target?.id : null,
      student_id: kind === "student" ? target?.id : null,
      label: needsTarget ? (target?.label ?? "") : t(`audience.${kind}`),
    };
    if (value.some((a) => audienceKey(a) === audienceKey(entry))) return;
    onChange([...value, entry]);
    setTarget(null);
  };

  return (
    <fieldset className="space-y-2">
      <legend className="text-sm font-medium">{t("audiences")}</legend>
      <div className="flex flex-wrap items-center gap-2">
        <Select
          value={kind}
          onValueChange={(v) => {
            setKind(v as AudienceKind);
            setTarget(null);
          }}
        >
          <SelectTrigger className="w-full sm:w-44" aria-label={t("audience_kind")}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {KINDS.map((k) => (
              <SelectItem key={k} value={k}>
                {t(`audience.${k}`)}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        {kind === "class_section" ? (
          <Select
            value={target ? String(target.id) : ""}
            onValueChange={(v) =>
              setTarget({
                id: Number(v),
                label: classSections.find((o) => o.value === v)?.label ?? v,
              })
            }
          >
            <SelectTrigger className="w-full sm:w-52" aria-label={t("class_section")}>
              <SelectValue placeholder={t("choose_class")} />
            </SelectTrigger>
            <SelectContent>
              {classSections.map((o) => (
                <SelectItem key={o.value} value={o.value}>
                  {o.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        ) : null}
        {kind === "role" ? (
          <Select
            value={target ? String(target.id) : ""}
            onValueChange={(v) =>
              setTarget({
                id: Number(v),
                label: roles.data?.find((r) => String(r.id) === v)?.name ?? v,
              })
            }
          >
            <SelectTrigger className="w-full sm:w-52" aria-label={t("role")}>
              <SelectValue placeholder={t("choose_role")} />
            </SelectTrigger>
            <SelectContent>
              {(roles.data ?? []).map((r) => (
                <SelectItem key={r.id} value={String(r.id)}>
                  {r.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        ) : null}
        {kind === "student" ? (
          <div className="w-full sm:w-64">
            <AsyncCombobox<StudentOption>
              endpoint="/downloads/audience-options/students"
              toOption={(s) => ({
                value: s.id,
                label: `${s.full_name} (${s.admission_no})`,
                description: s.class_section_label ?? undefined,
              })}
              value={target?.id ?? null}
              onChange={(v, option) =>
                setTarget(typeof v === "number" && option ? { id: v, label: option.label } : null)
              }
              placeholder={t("choose_student")}
              aria-label={t("student")}
            />
          </div>
        ) : null}
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={needsTarget && target === null}
          onClick={add}
        >
          <Plus aria-hidden />
          {t("add_audience")}
        </Button>
      </div>
      {value.length > 0 ? (
        <ul className="flex flex-wrap gap-1" aria-label={t("audiences")}>
          {value.map((a) => (
            <li key={audienceKey(a)}>
              <Badge variant="secondary" className="gap-1 pe-1">
                {needsLabel(a.kind) ? `${t(`audience.${a.kind}`)}: ${a.label}` : a.label}
                <button
                  type="button"
                  className="rounded-full p-0.5 hover:bg-muted"
                  aria-label={t("remove_audience", { name: a.label })}
                  onClick={() => onChange(value.filter((x) => audienceKey(x) !== audienceKey(a)))}
                >
                  <X className="size-3" aria-hidden />
                </button>
              </Badge>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-xs text-muted-foreground">{t("no_audiences")}</p>
      )}
    </fieldset>
  );
}

function needsLabel(kind: AudienceKind): boolean {
  return kind === "class_section" || kind === "student" || kind === "role";
}

/** Share contents with audiences for a date window. */
export function ShareSheet({
  open,
  initialContents,
  onOpenChange,
}: {
  open: boolean;
  initialContents: Content[];
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("downloads");
  const form = useForm<ShareFormValues>({
    resolver: zodResolver(shareFormSchema),
    defaultValues: { title: "", description: "", share_date: today(), valid_until: "" },
  });
  const [contents, setContents] = useState<{ id: number; title: string }[]>([]);
  const [audiences, setAudiences] = useState<Labelled[]>([]);
  const [error, setError] = useState<string | null>(null);
  const save = useDownloadsMutation(downloadsApi.createShare);

  useEffect(() => {
    if (!open) return;
    form.reset({
      title: initialContents.length === 1 ? (initialContents[0]?.title ?? "") : "",
      description: "",
      share_date: today(),
      valid_until: "",
    });
    setContents(initialContents.map((c) => ({ id: c.id, title: c.title })));
    setAudiences([]);
    setError(null);
  }, [open, initialContents, form]);

  return (
    <EntityFormSheet
      open={open}
      onOpenChange={onOpenChange}
      title={t("share_title")}
      description={t("share_description")}
      form={form}
      pending={save.isPending}
      submitLabel={t("share")}
      className="sm:max-w-2xl"
      onSubmit={(values) => {
        if (contents.length === 0) return setError(t("need_content"));
        if (audiences.length === 0) return setError(t("need_audience"));
        setError(null);
        save.mutate(
          {
            title: values.title.trim(),
            description: values.description || null,
            share_date: values.share_date,
            valid_until: values.valid_until || null,
            content_ids: contents.map((c) => c.id),
            audiences: audiences.map((a) => ({
              kind: a.kind,
              role_id: a.role_id ?? null,
              class_section_id: a.class_section_id ?? null,
              student_id: a.student_id ?? null,
            })),
          },
          {
            onSuccess: () => {
              toast.success(t("shared"));
              onOpenChange(false);
            },
            onError: (e) => {
              if (isApiError(e)) setError(e.message);
            },
          },
        );
      }}
    >
      <TextField control={form.control} name="title" label={t("title")} required />
      <RichTextField control={form.control} name="description" label={t("description")} />
      <div className="grid gap-4 sm:grid-cols-2">
        <DateField control={form.control} name="share_date" label={t("share_date")} required />
        <DateField
          control={form.control}
          name="valid_until"
          label={t("valid_until")}
          description={t("valid_until_hint")}
        />
      </div>
      <fieldset className="space-y-2">
        <legend className="text-sm font-medium">{t("contents")}</legend>
        <AsyncCombobox<Content>
          endpoint="/downloads/contents"
          toOption={(c) => ({ value: c.id, label: c.title, description: c.content_type.name })}
          value={null}
          onChange={(v, option) => {
            if (typeof v === "number" && option && !contents.some((c) => c.id === v))
              setContents([...contents, { id: v, title: option.label }]);
          }}
          placeholder={t("add_content")}
          aria-label={t("add_content")}
        />
        <ul className="flex flex-wrap gap-1">
          {contents.map((c) => (
            <li key={c.id}>
              <Badge variant="outline" className="gap-1 pe-1">
                {c.title}
                <button
                  type="button"
                  className="rounded-full p-0.5 hover:bg-muted"
                  aria-label={t("remove_content", { name: c.title })}
                  onClick={() => setContents(contents.filter((x) => x.id !== c.id))}
                >
                  <X className="size-3" aria-hidden />
                </button>
              </Badge>
            </li>
          ))}
        </ul>
      </fieldset>
      <AudienceBuilder value={audiences} onChange={setAudiences} />
      {error ? (
        <p className="text-sm text-destructive" role="alert">
          {error}
        </p>
      ) : null}
    </EntityFormSheet>
  );
}
