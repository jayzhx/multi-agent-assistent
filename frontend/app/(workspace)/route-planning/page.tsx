import type { Metadata } from "next";
import { RoutePlanningPage } from "../../../features/route-planning/route-planning-page";

export const metadata: Metadata = { title: "路途规划 · 行序" };

export default function Page() {
  return <RoutePlanningPage />;
}
