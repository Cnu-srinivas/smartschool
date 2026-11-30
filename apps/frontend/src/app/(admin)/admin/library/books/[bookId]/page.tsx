import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getTranslations } from "next-intl/server";

import { BookDetailPage } from "@/features/library/components/book-detail-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("library");
  return { title: t("books.detail_title") };
}

export default async function Page({ params }: { params: Promise<{ bookId: string }> }) {
  const { bookId } = await params;
  const value = Number(bookId);
  if (!Number.isInteger(value) || value <= 0) notFound();
  return <BookDetailPage bookId={value} />;
}
