import { useTranslations } from "next-intl";

import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

type Tone = "success" | "warning" | "danger" | "info" | "neutral";

const TONE_CLASSES: Record<Tone, string> = {
  success: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-400",
  warning: "bg-amber-500/15 text-amber-700 dark:text-amber-400",
  danger: "bg-destructive/10 text-destructive",
  info: "bg-sky-500/15 text-sky-700 dark:text-sky-400",
  neutral: "bg-muted text-muted-foreground",
};

/** Common statuses across modules; extend here (and in `status.*` messages) as needed. */
const STATUS_TONES: Record<string, Tone> = {
  active: "success",
  inactive: "neutral",
  enabled: "success",
  disabled: "neutral",
  current: "info",
  pending: "warning",
  approved: "success",
  rejected: "danger",
  cancelled: "neutral",
  paid: "success",
  partial: "warning",
  unpaid: "danger",
  overdue: "danger",
  present: "success",
  absent: "danger",
  late: "warning",
  draft: "neutral",
  published: "success",
  planned: "neutral",
  ready: "success",
  reversed: "danger",
  assigned: "info",
  skipped: "neutral",
  info: "info",
  pass: "success",
  fail: "danger",
  incomplete: "warning",
};

interface StatusBadgeProps {
  status: string;
  /** Override the label (defaults to `status.<status>` or the raw status). */
  label?: string;
  tone?: Tone;
  className?: string;
}

export function StatusBadge({ status, label, tone, className }: StatusBadgeProps) {
  const t = useTranslations("status");
  const key = status.toLowerCase();
  const resolvedTone = tone ?? STATUS_TONES[key] ?? "neutral";
  const text = label ?? (t.has(key) ? t(key) : status);
  return (
    <Badge
      variant="secondary"
      className={cn("border-transparent", TONE_CLASSES[resolvedTone], className)}
    >
      {text}
    </Badge>
  );
}
