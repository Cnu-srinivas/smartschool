"use client";

import type { LucideIcon } from "lucide-react";
import { MoreHorizontal } from "lucide-react";
import { useTranslations } from "next-intl";

import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";

export interface RowAction {
  label: string;
  icon?: LucideIcon;
  onSelect: () => void;
  destructive?: boolean;
  disabled?: boolean;
  /** Hide (e.g. permission missing). */
  hidden?: boolean;
}

export function RowActions({ actions, label }: { actions: readonly RowAction[]; label?: string }) {
  const t = useTranslations("dataTable");
  const visible = actions.filter((action) => !action.hidden);
  if (visible.length === 0) return null;
  const regular = visible.filter((a) => !a.destructive);
  const destructive = visible.filter((a) => a.destructive);

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="ghost" size="icon-sm" aria-label={label ?? t("row_actions")}>
          <MoreHorizontal aria-hidden />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        {regular.map(({ label: text, icon: Icon, onSelect, disabled }) => (
          <DropdownMenuItem key={text} onSelect={onSelect} disabled={disabled}>
            {Icon ? <Icon aria-hidden /> : null}
            {text}
          </DropdownMenuItem>
        ))}
        {regular.length > 0 && destructive.length > 0 ? <DropdownMenuSeparator /> : null}
        {destructive.map(({ label: text, icon: Icon, onSelect, disabled }) => (
          <DropdownMenuItem
            key={text}
            onSelect={onSelect}
            disabled={disabled}
            variant="destructive"
          >
            {Icon ? <Icon aria-hidden /> : null}
            {text}
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
