"use client";

import { Users } from "lucide-react";
import { useTranslations } from "next-intl";

import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { usePortalChild } from "@/lib/portal-child";

/** Parents with several linked children pick whose data the portal shows. */
export function ChildSwitcher() {
  const t = useTranslations("portal");
  const { children, studentId, selectChild } = usePortalChild();
  if (children.length === 0) return null;

  return (
    <Select
      value={studentId === null ? undefined : String(studentId)}
      onValueChange={(v) => selectChild(Number(v))}
    >
      <SelectTrigger size="sm" className="w-auto min-w-40" aria-label={t("select_child")}>
        <Users aria-hidden />
        <SelectValue placeholder={t("select_child")} />
      </SelectTrigger>
      <SelectContent align="end">
        {children.map((child) => (
          <SelectItem key={child.student_id} value={String(child.student_id)}>
            {child.full_name}
            {child.class_section_label ? ` (${child.class_section_label})` : ""}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}
