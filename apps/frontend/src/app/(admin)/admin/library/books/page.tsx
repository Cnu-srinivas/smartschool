import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { BooksPage } from "@/features/library/components/books-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("library");
  return { title: t("books.title") };
}

export default function Page() {
  return <BooksPage />;
}
