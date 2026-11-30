"use client";

import { Download, FileText, Info } from "lucide-react";
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";
import { toast } from "sonner";

import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { initials } from "@/components/layout/user-menu";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ProfileSelfService } from "@/features/custom-fields/components/portal-profile-editor";
import { isApiError } from "@/lib/api-client";

import { portalApi, usePortalProfile } from "../api";
import type { PortalProfile, ProfileGuardian } from "../schemas";
import { fileSize } from "../utils";
import { PortalErrorState, PortalSection, SectionSkeleton } from "./portal-section";

function Field({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="text-sm break-words">{value ?? "—"}</dd>
    </div>
  );
}

function FieldGrid({ children }: { children: ReactNode }) {
  return <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-2 lg:grid-cols-3">{children}</dl>;
}

export function useDownloadToast() {
  const tErrors = useTranslations("errors");
  return (promise: Promise<void>) =>
    promise.catch((error: unknown) =>
      toast.error(isApiError(error) ? error.message : tErrors("generic")),
    );
}

function GuardianCard({ guardian }: { guardian: ProfileGuardian }) {
  const t = useTranslations("portal.profile");
  return (
    <FieldGrid>
      <Field label={t("father_name")} value={guardian.father_name} />
      <Field label={t("father_phone")} value={guardian.father_phone} />
      <Field label={t("father_occupation")} value={guardian.father_occupation} />
      <Field label={t("mother_name")} value={guardian.mother_name} />
      <Field label={t("mother_phone")} value={guardian.mother_phone} />
      <Field label={t("mother_occupation")} value={guardian.mother_occupation} />
      <Field label={t("guardian_name")} value={guardian.guardian_name} />
      <Field label={t("guardian_relation")} value={guardian.guardian_relation} />
      <Field label={t("guardian_phone")} value={guardian.guardian_phone} />
      <Field label={t("guardian_email")} value={guardian.guardian_email} />
      <Field label={t("guardian_address")} value={guardian.guardian_address} />
    </FieldGrid>
  );
}

