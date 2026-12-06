import type { Metadata } from "next";
import { ItineraryDetail } from "../../../../features/travel-planning/itinerary-detail";

export const metadata: Metadata = { title: "行程详情 · 行序" };

export default async function ItineraryDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <ItineraryDetail id={id} />;
}
