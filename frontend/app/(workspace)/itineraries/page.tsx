import type { Metadata } from "next";
import { Suspense } from "react";
import { Spinner } from "../../../components/ui";
import { ItineraryList } from "../../../features/travel-planning/itinerary-list";

export const metadata: Metadata = { title: "我的行程 · 行序" };

export default function ItinerariesPage() {
  return <Suspense fallback={<Spinner label="正在加载我的行程" />}><ItineraryList /></Suspense>;
}
