import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { RoomsPage } from "@/features/hostel/components/rooms-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("hostel");
  return { title: t("rooms.title") };
}

export default function Page() {
  return <RoomsPage />;
}
