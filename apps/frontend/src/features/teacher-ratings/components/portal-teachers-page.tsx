"use client";

import { Loader2, Users } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { EmptyState } from "@/components/empty-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import {
  PortalErrorState,
  PortalSection,
  SectionSkeleton,
} from "@/features/portal/components/portal-section";
import { isApiError } from "@/lib/api-client";

import { teacherRatingsApi, usePortalTeachers, useTeacherRatingMutation } from "../api";
import type { TeacherRatingTeacher } from "../schemas";
import { Stars, StarInput } from "./stars";
import { RatingStatusBadge } from "./teacher-ratings-page";

export function PortalTeachersPage() {
  const t = useTranslations("teacherRatings.portal");
  return (
    <PortalSection title={t("title")} feature="teachers_rating" module={null}>
      {(studentId) => <TeachersContent studentId={studentId} />}
    </PortalSection>
  );
}

function TeachersContent({ studentId }: { studentId: number }) {
  const t = useTranslations("teacherRatings.portal");
  const query = usePortalTeachers(studentId);
  if (query.isPending) return <SectionSkeleton rows={3} />;
  if (query.isError)
    return <PortalErrorState error={query.error} onRetry={() => void query.refetch()} />;
  if (query.data.teachers.length === 0)
    return <EmptyState icon={Users} title={t("empty")} description={t("empty_hint")} />;
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">{t("intro")}</p>
      <div className="grid gap-4 md:grid-cols-2">
        {query.data.teachers.map((teacher) => (
          <TeacherCard key={teacher.staff_id} teacher={teacher} studentId={studentId} />
        ))}
      </div>
    </div>
  );
}

export function TeacherCard({
  teacher,
  studentId,
}: {
  teacher: TeacherRatingTeacher;
  studentId: number;
}) {
  const t = useTranslations("teacherRatings.portal");
  const [rating, setRating] = useState<number | null>(null);
  const [comment, setComment] = useState("");
  const [error, setError] = useState<string | null>(null);
  const rate = useTeacherRatingMutation(
    (body: { rating: number; comment: string | null }) =>
      teacherRatingsApi.rate(studentId, { staff_id: teacher.staff_id, ...body }),
    { silentError: true },
  );
  const labelId = `rating-${teacher.staff_id}`;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (rating === null) {
      setError(t("pick_rating"));
      return;
    }
    setError(null);
    rate.mutate(
      { rating, comment: comment.trim() || null },
      {
        onSuccess: () => toast.success(t("thanks")),
        onError: (e) => setError(isApiError(e) ? e.message : t("failed")),
      },
    );
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2 text-base">
          {teacher.full_name}
          {teacher.is_class_teacher ? (
            <Badge variant="secondary">{t("class_teacher")}</Badge>
          ) : null}
        </CardTitle>
        <p className="text-sm text-muted-foreground">
          {[teacher.designation, teacher.subjects.join(", ")].filter(Boolean).join(" · ") || "—"}
        </p>
      </CardHeader>
      <CardContent>
        {teacher.my_rating ? (
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <Stars value={teacher.my_rating.rating} />
              <RatingStatusBadge status={teacher.my_rating.status} />
            </div>
            {teacher.my_rating.comment ? (
              <p className="text-sm whitespace-pre-line">{teacher.my_rating.comment}</p>
            ) : null}
            <p className="text-xs text-muted-foreground">{t("already_rated")}</p>
          </div>
        ) : (
          <form onSubmit={submit} className="space-y-3" noValidate>
            <div className="space-y-1">
              <p id={labelId} className="text-sm font-medium">
                {t("your_rating")}
              </p>
              <StarInput
                name={`stars-${teacher.staff_id}`}
                value={rating}
                onChange={setRating}
                labelledBy={labelId}
                disabled={rate.isPending}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor={`comment-${teacher.staff_id}`}>{t("comment")}</Label>
              <Textarea
                id={`comment-${teacher.staff_id}`}
                value={comment}
                maxLength={1000}
                onChange={(e) => setComment(e.target.value)}
                disabled={rate.isPending}
              />
            </div>
            {error ? (
              <p className="text-sm text-destructive" role="alert">
                {error}
              </p>
            ) : null}
            <Button type="submit" size="sm" disabled={rate.isPending}>
              {rate.isPending ? (
                <Loader2 className="animate-spin" data-icon="inline-start" aria-hidden />
              ) : null}
              {t("submit")}
            </Button>
          </form>
        )}
      </CardContent>
    </Card>
  );
}