function ProfileView({ profile, studentId }: { profile: PortalProfile; studentId: number }) {
  const t = useTranslations("portal.profile");
  const run = useDownloadToast();
  const address = [profile.city, profile.state, profile.postal_code].filter(Boolean).join(", ");

  return (
    <div className="space-y-4">
      <Card>
        <CardContent className="flex flex-col gap-4 sm:flex-row sm:items-center">
          <Avatar className="size-20">
            {profile.photo_url ? <AvatarImage src={profile.photo_url} alt="" /> : null}
            <AvatarFallback className="text-lg">{initials(profile.full_name)}</AvatarFallback>
          </Avatar>
          <div className="space-y-1">
            <p className="text-xl font-semibold">{profile.full_name}</p>
            <p className="text-sm text-muted-foreground">
              {profile.enrollment
                ? `${profile.enrollment.class_section_label} · ${profile.enrollment.academic_year.name}`
                : t("not_enrolled")}
            </p>
            <p className="text-xs text-muted-foreground">
              {t("admission_no")}: {profile.admission_no}
              {profile.enrollment?.roll_no
                ? ` · ${t("roll_no")}: ${profile.enrollment.roll_no}`
                : ""}
            </p>
          </div>
        </CardContent>
      </Card>

      {/* Self-service edit (when the school allows it), pending request and portal custom
          fields; falls back to the read-only hint. */}
      <ProfileSelfService
        studentId={studentId}
        readOnlyNotice={
          <Alert>
            <Info aria-hidden />
            <AlertDescription>{t("read_only_hint")}</AlertDescription>
          </Alert>
        }
      />

      <Card>
        <CardHeader>
          <CardTitle className="text-base">{t("personal")}</CardTitle>
        </CardHeader>
        <CardContent>
          <FieldGrid>
            <Field
              label={t("date_of_birth")}
              value={profile.date_of_birth ? <DateText value={profile.date_of_birth} /> : null}
            />
            <Field
              label={t("gender")}
              value={profile.gender ? t(`genders.${profile.gender}`) : null}
            />
            <Field label={t("blood_group")} value={profile.blood_group} />
            <Field label={t("religion")} value={profile.religion} />
            <Field label={t("category")} value={profile.category_name} />
            <Field label={t("house")} value={profile.house_name} />
            <Field
              label={t("admission_date")}
              value={profile.admission_date ? <DateText value={profile.admission_date} /> : null}
            />
          </FieldGrid>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">{t("contact")}</CardTitle>
        </CardHeader>
        <CardContent>
          <FieldGrid>
            <Field label={t("mobile")} value={profile.mobile_no} />
            <Field label={t("email")} value={profile.email} />
            <Field label={t("current_address")} value={profile.current_address} />
            <Field label={t("permanent_address")} value={profile.permanent_address} />
            <Field label={t("city_state")} value={address || null} />
          </FieldGrid>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">{t("guardians")}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-6">
          {profile.guardians.length === 0 ? (
            <p className="text-sm text-muted-foreground">{t("no_guardians")}</p>
          ) : (
            profile.guardians.map((g, i) => <GuardianCard key={i} guardian={g} />)
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">{t("documents")}</CardTitle>
        </CardHeader>
        <CardContent>
          {profile.documents.length === 0 ? (
            <p className="text-sm text-muted-foreground">{t("no_documents")}</p>
          ) : (
            <ul className="divide-y">
              {profile.documents.map((doc) => (
                <li key={doc.id} className="flex items-center justify-between gap-3 py-2">
                  <div className="flex min-w-0 items-center gap-2">
                    <FileText className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium">{doc.title}</p>
                      <p className="truncate text-xs text-muted-foreground">
                        {doc.file_name} · {fileSize(doc.size_bytes)}
                      </p>
                    </div>
                  </div>
                  <Button
                    variant="outline"
                    size="sm"
                    aria-label={t("download_named", { name: doc.title })}
                    onClick={() =>
                      void run(portalApi.downloadDocument(studentId, doc.id, doc.file_name))
                    }
                  >
                    <Download aria-hidden />
                    <span className="hidden sm:inline">{t("download")}</span>
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      {profile.timeline ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">{t("timeline")}</CardTitle>
          </CardHeader>
          <CardContent>
            {profile.timeline.length === 0 ? (
              <p className="text-sm text-muted-foreground">{t("no_timeline")}</p>
            ) : (
              <ol className="space-y-4 border-s ps-4">
                {profile.timeline.map((entry) => (
                  <li key={entry.id} className="space-y-1">
                    <p className="text-xs text-muted-foreground">
                      <DateText value={entry.entry_date} />
                    </p>
                    <p className="text-sm font-medium">{entry.title}</p>
                    {entry.description ? (
                      <p className="text-sm whitespace-pre-line text-muted-foreground">
                        {entry.description}
                      </p>
                    ) : null}
                    {entry.has_file ? (
                      <Button
                        variant="link"
                        size="sm"
                        className="h-auto px-0"
                        onClick={() =>
                          void run(portalApi.downloadTimelineFile(studentId, entry.id))
                        }
                      >
                        <Download aria-hidden />
                        {t("attachment")}
                      </Button>
                    ) : null}
                  </li>
                ))}
              </ol>
            )}
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}

function ProfileContent({ studentId }: { studentId: number }) {
  const query = usePortalProfile(studentId);
  const t = useTranslations("portal.profile");
  if (query.isPending) return <SectionSkeleton rows={5} />;
  if (query.isError)
    return <PortalErrorState error={query.error} onRetry={() => void query.refetch()} />;
  if (!query.data) return <EmptyState title={t("not_found")} />;
  return <ProfileView profile={query.data} studentId={studentId} />;
}

export function PortalProfilePage() {
  const t = useTranslations("portal");
  return (
    <PortalSection title={t("nav.profile")} feature={null} module={null}>
      {(studentId) => <ProfileContent studentId={studentId} />}
    </PortalSection>
  );
}
