"use client";

import { Settings2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { toast } from "sonner";

import { ErrorState } from "@/components/error-state";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { usePermission } from "@/lib/permissions";

import { cvApi, useCvMutation, useCvSettings } from "../api";
import { CV_SECTIONS, type CvSettings } from "../schemas";

const TOGGLES = [
  "show_photo",
  "show_contact",
  "show_guardian",
  "portal_edit",
  "portal_download",
] as const;

/** CV settings: printed sections and portal access (cv_setting view/edit). */
export function CvSettingsButton() {
  const t = useTranslations("studentCv");
  const canView = usePermission("cv_setting", "view");
  const canEdit = usePermission("cv_setting", "edit");
  const [open, setOpen] = useState(false);
  const query = useCvSettings();
  const [draft, setDraft] = useState<CvSettings | null>(null);
  const save = useCvMutation((body: CvSettings) => cvApi.updateSettings(body));
  useEffect(() => {
    if (open && query.data) setDraft(query.data);
  }, [open, query.data]);
  if (!canView && !canEdit) return null;

  const toggleSection = (section: (typeof CV_SECTIONS)[number], on: boolean) =>
    draft &&
    setDraft({
      ...draft,
      sections: CV_SECTIONS.filter((s) => (s === section ? on : draft.sections.includes(s))),
    });

  return (
    <>
      <Button variant="outline" onClick={() => setOpen(true)}>
        <Settings2 aria-hidden />
        {t("settings")}
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t("settings_title")}</DialogTitle>
            <DialogDescription>{t("settings_description")}</DialogDescription>
          </DialogHeader>
          {query.isPending || !draft ? (
            query.error ? (
              <ErrorState error={query.error} onRetry={() => void query.refetch()} />
            ) : (
              <Skeleton className="h-48 w-full" />
            )
          ) : (
            <div className="space-y-4">
              <fieldset className="space-y-2">
                <legend className="text-sm font-medium">{t("printed_sections")}</legend>
                <div className="grid gap-2 sm:grid-cols-2">
                  {CV_SECTIONS.map((section) => (
                    <div key={section} className="flex items-center gap-2">
                      <Checkbox
                        id={`cv-section-${section}`}
                        checked={draft.sections.includes(section)}
                        disabled={!canEdit}
                        onCheckedChange={(on) => toggleSection(section, on === true)}
                      />
                      <Label htmlFor={`cv-section-${section}`} className="font-normal">
                        {t(`section_${section}`)}
                      </Label>
                    </div>
                  ))}
                </div>
              </fieldset>
              <div className="space-y-2">
                {TOGGLES.map((key) => (
                  <div
                    key={key}
                    className="flex items-center justify-between gap-3 rounded-md border p-3"
                  >
                    <div>
                      <Label htmlFor={`cv-${key}`}>{t(key)}</Label>
                      <p className="text-xs text-muted-foreground">{t(`${key}_hint`)}</p>
                    </div>
                    <Switch
                      id={`cv-${key}`}
                      checked={draft[key]}
                      disabled={!canEdit}
                      onCheckedChange={(on) => setDraft({ ...draft, [key]: on })}
                    />
                  </div>
                ))}
              </div>
            </div>
          )}
          <DialogFooter>
            <Button variant="outline" onClick={() => setOpen(false)}>
              {t("close")}
            </Button>
            {canEdit ? (
              <Button
                disabled={!draft || save.isPending}
                onClick={() =>
                  draft &&
                  save.mutate(draft, {
                    onSuccess: () => {
                      toast.success(t("settings_saved"));
                      setOpen(false);
                    },
                  })
                }
              >
                {t("save")}
              </Button>
            ) : null}
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
