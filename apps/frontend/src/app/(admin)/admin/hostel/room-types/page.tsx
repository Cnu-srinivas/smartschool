import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { RoomTypesPage } from "@/features/hostel/components/room-types-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("hostel");
  return { title: t("room_types.title") };
}

export default function Page() {
  return <RoomTypesPage />;
}
