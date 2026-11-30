"use client";

import { Loader2, Plus, Search, Users, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useId, useMemo, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { useDebouncedValue } from "@/lib/use-debounced-value";

import {
  useClassSectionOptions,
  usePeopleSearch,
  usePreviewAudience,
  useRoleOptions,
} from "../api";
import {
  audienceToApi,
  isAudienceEmpty,
  type Audience,
  type ClassSectionOption,
  type ClassTarget,
  type IndividualRef,
} from "../schemas";

interface AudienceBuilderProps {
  value: Audience;
  onChange: (value: Audience) => void;
  disabled?: boolean;
}

function toggle<T>(list: readonly T[], item: T, on: boolean): T[] {
  const without = list.filter((x) => x !== item);
  return on ? [...without, item] : without;
}

function CheckRow({
  checked,
  onCheckedChange,
  label,
  description,
  disabled,
}: {
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
  label: string;
  description?: string;
  disabled?: boolean;
}) {
  const id = useId();
  return (
    <div className="flex items-start gap-2">
      <Checkbox
        id={id}
        checked={checked}
        onCheckedChange={(v) => onCheckedChange(v === true)}
        disabled={disabled}
      />
      <div className="grid gap-0.5 leading-none">
        <Label htmlFor={id} className="font-normal">
          {label}
        </Label>
        {description ? <p className="text-xs text-muted-foreground">{description}</p> : null}
      </div>
    </div>
  );
}

/** Roles, whole-school groups, class-sections and individual people. */
export function AudienceBuilder({ value, onChange, disabled }: AudienceBuilderProps) {
  const t = useTranslations("communications");
  const roles = useRoleOptions();
  const sections = useClassSectionOptions();
  const preview = usePreviewAudience();
  const [search, setSearch] = useState("");
  const q = useDebouncedValue(search, 300);
  const people = usePeopleSearch(q);
  const set = (patch: Partial<Audience>) => {
    preview.reset();
    onChange({ ...value, ...patch });
  };

  const byClass = useMemo(() => {
    const groups = new Map<number, { name: string; sections: ClassSectionOption[] }>();
    for (const cs of sections.data ?? []) {
      const group = groups.get(cs.class_id) ?? { name: cs.class_name, sections: [] };
      group.sections.push(cs);
      groups.set(cs.class_id, group);
    }
    return [...groups.entries()];
  }, [sections.data]);

  const isPicked = (ref: IndividualRef) =>
    value.individuals.some((p) => p.type === ref.type && p.id === ref.id);

  return (
    <div className="grid gap-6" aria-label={t("audience")} role="group">
      <fieldset className="grid gap-2" disabled={disabled}>
        <legend className="mb-1 text-sm font-medium">{t("audience_groups")}</legend>
        <CheckRow
          label={t("all_students")}
          checked={value.all_students}
          onCheckedChange={(on) => set({ all_students: on })}
        />
        <CheckRow
          label={t("all_guardians")}
          checked={value.all_guardians}
          onCheckedChange={(on) => set({ all_guardians: on })}
        />
      </fieldset>

      <fieldset className="grid gap-2" disabled={disabled}>
        <legend className="mb-1 text-sm font-medium">{t("audience_roles")}</legend>
        {roles.isPending ? (
          <Skeleton className="h-16 w-full" />
        ) : roles.isError ? (
          <p className="text-sm text-destructive">{t("load_failed")}</p>
        ) : (
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {roles.data.map((role) => (
              <CheckRow
                key={role.id}
                label={role.name}
                checked={value.role_ids.includes(role.id)}
                onCheckedChange={(on) => set({ role_ids: toggle(value.role_ids, role.id, on) })}
              />
            ))}
          </div>
        )}
      </fieldset>

      <fieldset className="grid gap-3" disabled={disabled}>
        <legend className="mb-1 text-sm font-medium">{t("audience_classes")}</legend>
        <div className="flex flex-wrap gap-4">
          {(["students", "guardians"] as ClassTarget[]).map((target) => (
            <CheckRow
              key={target}
              label={t(`class_target_${target}`)}
              checked={value.class_targets.includes(target)}
              onCheckedChange={(on) =>
                set({ class_targets: toggle(value.class_targets, target, on) })
              }
            />
          ))}
        </div>
        {sections.isPending ? (
          <Skeleton className="h-16 w-full" />
        ) : byClass.length === 0 ? (
          <p className="text-sm text-muted-foreground">{t("no_classes")}</p>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {byClass.map(([classId, group]) => {
              const ids = group.sections.map((s) => s.id);
              const all = ids.every((id) => value.class_section_ids.includes(id));
              return (
                <div key={classId} className="rounded-md border p-3">
                  <CheckRow
                    label={group.name}
                    checked={all}
                    onCheckedChange={(on) =>
                      set({
                        class_section_ids: on
                          ? [...new Set([...value.class_section_ids, ...ids])]
                          : value.class_section_ids.filter((id) => !ids.includes(id)),
                      })
                    }
                  />
                  <div className="mt-2 flex flex-wrap gap-3 ps-6">
                    {group.sections.map((cs) => (
                      <CheckRow
                        key={cs.id}
                        label={cs.section_name}
                        checked={value.class_section_ids.includes(cs.id)}
                        onCheckedChange={(on) =>
                          set({ class_section_ids: toggle(value.class_section_ids, cs.id, on) })
                        }
                      />
                    ))}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </fieldset>

      <fieldset className="grid gap-2" disabled={disabled}>
        <legend className="mb-1 text-sm font-medium">{t("audience_individuals")}</legend>
        <div className="relative">
          <Search
            className="pointer-events-none absolute start-2.5 top-2.5 size-4 text-muted-foreground"
            aria-hidden
          />
          <Input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={t("search_people")}
            aria-label={t("search_people")}
            className="ps-8"
          />
        </div>
        {q.trim().length >= 2 ? (
          <ul className="max-h-56 overflow-auto rounded-md border" aria-label={t("search_results")}>
            {people.isFetching ? (
              <li className="flex items-center gap-2 p-2 text-sm text-muted-foreground">
                <Loader2 className="size-4 animate-spin" aria-hidden />
                {t("searching")}
              </li>
            ) : (people.data ?? []).length === 0 ? (
              <li className="p-2 text-sm text-muted-foreground">{t("no_people")}</li>
            ) : (
              (people.data ?? []).map((person) => {
                const ref = { type: person.type, id: person.id };
                const picked = isPicked(ref);
                return (
                  <li
                    key={`${person.type}-${person.id}`}
                    className="flex items-center justify-between gap-2 border-b p-2 last:border-b-0"
                  >
                    <div className="min-w-0 text-sm">
                      <p className="truncate font-medium">{person.name}</p>
                      <p className="truncate text-xs text-muted-foreground">
                        {t(`person_type_${person.type}`)}
                        {person.description ? ` · ${person.description}` : ""}
                        {person.email ? ` · ${person.email}` : ""}
                      </p>
                    </div>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      disabled={picked}
                      onClick={() =>
                        set({
                          individuals: [...value.individuals, { ...ref, label: person.name }],
                        })
                      }
                      aria-label={t("add_person", { name: person.name })}
                    >
                      <Plus aria-hidden />
                      {picked ? t("added") : t("add")}
                    </Button>
                  </li>
                );
              })
            )}
          </ul>
        ) : null}
        {value.individuals.length > 0 ? (
          <ul className="flex flex-wrap gap-2" aria-label={t("selected_people")}>
            {value.individuals.map((p) => (
              <li key={`${p.type}-${p.id}`}>
                <Badge variant="secondary" className="gap-1">
                  {p.label ?? `${t(`person_type_${p.type}`)} #${p.id}`}
                  <button
                    type="button"
                    className="rounded-sm hover:text-destructive"
                    onClick={() =>
                      set({
                        individuals: value.individuals.filter(
                          (x) => !(x.type === p.type && x.id === p.id),
                        ),
                      })
                    }
                    aria-label={t("remove_person", { name: p.label ?? String(p.id) })}
                  >
                    <X className="size-3" aria-hidden />
                  </button>
                </Badge>
              </li>
            ))}
          </ul>
        ) : null}
      </fieldset>

      <div className="flex flex-wrap items-center gap-3">
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={disabled || isAudienceEmpty(value) || preview.isPending}
          onClick={() => preview.mutate(audienceToApi(value))}
        >
          {preview.isPending ? (
            <Loader2 className="animate-spin" aria-hidden />
          ) : (
            <Users aria-hidden />
          )}
          {t("count_recipients")}
        </Button>
        {preview.data ? (
          <p className="text-sm" role="status" data-testid="audience-count">
            {t("recipient_summary", {
              total: preview.data.total,
              email: preview.data.with_email,
              phone: preview.data.with_phone,
            })}
          </p>
        ) : preview.isError ? (
          <p className="text-sm text-destructive" role="status">
            {t("load_failed")}
          </p>
        ) : null}
      </div>
    </div>
  );
}
